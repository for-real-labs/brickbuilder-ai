import logging
from typing import Dict, Literal, Optional

from pydantic import BaseModel, Field
from fastapi import HTTPException

from .validationReviewEmail import validation_review_state
from ..utils.pip_drafts import DRAFT_ERROR as pip_draft_error
from ..utils.pip_drafts import (VALIDATION_MESSAGES, can_read_draft, can_repeat_validation, draft_credit_refunded, is_model_draft, is_pip_draft, read_draft_model,
                               validation_attempt, validation_status)
from ..utils.generation_mode import ALL_PARTS_AGENT_ENDPOINTS, IMPORTED_MODEL_ENDPOINTS, GenerationMode, generation_mode
from ..utils.auth import LOCAL_DB_ENABLED
from ..utils.authorization import owns_generation
from ..utils.visual_review import saved_review
from ..utils.building_agents import PIP_CONFIGS, LEGACY_SCRIPT_AGENTS, PIP_ENDPOINT, in_process_agent
from ..utils.prompt_parts_limit import saved_parts_limit
from ..utils.generation_storage import generation_storage
from ..utils.posthog_client import track_error

logger = logging.getLogger(__name__)


class GetGenerationRequest(BaseModel):
    generation_id: str


class BuildDetails(BaseModel):
    prompt: str | None = None
    piece_limit: int | None = None
    ai_model: str | None = None
    has_notes: bool = False


class GetGenerationResponse(BaseModel):
    model_generation_id: Optional[str] = None
    version: int = 1
    previous_completed_generation_id: Optional[str] = None
    endpoint: Optional[str] = None
    building_agent: str | None = None
    orderable: bool = True
    vehicle_instructions_checked: bool = False
    pip_premium: bool = False
    is_unverified_draft: bool = False
    is_shared_draft: bool = False
    validation_source_id: Optional[str] = None
    credits_returned: bool = False
    validation_status: Literal["in_progress", "failed", "completed", "cancelled"] | None = None
    validation_credits_returned: bool = False
    can_repeat_validation: bool = False
    validation_review_email_status: Literal["ready", "pending", "sent", "failed"] | None = None
    mode: GenerationMode = 'basic_bricks'
    max_parts: Optional[int] = None
    build_details: BuildDetails | None = None
    can_recolor: bool = False
    can_link_parts_list: bool = False
    input_type: Optional[str] = None
    generation_id: str
    status: str  # "started", "queued", "processing", "ldr_processing", "completed", "failed"
    prompt: Optional[str] = None
    name: Optional[str] = None
    example_edit_prompt: Optional[str] = None
    created_at: Optional[str] = None
    generation_duration_seconds: Optional[float] = None
    detail_level: Optional[float] = None
    ldr_content: Optional[str] = None  # Completed model or saved draft
    mpd_url: Optional[str] = None  # The saved MPD, when available
    glb_url: Optional[str] = None  # Original generated mesh, available when completed
    external_image_url: Optional[str] = None  # Available during processing and completed
    processed_image_url: Optional[str] = None  # Available when image processing is done
    preview_image_url: Optional[str] = None  # User-uploaded preview image, if set
    reference_images: Dict[str, str] = Field(default_factory=dict)
    xyzrgb_url: Optional[str] = None
    problematic_xyzrgb_url: Optional[str] = None
    error_message: Optional[str] = None  # Only when failed


