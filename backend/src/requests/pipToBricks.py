"""All parts builds and revisions for the Pip agent."""

from __future__ import annotations

import ast
import asyncio
import base64
import io
import json
import logging
import os
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx
from fastapi import HTTPException
from storage3.exceptions import StorageApiError

from pip_agent.app import ASSISTED as EXAMPLE_METHODS
from pip_agent.app import Options, start_build
from pip_agent.authored_guide import has_routes
from pip_agent.examples.vehicle_parts import pack_vehicle_parts
from pip_agent.ldraw import default_library_dir
from pip_agent.pip_routing import ROUTES, SOL
from pip_agent.provider import ProviderError
from pip_agent.recipes import included_recipes
from pip_agent.render import find_leocad
from pip_agent.runner import SandboxError, script_account
from pip_agent.sandbox import validate_script
from pip_agent.set_vehicle import vehicle_subject

from ..utils import auth, owner_alerts
from ..utils.agent_artifacts import INSTRUCTIONS_FILE
from ..utils.auth import handle_auth_and_tracking
from ..utils.authorization import owns_generation, require_generation_access
from ..utils.build_design_guidance import guided_build_prompt
from ..utils.building_agents import (
    ADMIN_MODELS,
    CLAUDE_V1,
    DEFAULT_PREMIUM_VERSION,
    ONE_BY_ONE,
    PIP_AGENT,
    PIP_AGENTS,
    PIP_CONFIGS,
    PIP_ENDPOINT,
    PipModel,
    can_choose_building_agent,
    open_to_everyone,
    premium_versions,
    selectable_models,
)
from ..utils.generation_budget import current_generation_usage
from ..utils.generation_mode import ALL_PARTS_AGENT_ENDPOINTS, IMPORTED_MODEL_ENDPOINTS
from ..utils.generation_storage import generation_storage
from ..utils.generation_tasks import start_generation_task
from ..utils.generation_titles import fallback_title
from ..utils.inventory_routing import InventorySource, describe, infer_inventory
from ..utils.llm_output import run_with_output
from ..utils.parts_catalog import PartsUnavailable, flat_model_inventory
from ..utils.parts_inventory import PartsInventory
from ..utils.pip_drafts import (
    DRAFT_ARCHIVE,
    DRAFT_ERROR,
    DRAFT_MODEL,
    MAX_DRAFT_FILE_BYTES,
    VALIDATION_MESSAGES,
    _read_model,
    can_repeat_validation,
    draft_archive,
    draft_credit_refunded,
    is_model_draft,
    is_pip_draft,
    read_draft_model,
    validate_preserved_sections,
    validation_attempt,
    validation_findings,
    validation_status,
)
from ..utils.pip_source_model import flat_view, import_source
from ..utils.pip_suggestions import USE_PARTS
from ..utils.prompt_parts_limit import saved_parts_limit, tighter_parts_limit
from ..utils.provider_keys import pip_keys
from ..utils.reference_photos import prepare_reference_photos
from ..utils.saved_parts_inventory import (
    load_inventory_snapshot,
    load_owned_parts_list,
    save_inventory,
)
from ..utils.storage_upload import upload_artifact
from .imageToBricks import ImageToBricksResponse

DESIGN_FILE = "pip-design.json"
LEGACY_DESIGN_FILE = "fable-design.json"
DRAFT_FILES = (DRAFT_MODEL, "parts.csv", "verification.json", "README.txt")
# Builds are long and each holds a worker thread, so they get their own small pool: a rush of
# Pip requests waits its turn instead of starving the rest of the API, and is refused past that.
MAX_BUILDS = max(1, int(os.getenv("PIP_MAX_CONCURRENT_BUILDS", os.getenv("FABLE_MAX_CONCURRENT_BUILDS", "3"))))
MAX_WAITING = 2 * MAX_BUILDS
BUILD_SECONDS = 30 * 60  # no new model call starts after this; the best clean revision is delivered
HARD_STOP_SECONDS = BUILD_SECONDS + 15 * 60  # a build still running then is abandoned
logger = logging.getLogger(__name__)
_builds = ThreadPoolExecutor(max_workers=MAX_BUILDS, thread_name_prefix="pip-build")
_in_flight = 0
# What the customer is shown while the agent uses each of its tools.
PROGRESS = {
    "search_parts": "Choosing parts", "inspect_part": "Choosing parts", "view_parts": "Choosing parts",
    "find_refs": "Finding construction examples", "extract_ref": "Studying the selected examples",
    "find_blueprint": "Finding construction examples", "use_blueprint": "Studying the selected examples",
    "find_parts": "Choosing parts", "search_parts_semantic": "Choosing parts",
    "measure_joints": "Measuring attachment points", "try_sections": "Testing individual assemblies",
    "fit_groups": "Aligning loose sections",
    "write_file": "Building the model", "run_python": "Building the model", "edit_file": "Improving the model",
    "check_model": "Checking the model", "render_model": "Reviewing the rendered model",
    "render_showcase": "Reviewing the rendered model", "render_steps": "Reviewing the rendered model",
    "publish_model": "Saving your model and building instructions",
    "look_up": "Choosing parts", "write_script": "Building the model", "build": "Building the model",
    "request_redesign": "Redesigning the section", "install_section": "Building a replacement section",
    "edit_script": "Improving the model", "patch": "Improving the model",
    "render": "Reviewing the rendered model", "finish": "Saving your model and building instructions",
}


