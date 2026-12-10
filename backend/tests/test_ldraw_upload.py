import asyncio
import io
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException, UploadFile

from src.utils.ldraw_upload import normalize_ldraw_upload, MAX_UPLOAD_BYTES
from src.requests import uploadLdraw as module
from src.requests import getGeneration, getPrice, novaToBricks

BRICK = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n'


def archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as zip:
        for name, contents in files.items(): zip.writestr(name, contents)
    return output.getvalue()


@pytest.mark.parametrize('filename', ['brick.ldr', 'brick.LDR', 'brick.mpd'])
def test_plain_geometry_becomes_nova_ready_mpd(filename):
    assert normalize_ldraw_upload(filename, ('\ufeff0 Author: Original creator\r\n' + BRICK).encode()).startswith('0 FILE model.ldr\n0 Author: Original creator\n')


def test_mpd_preserves_hierarchy_inherited_colors_and_steps():
    source = '0 FILE root.ldr\n1 4 10 0 0 1 0 0 0 1 0 0 0 1 child.ldr\n0 STEP\n0 FILE child.ldr\n' + BRICK.replace('1 4 ', '1 16 ')
    assert normalize_ldraw_upload('model.mpd', source.encode()) == source


def test_io_unwraps_encrypted_studio_archive():
    result = normalize_ldraw_upload('brick.io', Path(__file__).with_name('fixtures').joinpath('studio-brick.io').read_bytes())
    assert BRICK in result and result.startswith('0 FILE model.ldr')


def test_io_preserves_embedded_custom_part_definitions():
    result = normalize_ldraw_upload('brick.io', archive({'model.ldr': BRICK.replace('3001.dat', 'CustomParts/part.dat'),
        'CustomParts/part.dat': '0 Custom part\n3 16 0 0 0 10 0 0 0 10 0\n'}))
    assert '0 FILE CustomParts/part.dat\n0 Custom part' in result


@pytest.mark.parametrize('filename,data', [
    ('brick.txt', BRICK.encode()), ('brick.ldr', b''), ('brick.ldr', b'not ldraw'),
    ('brick.ldr', b'0 empty'), ('brick.ldr', BRICK.replace('3001.dat', '../secrets.dat').encode()),
    ('brick.ldr', BRICK.replace('3001.dat', '/etc/passwd').encode()),
    ('brick.ldr', BRICK.replace('0 0 0 1', 'nan 0 0 1', 1).encode()),
    ('brick.mpd', ('0 FILE loop.ldr\n' + BRICK.replace('3001.dat', 'loop.ldr')).encode()),
    ('brick.mpd', ('0 FILE model.ldr\n' + BRICK.replace('3001.dat', 'missing.ldr')).encode()),
    ('brick.io', b'not a zip'), ('brick.io', archive({'notes.txt': 'missing model'})),
    ('brick.io', archive({'model.ldr': BRICK, '../secret.dat': 'bad'})),
])
def test_rejects_invalid_uploads(filename, data):
    with pytest.raises(ValueError): normalize_ldraw_upload(filename, data)


def test_rejects_zip_bomb_before_reading():
    with pytest.raises(ValueError, match='too large'):
        normalize_ldraw_upload('model.io', archive({'model.ldr': BRICK, 'large.txt': '0' * (MAX_UPLOAD_BYTES + 1)}))