async def get_generation(request: GetGenerationRequest, auth_info: dict, *, instruction_access: bool = False) -> GetGenerationResponse:
    """
    Get generation status and data by generation ID.
    
    This endpoint is used for polling to check generation progress.
    Anyone with the link can view the generation status and saved geometry.
    Unfinished jobs expose only display data to visitors.
    Reasoning output and ownership operations use separate, private endpoints.
    
    Returns:
        - status: "started" | "queued" | "processing" | "ldr_processing" | "completed" | "failed"
        - external_image_url: Available once image generation is done (during processing)
        - ldr_content, mpd_url: Available when geometry has been saved
        - error_message: Available when status is "failed"
    """
    # Generation storage requires Supabase. When it is not configured there is
    # nothing to retrieve, so report the generation as not found rather than 500.
    if generation_storage is None:
        raise HTTPException(
            status_code=404,
            detail=f"Generation {request.generation_id} not found",
        )

    try:

        # Get the generation record
        generation = await (generation_storage.get_generation(request.generation_id, include_deleted=True)
                            if instruction_access else generation_storage.get_generation(request.generation_id))
        if not generation or (generation.get("deleted_at") and not instruction_access):
            raise HTTPException(status_code=404, detail=f"Generation {request.generation_id} not found")

        status = generation.get("status", "started")
        ldr_url = generation.get("ldr_url")
        mpd_url = generation.get("mpd_url")
        interrupted = status in {"failed", "cancelled"}
        known_draft = is_model_draft(generation)
        draft_content = None
        if known_draft or (interrupted and generation.get("endpoint") in ALL_PARTS_AGENT_ENDPOINTS):
            draft_content = await read_draft_model(generation_storage, generation, expected=known_draft)
        draft_orderable = bool(draft_content) and can_read_draft(generation, auth_info)
        saved_ldr = draft_content
        if (status == "completed" or interrupted) and ldr_url and not saved_ldr:
            try:
                saved_ldr = (await generation_storage.download_file_from_storage(ldr_url)).decode("utf-8")
            except Exception:
                logger.warning("Could not load saved LDraw for %s", request.generation_id, exc_info=True)

        draft_mpd_url = mpd_url if interrupted and not draft_content else None
        has_draft = interrupted and bool(saved_ldr or draft_mpd_url)
        attempt = await validation_attempt(generation_storage, generation) if draft_content and is_pip_draft(generation) else None
        attempt_status = validation_status(attempt) if attempt else None
        can_repeat = draft_orderable and is_pip_draft(generation) and not generation.get("deleted_at") and can_repeat_validation(auth_info)
        validation_message = VALIDATION_MESSAGES.get(status) if interrupted and generation.get("validation_source_id") else None
        if status != "completed" and not owns_generation(generation, auth_info):
            return GetGenerationResponse(
                generation_id=request.generation_id,
                status=status,
                endpoint=generation.get("endpoint"),
                building_agent=in_process_agent(generation.get("model_used_3d")),
                mode=generation_mode(generation.get("endpoint"), generation.get("mode")),
                ldr_content=saved_ldr,
                mpd_url=draft_mpd_url,
                orderable=draft_orderable and not generation.get("deleted_at"),
                is_unverified_draft=has_draft,
                is_shared_draft=has_draft,
                validation_status=attempt_status,
                can_repeat_validation=can_repeat,
                error_message=("This build failed and has no viewable model."
                               if status == "failed" and not has_draft else validation_message if has_draft else None),
            )

        prompt = generation.get("prompt")
        name = generation.get("name")
        detail_level = generation.get("detail_level")
        external_image_url = generation.get("external_image_url")
        processed_image_url = generation.get("processed_image_url")
        preview_image_url = generation.get("preview_image_url")
        reference_images = generation.get("reference_images") or {}
        xyzrgb_url = generation.get("xyzrgb_url")
        problematic_xyzrgb_url = generation.get("problematic_xyzrgb_url")
        error_message = generation.get("error_message")
        if error_message == pip_draft_error:
            error_message = error_message.replace("Fable", "Pip", 1)
        # Polling is read-only. A delayed database heartbeat is not evidence
        # that the generation worker died; durable recovery owns that decision.

        previous_id = None
        if generation.get("version", 1) > 1 and status != "completed" and not has_draft:
            previous = await generation_storage.get_previous_completed_generation(generation)
            previous_id = previous["id"] if previous else None

        # Build response based on status
        piece_limit = saved_parts_limit(generation)
        details = None
        if status == "completed" and owns_generation(generation, auth_info) and generation.get("endpoint") not in IMPORTED_MODEL_ENDPOINTS:
            model = generation.get("model_used_3d")
            if model in PIP_CONFIGS or model in LEGACY_SCRIPT_AGENTS:
                from .pipToBricks import _read_saved_design

                artifact_id = generation.get("restored_from_id") or generation.get("saved_from_id") or request.generation_id
                try:
                    saved = await _read_saved_design(artifact_id)
                    model = saved.get("model")
                except Exception:
                    model = None
                    logger.debug("Build model metadata unavailable for %s", artifact_id, exc_info=True)
            details = BuildDetails(prompt=prompt, piece_limit=piece_limit,
                                   has_notes=bool(saved_review(generation).get("candidates")),
                                   ai_model=model if isinstance(model, str) and model not in {"", "unknown"} else None)
        response = GetGenerationResponse(
            max_parts=piece_limit,
            build_details=details,
            can_recolor=bool(status == "completed" and saved_ldr and (LOCAL_DB_ENABLED or auth_info.get("authenticated"))
                             and owns_generation(generation, auth_info)),
            can_link_parts_list=bool(status == "completed" and generation.get("has_parts_inventory")
                                     and generation.get("endpoint") in ALL_PARTS_AGENT_ENDPOINTS
                                     and auth_info.get("authenticated") and owns_generation(generation, auth_info)),
            model_generation_id=generation.get("generation_id", request.generation_id),
            version=generation.get("version", 1),
            previous_completed_generation_id=previous_id,
            endpoint=generation.get("endpoint"),
            building_agent=in_process_agent(generation.get("model_used_3d")),
            orderable=not generation.get("deleted_at") and (draft_orderable or (
                status == "completed" and generation.get("endpoint") not in IMPORTED_MODEL_ENDPOINTS)),
            is_unverified_draft=has_draft,
            ldr_content=saved_ldr,
            mode=generation_mode(generation.get("endpoint"), generation.get("mode")),
            input_type=generation.get("input_type"),
            generation_id=request.generation_id,
            status=status,
            prompt=prompt,
            name=name,
            example_edit_prompt=generation.get("example_edit_prompt"),
            created_at=generation.get("created_at"),
            pip_premium=bool(generation.get("pip_premium")),
            generation_duration_seconds=generation.get("generation_duration_seconds"),
            detail_level=detail_level,
            external_image_url=external_image_url,
            processed_image_url=processed_image_url,
            preview_image_url=preview_image_url,
            reference_images=reference_images,
            xyzrgb_url=xyzrgb_url,
            problematic_xyzrgb_url=problematic_xyzrgb_url,
            validation_source_id=generation.get("validation_source_id"),
            validation_status=attempt_status,
            can_repeat_validation=can_repeat,
            validation_review_email_status=await validation_review_state(generation_storage, generation, auth_info),
            error_message=validation_message or error_message,
            mpd_url=None if draft_content else mpd_url,
            glb_url=generation.get("glb_url") if status == "completed" else None,
        )

        if draft_content and known_draft:
            try:
                response.credits_returned = await draft_credit_refunded(generation_storage, generation)
                if attempt and attempt_status in {"failed", "cancelled"} and owns_generation(attempt, auth_info):
                    response.validation_credits_returned = (response.credits_returned if attempt["id"] == generation["id"]
                                                            else await draft_credit_refunded(generation_storage, attempt))
            except Exception:
                logger.warning("Could not verify credit refund for %s", request.generation_id, exc_info=True)

        if status == "completed" and saved_ldr and generation.get("endpoint") == PIP_ENDPOINT:
            header = saved_ldr.partition("\n1 ")[0].splitlines()
            response.vehicle_instructions_checked = "0 !BRICKBUILDER VEHICLE_INSTRUCTIONS_REPLAYED" in header
        return response

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Failed to get generation")
        track_error(
            error_type=type(e).__name__, 
            error_message=str(e), 
            endpoint="/getGeneration", 
            user_id="unknown"
        )
        raise HTTPException(status_code=500, detail="Failed to retrieve generation")
