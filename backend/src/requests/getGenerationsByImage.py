import logging
from typing import List, Optional

from pydantic import BaseModel
from fastapi import HTTPException

from ..utils.pip_drafts import is_pip_draft
from ..utils.generation_storage import generation_storage
from ..utils.authorization import require_generation_access
from ..utils.posthog_client import track_api_call, track_error

logger = logging.getLogger(__name__)


class GetGenerationsByImageRequest(BaseModel):
    generation_id: str  # Row ID of any revision of the model
    user_id: Optional[str] = None  # Optional - if not provided, uses auth_info


class GenerationInfo(BaseModel):
    """Basic generation information"""
    id: str
    generation_id: str
    version: int
    user_id: Optional[str] = None
    user_type: Optional[str] = None
    is_fork_source: bool = False
    validation_source_id: str | None = None
    is_unverified_draft: bool = False
    prompt: str
    name: Optional[str] = None
    generation_duration_seconds: Optional[float] = None
    detail_level: float
    endpoint: str
    created_at: str
    updated_at: Optional[str] = None
    status: str
    ldr_url: Optional[str] = None
    xyzrgb_url: Optional[str] = None
    parts_list_csv_url: Optional[str] = None
    original_image_url: Optional[str] = None
    processed_image_url: Optional[str] = None
    preview_image_url: Optional[str] = None
    external_image_url: Optional[str] = None
    external_glb_url: Optional[str] = None
    model_used_image: Optional[str] = None
    model_used_3d: Optional[str] = None
    ordered: Optional[bool] = False


class GetGenerationsByImageResponse(BaseModel):
    generations: List[GenerationInfo]
    total_count: int


async def get_generations_by_image(
    request: GetGenerationsByImageRequest, 
    auth_info: dict
) -> GetGenerationsByImageResponse:
    """
    Get all versions of the model containing the requested revision.
    The legacy endpoint name is retained; image URLs no longer group models.
    
    Args:
        request: GetGenerationsByImageRequest containing a revision ID
        auth_info: Authentication information
        
    Returns:
        GetGenerationsByImageResponse with list of all generations for that image
    """
    try:
        user_id = auth_info.get("user_id")
        if request.user_id and request.user_id != user_id:
            raise HTTPException(status_code=403, detail="Cannot list another user's generations")

        if not user_id:
            raise HTTPException(status_code=401, detail="User ID not found")
        
        # Determine user type
        is_authenticated = auth_info.get("authenticated", False)
        user_type = "authenticated" if is_authenticated else "anonymous"
        user_email = auth_info.get("user_email", user_id if not is_authenticated else "unknown")
        
        # Track API call
        track_api_call(
            endpoint="/getGenerationsByImage",
            user_id=user_email,
            request_data={
                "generation_id": request.generation_id,
                "user_id": user_id,
                "user_type": user_type
            }
        )
        
        source = await generation_storage.get_generation(request.generation_id)
        if not source:
            raise HTTPException(status_code=404, detail="Generation not found")
        require_generation_access(source, auth_info)
        generations = await generation_storage.get_generation_versions(
            generation_id=source["generation_id"],
            user_id=user_id,
            user_type=user_type
        )
        
        generation_infos = [GenerationInfo(**{**gen, "is_unverified_draft": is_pip_draft(gen)}) for gen in generations]
        if generations:
            root = source if source["id"] == source["generation_id"] else await generation_storage.get_generation(
                source["generation_id"], include_deleted=True)
            original_id = root and (root.get("forked_from_id") or root.get("validation_source_id"))
            if original_id:
                original = await generation_storage.get_generation(original_id)
                if original and original.get("status") == "completed":
                    # Only the exact public revision is visible here. Leave the
                    # creator's identity, job metadata and other history private.
                    generation_infos.append(GenerationInfo(
                        id=original["id"], generation_id=original["id"], version=0,
                        is_fork_source=True, status="completed", prompt=original.get("prompt") or "",
                        name=original.get("name"), detail_level=original.get("detail_level") or 0,
                        endpoint=original.get("endpoint") or "", created_at=original["created_at"],
                        preview_image_url=original.get("preview_image_url"),
                    ))
                elif original and root.get("validation_source_id") == original_id and is_pip_draft(original):
                    generation_infos.append(GenerationInfo(
                        id=original["id"], generation_id=original["id"], version=0,
                        is_fork_source=True, status="failed", is_unverified_draft=True,
                        prompt="", name="Unverified draft", detail_level=0,
                        endpoint=original.get("endpoint") or "", created_at=original["created_at"],
                    ))

        return GetGenerationsByImageResponse(
            generations=generation_infos,
            total_count=len(generation_infos)
        )
        
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Failed to retrieve generations by image")
        track_error(
            error_type=type(e).__name__,
            error_message=str(e),
            endpoint="/getGenerationsByImage",
            user_id=auth_info.get("user_email", "unknown")
        )
        raise HTTPException(status_code=500, detail="Failed to retrieve generations")