@pytest.mark.parametrize('anonymous', [True, False])
def test_upload_stores_private_unorderable_geometry_without_running_ai(monkeypatch, anonymous):
    builder = Mock(); builder.table.return_value.update.return_value.eq.return_value.execute.return_value = SimpleNamespace(data=[{}])
    storage = SimpleNamespace(client=builder, create_generation=AsyncMock(return_value='g'), store_model_file=AsyncMock(), update_status=AsyncMock())
    monkeypatch.setattr(module, 'generation_storage', storage)
    tracking = Mock(return_value={'user_email': 'builder@example.com', 'is_anonymous': anonymous, 'is_developer': False})
    monkeypatch.setattr(module, 'handle_auth_and_tracking', tracking)
    response = asyncio.run(module.upload_ldraw(UploadFile(filename='castle.ldr', file=io.BytesIO(BRICK.encode())), {'user_id': 'owner', 'rate_limit_id': 'ip_v1_' + 'a' * 64}, '/use-ai-to-edit-ldraw'))
    assert response.generation_id == 'g'
    assert storage.create_generation.call_args.kwargs['guest_ip_hash'] == 'ip_v1_' + 'a' * 64
    assert storage.create_generation.call_args.kwargs['endpoint'] == 'uploadLdraw'
    assert storage.create_generation.call_args.kwargs['input_format'] == 'ldr'
    assert storage.create_generation.call_args.kwargs['entry_page'] == '/use-ai-to-edit-ldraw'
    assert storage.create_generation.call_args.kwargs['user_id'] == 'owner'
    assert storage.create_generation.call_args.kwargs['user_type'] == ('anonymous' if anonymous else 'authenticated')
    assert tracking.call_args.kwargs['required_credits'] == 0
    assert storage.store_model_file.call_args.args == ('g', '0 FILE model.ldr\n' + BRICK, 'ldr')
    storage.update_status.assert_awaited_with('g', 'completed')


def test_invalid_upload_never_creates_a_generation(monkeypatch):
    storage = SimpleNamespace(create_generation=AsyncMock())
    monkeypatch.setattr(module, 'generation_storage', storage)
    with pytest.raises(HTTPException) as error:
        asyncio.run(module.upload_ldraw(UploadFile(filename='model.io', file=io.BytesIO(b'invalid')), {}))
    assert error.value.status_code == 400
    storage.create_generation.assert_not_called()


@pytest.mark.parametrize('identity', [{}, {'authenticated': True, 'user_id': 'other'}])
def test_completed_upload_can_be_viewed_by_other_buyers(monkeypatch, identity):
    monkeypatch.setattr(getGeneration, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value={
        'status': 'completed', 'endpoint': 'uploadLdraw', 'user_type': 'authenticated', 'user_id': 'owner'})))
    result = asyncio.run(getGeneration.get_generation(getGeneration.GetGenerationRequest(generation_id='g'), identity))
    assert result.status == 'completed'


def test_unfinished_upload_cannot_be_priced(monkeypatch):
    storage = SimpleNamespace(get_generation=AsyncMock(return_value={'endpoint': 'uploadLdraw'}),
                              download_file_from_storage=AsyncMock())
    monkeypatch.setattr(getPrice, 'generation_storage', storage)
    with pytest.raises(HTTPException) as error:
        asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='g'), {}))
    assert error.value.status_code == 409
    storage.download_file_from_storage.assert_not_awaited()


@pytest.mark.parametrize('identity', [{}, {'authenticated': True, 'user_id': 'other'}, {'authenticated': True, 'user_id': 'owner'}])
def test_nova_edit_imports_completed_upload_as_geometry(monkeypatch, identity):
    storage = SimpleNamespace(get_generation=AsyncMock(return_value={'user_id': 'owner', 'user_type': 'authenticated',
        'status': 'completed', 'endpoint': 'uploadLdraw', 'ldr_url': 'source'}), download_file_from_storage=AsyncMock(return_value=BRICK.encode()))
    monkeypatch.setattr(novaToBricks, 'generation_storage', storage)
    session = AsyncMock(); monkeypatch.setattr(novaToBricks, '_owned_session', session)
    request = novaToBricks.NovaToBricksRequest(prompt='Make it blue', source_generation_id='g')
    asyncio.run(novaToBricks._prepare_edit(request, identity))
    assert request._nova_source_ldr == BRICK and request._nova_uploaded_source is True
    session.assert_not_called()


