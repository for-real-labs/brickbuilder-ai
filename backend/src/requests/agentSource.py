"""Download an authorized saved build archive, including historical revisions."""
import asyncio

from fastapi import HTTPException
from fastapi.responses import Response

from ..utils.authorization import require_generation_access
from ..utils.generation_mode import ALL_PARTS_AGENT_ENDPOINTS
from ..utils.generation_storage import generation_storage
from ..utils.pip_drafts import download_archive, draft_archive


async def get_draft_archive(generation_id: str, auth_info: dict) -> Response:
    if generation_storage is None:
        raise HTTPException(status_code=503, detail="Generation storage is unavailable")
    generation = await generation_storage.get_generation(generation_id)
    if not generation:
        raise HTTPException(status_code=404, detail="Generation not found")
    require_generation_access(generation, auth_info)
    if generation.get("endpoint") not in ALL_PARTS_AGENT_ENDPOINTS or generation.get("status") != "failed":
        raise HTTPException(status_code=404, detail="Draft unavailable for this generation")
    try:
        bucket = generation_storage.client.storage.from_("generation-output")
        artifact_id = generation.get('restored_from_id') or generation_id
        data = (await draft_archive(generation_storage, generation) if generation.get("validation_source_id")
                else await asyncio.to_thread(download_archive, bucket, artifact_id, generation.get("endpoint")))
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Draft archive not found") from exc
    return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="model-draft.zip"',
                                                                "Cache-Control": "private, no-store"})
