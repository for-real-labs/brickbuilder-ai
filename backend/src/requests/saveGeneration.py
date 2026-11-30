"""Copy a finished, shareable model into an authenticated account."""
import logging
import os
from datetime import datetime, timezone
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException
from pydantic import BaseModel

from ..utils import auth
from ..utils.database import execute_query
from ..utils.generation_storage import generation_storage
from .restoreGeneration import RestoreGenerationResponse, SNAPSHOT_COLUMNS

logger = logging.getLogger(__name__)
# Personal source photos stay with the source generation.
COPY_COLUMNS = set(SNAPSHOT_COLUMNS) - {"reference_images", "original_image_url", "external_image_url",
                                       "processed_image_url", "input_image_name", "has_parts_inventory"}


class ProfileSaveStatus(BaseModel):
    saved: bool


async def _profile_save_target(source_id: str, identity: dict) -> tuple[dict, str, dict]:
    if not identity.get("authenticated") or identity.get("is_anonymous") or identity.get("is_developer"):
        raise HTTPException(401, "Sign in to save this model to your profile.")
    try:
        owner = str(UUID(identity["user_id"]))
    except (KeyError, TypeError, ValueError):
        raise HTTPException(401, "Sign in to save this model to your profile.") from None
    if generation_storage is None or auth.LOCAL_DB_ENABLED:
        raise HTTPException(503, "Model saving is unavailable.")

    source = await generation_storage.get_generation(source_id)
    if not source or source.get("status") != "completed" or not (source.get("ldr_url") or source.get("mpd_url")):
        raise HTTPException(404, "Completed model not found.")
    if source.get("user_type") == "authenticated" and source.get("user_id") == owner:
        return source, source_id, {}

    artifact_id = source.get("saved_from_id") or source.get("restored_from_id") or source_id
    saved_id = str(uuid5(NAMESPACE_URL, f"brickbuilder:profile-save:{owner}:{artifact_id}"))
    fields = {"user_id": owner, "user_type": "authenticated", "saved_from_id": artifact_id}
    return source, saved_id, fields


async def get_profile_save_status(source_id: str, identity: dict) -> ProfileSaveStatus:
    _, saved_id, fields = await _profile_save_target(source_id, identity)
    if not fields:
        return ProfileSaveStatus(saved=True)

    existing = await generation_storage.get_generation(saved_id)
    return ProfileSaveStatus(saved=bool(existing and all(existing.get(key) == value for key, value in fields.items())))


async def save_generation(source_id: str, identity: dict) -> RestoreGenerationResponse:
    source, saved_id, fields = await _profile_save_target(source_id, identity)
    if not fields:
        return RestoreGenerationResponse(generation_id=saved_id)
    existing = await generation_storage.get_generation(saved_id, include_deleted=True)
    if existing:
        if any(existing.get(key) != value for key, value in fields.items()):
            raise HTTPException(409, "Could not save this model. Please try again.")
        if existing.get("deleted_at"):
            await execute_query(generation_storage.client.table("generations").update({"deleted_at": None})
                                .eq("id", saved_id).eq("user_id", fields["user_id"]))
        return RestoreGenerationResponse(generation_id=saved_id)

    now = datetime.now(timezone.utc).isoformat()
    saved = {key: source[key] for key in COPY_COLUMNS if source.get(key) is not None}
    saved.update(fields, id=saved_id, generation_id=saved_id, forked_from_id=source_id,
                 endpoint=source["endpoint"], status="completed", is_community=False, notification_seen=True,
                 created_at=now, updated_at=now, billing_policy_version=2,
                 billing_livemode=os.getenv("API_MODE") == "production")
    try:
        await execute_query(generation_storage.client.table("generations").insert(saved))
    except Exception:
        existing = await generation_storage.get_generation(saved_id)
        if not existing or any(existing.get(key) != value for key, value in fields.items()):
            logger.exception("Failed to save model %s", source_id)
            raise HTTPException(503, "Could not save this model. Please try again.") from None
    return RestoreGenerationResponse(generation_id=saved_id)