def test_upload_response_marks_geometry_unorderable_and_all_parts(monkeypatch):
    monkeypatch.setattr(getGeneration, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value={
        'status': 'completed', 'endpoint': 'uploadLdraw', 'user_type': 'authenticated', 'user_id': 'owner', 'ldr_url': 'source'}),
        download_file_from_storage=AsyncMock(return_value=BRICK.encode())))
    response = asyncio.run(getGeneration.get_generation(getGeneration.GetGenerationRequest(generation_id='g'), {'authenticated': True, 'user_id': 'owner'}))
    assert response.orderable is False and response.mode == 'all_parts'
    assert response.ldr_content == BRICK


def test_local_view_and_order_reuse_one_anonymous_hosted_generation(monkeypatch):
    from uuid import uuid4
    source_id = uuid4()
    ip_hash = 'ip_v1_' + 'a' * 64
    storage = SimpleNamespace(get_generation=AsyncMock(side_effect=[None, {'status': 'completed'}]),
                              create_generation=AsyncMock())
    monkeypatch.setattr(module, 'generation_storage', storage)
    persist = AsyncMock(side_effect=lambda generation_id, model, name: module.UploadLdrawResponse(generation_id=generation_id))
    monkeypatch.setattr(module, 'save_imported_ldraw', persist)

    def transfer():
        return asyncio.run(module.transfer_local_model(
            UploadFile(filename='castle.ldr', file=io.BytesIO(BRICK.encode())), source_id, 'My castle', ip_hash))

    first, again = transfer(), transfer()
    assert first.generation_id == again.generation_id
    storage.create_generation.assert_awaited_once()
    fields = storage.create_generation.call_args.kwargs
    assert fields['user_id'] == f'local_{ip_hash}'
    assert fields['user_type'] == 'anonymous'
    assert fields['endpoint'] == 'uploadLdraw'
    assert fields['generation_id'] == first.generation_id
    persist.assert_awaited_once_with(first.generation_id, '0 FILE model.ldr\n' + BRICK, 'My castle')

def test_failed_studio_export_has_one_downloadable_profile_entry_on_retry(monkeypatch):
    from uuid import uuid4
    original = b'0 FILE duplicate.ldr\r\n0 FILE duplicate.ldr'
    store = AsyncMock()
    store.get_generation.side_effect = [None, {'status': 'failed', 'uploaded_filename': 'House.mpd'}]
    raw = AsyncMock()
    monkeypatch.setattr(module, 'generation_storage', store)
    monkeypatch.setattr(module, 'store_original', raw)
    request = uuid4()
    def submit():
        upload = UploadFile(filename='House.mpd', file=io.BytesIO(original))
        return asyncio.run(module.upload_ldraw(upload, {'user_id': 'owner'}, request_id=request))
    first = submit()
    assert submit() == first
    assert store.create_generation.await_args.kwargs['endpoint'] == 'uploadLdraw'
    assert store.create_generation.await_args.kwargs['user_id'] == 'owner'
    store.create_generation.assert_awaited_once()
    raw.assert_awaited_once_with(store, first.generation_id, 'House.mpd', original)
    store.update_status.assert_awaited_once_with(first.generation_id, 'failed', 'The model contains duplicate submodel names.')


def test_download_original_enforces_ownership_even_on_completed_models(monkeypatch):
    store = Mock()
    store.get_generation = AsyncMock(return_value={'user_id': 'owner', 'user_type': 'authenticated',
                                                  'status': 'completed', 'uploaded_filename': 'House.io'})
    bucket = store.client.storage.from_.return_value
    bucket.download.return_value = b'original archive bytes'
    monkeypatch.setattr(module, 'generation_storage', store)
    with pytest.raises(HTTPException) as forbidden:
        asyncio.run(module.download_original('g', {'authenticated': True, 'user_id': 'other'}))
    assert forbidden.value.status_code == 404
    bucket.download.assert_not_called()
    result = asyncio.run(module.download_original('g', {'authenticated': True, 'user_id': 'owner'}))
    assert result.body == b'original archive bytes'
    store.client.storage.from_.assert_called_once_with('generation-output')
    bucket.download.assert_called_once_with('g/original-model')
