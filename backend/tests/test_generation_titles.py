import asyncio
import base64
import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image

from src.utils import generation_titles as titles
from src.utils import generation_storage as storage_module
from src.utils.generation_storage import GenerationStorage
from src.requests import updateGenerationName as rename
from fastapi import HTTPException


def test_fallback_titles_are_short_and_do_not_reuse_instruction_prefixes():
    assert titles.fallback_title('Please create me a dachshund in sunglasses. Use 300 bricks.') == 'Dachshund in sunglasses'
    assert titles.fallback_title('Image reference') == 'Custom Model'
    assert titles.fallback_title(None) == 'Custom Model'
    assert titles.fallback_title('Image to bricks conversion') == 'Custom Model'
    assert titles.fallback_title('No text prompt') == 'Custom Model'
    assert titles.fallback_title('Updated model from abc123') == 'Custom Model'
    assert titles.fallback_title('Resized model from abc123') == 'Custom Model'
    assert len(titles.fallback_title('long ' * 50).split()) <= 3
    assert len(titles.clean_title('abcdefghij ' * 20)) <= 80
    assert titles.clean_title('  "Moon   Rover"\n ') == 'Moon Rover'


@pytest.mark.parametrize('response, expected', [
    ('Brick-Built Lizard with Long Tail', 'Lizard'),
    ('Brick‑Built Lizard with Long Tail', 'Lizard'),
    ('LEGO model of a Lizard', 'Lizard'),
    ('Lightning McQueen', 'Lightning McQueen'),
    ('Ford Model T', 'Ford Model T'),
    ('Model T', 'Model T'),
    ('Model of a Lizard', 'Lizard'),
    ('Red Porsche 911 Turbo', 'Red Porsche 911'),
    ('A LEGO Rocket Ship', 'Rocket Ship'),
    ('Moon Rover Brick Model', 'Moon Rover'),
    ('Brick-Built', ''),
])
def test_names_describe_the_subject_in_at_most_three_words(response, expected):
    assert titles.clean_title(response) == expected


def test_provider_construction_terms_are_removed_before_saving(monkeypatch):
    monkeypatch.setattr(titles, '_request_title', AsyncMock(return_value='Brick-Built Lizard with Long Tail'))
    assert asyncio.run(titles.generate_title({'prompt': 'a lizard'}, None)) == 'Lizard'


@pytest.mark.parametrize('response', ['', '  "Sunny Dachshund"  '])
def test_title_generation_normalizes_provider_output_or_falls_back(monkeypatch, response):
    monkeypatch.setattr(titles, '_request_title', AsyncMock(return_value=response))
    assert asyncio.run(titles.generate_title({'prompt': 'a dachshund in sunglasses'}, None)) == (response.strip(' "') or 'Dachshund in sunglasses')


def test_provider_failure_and_timeout_do_not_fail_a_build(monkeypatch):
    monkeypatch.setattr(titles, '_request_title', AsyncMock(side_effect=TimeoutError()))
    assert asyncio.run(titles.generate_title({'prompt': 'a red rocket'}, None)) == 'Red rocket'


@pytest.mark.parametrize('provider', ['anthropic', 'openai'])
def test_title_request_uses_reference_data_and_extracts_only_text(monkeypatch, provider):
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setenv(f'{provider.upper()}_API_KEY', 'test-key')
    response = {'content': [{'type': 'text', 'text': 'Sunny Dachshund'}]} if provider == 'anthropic' else {
        'output': [{'type': 'reasoning', 'summary': []}, {'type': 'message', 'content': [{'type': 'output_text', 'text': 'Sunny Dachshund'}]}]}
    post = AsyncMock(return_value=response)
    monkeypatch.setattr(titles, 'post_json', post)
    assert asyncio.run(titles.generate_title({'id': 'g', 'prompt': 'a dachshund in sunglasses'}, None)) == 'Sunny Dachshund'
    payload = post.await_args.args[3]
    assert 'reference' in payload.get('system', payload.get('instructions', ''))
    assert post.await_args.args[1] in {titles.ANTHROPIC_URL, titles.OPENAI_URL}


@pytest.mark.parametrize('url', [
    'https://example.com/secret.png',
    'https://db.example/storage/v1/object/public/generations/generations/other/image.png',
    'https://db.example/storage/v1/object/public/generations/generations/g/%2e%2e/secret.png',
])
@pytest.mark.parametrize('field', ['processed_image_url', 'preview_image_url'])
def test_reference_image_never_fetches_arbitrary_urls_or_other_models(url, field):
    client = Mock()
    assert asyncio.run(titles.read_generation_reference_image({'id': 'g', field: url}, client, prefer_preview=True)) is None
    client.from_.assert_not_called()


