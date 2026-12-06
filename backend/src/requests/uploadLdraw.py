"""Persist unvalidated LDraw uploads for preview and catalog-constrained Nova edits."""
import asyncio
import logging
from pathlib import PurePosixPath
from hashlib import sha256
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import HTTPException, UploadFile
from pydantic import BaseModel
from postgrest.exceptions import APIError

from ..utils.auth import handle_auth_and_tracking
from ..utils.database import execute_query
from ..utils.generation_storage import generation_storage
from ..utils.ldraw_upload import MAX_UPLOAD_BYTES, normalize_ldraw_upload

logger = logging.getLogger(__name__)


class UploadLdrawResponse(BaseModel):
    generation_id: str
    message: str = 'Model imported. Open it to edit with AI.'


async def upload_ldraw(file: UploadFile, auth_info: dict, entry_page: str | None = None) -> UploadLdrawResponse:
    if generation_storage is None:
        raise HTTPException(503, 'Generation storage is unavailable')
    filename, model = await read_ldraw_upload(file)
    info = handle_auth_and_tracking(auth_info, '/uploadLdraw', {'format': PurePosixPath(filename).suffix.lower()}, required_credits=0)
    owner = auth_info.get('user_id') or info['user_email']
    name = PurePosixPath(filename.replace('\\', '/')).stem[:120] or 'Imported LDraw model'
    generation_id = await generation_storage.create_generation(
        guest_ip_hash=auth_info.get('rate_limit_id'),
        user_id=owner, user_type='anonymous' if info['is_anonymous'] else 'authenticated',
        prompt=f'Imported LDraw model: {name}', detail_level=40, endpoint='uploadLdraw', model_3d='ldraw-import',
        input_format=PurePosixPath(filename).suffix.lower().lstrip('.'), entry_page=entry_page,
    )
    return await save_imported_ldraw(generation_id, model, name)


async def read_ldraw_upload(file: UploadFile, *, inventory_only: bool = False) -> tuple[str, str]:
    try:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
    finally:
        await file.close()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, 'Choose a model smaller than 16 MB.')
    filename = file.filename or 'model.ldr'
    try:
        return filename, await asyncio.to_thread(normalize_ldraw_upload, filename, data, inventory_only=inventory_only)
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(400, str(exc)) from None


async def save_imported_ldraw(generation_id: str, model: str, name: str) -> UploadLdrawResponse:
    try:
        await generation_storage.store_model_file(generation_id, model, 'ldr', raise_on_error=True)
        await asyncio.to_thread(lambda: generation_storage.client.table('generations').update({
            'name': name, 'example_edit_prompt': 'Adapt this model to use only available Brickwith parts and colors, preserving its appearance.'
        }).eq('id', generation_id).execute())
        await generation_storage.update_status(generation_id, 'completed')
    except Exception:
        logger.exception('Failed to save imported model %s', generation_id)
        await generation_storage.update_status(generation_id, 'failed', 'Unable to save the uploaded model. Please try again.')
        raise HTTPException(503, 'Unable to save the uploaded model. Please try again.') from None
    return UploadLdrawResponse(generation_id=generation_id)


async def transfer_local_model(file: UploadFile, source_id: UUID, name: str, ip_hash: str) -> UploadLdrawResponse:
    if generation_storage is None:
        raise HTTPException(503, 'Generation storage is unavailable')
    _, model = await read_ldraw_upload(file)
    name = " ".join(name.split())[:120] or "Local brick model"
    owner = f"local_{ip_hash}"
    checksum = sha256(model.encode()).hexdigest()
    generation_id = str(uuid5(NAMESPACE_URL, f"brickbuilder-local-order:{owner}:{source_id}:{checksum}"))
    existing = await generation_storage.get_generation(generation_id)
    if existing and existing.get("status") == "completed":
        return UploadLdrawResponse(generation_id=generation_id)
    if existing and existing.get("status") != "failed":
        raise HTTPException(409, "The model is being transferred. Try again in a moment.")
    if existing:
        result = await execute_query(generation_storage.client.table("generations").update({"status": "started"})
                                     .eq("id", generation_id).eq("status", "failed"))
        if not result.data:
            raise HTTPException(409, "The model is being transferred. Try again in a moment.")
    else:
        try:
            await generation_storage.create_generation(
                generation_id=generation_id, user_id=owner, user_type="anonymous", guest_ip_hash=ip_hash,
                prompt=f"Local model: {name}", detail_level=40, endpoint="uploadLdraw", model_3d="ldraw-import",
                input_format="ldr", entry_page="/",
            )
        except APIError as exc:
            if exc.code == "23505":
                raise HTTPException(409, "The model is being transferred. Try again in a moment.") from None
            raise
    return await save_imported_ldraw(generation_id, model, name)
