import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from src.requests import buildInstructions as module


def storage(row, bucket):
    return SimpleNamespace(get_generation=AsyncMock(return_value=row),
                           client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket)))


@pytest.mark.parametrize('row', [None, {'status': 'processing', 'endpoint': 'novaToBricks'},
                                    {'status': 'failed', 'endpoint': 'novaToBricks'},
                                    {'status': 'completed', 'endpoint': 'llmToBricks'}])
def test_only_completed_agent_model_geometry_is_available(monkeypatch, row):
    monkeypatch.setattr(module, 'generation_storage', storage(row, None))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(module.get_build_instructions('generation'))
    assert exc.value.status_code == 404


@pytest.mark.parametrize('restored_from_id', [None, 'source'])
@pytest.mark.parametrize('endpoint', ['novaToBricks', 'pipModelCall'])
def test_finished_model_reads_cached_steps_without_reading_private_source(monkeypatch, restored_from_id, endpoint):
    reads = []
    class Bucket:
        def download(self, path):
            reads.append(path)
            return b'0 FILE model.ldr\n0 STEP\n0 STEP'
    monkeypatch.setattr(module, 'generation_storage', storage({
        'status': 'completed', 'endpoint': endpoint, 'restored_from_id': restored_from_id,
    }, Bucket()))
    response = asyncio.run(module.get_build_instructions('generation'))
    assert response.body.count(b'0 STEP') == 2
    assert response.headers['cache-control'] == 'private, no-store'
    filename = 'pip-instructions.ldr' if endpoint == 'pipModelCall' else 'nova-instructions-reviewed-v6.ldr'
    assert reads == [f'{restored_from_id or "generation"}/{filename}']


@pytest.mark.parametrize('endpoint,agent', [('pipModelCall', 'pip-agent'), ('novaToBricks', 'fable-lean-v2-gpt-6.2-sol')])
@pytest.mark.parametrize('missing', [False, True])
def test_pip_reads_model_steps_with_legacy_fallback(monkeypatch, endpoint, agent, missing):
    reads = []
    def bucket(name):
        def download(path):
            reads.append((name, path))
            if name == 'generations' and missing:
                raise FileNotFoundError()
            return b'0 model\n0 STEP'
        return SimpleNamespace(download=download)
    row = {'status': 'completed', 'endpoint': endpoint, 'model_used_3d': agent, 'saved_from_id': 'source',
           'ldr_url': 'https://storage.example/storage/v1/object/public/generations/generations/source/model.ldr'}
    db = storage(row, None)
    db.client.storage.from_ = bucket
    monkeypatch.setattr(module, 'generation_storage', db)
    response = asyncio.run(module.get_build_instructions('saved'))
    assert response.body == b'0 model\n0 STEP'
    expected = [('generations', 'generations/source/model.ldr')]
    if missing:
        expected.append(('generation-output', f'source/{module.INSTRUCTIONS_FILE}'))
    assert reads == expected
@pytest.mark.parametrize('available', [(5, 3), (4,), (3,), (2,), (1,)])
@pytest.mark.parametrize('source', [{}, {'saved_from_id': 'original'}, {'restored_from_id': 'original'}])
def test_legacy_nova_serves_newest_published_steps_for_the_exact_revision(monkeypatch, available, source):
    artifact = 'original' if source else 'generation'
    files = {f'{artifact}/nova-instructions-reviewed-v{v}.ldr': f'0 version {v}\n0 STEP'.encode()
             for v in available}
    class Bucket:
        def download(self, path):
            assert path.startswith(f'{artifact}/nova-instructions-reviewed-v')
            if path not in files:
                raise FileNotFoundError(path)
            return files[path]

    row = {'status': 'completed', 'endpoint': 'novaToBricks', **source}
    monkeypatch.setattr(module, 'generation_storage', storage(row, Bucket()))
    response = asyncio.run(module.get_build_instructions('generation'))
    assert response.body == files[f'{artifact}/nova-instructions-reviewed-v{max(available)}.ldr']


def test_historical_unchecked_preview_cannot_read_or_create_instructions(monkeypatch):
    class Bucket:
        def download(self, path):
            pytest.fail('Unchecked history must never reach the instruction cache or private source')
    monkeypatch.setattr(module, 'generation_storage', storage({
        'status': 'completed', 'endpoint': 'novaToBricks', 'nova_build_mode': 'preview'}, Bucket()))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(module.get_build_instructions('generation'))
    assert exc.value.status_code == 409
    assert 'Create a new build' in exc.value.detail and 'Verify Build' not in exc.value.detail


def test_old_pip_instructions_remain_readable(monkeypatch):
    class Bucket:
        def download(self, path):
            if path == "generation/nova-instructions-reviewed-v5.ldr":
                return b"0 STEP"
            raise FileNotFoundError(path)

    row = {"status": "completed", "endpoint": "pipModelCall"}
    monkeypatch.setattr(module, "generation_storage", storage(row, Bucket()))
    assert asyncio.run(module.get_build_instructions("generation")).body == b"0 STEP"