def test_reference_image_reads_only_the_models_storage_path_and_resizes_it():
    output = io.BytesIO()
    Image.new('RGB', (1024, 800)).save(output, 'PNG')
    bucket = SimpleNamespace(download=Mock(return_value=output.getvalue()))
    client = SimpleNamespace(from_=Mock(return_value=bucket))
    image = asyncio.run(titles.read_generation_reference_image({'id': 'g', 'original_image_url':
        'https://db.example/storage/v1/object/public/generations/generations/g/original.png'}, client))
    client.from_.assert_called_once_with('generations')
    bucket.download.assert_called_once_with('generations/g/original.png')
    with Image.open(io.BytesIO(base64.b64decode(image))) as resized:
        assert resized.size == (512, 400)


class Query:
    def __init__(self, client):
        self.client = client
        self.filters = []
        self.values = None
    def select(self, fields): return self
    def eq(self, key, value): self.filters.append(('eq', key, value)); return self
    def neq(self, key, value): self.filters.append(('neq', key, value)); return self
    def is_(self, key, value): self.filters.append(('is', key, value)); return self
    def update(self, values): self.values = values; return self
    def insert(self, values): self.values = values; return self
    def execute(self):
        if self.values:
            self.client.writes.append((self.values, self.filters))
        return SimpleNamespace(data=[self.client.row])


def make_storage(row):
    client = SimpleNamespace(row=row, writes=[], storage=Mock())
    client.table = lambda _: Query(client)
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = client
    storage.get_generation = AsyncMock(return_value=row)
    return storage


def test_completion_saves_name_before_publishing_and_guards_concurrent_renames(monkeypatch):
    storage = make_storage({'id': 'g', 'prompt': 'a dog', 'name': None, 'status': 'processing'})
    generate = AsyncMock(return_value={'name': 'Sunny Dachshund', 'example_edit_prompt': 'Make the sunglasses blue'})
    monkeypatch.setattr(storage_module, 'generate_title_details', generate)
    asyncio.run(storage.update_status('g', 'completed'))
    assert storage.client.writes[0] == ({'name': 'Sunny Dachshund', 'example_edit_prompt': 'Make the sunglasses blue'}, [('eq', 'id', 'g'), ('is', 'name', 'null'), ('neq', 'status', 'cancelled')])
    assert storage.client.writes[1][0]['status'] == 'completed'
    generate.assert_awaited_once()


def test_completion_renders_and_saves_missing_preview_before_publishing(monkeypatch):
    row = {'id': 'edit', 'status': 'processing', 'name': 'Lakehouse', 'example_edit_prompt': 'Move the boat',
           'ldr_url': 'https://storage.example/storage/v1/object/public/generations/generations/edit/model.ldr'}
    storage = make_storage(row)
    storage.bucket_name = 'generations'
    download = storage.client.storage.from_.return_value.download
    download.return_value = b'edited geometry'
    render = Mock(return_value=b'rendered png')
    monkeypatch.setattr(storage_module, 'render_generation_preview', render)
    storage._upload_file_to_storage = AsyncMock(return_value='edit.png')

    asyncio.run(storage.update_status('edit', 'completed'))

    download.assert_called_once_with('generations/edit/model.ldr')
    render.assert_called_once_with(b'edited geometry')
    assert storage._upload_file_to_storage.await_args.args[0] == b'rendered png'
    preview, status = storage.client.writes
    assert preview == ({'preview_image_url': 'edit.png'}, [
        ('eq', 'id', 'edit'), ('is', 'preview_image_url', 'null'),
        ('is', 'deleted_at', 'null'), ('neq', 'status', 'cancelled'),
    ])
    assert status[0]['status'] == 'completed'


@pytest.mark.parametrize('changes', [
    {'preview_image_url': 'already-saved.png'},
    {'deleted_at': '2026-11-19'},
    {'status': 'cancelled'},
    {'ldr_url': 'https://outside.example/model.ldr'},
    {'ldr_url': 'https://db.example/local-storage/generations/generations/other/model.ldr'},
])
def test_automatic_preview_skips_existing_previews_and_unrelated_artifacts(changes):
    storage = make_storage({})
    row = {'id': 'edit', 'ldr_url': 'https://db.example/local-storage/generations/generations/edit/model.ldr',
           **changes}
    asyncio.run(storage.ensure_generation_preview(row))
    storage.client.storage.from_.assert_not_called()