class BuildCancelled(Exception):
    """The generation was cancelled; stop the agent at its next step."""


class BuildTimedOut(Exception):
    """The build ran far past its time limit; stop the agent at its next step."""


class RejectedDraft(ValueError):
    """No revision passed the checks. The last build stays downloadable, with its verification report."""

    def __init__(self, archive: bytes, reason: str):
        super().__init__(DRAFT_ERROR)
        self.archive = archive
        self.reason = reason


def _rejection_reason(folder: Path, stop_reason: str) -> str:
    report = folder / "verification.json"
    try:
        if report.is_symlink() or report.stat().st_size > MAX_DRAFT_FILE_BYTES:
            return stop_reason
        data = json.loads(report.read_bytes())
    except (OSError, ValueError):
        return stop_reason
    if not isinstance(data, dict):
        return stop_reason
    reason = str(data.get("stopped") or stop_reason)
    errors = data.get("errors")
    if isinstance(errors, list) and errors:
        examples = [f"{issue['kind']}: {issue['message']}" for issue in errors[:3]
                    if isinstance(issue, dict) and issue.get("kind") and issue.get("message")]
        reason += f". Failed checks ({len(errors)}): " + " | ".join(examples)
    return reason


def _draft_archive(folder: Path) -> bytes:
    """The rejected build, its parts list and its failed checks as one bounded zip."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in DRAFT_FILES:
            source = folder / name
            if source.is_file() and not source.is_symlink() and source.stat().st_size <= MAX_DRAFT_FILE_BYTES:
                if name == DRAFT_MODEL:
                    archive.writestr(name, pack_vehicle_parts(source.read_text(encoding="utf-8")))
                else:
                    archive.write(source, name)
    return buffer.getvalue()


@dataclass(frozen=True)
class Design:
    """What a later revision needs from an earlier build: its script and what was asked for."""

    script: str
    requests: tuple[str, ...]
    model: str | None = None  # the model that built it, for an agent that offers a choice
    last_change: str = ""
    source_ldraw: str | None = None
    name: str = ""
    validation_prompt: str = ""
    validation_guidance: str = ""
    preserved_sections: frozenset[str] = frozenset()
    instruction_source: str | None = None


@dataclass(frozen=True)
class Built:
    ldraw: str
    script: str
    preview: bytes | None
    vehicle_title: str | None = None
    vehicle_edit: dict | None = None


async def _import_geometry(source: dict, auth_info: dict) -> Design:
    """Import only the geometry visible in the model viewer."""
    if source.get("status") != "completed":
        if not is_pip_draft(source):
            require_generation_access(source, auth_info)
        if not is_model_draft(source):
            raise HTTPException(409, "Pip needs a saved model to edit.")
        draft = await read_draft_model(generation_storage, source)
        if draft is None:
            require_generation_access(source, auth_info)
            raise HTTPException(409, "This draft has no saved geometry to edit.")
        content = draft.encode("utf-8")
    else:
        restored_pip = (source.get("endpoint") == "updateModel" and source.get("model_used_3d") in PIP_AGENTS
                        and (source.get("restored_from_id") or source.get("saved_from_id")))
        importable = {*ALL_PARTS_AGENT_ENDPOINTS, *IMPORTED_MODEL_ENDPOINTS}
        if not restored_pip and source.get("endpoint") not in importable:
            raise HTTPException(409, "Keep the original build mode when editing this model.")
        if not source.get("ldr_url"):
            raise HTTPException(409, "This model has no saved geometry to edit.")
        content = await generation_storage.download_file_from_storage(source["ldr_url"])
    try:
        script, geometry = await asyncio.to_thread(import_source, content, None)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    name = source.get("name") if source.get("status") == "completed" or owns_generation(source, auth_info) else None
    return Design(script, (), source_ldraw=geometry, name=name or "")


async def _read_saved_design(artifact_id: str) -> dict:
    bucket = generation_storage.client.storage.from_("generation-output")
    try:
        data = await asyncio.to_thread(bucket.download, f"{artifact_id}/{DESIGN_FILE}")
    except (FileNotFoundError, StorageApiError) as exc:
        if isinstance(exc, StorageApiError) and str(exc.status) != "404" and exc.code not in {"not_found", "NoSuchKey"}:
            raise
        data = await asyncio.to_thread(bucket.download, f"{artifact_id}/{LEGACY_DESIGN_FILE}")
    if len(data) > 2 * 1024 * 1024:
        raise ValueError("Oversized saved design")
    saved = json.loads(data)
    if not isinstance(saved, dict) or not isinstance(saved.get("script"), str) or not saved["script"].strip():
        raise ValueError("Invalid saved design")
    return saved


async def _pip_snapshot_design(source: dict, auth_info: dict) -> Design:
    """Resolve the selected public geometry to its own script, including saves of restored copies."""
    snapshot = source
    own_history = owns_generation(source, auth_info)
    visited = {source["id"]}
    while ancestor := snapshot.get("saved_from_id") or snapshot.get("restored_from_id"):
        if ancestor in visited:
            return await _import_geometry(source, auth_info)
        visited.add(ancestor)
        own_history = own_history and not snapshot.get("saved_from_id")
        snapshot = await generation_storage.get_generation(ancestor, include_deleted=True)
        if (not snapshot or snapshot.get("status") != "completed" or snapshot.get("model_used_3d") not in PIP_AGENTS
                or snapshot.get("ldr_url") != source["ldr_url"]):
            return await _import_geometry(source, auth_info)
        own_history = own_history and owns_generation(snapshot, auth_info)

    if own_history:
        return await _source_design({**snapshot, "name": source.get("name")}, auth_info)
    if snapshot.get("endpoint") in ALL_PARTS_AGENT_ENDPOINTS:
        try:
            saved = await _read_saved_design(snapshot["id"])
            script = await asyncio.to_thread(_shared_script, saved)
        except (OSError, ValueError, TypeError, RecursionError, StorageApiError, httpx.HTTPError):
            return await _import_geometry(source, auth_info)
        geometry = await generation_storage.download_file_from_storage(source["ldr_url"])
        script, geometry = await _editable_export(script, geometry)
        return Design(script, (), source_ldraw=geometry, name=source.get("name") or "")
    return await _import_geometry(source, auth_info)


def _shared_script(saved: dict) -> str:
    # Export executable construction only. Creator notes can appear in comments or docstrings.
    tree = validate_script(saved["script"])
    notes = [item for item in (saved.get("requests") or []) if isinstance(item, str) and item.strip()]
    review = saved.get("edit_review")
    if isinstance(review, dict) and isinstance(review.get("evidence"), str) and review["evidence"].strip():
        notes.append(review["evidence"])
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            node.value = ast.Constant(None)
    # A script can also repeat a request in a print call or another string literal.
    # In that case the visible, named pieces provide a construction-only fallback.
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and any(note in node.value for note in notes):
            raise ValueError("Saved script contains private edit context")
    return ast.unparse(tree)


async def _editable_export(script: str, content: bytes) -> tuple[str, str]:
    # Previously saved compact builds can call a retired sandbox asset. The customer's export
    # already has every placement, so import it just as an uploaded model would be imported.
    if "vehicle_model" in script and "mustang-1967-v1" in script:
        return await asyncio.to_thread(import_source, content, None)
    return script, content.decode("utf-8")


async def _source_design(source: dict, auth_info: dict) -> Design:
    require_generation_access(source, auth_info)
    if source.get("model_used_3d") not in PIP_CONFIGS or source.get("status") != "completed":
        raise HTTPException(409, "Choose a completed Pip model or start a new build.")
    artifact_id = source.get("restored_from_id") or source["id"]
    try:
        saved = await _read_saved_design(artifact_id)
        script, requests = saved["script"], saved["requests"]
        if not isinstance(requests, list) or not all(isinstance(item, str) for item in requests):
            raise ValueError("Invalid saved request history")
        model = saved.get("model")
        review = saved.get("edit_review")
        evidence = review.get("evidence") if isinstance(review, dict) else None
        geometry = None
        if source.get("model_used_3d") in PIP_AGENTS and source.get("ldr_url"):
            # Use the visible revision and its instructions even if the script now repairs differently.
            content = await generation_storage.download_file_from_storage(source["ldr_url"])
            script, geometry = await _editable_export(script, content)
        return Design(script, tuple(requests[-8:]), model if isinstance(model, str) else None,
                      evidence[:800] if isinstance(evidence, str) else "", geometry, source.get("name") or "")
    except (OSError, ValueError, KeyError, TypeError, StorageApiError, httpx.HTTPError):
        raise HTTPException(409, "The saved Pip design is unavailable.") from None


def _pip_route(agent_id, variant, request):
    if (agent_id != PIP_AGENT or variant.model != SOL or request.agent_model is not None
            or request.billing_source == "personal"):
        return None
    mode = os.getenv("PIP_ESCALATION_MODE", "off")
    if mode == "off":
        return None
    if mode not in ROUTES:
        raise ValueError(f"Invalid PIP_ESCALATION_MODE: {mode}")
    return mode


def _run(prompt: str, variant: PipModel, max_parts: int | None, references: list[bytes] | None, script: str | None,
         key: str, on_event, examples: bool = False, example_query: str | None = None,
         inventory: PartsInventory | None = None, jev_key: str | None = None, image_example_query: bool = False,
         pip_run: bool = False, edit_source: str | None = None, pip_routing: str | None = None,
         recipe_model_name: str = "", validation_sections: frozenset[str] | None = None,
         instruction_source: str | None = None, validation_guidance: str = "",
         use_larger_parts: bool = False, premium_version: str = DEFAULT_PREMIUM_VERSION, approved_assemblies=None,
         review_references=False) -> Built:
    """Run one build to the end in a scratch directory. Blocking: call it from a worker thread.

    ``example_query`` is what examples are searched for: the customer's own request, without the
    design guidance the app adds to ``prompt``.
    """
    validation = validation_sections is not None
    with tempfile.TemporaryDirectory(prefix="pip-generation-") as scratch:
        root = Path(scratch)
        if variant.premium and (edit_source or script):
            prompt = ("Edit the existing model. Preserve its scale, colors and unchanged assemblies. "
                      "Return the complete revised model.\n" + prompt)
            if edit_source:
                geometry = flat_view(edit_source)
                if premium_version != ONE_BY_ONE:
                    prompt += "\nExisting model (LDraw data):\n" + geometry
            else:
                prompt += "\nExisting construction script (reference only):\n" + script
        if variant.premium and premium_version != ONE_BY_ONE:
            if premium_version == DEFAULT_PREMIUM_VERSION:
                from pip_premium_chatgpt.generation import build
            elif premium_version == CLAUDE_V1:
                from pip_premium_claude_v1.generation import build
            else:
                raise ValueError("Unknown Premium version")
            extra = {"approved_assemblies": approved_assemblies} if approved_assemblies is not None else {}
            if review_references and premium_version == DEFAULT_PREMIUM_VERSION:
                extra["review_references"] = True
            return Built(*build(root, prompt, references, key, on_event, inventory, max_parts, **extra))
        if variant.premium:
            from pip_premium.generation import UnpublishedDraft, build

            try:
                return Built(*build(root, prompt, references, key, on_event, inventory, max_parts,
                                    one_by_one=True, use_larger_parts=use_larger_parts,
                                    edit_source=geometry if edit_source else None))
            except UnpublishedDraft as exc:
                raise RejectedDraft(_draft_archive(root), str(exc)) from exc
        pictures = []
        for index, reference in enumerate(references or (), start=1):
            picture = root / f"reference-upload-{index}.jpg"
            picture.write_bytes(reference)
            pictures.append(picture)
        inventory_csv = None
        if inventory is not None:
            inventory_csv = inventory.catalog().to_palette_csv()
            # Keep the brief bounded on large sets. Every row is also accessible through lookup.
            rows = [f"{p.part_id} {p.color_id} {p.quantity}" for p in inventory.parts[:150]]
            preference = "" if script or edit_source or validation else USE_PARTS + " "
            prompt += ("\n\nBuild only with the supplied parts. You may use fewer pieces. " + preference +
                       "Each row gives part ID, LDraw color and available quantity. From the first placement, "
                       "you may use every copy of each part and color. Plan repeated features within those quantities. "
                       "In your script, parts_left(part, color) returns the copies still "
                       "unused, including zero for a missing lot. If a plate runs short, span the same supports with smaller "
                       "in-set plates. Check the new seams, clearance and attachments, including details above the repair. "
                       "Use look_up for additional parts and exact quantities.\n" + "\n".join(rows))
        verify_edit = bool(script and pip_run and not validation)
        options = Options(inventory_csv=inventory_csv, model=variant.provider_model, method=variant.method,
                          effort=variant.effort,
                          max_parts=max_parts, api_key=key, max_seconds=BUILD_SECONDS,
                          examples=examples and variant.method in EXAMPLE_METHODS, example_query=example_query,
                          recipe_query=prompt if validation else None, validation_sections=validation_sections,
                          validation_guidance=validation_guidance,
                          budget_usd=float("inf") if pip_run and variant.model == SOL and not pip_routing else None,
                          jev_key=jev_key, image_example_query=image_example_query,
                          software_rendering=variant.software_rendering, verify_edit=verify_edit, pip_recovery=pip_run,
                          pip_routing=pip_routing, recipe_model_name=recipe_model_name)
        result = start_build(prompt, root / "session", options, references=pictures, on_event=on_event,
                             script=script, edit_source=edit_source,
                             **({"instruction_source": instruction_source} if instruction_source else {}))
        if result.published is None:
            if result.status == "refused":
                raise ValueError("Pip could not build this request.")
            if result.rejected:
                folder = root / "session" / result.rejected
                raise RejectedDraft(_draft_archive(folder), _rejection_reason(folder, result.reason))
            if verify_edit:
                raise ValueError(result.reason)
            raise ValueError("Pip could not finish a model that passes its checks. Try a simpler request.")
        published = root / "session" / result.published["path"]
        model = (published / "model.ldr").read_text(encoding="utf-8")
        if verify_edit or validation:
            report = json.loads((published / "report.json").read_text())
            try:
                if result.status != "published":
                    raise ValueError(result.reason or "Pip could not verify the requested changes.")
                if validation:
                    if not report["ok"]:
                        raise ValueError("The repaired model failed its physical checks.")
                    validate_preserved_sections(flat_view(edit_source or ""), flat_view(model), validation_sections)
            except ValueError as exc:
                # Keep the model this run produced, even if it cannot replace the original as a verified build.
                report.update(passed=False, stopped=str(exc))
                (published / "verification.json").write_text(json.dumps(report), encoding="utf-8")
                (published / "bom.csv").rename(published / "parts.csv")
                raise RejectedDraft(_draft_archive(published), _rejection_reason(published, str(exc))) from exc
        build_script = (published / "build.py").read_text(encoding="utf-8")
        if pip_run and on_event is not None:
            on_event("recipe_usage", {"included": included_recipes(build_script)})
        preview = published / "preview.png"
        title = result.published.get("title") if result.published.get("vehicle_start") else None
        if result.published.get("set_chassis"):
            title = fallback_title(vehicle_subject(example_query or prompt))
        return Built(pack_vehicle_parts(model),
                     build_script,
                     preview.read_bytes() if preview.is_file() else None,
                     title,
                     result.published.get("vehicle_edit"))


def _change_request(prompt: str, design: Design | None) -> str:
    if not design or not design.requests:
        return prompt
    earlier = "\n".join(f"- {request}" for request in design.requests)
    if design.last_change:
        earlier += f"\nObserved result of the last edit: {design.last_change}"
    return f"{prompt}\n\nWhat was asked for before, for context:\n{earlier}"


async def _build(generation_id, request, agent_id, variant, design, references, key, jev_key=None, _on_thinking=None, *,
                 on_progress):
    selection_metadata = {}
    saved_selection = None
    selection_lock = asyncio.Lock()

    async def save_selection():
        nonlocal saved_selection
        async with selection_lock:
            selection = selection_metadata
            if not selection or selection == saved_selection:
                return
            try:
                await generation_storage.save_example_selection(generation_id, selection)
            except Exception:
                logger.warning("Pip selection metadata save failed for %s", generation_id, exc_info=True)
            else:
                saved_selection = selection

    async def heartbeat():
        while True:
            await asyncio.sleep(5)
            try:
                await generation_storage.heartbeat(generation_id)
            except Exception:
                logger.warning("Pip heartbeat failed for %s", generation_id, exc_info=True)
            await save_selection()

    global _in_flight
    loop = asyncio.get_running_loop()
    ledger = current_generation_usage.get()
    cancelled = threading.Event()
    clock = {"hard_stop": float("inf")}  # set when the build leaves the queue and starts
    calls: list[dict] = []
    exhausted = None
    stop_reason = None
    stage = "building the model"
    shown: list[str] = []

    from .reference_review import Review

    review_batch = {}
    review = Review()

    def on_event(kind: str, data: dict):
        """Called on the agent's worker thread for every step it takes."""
        nonlocal exhausted, stop_reason, selection_metadata
        if kind == "done":
            stop_reason = data.get("reason")
        if kind == "round_limit" and agent_id in PIP_AGENTS:
            exhausted = data
        if cancelled.is_set():
            raise BuildCancelled
        if time.monotonic() >= clock["hard_stop"]:
            raise BuildTimedOut
        if kind == "reference_review":
            pending = review.poll(generation_storage, generation_id, data, on_progress)
            return asyncio.run_coroutine_threadsafe(pending, loop).result(timeout=20)
        if kind == "assembly_candidates" and variant.premium and request.premium_version == DEFAULT_PREMIUM_VERSION:
            review_batch.update(data)
        if kind == "turn":
            calls.append(data["usage"])
            if ledger is not None:
                ledger.replace_source(f"pip-{generation_id}", calls)
        elif kind == "example_query" and ledger is not None:
            ledger.replace_source(f"pip-example-query-{generation_id}", [data["usage"]])
        elif kind == "visual_review" and request.premium_version == DEFAULT_PREMIUM_VERSION:
            from ..utils.visual_review import archive_review

            # This callback runs on the build thread. Complete transfers before
            # leaving its private directory. The event loop can still heartbeat.
            try:
                task = archive_review(generation_storage, generation_id, data["root"])
                notes = asyncio.run_coroutine_threadsafe(task, loop).result()
                selection_metadata = {**selection_metadata, "visual_review": notes}
            except Exception:
                logger.warning("Review archive failed for %s", generation_id, exc_info=True)
        elif kind == "example_selection":
            selection_metadata = {**selection_metadata, **data}
        elif kind in ("recipe_suggestions", "recipe_usage"):
            recipes = {**selection_metadata.get("recipes", {}), **data}
            selection_metadata = {**selection_metadata, "recipes": recipes}
        elif kind == "premium_section":
            progress = f"Building and checking section {data['number']} of {data['total']}"
            asyncio.run_coroutine_threadsafe(on_progress(progress), loop)
        elif kind == "studio_render":
            asyncio.run_coroutine_threadsafe(on_progress("Rendering the studio preview"), loop)
        elif kind == "tool_call":
            text = PROGRESS.get(data.get("name"))
            if text and shown[-1:] != [text]:
                shown.append(text)
                asyncio.run_coroutine_threadsafe(on_progress(text), loop)

    def work() -> Built:
        """Runs on a build thread once one is free; time spent waiting for it does not count."""
        clock["hard_stop"] = time.monotonic() + HARD_STOP_SECONDS
        build_prompt = _change_request(prompt if variant.premium else guided_build_prompt(prompt), design)
        if design and design.validation_prompt:
            build_prompt = design.validation_prompt
        if request.saved_parts_list_id and request.parts_inventory and design and design.source_ldraw and not design.validation_prompt:
            try:
                request.parts_inventory.catalog().validate(flat_model_inventory(flat_view(design.source_ldraw)))
            except PartsUnavailable as shortage:
                build_prompt += ("\n\nThe previous model needs changes to fit the current parts list. "
                                 "Replace or remove the unavailable pieces and reduce any excess quantities, "
                                 "preserving the previous design where possible. Keep the result connected. "
                                 f"Inventory differences: {shortage}")
        library = None
        if variant.premium and request.premium_version == DEFAULT_PREMIUM_VERSION:
            from .assembly_reviews import approved
            try:
                library = asyncio.run_coroutine_threadsafe(approved(generation_storage.client), loop).result(timeout=8)
            except Exception:
                logger.warning("Pip assembly library unavailable")
        built = _run(build_prompt, variant, request.max_parts, references,
                    design.script if design else None, key, on_event, request.use_examples,
                    request.prompt or "", request.parts_inventory, jev_key=jev_key,
                    image_example_query=agent_id in PIP_AGENTS, pip_run=agent_id in PIP_AGENTS,
                    edit_source=design.source_ldraw if design else None,
                    pip_routing=_pip_route(agent_id, variant, request), recipe_model_name=design.name if design else "",
                    **({"review_references": True} if variant.premium and not design
                       and getattr(request, "review_references", False) and not request.generation_id else {}),
                    **({"approved_assemblies": library} if library is not None else {}),
                    **({"premium_version": request.premium_version} if variant.premium else {}),
                    **({"use_larger_parts": True} if variant.premium and request.use_larger_parts else {}),
                    **({"validation_sections": design.preserved_sections,
                        "validation_guidance": design.validation_guidance,
                        "instruction_source": design.instruction_source} if design and design.validation_prompt else {}))
        return built

    pulse = asyncio.create_task(heartbeat())
    prompt = request.prompt or "Build the subject in the photo."
    _in_flight += 1
    try:
        await generation_storage.update_status(generation_id, "processing")
        await on_progress("Designing your model")
        try:
            built = await loop.run_in_executor(_builds, work)
        finally:
            await save_selection()
        stage = "saving the model and building instructions"
        await on_progress("Saving your model and building instructions")
        parts_ldraw = flat_view(built.ldraw) if agent_id in PIP_AGENTS else built.ldraw
        if request.parts_inventory is not None:
            request.parts_inventory.catalog().validate(flat_model_inventory(parts_ldraw))
        bucket = generation_storage.client.storage.from_("generation-output")
        # Record provenance. Each subsequent request chooses its own model.
        saved = {"agent": agent_id, "model": variant.provider_model, "script": built.script,
                 "requests": [*(design.requests if design else ()), prompt]}
        if variant.premium:
            saved["premium_version"] = request.premium_version
        if built.vehicle_edit:
            saved["vehicle_edit"] = built.vehicle_edit
        await upload_artifact(bucket, path=f"{generation_id}/{DESIGN_FILE}", file=json.dumps(saved).encode(),
                              content_type="application/json")
        if agent_id not in PIP_AGENTS:
            await upload_artifact(bucket, path=f"{generation_id}/{INSTRUCTIONS_FILE}", file=built.ldraw.encode(),
                                  content_type="text/plain")
        if references:
            image = "data:image/jpeg;base64," + base64.b64encode(references[0]).decode("ascii")
            await generation_storage.store_images(generation_id, original_image_url=image,
                                                  processed_image_url=image)
        await generation_storage.store_model_file(generation_id, built.ldraw, "ldr", raise_on_error=True)
        await generation_storage.store_parts_list_csv(generation_id, parts_ldraw, raise_on_error=True,
                                                      supplier_parts=agent_id in PIP_AGENTS)
        if built.preview:
            await generation_storage.store_preview_image(generation_id, built.preview)
        # Vehicle generation already has a registry title and a hard end-to-end spending ceiling.
        if built.vehicle_title:
            await generation_storage.update_status(generation_id, "completed", model_title=built.vehicle_title)
        else:
            await generation_storage.update_status(generation_id, "completed")
        if review_batch:
            from .assembly_reviews import save_candidates
            try:
                await save_candidates(generation_storage.client,generation_id,review_batch)
            except Exception:
                logger.warning("Could not store private assembly proposals for %s",generation_id)
    except asyncio.CancelledError:
        cancelled.set()  # the worker thread stops at the agent's next step, so no more is spent
        raise
    except Exception as exc:
        logger.exception("Pip generation failed for %s", generation_id)
        reason = None
        if isinstance(exc, RejectedDraft):
            reason = exc.reason
            try:
                await upload_artifact(generation_storage.client.storage.from_("generation-output"),
                                      path=f"{generation_id}/{DRAFT_ARCHIVE}", file=exc.archive,
                                      content_type="application/zip")
            except Exception as upload_error:  # the draft is a courtesy: without it the build simply failed
                logger.warning("Pip draft upload failed for %s", generation_id, exc_info=True)
                reason += f". The draft upload also failed ({type(upload_error).__name__})."
                exc = ValueError("Pip could not finish a model that passes its checks. Try a simpler request.")
        message = (str(exc) if isinstance(exc, ValueError)
                   else "Pip ran out of time on this build. Try a simpler request."
                   if isinstance(exc, BuildTimedOut) else "Pip could not complete this build.")
        if reason is None:
            if isinstance(exc, (ValueError, BuildTimedOut)):
                reason = message
                if stop_reason and stop_reason != "finished" and stop_reason not in reason:
                    reason += f" Agent stopped: {stop_reason}."
            elif isinstance(exc, ProviderError):
                reason = str(exc)
            else:
                reason = f"{type(exc).__name__} while {stage}."
                if isinstance(exc, httpx.HTTPStatusError):
                    reason += f" HTTP status {exc.response.status_code}."
        if exhausted:
            reason += f" Round limit: {exhausted['rounds']}. Last check: {exhausted['check']}"
        await generation_storage.record_failure(generation_id, message, reason,
                                                validation=bool(design and design.validation_prompt))
        if exhausted and not (design and design.validation_prompt):
            actions = ", ".join(f"{count} {name}" for name, count in exhausted["actions"].items())
            detail = (f"Pip reached the round limit ({exhausted['rounds']}) on this "
                      f"{'edit' if design else 'build'}.\nActions: {actions}.\n"
                      f"Last check: {exhausted['check']}\n"
                      f"Model: https://brickbuilder.ai/?id={generation_id}&exact=1")
            await owner_alerts.report("Pip ran out of rounds", detail, f"pip-round-limit/{generation_id}")
        return message
    finally:
        _in_flight -= 1
        pulse.cancel()
        await asyncio.gather(pulse, return_exceptions=True)


