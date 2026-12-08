"""BrickBuilder jobs and persistence around Nova's own private agent service."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import tempfile
from pathlib import Path
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import Field, PrivateAttr, field_validator, model_validator

from .imageToBricks import ImageToBricksResponse
from .astrologyToBricks import AGENT, astrology_to_bricks
from .fableToBricks import fable_to_bricks
from .llmToBricks import LlmToBricksRequest, SUPPORTED_MODELS
from ..utils.generation_mode import IMPORTED_MODEL_ENDPOINTS, ALL_PARTS_AGENT_ENDPOINTS
from ..utils.provider_keys import resolve as resolve_provider_key, personal_billing_task
from ..utils.auth import deduct_credits, get_user_with_optional_auth, handle_auth_and_tracking
from ..utils.authorization import owns_generation, require_generation_access
from ..utils.generation_storage import generation_storage
from ..utils.generation_tasks import start_generation_task
from ..utils.llm_output import run_with_output
from ..utils.build_design_guidance import guided_build_prompt
from ..utils.building_agents import (FABLE_AGENTS, PIP_AGENT, PIP_AGENTS, RETIRED_AGENTS, can_choose_building_agent,
                                    in_process_agent, open_to_everyone)
from ..utils.nova_service import NovaService, NovaDraftError, NOVA_INSTRUCTIONS_FILE
from ..utils.saved_parts_inventory import load_inventory, save_inventory
from ..utils.parts_inventory import PartsInventory
from ..utils.prompt_parts_limit import saved_parts_limit, tighter_parts_limit
from ..utils.pip_drafts import draft_archive, is_model_draft, is_pip_draft
from ..utils.storage_upload import upload_artifact
from ..utils.pack_ldraw_model import LDrawPacker
from ..utils.posthog_client import track_error, track_image_conversion
from ..utils.generation_attribution import infer_input_type

def _nova_service(request, auth_info):
    previous = request._nova_session
    key = 'local-native' if request.auth_mode == 'native' else f"{auth_info.get('is_anonymous', True)}:{auth_info.get('user_id') or auth_info.get('guest_user_id')}"
    if request._provider_api_key:
        key += ':personal:' + hashlib.sha256(request._provider_api_key.encode()).hexdigest()
    return NovaService(tenant_key=key, tenant_id=previous.get('tenant') if previous else None, **({'api_key': request._provider_api_key} if request._provider_api_key else {}))


logger = logging.getLogger(__name__)
_background_tasks: set[asyncio.Task] = set()


def _generation_timeout() -> float | None:
    try:
        seconds = float(os.getenv("NOVA_TIMEOUT_SECONDS", "0"))
        return seconds if math.isfinite(seconds) and 60 <= seconds <= 86400 else None
    except ValueError:
        return None


class NovaToBricksRequest(LlmToBricksRequest):
    building_agent: str = PIP_AGENT
    # The model for an agent that offers a choice (the Pip agent). None uses the agent's default.
    agent_model: str | None = Field(default=None, max_length=64)
    # Show the agent the example builds closest to the request first (Generation settings; the Pip agent).
    # The website sends it on unless the customer turned it off.
    use_examples: bool = False
    auth_mode: Literal["api_key", "native"] = "api_key"
    parts_inventory: PartsInventory | None = None

    @field_validator('building_agent')
    @classmethod
    def known_agent(cls, value):
        if value != "nova" and not in_process_agent(value):
            raise ValueError("Unknown building agent")
        return value

    @model_validator(mode="after")
    def offered_agent_and_model(self):
        # A retired agent's earlier builds can still be changed, but it starts no new ones.
        if self.building_agent in RETIRED_AGENTS and not self.generation_id:
            raise ValueError("This building agent has been replaced; choose another")
        if self.agent_model is not None:
            variant = FABLE_AGENTS.get(self.building_agent)
            if variant is None or (self.agent_model != variant.model and self.agent_model not in variant.models):
                raise ValueError("This building agent does not offer that model")
        return self

    @field_validator('parts_inventory')
    @classmethod
    def compatible_inventory(cls, value):
        # Override the Basic bricks validator inherited from LlmToBricksRequest.
        return value

    _nova_session: dict | None = PrivateAttr(default=None)
    _nova_source_ldr: str | None = PrivateAttr(default=None)
    _nova_uploaded_source: bool = PrivateAttr(default=False)
    _nova_input_type: Optional[str] = PrivateAttr(default=None)
    _nova_input_format: Optional[str] = PrivateAttr(default=None)


class PipModelCallRequest(NovaToBricksRequest):
    model: str = FABLE_AGENTS[PIP_AGENT].model

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        return FABLE_AGENTS[PIP_AGENT].using(value.strip()).model

    @model_validator(mode="after")
    def resolve_model_choice(self):
        if "model" in self.model_fields_set:
            if self.agent_model is not None and self.agent_model != self.model:
                raise ValueError("Choose one model for Pip")
            self.agent_model = self.model
        return self

    @field_validator("building_agent")
    @classmethod
    def pip_agent_only(cls, value):
        if value not in PIP_AGENTS:
            raise ValueError("Choose a Pip agent for this endpoint")
        return value


async def _prepare_edit(request: NovaToBricksRequest, auth_info: dict, source=None) -> None:
    if source is None:
        source = await generation_storage.get_generation(request.generation_id)
    if not source:
        raise HTTPException(404, 'Generation not found')
    source_limit = saved_parts_limit(source)
    request.max_parts = tighter_parts_limit(request.max_parts, source_limit)
    try:
        require_generation_access(source, auth_info)
        owned = True
    except HTTPException:
        owned = False
    if source.get('endpoint') == 'llmToBricks':
        raise HTTPException(409, 'This model uses Basic bricks mode. Keep that mode when editing it.')
    if owned and source.get('has_parts_inventory'):
        request.parts_inventory = await load_inventory(
            generation_storage, source.get('restored_from_id') or request.generation_id)
    request._nova_input_type = source.get('input_type') or infer_input_type(source.get('endpoint'))
    request._nova_input_format = source.get('input_format')
    request._nova_uploaded_source = source.get('endpoint') in {*IMPORTED_MODEL_ENDPOINTS, 'glbToBricks', 'objToBricks'}
    # Restored geometry starts a fresh chat. The original chat may have since
    # advanced past the restored snapshot.
    if owned and not request._nova_uploaded_source and not source.get('restored_from_id'):
        try:
            request._nova_session = await _owned_session(request.generation_id, auth_info)
        except HTTPException as exc:
            if exc.status_code != 409 or source.get('status') != 'completed' or source.get('endpoint') != 'novaToBricks':
                raise
        else:
            # Finished models can change providers or accounts by importing their
            # geometry into a fresh chat. Anthropic thinking signatures belong to
            # the account that created them and cannot follow a credential switch.
            previous = request._nova_session
            if source_limit is None:
                request.max_parts = tighter_parts_limit(request.max_parts, saved_parts_limit(previous))
            # Owned edits/resumes keep their original inventory, including provider switches.
            if previous.get('parts_inventory'):
                request.parts_inventory = PartsInventory.model_validate(previous['parts_inventory'])
            account_changed = (previous['model'].startswith('claude-')
                               and previous['auth_mode'] == 'api_key'
                               and previous.get('provider_key_id') != _anthropic_key_id(request._provider_api_key))
            account_changed = account_changed or previous.get('personal_billing', False) != bool(request._provider_api_key)
            if request._provider_api_key and previous.get('provider_key_id') != _anthropic_key_id(request._provider_api_key):
                account_changed = True
            if account_changed and source.get('status') != 'completed':
                raise HTTPException(409, 'Continue this unfinished build with its original billing source and key, or start a new build.')
            if source.get('status') == 'completed' and (request.model != previous['model'] or account_changed):
                request._nova_session = None
            else:
                request.model = request._nova_session['model']
                request.auth_mode = request._nova_session['auth_mode']
            if source.get('status') != 'completed':
                return
    # Completed geometry is public; sessions and source archives are not.
    if source.get('status') != 'completed' or (source.get('endpoint') not in {'novaToBricks', 'uploadLdraw'} and not request._nova_uploaded_source):
        raise HTTPException(404, 'Generation not found')
    if not source.get('ldr_url'):
        if request._nova_session:
            return
        raise HTTPException(409, 'This model has no saved geometry to copy')
    content = await generation_storage.download_file_from_storage(source['ldr_url'])
    if not content or len(content) > 16 * 1024 * 1024:
        raise HTTPException(409, 'The saved model cannot be imported into Nova')
    try:
        request._nova_source_ldr = content.decode('utf-8')
    except UnicodeDecodeError:
        raise HTTPException(409, 'The saved model cannot be imported into Nova') from None


def _anthropic_key_id(api_key=None) -> str | None:
    from ..utils.provider_keys import provider_env
    key = api_key or provider_env("ANTHROPIC_API_KEY")
    return hashlib.sha256(key.encode()).hexdigest() if key else None


async def _save_session(generation_id: str, session: dict):
    if session.get("model", "").startswith("claude-") and session.get("auth_mode") == "api_key":
        session = {**session, "provider_key_id": _anthropic_key_id()}
    bucket = generation_storage.client.storage.from_("generation-output")
    await upload_artifact(bucket, path=f"{generation_id}/nova-session.json",
                          file=json.dumps(session, allow_nan=False).encode(), content_type="application/json")


async def _owned_session(generation_id: str, auth_info: dict) -> dict:
    generation = await generation_storage.get_generation(generation_id)
    if not generation:
        raise HTTPException(status_code=404, detail="Generation not found")
    require_generation_access(generation, auth_info)
    if generation.get("endpoint") != "novaToBricks":
        raise HTTPException(status_code=400, detail="This generation does not have a Nova session")
    if generation.get("status") not in {"completed", "failed", "cancelled"}:
        raise HTTPException(status_code=409, detail="Wait for the current Nova job to finish before continuing it")
    try:
        bucket = generation_storage.client.storage.from_("generation-output")
        data = await asyncio.to_thread(bucket.download, f"{generation_id}/nova-session.json")
        if len(data) > 2 * 1024 * 1024:
            raise ValueError("Oversized session metadata")
        session = json.loads(data)
        NovaService.session_id(session['chat_id'])
        if not isinstance(session.get('tenant'), str) or len(session['tenant']) != 64:
            raise ValueError('Invalid tenant metadata')
        if session['model'] not in SUPPORTED_MODELS or session['auth_mode'] not in {'api_key', 'native'}:
            raise ValueError("Invalid session metadata")
        if session.get('parts_inventory'):
            PartsInventory.model_validate(session['parts_inventory'])
        return session
    except Exception:
        raise HTTPException(status_code=409, detail="This generation predates the Nova runtime integration or its session is unavailable") from None


@personal_billing_task
async def process_nova_to_bricks_task(generation_id, request, user_info, auth_info, on_thinking=None, on_progress=None):
    async def heartbeat():
        while True:
            await asyncio.sleep(5)
            try:
                await generation_storage.heartbeat(generation_id)
            except Exception:
                logger.warning("Unable to refresh Nova heartbeat for %s", generation_id, exc_info=True)

    heartbeat_task = None
    try:
        await generation_storage.update_status(generation_id, "processing")
        heartbeat_task = asyncio.create_task(heartbeat())
        provider = SUPPORTED_MODELS[request.model].provider
        async with _nova_service(request, auth_info) as nova:
            try:
                build_request = request.model_copy(update={"prompt": guided_build_prompt(request.prompt)})
                result = await asyncio.wait_for(nova.run(build_request, provider,
                    lambda session: _save_session(generation_id, session), on_thinking, request._nova_session,
                    on_progress=on_progress),
                    timeout=_generation_timeout())
            except NovaDraftError as exc:
                bucket = generation_storage.client.storage.from_('generation-output')
                await upload_artifact(bucket, path=f'{generation_id}/nova-draft.zip',
                                      file=exc.archive, content_type='application/zip')
                raise
            except asyncio.TimeoutError:
                raise ValueError("Nova reached the build time limit. Its session is retained for continuation.") from None
        if on_thinking:
            await on_thinking("\n\nSaving Nova's model and source files.\n\n")
        if on_progress:
            await on_progress("Saving your model and source files")
        with tempfile.TemporaryDirectory(prefix="brickbuilder-nova-import-") as directory:
            model_path = Path(directory) / "model.mpd"
            model_path.write_text(result.mpd, encoding="utf-8")
            packer = LDrawPacker(ldraw_path=os.getenv("LDRAW_DIR"))
            packed_path = await asyncio.to_thread(packer.pack_ldraw_model, str(model_path))
            packed_mpd = Path(packed_path).read_text(encoding="utf-8")
        if request.image_inputs:
            image = request.image_inputs[0].data_url
            await generation_storage.store_images(generation_id=generation_id, original_image_url=image, processed_image_url=image)
        await generation_storage.store_model_file(generation_id, result.ldr, "ldr", raise_on_error=True)
        # Staging's shared schema stores ldr_url, without an mpd_url column.
        # The viewer packs this display LDR through /ldrToMpd, as for other
        # generations. Nova's original hierarchy remains in the source ZIP.
        # The display export has one root physical placement per line. Embedded
        # DAT definitions, if present, are retained for viewing but are not inventory.
        root = result.ldr.split("\n0 FILE ", 1)[0]
        await generation_storage.store_parts_list_csv(generation_id, root, raise_on_error=True)
        if result.preview:
            await generation_storage.store_preview_image(generation_id, result.preview)
        bucket = generation_storage.client.storage.from_("generation-output")
        await upload_artifact(bucket, path=f"{generation_id}/nova-source.zip", file=result.archive,
                              content_type="application/zip")
        if result.instructions:
            await upload_artifact(bucket, path=f"{generation_id}/{NOVA_INSTRUCTIONS_FILE}",
                                  file=result.instructions.encode('utf-8'), content_type="text/plain")
        await deduct_credits(user_info=user_info, auth_info=auth_info, credits_to_deduct=1,
                             operation_description=f"Nova generation ({request.model})")
        await generation_storage.update_status(generation_id, "completed")
        track_image_conversion(user_id=user_info["user_email"], success=True, has_mpd=True,
                               ldr_size=len(result.ldr), mpd_size=len(packed_mpd.encode()), image_type="nova_full_set",
                               is_developer=user_info["is_developer"])
        return None
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.exception("Nova generation failed for %s", generation_id)
        message = str(getattr(exc, "detail", None) or exc) or "Nova generation failed"
        if isinstance(exc, NovaDraftError) and exc.__cause__:
            await generation_storage.record_failure(generation_id, message, str(exc.__cause__))
        else:
            await generation_storage.update_status(generation_id, "failed", message)
        track_error(error_type=type(exc).__name__, error_message=message, endpoint="/novaToBricks",
                    user_id=user_info.get("user_email", "anonymous"))
        return message
    finally:
        if heartbeat_task:
            heartbeat_task.cancel()
            await asyncio.gather(heartbeat_task, return_exceptions=True)


async def nova_to_bricks(request: NovaToBricksRequest, auth_info: dict = Depends(get_user_with_optional_auth), http_request=None) -> ImageToBricksResponse:
    if generation_storage is None:
        raise HTTPException(status_code=503, detail="Generation storage is unavailable")
    source = await generation_storage.get_generation(request.generation_id) if request.generation_id else None
    if request.generation_id and (not source or source.get("deleted_at")):
        raise HTTPException(404, "Generation not found")
    if source and source.get("status") != "completed" and not is_pip_draft(source):
        require_generation_access(source, auth_info)
    source_agent = in_process_agent(source.get("model_used_3d")) if source else None
    if source and is_model_draft(source) and not is_pip_draft(source) and request.building_agent != "nova":
        # An older agent's failed session may lack a saved design. Edit its archived geometry with Pip.
        request.building_agent = PIP_AGENT
        request.agent_model = None
        source_agent = None
    forks_public_agent = source is not None and source_agent is not None and not owns_generation(source, auth_info)
    if forks_public_agent:
        request.building_agent = PIP_AGENT
        request.agent_model = None
    if (not open_to_everyone(request.building_agent, request.agent_model)
            and not can_choose_building_agent(auth_info, http_request)):
        name = {AGENT: "Astrology", "nova": "Nova"}.get(request.building_agent, "Fable")
        raise HTTPException(403, f"{name} is unavailable for this account.")
    agent = request.building_agent if forks_public_agent else source_agent or request.building_agent
    if isinstance(request, PipModelCallRequest) and agent not in PIP_AGENTS:
        raise HTTPException(409, "Edit this model with its original building agent.")
    if agent == AGENT:
        return await astrology_to_bricks(request, auth_info, source, http_request=http_request)
    if agent in FABLE_AGENTS:
        return await fable_to_bricks(request, auth_info, source, http_request=http_request)
    await resolve_provider_key(request, auth_info, SUPPORTED_MODELS[request.model].provider)
    if request.generation_id:
        await _prepare_edit(request, auth_info, source)
        await resolve_provider_key(request, auth_info, SUPPORTED_MODELS[request.model].provider)
    if request.auth_mode == 'native':
        from ..utils.local_provider_connections import require_local_development
        if http_request is None:
            raise HTTPException(status_code=403, detail="Native Nova connections require localhost")
        require_local_development(http_request)
    provider = SUPPORTED_MODELS[request.model].provider
    user_info = handle_auth_and_tracking(auth_info=auth_info, endpoint="/novaToBricks", required_credits=1,
        track_properties={"has_image": bool(request.image_inputs), "model": request.model, "provider": provider,
                          "auth_mode": request.auth_mode, "is_edit": bool(request.generation_id)})
    try:
        async with _nova_service(request, auth_info) as nova:
            await nova.generation_ready()
            if not request._provider_api_key:
                await nova.configure_model(request.model, SUPPORTED_MODELS[request.model].provider, request.auth_mode)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    generation_id = await generation_storage.create_generation(
        guest_ip_hash=auth_info.get('rate_limit_id'),
        personal_billing=bool(request._provider_api_key),
        user_id=auth_info.get("user_id", user_info["user_email"]),
        user_type="anonymous" if user_info["is_anonymous"] else "authenticated",
        prompt=request.prompt or "Image reference", detail_level=request.detail_level,
        endpoint="novaToBricks", model_3d=request.model, max_parts=request.max_parts,
        input_type=request._nova_input_type or ("image" if request.image_inputs else "text"),
        input_format=request._nova_input_format, entry_page=request.entry_page,
        edit_generation_id=request.generation_id,
    )
    await save_inventory(generation_storage, generation_id, request.parts_inventory)
    task = start_generation_task(generation_id, run_with_output(generation_id, process_nova_to_bricks_task, request, user_info, auth_info, native_progress=True))
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return ImageToBricksResponse(generation_id=generation_id, message="Nova generation started. Poll /generation/{generation_id} for status.")


async def get_nova_source(generation_id: str, auth_info: dict = Depends(get_user_with_optional_auth)) -> Response:
    if generation_storage is None:
        raise HTTPException(status_code=503, detail="Generation storage is unavailable")
    generation = await generation_storage.get_generation(generation_id)
    if not generation:
        raise HTTPException(status_code=404, detail="Generation not found")
    require_generation_access(generation, auth_info)
    draft = generation.get("status") == "failed"
    # An agent that runs inside the API keeps no Nova source, but its rejected draft is stored the same way.
    if (generation.get("endpoint") not in ALL_PARTS_AGENT_ENDPOINTS or generation.get("status") not in {"completed", "failed"}
            or (in_process_agent(generation.get("model_used_3d")) and not draft)):
        raise HTTPException(status_code=404, detail="Nova source is not available for this generation")
    filename = "nova-draft.zip" if draft else "nova-source.zip"
    try:
        bucket = generation_storage.client.storage.from_("generation-output")
        artifact_id = generation.get('restored_from_id') or generation_id
        data = (await draft_archive(generation_storage, generation) if draft and generation.get("validation_source_id")
                else await asyncio.to_thread(bucket.download, f"{artifact_id}/{filename}"))
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Nova source archive not found") from exc
    return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="nova-draft.zip"' if draft else 'attachment; filename="nova-set-source.zip"',
                                                                "Cache-Control": "private, no-store"})