@pytest.mark.parametrize('row', [None, {'name': 'My Custom Name', 'example_edit_prompt': 'Make it blue'}, {'name': None, 'status': 'cancelled'}])
def test_existing_names_and_cancelled_builds_are_never_renamed(monkeypatch, row):
    storage = make_storage(row)
    generate = AsyncMock()
    monkeypatch.setattr(storage_module, 'generate_title_details', generate)
    asyncio.run(storage.ensure_generation_name('g'))
    generate.assert_not_awaited()
    assert storage.client.writes == []


def test_naming_storage_failure_does_not_block_completion(monkeypatch):
    storage = make_storage({'id': 'g', 'name': None})
    monkeypatch.setattr(storage_module, 'generate_title_details', AsyncMock(side_effect=RuntimeError()))
    asyncio.run(storage.update_status('g', 'completed'))
    assert storage.client.writes[0][0]['status'] == 'completed'


def test_derived_generation_inherits_saved_name():
    storage = make_storage({'id': 'source', 'generation_id': 'root', 'name': 'My Custom Name', 'user_id': 'user', 'user_type': 'authenticated'})
    asyncio.run(storage.create_generation('user', 'authenticated', 'Resize model', 40, edit_generation_id='source'))
    assert storage.client.writes[0][0]['name'] == 'My Custom Name'
    assert storage.client.writes[0][0]['generation_id'] == 'root'
    assert 'source_generation_id' not in storage.client.writes[0][0]


@pytest.mark.parametrize('auth,row,status', [
    ({'authenticated': False, 'is_anonymous': True}, {'user_id': 'owner', 'user_type': 'authenticated'}, 401),
    ({'authenticated': True, 'user_id': 'other'}, {'user_id': 'owner', 'user_type': 'authenticated', 'is_community': True}, 403),
    ({'authenticated': True, 'user_id': 'owner'}, {'user_id': 'owner', 'user_type': 'anonymous'}, 403),
])
def test_rename_rejects_visitors_and_nonowners_even_for_community_models(monkeypatch, auth, row, status):
    storage = make_storage(row)
    monkeypatch.setattr(rename, 'generation_storage', storage)
    monkeypatch.setattr(rename, 'handle_auth_and_tracking', lambda **_: {'user_email': 'test'})
    with pytest.raises(HTTPException) as error:
        asyncio.run(rename.update_generation_name(rename.UpdateGenerationNameRequest(generation_id='g', name='New Name'), auth))
    assert error.value.status_code == status
    assert storage.client.writes == []


def test_owner_rename_persists_trimmed_name_with_owner_filters(monkeypatch):
    storage = make_storage({'id': 'g', 'user_id': 'owner', 'user_type': 'authenticated'})
    monkeypatch.setattr(rename, 'generation_storage', storage)
    monkeypatch.setattr(rename, 'handle_auth_and_tracking', lambda **_: {'user_email': 'test'})
    result = asyncio.run(rename.update_generation_name(rename.UpdateGenerationNameRequest(generation_id='g', name='  New Name  '), {'authenticated': True, 'user_id': 'owner'}))
    assert result.name == 'New Name'
    assert storage.client.writes == [({'name': 'New Name'}, [('eq', 'id', 'g'), ('eq', 'user_id', 'owner'), ('eq', 'user_type', 'authenticated')])]


def test_title_and_subject_specific_example_are_created_in_one_request(monkeypatch):
    request = AsyncMock(return_value='{"name":"Brick-built Fish", "example_edit_prompt":"Make the fins blue and add a longer tail"}')
    monkeypatch.setattr(titles, '_request_title', request)
    result = asyncio.run(titles.generate_title_details({'id': 'fish', 'prompt': 'image reference'}, None))
    assert result == {'name': 'Fish', 'example_edit_prompt': 'Make the fins blue and add a longer tail'}
    request.assert_awaited_once()


@pytest.mark.parametrize('response', ['not-json', '{"name":42,"example_edit_prompt":[]}', '{"name":"Fish","example_edit_prompt":"' + 'x' * 201 + '"}', '[]'])
def test_malformed_metadata_still_provides_a_bounded_subject_example(monkeypatch, response):
    monkeypatch.setattr(titles, '_request_title', AsyncMock(return_value=response))
    result = asyncio.run(titles.generate_title_details({'name': 'Fish', 'prompt': 'image reference'}, None))
    assert result['name'] == 'Fish'
    assert result['example_edit_prompt'] == 'Change the colors of the Fish and add more detail'


