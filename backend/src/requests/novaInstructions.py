"""Read Nova construction steps as physical placements for the existing viewer."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import unquote, urlsplit
from fastapi import HTTPException
from fastapi.responses import Response
from ..utils.building_agents import PIP_AGENTS, PIP_ENDPOINT, in_process_agent
from ..utils.generation_mode import ALL_PARTS_AGENT_ENDPOINTS
from ..utils.generation_storage import generation_storage
from ..utils.nova_service import NOVA_INSTRUCTIONS_VERSION
from ..utils.nova_service import NovaService, read_export, INSTRUCTIONS_FILE, NOVA_INSTRUCTIONS_FILE, NovaInstructionPlanError


_instruction_exports: dict[tuple[str, str], asyncio.Task[bytes]] = {}
_instruction_load_slots = asyncio.Semaphore(2)


async def get_nova_instructions(generation_id: str, *, instruction_access: bool = False) -> Response:
    if generation_storage is None:
        raise HTTPException(503, 'Generation storage is unavailable')
    row = await (generation_storage.get_generation(generation_id, include_deleted=True)
                 if instruction_access else generation_storage.get_generation(generation_id))
    if not row or row.get('status') != 'completed' or row.get('endpoint') not in ALL_PARTS_AGENT_ENDPOINTS:
        raise HTTPException(404, 'Nova instructions are unavailable')
    if row.get('nova_build_mode') == 'preview':
        raise HTTPException(409, 'Instructions are unavailable for this earlier unchecked preview. Create a new build.')
    artifact_id = row.get('saved_from_id') or row.get('restored_from_id') or generation_id
    local_agent = row.get('endpoint') == PIP_ENDPOINT or in_process_agent(row.get('model_used_3d'))
    filename = INSTRUCTIONS_FILE if local_agent else NOVA_INSTRUCTIONS_FILE
    model_path = None
    if row.get('endpoint') == PIP_ENDPOINT or row.get('model_used_3d') in PIP_AGENTS:
        # Saved copies can point to the original revision's public model.
        path = unquote(urlsplit(row.get('ldr_url') or '').path)
        match = re.fullmatch(r'/+(?:storage/v1/object/public|local-storage)/generations/'
                             r'(generations/[\w-]+/[\w.-]+\.ldr)', path)
        if match:
            model_path = match.group(1)
    key = (artifact_id, model_path or filename)
    task = _instruction_exports.get(key)
    if task is None:
        task = asyncio.create_task(_load_instructions(artifact_id, filename, model_path))
        _instruction_exports[key] = task
        task.add_done_callback(lambda completed: _instruction_exports.pop(key, None))
    # A visitor leaving must not cancel the shared export for other visitors.
    data = await asyncio.shield(task)
    return Response(data, media_type='text/plain', headers={'Cache-Control': 'private, no-store',
                    'Content-Disposition': 'attachment; filename="nova-instructions.ldr"'})


async def _load_instructions(generation_id: str, filename: str, model_path: str | None) -> bytes:
    if model_path:
        try:
            models = generation_storage.client.storage.from_('generations')
            return await asyncio.to_thread(models.download, model_path)
        except Exception:
            # Older Pip builds also have an archived instruction file.
            pass
    bucket = generation_storage.client.storage.from_('generation-output')
    try:
        data = await asyncio.to_thread(_read_published_instructions, bucket, generation_id, filename)
    except Exception:
        try:
            async with _instruction_load_slots:
                archive = await asyncio.to_thread(bucket.download, f'{generation_id}/nova-source.zip')
                original = await asyncio.to_thread(read_export, archive, {})
                async with NovaService() as runtime:
                    content = await runtime.instructions(original.mpd)
                data = content.encode('utf-8')
                await asyncio.to_thread(bucket.upload, path=f'{generation_id}/{filename}', file=data,
                                       file_options={'content-type': 'text/plain', 'upsert': 'true'})
        except NovaInstructionPlanError as exc:
            raise HTTPException(409, str(exc)) from None
        except Exception as exc:
            raise HTTPException(503, 'Nova construction steps are unavailable. Check the private Nova runtime.') from exc
    return data

def _read_published_instructions(bucket, generation_id: str, filename: str) -> bytes:
    if filename != NOVA_INSTRUCTIONS_FILE:
        return bucket.download(f'{generation_id}/{filename}')

    # Keep the newest published sequence for this revision across planner upgrades.
    for version in range(NOVA_INSTRUCTIONS_VERSION, 0, -1):
        try:
            data = bucket.download(f'{generation_id}/nova-instructions-reviewed-v{version}.ldr')
        except Exception:
            continue
        if data:
            return data
    raise FileNotFoundError(f'No published instructions for {generation_id}')
