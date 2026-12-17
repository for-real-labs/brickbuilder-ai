"""Download an authorized saved build archive, including historical revisions."""
import asyncio

from fastapi import HTTPException
from fastapi.responses import Response

from ..utils.authorization import require_generation_access
from ..utils.building_agents import in_process_agent
from ..utils.generation_mode import ALL_PARTS_AGENT_ENDPOINTS
from ..utils.generation_storage import generation_storage
from ..utils.pip_drafts import draft_archive


async def get_nova_source(generation_id: str, auth_info: dict) -> Response:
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