def _ready(software_rendering: bool = False) -> bool:
    """The parts library and renderer are installed, and build scripts can be run safely.

    A build script is code the model wrote. On a shared service it must run under its own
    unprivileged account, away from the API's secrets; anything less is refused. Only an offline
    local checkout, where the developer is the only user, may run scripts as the caller.
    """
    try:
        isolated = script_account().separate or auth.LOCAL_DB_ENABLED
        library = default_library_dir()
        return (isolated and (software_rendering or bool(find_leocad())) and
                (library / "LDConfig.ldr").is_file() and (library / "parts").is_dir())
    except (OSError, SandboxError):
        return False


async def _require_unused_validation(source, auth_info):
    attempt = await validation_attempt(generation_storage, source)
    if attempt:
        status = validation_status(attempt)
        detail = VALIDATION_MESSAGES[status]
        if status == "failed" and owns_generation(attempt, auth_info) and await draft_credit_refunded(generation_storage, attempt):
            detail += " Your validation credits were refunded."
        raise HTTPException(409, {"message": detail, "validation_status": status})


async def _draft_instruction_source(source, auth_info):
    # Older draft archives contain flat geometry. The owner's last completed
    # revision can still provide the checked assembly path for that geometry.
    if not owns_generation(source, auth_info) or not source.get("generation_id") or not source.get("version"):
        return None
    try:
        previous = await generation_storage.get_previous_completed_generation(source)
        if previous and previous.get("ldr_url"):
            text = (await generation_storage.download_file_from_storage(previous["ldr_url"])).decode("utf-8")
            if len(text) <= MAX_DRAFT_FILE_BYTES and has_routes(text):
                return text
    except (StorageApiError, httpx.HTTPError, OSError, ValueError):
        logger.warning("Could not load prior instructions for draft validation", exc_info=True)
    return None


