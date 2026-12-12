"""Persist unvalidated LDraw uploads for preview and catalog-constrained Nova edits."""
import asyncio
import logging
from pathlib import PurePosixPath
from hashlib import sha256
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from postgrest.exceptions import APIError

from ..utils.auth import handle_auth_and_tracking
from ..utils.authorization import require_generation_access
from ..utils.storage_upload import upload_artifact
from ..utils.database import execute_query
from ..utils.generation_storage import generation_storage
from ..utils.ldraw_upload import MAX_UPLOAD_BYTES, normalize_ldraw_upload

logger = logging.getLogger(__name__)


class UploadLdrawResponse(BaseModel):
    generation_id: str
    message: str = 'Model imported. Open it to edit with AI.'


async def upload_ldraw(file: UploadFile, auth_info: dict, entry_page: str | None = None,
                       request_id: UUID | None = None) -> UploadLdrawResponse:
    if generation_storage is None:
        raise HTTPException(503, 'Generation storage is unavailable')
    if request_id is not None:
        filename, data = await read_upload_bytes(file)
        info = handle_auth_and_tracking(auth_info, '/uploadLdraw', {'source': 'studio_export'}, required_credits=0)
        return await save_profile_upload(generation_storage, filename=filename, data=data, request_id=request_id,
            owner=auth_info.get('user_id') or info['user_email'],
            user_type='anonymous' if info['is_anonymous'] else 'authenticated',
            guest_ip_hash=auth_info.get('rate_limit_id'), entry_page=entry_page)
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


async def read_upload_bytes(file: UploadFile) -> tuple[str, bytes]:
    try:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
    finally:
        await file.close()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, 'Choose a model smaller than 16 MB.')
    path = PurePosixPath((file.filename or 'model.ldr').replace('\\', '/'))
    if path.suffix.lower() not in {'.ldr', '.mpd', '.io'}:
        raise HTTPException(400, 'Choose a Studio .io, LDraw .ldr, or .mpd file.')
    if not data:
        raise HTTPException(400, 'The uploaded file is empty.')
    name = ''.join(c for c in path.stem if c.isprintable())[:120] or 'model'
    return name + path.suffix, data


async def read_ldraw_upload(file: UploadFile, *, inventory_only: bool = False) -> tuple[str, str]:
    filename, data = await read_upload_bytes(file)
    try:
        return filename, await asyncio.to_thread(normalize_ldraw_upload, filename, data, inventory_only=inventory_only)
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(400, str(exc)) from None


async def store_original(storage, generation_id: str, filename: str, data: bytes):
    bucket = storage.client.storage.from_('generation-output')
    await upload_artifact(bucket, path=f'{generation_id}/original-model', file=data,
                          content_type='application/octet-stream')
    await execute_query(storage.client.table('generations').update({
        'uploaded_filename': filename
    }).eq('id', generation_id))


async def download_original(generation_id: str, identity: dict):
    if generation_storage is None:
        raise HTTPException(503, 'Generation storage is unavailable.')
    row = await generation_storage.get_generation(generation_id)
    if not row or not row.get('uploaded_filename'):
        raise HTTPException(404, 'Original upload unavailable.')
    require_generation_access(row, identity)
    bucket = generation_storage.client.storage.from_('generation-output')
    data = await asyncio.to_thread(bucket.download, f'{generation_id}/original-model')
    return Response(data, media_type='application/octet-stream', headers={
        'Cache-Control': 'private, no-store', 'Content-Disposition': 'attachment',
        'X-Content-Type-Options': 'nosniff',
    })


async def save_profile_upload(storage, *, filename, data, request_id, owner, user_type,
                              guest_ip_hash=None, entry_page=None, rejection=None):
    # A rejected instruction submission is a free file import. Its ID is distinct
    # from a billable retry after a cooldown, even for identical bytes.
    source = 'instruction' if rejection else 'studio'
    file_hash = sha256(data).hexdigest()
    generation_id = str(uuid5(NAMESPACE_URL, f'upload:{source}:{owner}:{request_id}:{filename}:{file_hash}'))
    existing = await storage.get_generation(generation_id)
    if not existing:
        try:
            await storage.create_generation(generation_id=generation_id, user_id=owner, user_type=user_type,
                endpoint='uploadLdraw', prompt=f'Uploaded model: {filename}', detail_level=40,
                model_3d='ldraw-import', input_type='ldraw', input_format=PurePosixPath(filename).suffix.lower()[1:],
                guest_ip_hash=guest_ip_hash, entry_page=entry_page)
        except APIError as exc:
            if exc.code != '23505':
                raise
            existing = await storage.get_generation(generation_id)
            if not existing:
                raise
    if existing and existing.get('uploaded_filename') and existing.get('status') in {'completed', 'failed'}:
        return UploadLdrawResponse(generation_id=generation_id)
    try:
        await store_original(storage, generation_id, filename, data)
    except Exception:
        await storage.update_status(generation_id, 'failed', 'Could not save the original upload.')
        raise HTTPException(503, 'Unable to save this upload. Please try again.') from None
    if rejection:
        await storage.update_status(generation_id, 'failed', rejection)
    else:
        try:
            model = await asyncio.to_thread(normalize_ldraw_upload, filename, data)
        except (ValueError, UnicodeError) as exc:
            await storage.update_status(generation_id, 'failed', str(exc))
        else:
            return await save_imported_ldraw(generation_id, model, PurePosixPath(filename).stem)
    return UploadLdrawResponse(generation_id=generation_id)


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
