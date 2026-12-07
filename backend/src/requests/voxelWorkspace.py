"""Export an edited grid or start the existing voxel-to-brick pipeline."""
import asyncio
import tempfile
from pathlib import Path

from fastapi import HTTPException, UploadFile
from fastapi.responses import Response

from .updateModel import process_update_model_task
from ..utils.auth import handle_auth_and_tracking
from ..utils.conversions.trimesh_voxelizer import write_vox_from_xyzrgb
from ..utils.generation_storage import generation_storage
from ..utils.generation_tasks import start_generation_task

MAX_BYTES = 4 * 1024 * 1024
MAX_VOXELS = 100_000


def read_grid(data: bytes) -> tuple[str, int]:
    try:
        text = data.decode('ascii')
        occupied = set()
        rows = []
        for line in text.splitlines():
            if not line.strip():
                continue
            x, y, z, r, g, b = map(int, line.split())
            point = (x, y, z)
            if max(map(abs, point)) > 1_000_000 or min(r, g, b) < 0 or max(r, g, b) > 255 or point in occupied:
                raise ValueError
            occupied.add(point)
            rows.append(f"{x} {y} {z} {r} {g} {b}")
            if len(occupied) > MAX_VOXELS:
                raise ValueError
        if not occupied:
            raise ValueError
        extent = max(max(axis) - min(axis) + 1 for axis in zip(*occupied))
        if extent > 65:
            raise ValueError
    except (UnicodeError, ValueError):
        raise HTTPException(422, 'Use unique integer XYZ coordinates in a grid up to 65 cells per side, up to 100,000 voxels, and RGB colors from 0 to 255.')
    return '\n'.join(rows), extent


def export_vox(text: str) -> bytes:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'model.vox'
        write_vox_from_xyzrgb(str(path), text)
        return path.read_bytes()


async def process_grid(file: UploadFile, identity: dict, *, export_only: bool):
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, 'Voxel files must be 4 MB or smaller.')
    endpoint = 'exportVoxelGrid' if export_only else 'voxelsToBricks'
    caller = handle_auth_and_tracking(identity, '/' + endpoint, {}, required_credits=0)
    text, extent = await asyncio.to_thread(read_grid, data)
    if export_only:
        content = await asyncio.to_thread(export_vox, text)
        return Response(content, media_type='application/octet-stream', headers={
            'Content-Disposition': 'attachment; filename="model.vox"', 'Cache-Control': 'private, no-store'})
    job = await generation_storage.create_generation(user_id=identity.get('user_id') or caller['user_email'],
        user_type='anonymous' if caller['is_anonymous'] else 'authenticated', guest_ip_hash=identity.get('rate_limit_id'),
        prompt=Path(file.filename or 'Voxel model').stem[:100] or 'Voxel model', endpoint=endpoint, detail_level=extent)
    try:
        await generation_storage.store_model_file(job, text, 'xyzrgb', raise_on_error=True)
        start_generation_task(job, process_update_model_task(job, job, text, {}, caller['user_email'], caller['is_developer']))
    except Exception as exc:
        await generation_storage.record_failure(job, 'Could not start voxel conversion.', type(exc).__name__)
        raise
    return {'generation_id': job}
