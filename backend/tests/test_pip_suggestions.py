import asyncio
import base64
import io
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from src.requests import buildBuddy
from src.utils import pip_suggestions as ideas


def trio(n=1, category=None, part='-'):
    return ''.join(f'{category or kind} | {kind} {n} | Build a little {kind} with a blue accent. | {part}\n'
                   for kind in ideas.CATEGORIES)


def pages(request, *chunks):
    async def stream():
        for chunk in chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk

    async def collect():
        return [json.loads(page) async for page in ideas.idea_pages(request, stream())]
    return asyncio.run(collect())


def test_stream_preserves_valid_unique_ideas_in_order():
    request = ideas.SuggestionRequest(parts_inventory={'name': 'Bin', 'parts': [
        {'part_id': '3001', 'color_id': 4, 'quantity': 8}]})
    text = trio(1) + trio(2) + trio(3) + trio(4)
    text = text.replace(' | -', ' | 3001')
    result = pages(request, 'unstructured output\n', text[:4], text[4:57], text[57:])
    assert len(result) == 3
    assert [idea['category'] for idea in result[0]] == list(ideas.CATEGORIES)
    assert result[2][-1]['title'] == 'animal 3'
    assert pages(request, trio(part='3001'), httpx.ReadTimeout('private error')) == result[:1]
    assert pages(request, trio(part='3001'), trio(part='3001')) == result[:1]
    partial = pages(ideas.SuggestionRequest(recent=['BUILDING 1']), trio())
    assert [i['category'] for i in partial[0]] == ['vehicle', 'animal']
    interrupted = pages(request, trio(part='3001'), trio(2, part='3001').splitlines(True)[0], httpx.ReadTimeout('private'))
    assert interrupted == [result[0], result[1][:1]]


def test_subject_and_reference_stay_attached_and_instructions_are_separate():
    buf = io.BytesIO()
    Image.new('RGB', (16, 16), 'red').save(buf, 'PNG')
    photo = {'image_base64': base64.b64encode(buf.getvalue()).decode()}
    request = ideas.SuggestionRequest(prompt='My red bus', reference_images=[photo, photo])
    payload = asyncio.run(ideas.suggestion_payload(request))
    system, user = payload['input']
    assert payload['store'] is False and payload['reasoning']['effort'] == 'low'
    assert 'My red bus' not in system['content'] and 'Preserve' in system['content']
    assert json.loads(user['content'][0]['text'])['subject'] == 'My red bus'
    assert len(user['content']) == 3
    assert all(item['image_url'].startswith('data:image/jpeg;base64,') for item in user['content'][1:])
    assert {idea['category'] for idea in pages(request, trio(category='Faithful / Coast'))[0]} == {'variation'}
    assert len(pages(request, trio(category='variation'))) == 1
    assert ideas.SuggestionRequest(reference_images=[photo]).has_subject


def test_inventory_uses_real_stock_and_allows_smaller_designs(monkeypatch):
    request = ideas.SuggestionRequest(parts_inventory={'name': 'Private label', 'parts': [
        {'part_id': '3001', 'color_id': 4, 'quantity': 5}]})
    monkeypatch.setattr(ideas, 'stock_rows', lambda inventory: ['3001 Red x5 Brick 2 x 4'])
    payload = asyncio.run(ideas.suggestion_payload(request))
    assert 'Private label' not in json.dumps(payload)
    assert '3001 Red x5' in json.dumps(payload)
    assert 'No minimum' in ideas.instructions(request)
    assert not pages(request, trio(part='3001, 9999'))
    assert len(pages(request, trio(part='3001'))) == 1


def test_stock_rows_are_bounded_and_prefer_repeated_shapes(monkeypatch):
    class Library:
        def description(self, part):
            return 'Brick'

        def colors(self):
            return {}

    monkeypatch.setattr(ideas, 'LDrawLibrary', Library)
    inventory = ideas.PartsInventory(name='Bin', parts=[
        {'part_id': str(i), 'color_id': 4, 'quantity': i} for i in range(1, 161)])
    rows = ideas.stock_rows(inventory)
    assert len(rows) == 150
    assert rows[0] == '160 4 x160 Brick'


@pytest.mark.parametrize('data', [{'prompt': 'a' * 2001}, {'recent': ['foo'] * 19}, {'recent': [' ']},
                                  {'image_base64': '@'}, {'parts_inventory': {'name': 'Bag', 'parts': []}}])
def test_rejects_invalid_inputs(data):
    with pytest.raises(ValidationError):
        ideas.SuggestionRequest(**data)


def test_limits_requests_before_calling_the_model(monkeypatch):
    generate = AsyncMock()
    monkeypatch.setattr(buildBuddy, 'generate_set', generate)

    def refuse(request, identity):
        assert identity == {'user_id': 'test'}
        raise HTTPException(429)

    monkeypatch.setattr(buildBuddy, 'limit_buddy_requests', refuse)
    with pytest.raises(HTTPException) as error:
        asyncio.run(buildBuddy.build_suggestions(ideas.SuggestionRequest(), None, {'user_id': 'test'}))
    assert error.value.status_code == 429
    generate.assert_not_awaited()


def test_never_forwards_reasoning_or_failed_partial_output(monkeypatch):
    original = httpx.AsyncClient

    def handler(request):
        events = [{'type': 'response.reasoning_summary_text.delta', 'delta': 'private'},
                  {'type': 'response.output_text.delta', 'delta': 'visible'}, {'type': 'response.completed'}]
        return httpx.Response(200, text=''.join('data: ' + json.dumps(event) + '\n\n' for event in events))

    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kwargs: original(transport=httpx.MockTransport(handler)))

    async def collect():
        return [chunk async for chunk in ideas.text_deltas({}, 'test-key')]
    assert asyncio.run(collect()) == ['visible', '\n']


def test_existing_parts_always_mix_categories_including_with_a_building_prompt():
    request = ideas.SuggestionRequest(prompt='A cottage', parts_inventory={'name': 'Test 4', 'parts': [
        {'part_id': '3001', 'color_id': 4, 'quantity': 5}]})
    assert not request.has_subject
    assert 'only inspiration' in ideas.instructions(request)
    lines = [trio(i, part='3001').splitlines(keepends=True) for i in range(3)]
    partial = pages(request, *[row[0] for row in lines] * 2)
    assert [idea['category'] for page in partial for idea in page] == ['building'] * 3
    assert not pages(request, trio(category='variation', part='3001'))
    result = pages(request, *[row[i] for i in range(3) for row in lines])
    assert [[idea['category'] for idea in page] for page in result] == [list(ideas.CATEGORIES)] * 3


def test_regular_pip_only_offers_three_variations():
    request = ideas.SuggestionRequest(prompt='A red London bus')
    assert 'only 3 lines' in ideas.instructions(request)
    assert len(pages(request, trio(1, 'variation'), trio(2, 'variation'))) == 1
