import asyncio
from io import BytesIO
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException, UploadFile
from src.requests import voxelWorkspace as workspace

GRID = b'-1 0 2 255 0 3\n0 0 2 0 255 4'


@pytest.mark.parametrize('content', [b'', b'0 0 1 255 30', b'0 0 0 0 0 256', GRID + b'\n-1 0 2 1 1 1', GRID + b'\n99 0 0 0 0 0'])
def test_invalid_grid_never_reaches_the_optimizer(content):
    with pytest.raises(HTTPException) as error:
        workspace.read_grid(content)
    assert error.value.status_code == 422


def test_export_contains_both_edited_voxels_and_their_palette():
    text, extent = workspace.read_grid(GRID)
    result = workspace.export_vox(text)
    assert extent == 2
    assert result.startswith(b'VOX ')
    assert b'XYZI' in result and b'RGBA' in result
    assert bytes([255, 0, 3, 255]) in result


def test_guest_conversion_stores_grid_and_uses_existing_brick_pipeline(monkeypatch):
    storage = AsyncMock()
    storage.create_generation.return_value = 'job'
    monkeypatch.setattr(workspace, 'generation_storage', storage)
    monkeypatch.setattr(workspace, 'handle_auth_and_tracking', Mock(return_value={'user_email':'guest', 'is_anonymous':True, 'is_developer':False}))
    worker = Mock(return_value=object())
    monkeypatch.setattr(workspace, 'process_update_model_task', worker)
    start = Mock()
    monkeypatch.setattr(workspace, 'start_generation_task', start)
    result = asyncio.run(workspace.process_grid(UploadFile(BytesIO(GRID), filename='house.xyzrgb'), {'user_id':'guest-id'}, export_only=False))
    assert result == {'generation_id':'job'}
    assert storage.create_generation.call_args.kwargs['user_id'] == 'guest-id'
    storage.store_model_file.assert_awaited_once_with('job', GRID.decode(), 'xyzrgb', raise_on_error=True)
    assert worker.call_args.args[2] == GRID.decode()
    start.assert_called_once_with('job', worker.return_value)
