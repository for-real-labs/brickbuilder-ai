import asyncio
import io
import zipfile
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from src.requests import novaInstructions as module


def storage(row, bucket):
    return SimpleNamespace(get_generation=AsyncMock(return_value=row),
                           client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _: bucket)))


@pytest.mark.parametrize('row', [None, {'status': 'processing', 'endpoint': 'novaToBricks'},
                                    {'status': 'failed', 'endpoint': 'novaToBricks'},
                                    {'status': 'completed', 'endpoint': 'llmToBricks'}])
def test_only_completed_nova_model_geometry_is_available(monkeypatch, row):
    monkeypatch.setattr(module, 'generation_storage', storage(row, None))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(module.get_nova_instructions('generation'))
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
    response = asyncio.run(module.get_nova_instructions('generation'))
    assert response.body.count(b'0 STEP') == 2
    assert response.headers['cache-control'] == 'private, no-store'
    version = 5 if endpoint == 'pipModelCall' else 6
    assert reads == [f'{restored_from_id or "generation"}/nova-instructions-reviewed-v{version}.ldr']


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
    response = asyncio.run(module.get_nova_instructions('saved'))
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
    response = asyncio.run(module.get_nova_instructions('generation'))
    assert response.body == files[f'{artifact}/nova-instructions-reviewed-v{max(available)}.ldr']


def test_historical_unchecked_preview_cannot_read_or_create_instructions(monkeypatch):
    class Bucket:
        def download(self, path):
            pytest.fail('Unchecked history must never reach the instruction cache or private source')
    monkeypatch.setattr(module, 'generation_storage', storage({
        'status': 'completed', 'endpoint': 'novaToBricks', 'nova_build_mode': 'preview'}, Bucket()))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(module.get_nova_instructions('generation'))
    assert exc.value.status_code == 409
    assert 'Create a new build' in exc.value.detail and 'Verify Build' not in exc.value.detail


def test_existing_models_use_the_original_nova_hierarchy_and_cache_only_steps(monkeypatch):
    source = '0 FILE main.ldr\n0 STEP\n0 FILE roof.ldr\n0 STEP'
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, 'w') as zipped:
        zipped.writestr('model.mpd', source)
        zipped.writestr('model.ldr', 'flat placements')
        zipped.writestr('conversation.json', 'PRIVATE CONVERSATION')
    writes, sources = [], []
    class Bucket:
        def download(self, path):
            if path.endswith('.ldr'): raise FileNotFoundError()
            return archive.getvalue()
        def upload(self, **kwargs): writes.append(kwargs)
    class Service:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def instructions(self, original):
            sources.append(original)
            return 'physical construction placements\n0 STEP\n0 STEP'
    monkeypatch.setattr(module, 'generation_storage', storage({'status': 'completed', 'endpoint': 'novaToBricks'}, Bucket()))
    monkeypatch.setattr(module, 'NovaService', Service)
    response = asyncio.run(module.get_nova_instructions('generation'))
    assert sources == [source]
    assert response.body.count(b'0 STEP') == 2
    assert b'PRIVATE' not in response.body
    assert writes[0]['path'] == 'generation/nova-instructions-reviewed-v6.ldr'
    assert writes[0]['file'] == response.body



def test_failed_plan_returns_repair_feedback_and_does_not_cache(monkeypatch):
    class Bucket:
        def download(self, path):
            if path.endswith('.ldr'): raise FileNotFoundError()
            return b'archive'
        def upload(self, **kwargs): pytest.fail('Failed instructions cannot be cached')
    class Service:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def instructions(self, original):
            raise module.NovaInstructionPlanError('Repair disconnected or blocked parts before opening instructions.')
    monkeypatch.setattr(module, 'generation_storage', storage({'status': 'completed', 'endpoint': 'novaToBricks'}, Bucket()))
    monkeypatch.setattr(module, 'read_export', lambda *args: SimpleNamespace(mpd='model'))
    monkeypatch.setattr(module, 'NovaService', Service)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(module.get_nova_instructions('generation'))
    assert exc.value.status_code == 409 and 'Repair disconnected' in exc.value.detail


def test_concurrent_visitors_share_one_instruction_export(monkeypatch):
    writes, exports = [], []
    class Bucket:
        def download(self, path):
            if path.endswith('.ldr'): raise FileNotFoundError()
            return b'archive'
        def upload(self, **kwargs): writes.append(kwargs)
    class Service:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def instructions(self, original):
            exports.append(original)
            await asyncio.sleep(0.01)
            return 'connected placements'
    monkeypatch.setattr(module, 'generation_storage', storage({'status': 'completed', 'endpoint': 'novaToBricks'}, Bucket()))
    monkeypatch.setattr(module, 'read_export', lambda *args: SimpleNamespace(mpd='model'))
    monkeypatch.setattr(module, 'NovaService', Service)
    async def run():
        results = await asyncio.gather(*(module.get_nova_instructions('generation') for _ in range(10)))
        assert all(result.body == b'connected placements' for result in results)
        await asyncio.sleep(0)
        assert not module._instruction_exports
    asyncio.run(run())
    assert exports == ['model'] and len(writes) == 1
