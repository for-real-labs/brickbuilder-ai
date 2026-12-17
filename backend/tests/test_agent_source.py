import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import pytest
from fastapi import HTTPException
from src.requests import agentSource


def test_failed_draft_download_checks_owner_and_uses_only_draft_archive(monkeypatch):
    from unittest.mock import Mock
    download = Mock(return_value=b'draft')
    storage = SimpleNamespace(get_generation=AsyncMock(return_value={
        'user_id': 'owner', 'user_type': 'authenticated', 'endpoint': 'novaToBricks', 'status': 'failed'}),
        client=SimpleNamespace(storage=SimpleNamespace(from_=lambda name: SimpleNamespace(download=download))))
    monkeypatch.setattr(module, 'generation_storage', storage)
    with pytest.raises(HTTPException):
        asyncio.run(agentSource.get_nova_source('generation', {'user_id': 'other', 'authenticated': True}))
    download.assert_not_called()
    response = asyncio.run(agentSource.get_nova_source('generation', {'user_id': 'owner', 'authenticated': True}))
    assert response.body == b'draft'
    assert response.headers['cache-control'] == 'private, no-store'
    download.assert_called_once_with('generation/nova-draft.zip')