async def pip_to_bricks(request, auth_info, source=None, *, validate=False, validation_guidance="", http_request=None,
                        recovery_id=None):
    owned = bool(source and owns_generation(source, auth_info))
    if validate and source is None:
        raise HTTPException(404, "Generation not found")
    if validate and not is_pip_draft(source):
        require_generation_access(source, auth_info)
        raise HTTPException(409, "Validation requires an unverified Pip draft.")
    if source and source.get("endpoint") == "llmToBricks":
        raise HTTPException(409, "This model uses Basic bricks mode. Keep that mode when editing it.")
    source_agent = source.get("model_used_3d") if source else None
    draft = bool(source and is_model_draft(source))
    use_saved_design = source_agent in PIP_CONFIGS and owned and not draft
    agent_id = PIP_AGENT
    if source:
        request.use_examples = False
    # A saved model identifies the author of a revision, never the next edit's provider.
    chosen_model = request.agent_model
    if not open_to_everyone(agent_id, chosen_model):
        connector = auth_info.get("auth_method") == "mcp_oauth" and chosen_model not in ADMIN_MODELS
        permitted = (can_choose_building_agent(auth_info, http_request) if connector
                     else chosen_model in selectable_models(auth_info, http_request))
        if not permitted:
            raise HTTPException(403, "Pip is unavailable for this account.")
    variant = PIP_CONFIGS.get(agent_id)
    if variant is None:
        raise HTTPException(422, "Unknown building agent.")
    auth.require_generation_account(auth_info)
    if request.saved_parts_list_id and source and not owned:
        require_generation_access(source, auth_info)
    repeat_validation = validate and can_repeat_validation(auth_info)
    if recovery_id and not repeat_validation:
        raise ValueError("Only admin validations can resume a recovery")
    if validate and not repeat_validation:
        await _require_unused_validation(source, auth_info)
    personal = request.billing_source == "personal"
    user_type = "anonymous" if auth_info.get("is_anonymous") else "authenticated"
    if generation_storage is None or not _ready(variant.software_rendering):
        raise HTTPException(503, "Pip is temporarily unavailable.")
    if _in_flight >= MAX_BUILDS + MAX_WAITING:
        raise HTTPException(503, "Pip is busy right now. Try again in a few minutes.")
    design = None
    validation_id = None
    archive = None
    if validate:
        if repeat_validation:
            validation_id = recovery_id or str(uuid4())
        else:
            validation_id = str(uuid5(NAMESPACE_URL, f"pip-validation:{source['id']}"))
        bucket = generation_storage.client.storage.from_("generation-output")
        try:
            archive = await draft_archive(generation_storage, source)
            findings, preserved = await asyncio.to_thread(validation_findings, archive)
            model = await asyncio.to_thread(_read_model, archive)
            script, geometry = await asyncio.to_thread(import_source, (model or "").encode(), None)
        except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile, StorageApiError) as exc:
            raise HTTPException(409, "The saved draft or its verification report is unavailable.") from exc
        instruction_source = None if has_routes(geometry) else await _draft_instruction_source(source, auth_info)
        design = Design(script, (), source_ldraw=geometry, name=(source.get("name") or "") if owned else "",
                        validation_prompt=findings, validation_guidance=validation_guidance,
                        preserved_sections=preserved, instruction_source=instruction_source)
    elif source and (source.get("endpoint") in {"glbToBricks", "objToBricks"} or
                     (source.get("glb_url") and source.get("endpoint") in {"textToBricks", "imageToBricks", "resizeModel"})):
        # Keep revision history and limits, but never seed Pip with the voxel conversion.
        if source.get("status") != "completed" or not request.image_inputs:
            raise HTTPException(422, "Reopen the 3D model to include a rendered view with your edit.")
    elif source:
        if (source_agent in PIP_AGENTS and source.get("status") == "completed" and source.get("ldr_url")):
            design = await _pip_snapshot_design(source, auth_info)
        elif use_saved_design and not source.get("saved_from_id"):
            design = await _source_design(source, auth_info)
        else:
            design = await _import_geometry(source, auth_info)
    selected = request.selected_sources()
    explicit_list = request.saved_parts_list_id
    used = selected
    snapshot = None
    if request.saved_parts_list_id:
        snapshot = await load_owned_parts_list(generation_storage, request.saved_parts_list_id, auth_info)
    elif owned and source.get("has_parts_inventory"):
        snapshot = await load_inventory_snapshot(generation_storage, source.get("restored_from_id") or request.generation_id)
        if snapshot.saved_list and not validate:
            snapshot = await load_owned_parts_list(generation_storage, snapshot.saved_list.id, auth_info)
    if snapshot:
        request.parts_inventory = snapshot.inventory
        if snapshot.saved_list and not validate:
            request.saved_parts_list_id = snapshot.saved_list.id
        used = [describe(snapshot.inventory, snapshot.saved_list.id if snapshot.saved_list else None)]
        if explicit_list:
            selected = used
        elif source.get('pip_inventory_sources') and not snapshot.saved_list:
            used = [InventorySource.model_validate(item) for item in source['pip_inventory_sources']]
    elif not source and not request.parts_inventory:
        request.parts_inventory, used = await infer_inventory(generation_storage, request.prompt, auth_info)
    variant = variant.using(chosen_model)
    if variant.premium:
        if validate or personal:
            raise HTTPException(422, "Premium is available for builds and edits using BrickBuilder credits.")
        request.use_examples = True
        if request.premium_version == CLAUDE_V1 and CLAUDE_V1 not in premium_versions(auth_info):
            raise HTTPException(403, "That Pip Premium version is unavailable for this account.")
        if request.parts_inventory and request.premium_version != ONE_BY_ONE:
            raise HTTPException(422, "This Pip Premium version cannot build from a parts list yet. "
                                "Choose Standard or One-by-one subassemblies.")
    if personal and variant.key_env != "OPENAI_API_KEY":
        raise HTTPException(422, "Choose an OpenAI model to use your own API keys.")
    key, jev_key = await pip_keys(auth_info) if personal else (os.getenv(variant.key_env), None)
    if not key:
        if auth.LOCAL_DB_ENABLED and agent_id in PIP_AGENTS:
            provider = "OpenAI" if variant.key_env == "OPENAI_API_KEY" else "Anthropic"
            raise HTTPException(400, f"I need an {provider} API key to build. A TypeSafe (Jev) API key is optional "
                                "and helps me find better examples. You can add both in Settings.")
        raise HTTPException(503, "Pip is temporarily unavailable.")
    request.max_parts = tighter_parts_limit(request.max_parts, saved_parts_limit(source))
    references = await prepare_reference_photos(request.image_inputs)
    # Every All parts engine uses the same admission, credit policy and viewer.
    endpoint = PIP_ENDPOINT
    handle_auth_and_tracking(auth_info, f"/{endpoint}", {
        "building_agent": agent_id, "agent_model": variant.model, "has_image": bool(references),
        "use_examples": request.use_examples and variant.method in EXAMPLE_METHODS,
        **({"premium_version": request.premium_version} if variant.premium else {}),
        "is_edit": bool(source)})
    try:
        job_id = await generation_storage.create_generation(
            user_id=auth_info["user_id"], user_type=user_type,
            guest_ip_hash=auth_info.get("rate_limit_id"), prompt=request.prompt or "Image reference",
            detail_level=request.detail_level, endpoint=endpoint, model_3d=agent_id,
            max_parts=request.max_parts, input_type=(source or {}).get("input_type") or ("image" if references else "text"),
            input_format=(source or {}).get("input_format"),
            entry_page=request.entry_page, edit_generation_id=request.generation_id, personal_billing=personal,
            selected_sources=selected, pip_sources=used,
            **({"pip_premium": True} if variant.premium else {}),
            **({"validation_source_id": source["id"], "generation_id": validation_id,
                "admin_validation": repeat_validation} if validate else {}))
    except Exception:
        # Simultaneous clicks race on the deterministic job ID. A rejected insert
        # rolls back its credit reservation together with the generation record.
        if validate and not repeat_validation:
            await _require_unused_validation(source, auth_info)
        raise
    try:
        if validate:
            # A worker crash or refusal should still leave the selected model viewable.
            await upload_artifact(bucket, path=f"{job_id}/{DRAFT_ARCHIVE}", file=archive, content_type="application/zip")
        if snapshot and snapshot.saved_list:
            await save_inventory(generation_storage, job_id, request.parts_inventory, saved_list=snapshot.saved_list)
        else:
            await save_inventory(generation_storage, job_id, request.parts_inventory)
    except Exception as exc:
        await generation_storage.record_failure(job_id, "Could not prepare the model for this build.",
                                                f"{type(exc).__name__} while saving the build inputs.", validation=validate)
        if validate:
            return ImageToBricksResponse(generation_id=job_id, message="Validation could not start.")
        raise
    start_generation_task(job_id, run_with_output(job_id, _build, request, agent_id, variant, design, references,
                                                  key, jev_key, native_progress=True))
    return ImageToBricksResponse(generation_id=job_id, message="Pip generation started.")