def test_existing_owner_name_is_preserved_when_saving_a_missing_example(monkeypatch):
    storage = make_storage({'id': 'g', 'name': 'My Fish', 'status': 'processing'})
    monkeypatch.setattr(storage_module, 'generate_title_details', AsyncMock(return_value={
        'name': 'Fish', 'example_edit_prompt': 'Make the fins blue',
    }))
    asyncio.run(storage.ensure_generation_name('g'))
    assert storage.client.writes == [({'example_edit_prompt': 'Make the fins blue'}, [
        ('eq', 'id', 'g'), ('eq', 'name', 'My Fish'), ('is', 'example_edit_prompt', 'null'), ('neq', 'status', 'cancelled')])]


def test_derivative_inherits_example_but_not_source_usage():
    storage = make_storage({'id': 'source', 'generation_id': 'root', 'name': 'Fish', 'example_edit_prompt': 'Make the fins blue',
                            'user_id': 'user', 'user_type': 'authenticated', 'tokens_used': 5000, 'estimated_cost_usd': '.1'})
    asyncio.run(storage.create_generation('user', 'authenticated', 'Make it bigger', 40, edit_generation_id='source'))
    values = storage.client.writes[0][0]
    assert values['example_edit_prompt'] == 'Make the fins blue'
    assert 'tokens_used' not in values and 'estimated_cost_usd' not in values


def test_metadata_provider_usage_is_included_in_the_generation_total(monkeypatch):
    from src.utils.generation_budget import GenerationUsage, current_generation_usage
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'test')
    monkeypatch.setattr(titles, 'post_json', AsyncMock(return_value={
        'content': [{'type': 'text', 'text': '{"name":"Fish","example_edit_prompt":"Make the fins blue"}'}],
        'usage': {'input_tokens': 100, 'output_tokens': 30},
    }))
    ledger = GenerationUsage('g')
    token = current_generation_usage.set(ledger)
    try:
        result = asyncio.run(titles.generate_title_details({'id': 'g', 'prompt': 'a fish'}, None))
    finally:
        current_generation_usage.reset(token)
    assert result['example_edit_prompt'] == 'Make the fins blue'
    assert ledger.values()['tokens_used'] == 130


def test_fenced_json_is_parsed_and_malformed_json_cannot_become_a_title(monkeypatch):
    monkeypatch.setattr(titles, '_request_title', AsyncMock(return_value='```json\n{"name":"Fish","example_edit_prompt":"Make the fins blue"}\n```'))
    assert asyncio.run(titles.generate_title_details({'prompt': 'a fish'}, None)) == {'name': 'Fish', 'example_edit_prompt': 'Make the fins blue'}
    monkeypatch.setattr(titles, '_request_title', AsyncMock(return_value='{"name":"Fish"'))
    assert asyncio.run(titles.generate_title_details({'prompt': 'a fish'}, None))['name'] == 'Fish'


def test_titles_prefer_openai_when_anthropic_is_also_configured(monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'test-claude')
    monkeypatch.setenv('OPENAI_API_KEY', 'test-openai')
    monkeypatch.delenv('GENERATION_TITLE_MODEL', raising=False)
    post = AsyncMock(return_value={'output': []})
    monkeypatch.setattr(titles, 'post_json', post)
    asyncio.run(titles._request_title({'id': 'g', 'prompt': 'rocket'}, None))
    assert post.await_args.args[1] == titles.OPENAI_URL
    assert post.await_args.args[3]['model'] == 'gpt-5.6-sol'


def test_preview_reader_uses_the_saved_preview_instead_of_the_input_image():
    output = io.BytesIO()
    Image.new('RGB', (800, 800), 'red').save(output, 'PNG')
    bucket = SimpleNamespace(download=Mock(return_value=output.getvalue()))
    client = SimpleNamespace(from_=Mock(return_value=bucket))
    prefix = 'https://db.example/storage/v1/object/public/generations/generations/g/'
    row = {'id': 'g', 'preview_image_url': prefix + 'preview.png', 'processed_image_url': prefix + 'input.png'}
    image = asyncio.run(titles.read_generation_reference_image(row, client, prefer_preview=True))
    bucket.download.assert_called_once_with('generations/g/preview.png')
    assert image


def test_registry_title_completes_a_budgeted_vehicle_without_another_provider_call(monkeypatch):
    storage = make_storage({'id': 'g', 'status': 'processing'})
    generator = AsyncMock()
    monkeypatch.setattr(storage_module, 'generate_title_details', generator)
    asyncio.run(storage.update_status('g', 'completed', model_title='1967 Ford Mustang convertible'))
    generator.assert_not_awaited()
    assert storage.client.writes[0][0]['name'] == '1967 Ford Mustang convertible'
    assert storage.client.writes[1][0]['status'] == 'completed'
