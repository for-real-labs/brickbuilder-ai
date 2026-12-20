import asyncio
import base64
import json
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from pip_agent.ldraw import default_library_dir
from src.utils import pip_idea_preview as previews, pip_idea_sets as sets
from src.utils.parts_inventory import PartsInventory

STOCK = {'name': 'Small bin', 'parts': [{'part_id': '3001', 'color_id': 4, 'quantity': 1}]}


def request(**changes):
    return sets.IdeaSetRequest.model_validate({'credits': 5, 'request_id': uuid4(), **changes})


@pytest.mark.parametrize('changes', [{'credits': 10}, {'parts_inventory': STOCK}, {'request_id': None}, {'credits': 0}])
def test_price_cannot_be_changed_by_the_client(changes):
    with pytest.raises(ValidationError):
        request(**changes)


def test_limit_stock_and_never_pass_through_raw_geometry():
    kit = Mock()
    inventory = PartsInventory(**STOCK)
    previews._stock_model(kit, inventory, ['0 0 0 0 0', '1 ../../raw.dat', '1 0 0 0 90', '1 4 0 0 0', '1 0 0 9999 0'])
    kit.place.assert_called_once_with('3001', 4, 0, 0, 0, rot=90)


def test_mirror_and_paint_rules_are_bounded():
    kit = Mock()
    previews._block_model(kit, ['4 -2 0 0 4 1 1', 'M 0 1 0 0 1 1 1', '3 0 0 0 999 999 999'])
    assert kit.fill.call_count == 2
    assert {call.args[2]: call.args[0] for call in kit.fill.call_args_list} == {
        4: {(-1, 0), (0, 0)}, 0: {(-2, 0), (1, 0)}}


@pytest.mark.skipif(not (default_library_dir()/'parts/3001.dat').exists(), reason='Needs real LDraw library')
@pytest.mark.parametrize('inventory,rows', [(None, '4 -2 0 0 4 2 1\nW 2 1 0'), (STOCK, '1 0 0 0 0\n1 0 0 3 0')])
def test_preview_contains_real_brick_model_and_matching_render(inventory, rows):
    result = previews.render(rows, PartsInventory(**inventory) if inventory else None)
    assert base64.b64decode(result['png']).startswith(b'\x89PNG')
    assert result['ldr'].count('3001.dat') == 1
    assert result['ldr'].count('.dat') == (1 if inventory else 3)


@pytest.mark.skipif(not (default_library_dir()/'parts/3001.dat').exists(), reason='Needs real LDraw library')
def test_interrupted_stream_keeps_a_real_render_and_model_with_warning(monkeypatch):
    async def interrupted(*args):
        yield '4 -2 0 0 4 2 1\n'
        raise TimeoutError()
    monkeypatch.setenv('OPENAI_API_KEY', 'test')
    monkeypatch.setattr(previews, 'text_deltas', interrupted)
    with pytest.raises(previews.PreviewUnavailable) as failure:
        asyncio.run(previews.idea_preview(previews.IdeaPreviewRequest(prompt='Build a red bus')))
    assert '3001.dat' in failure.value.model
    assert base64.b64decode(failure.value.png).startswith(b'\x89PNG')


@pytest.mark.skipif(not (default_library_dir()/'parts/3001.dat').exists(), reason='Needs real LDraw library')
def test_placement_limit_keeps_a_still_and_renderer_failure_keeps_the_model(monkeypatch):
    monkeypatch.setattr(previews, '_MAX_PARTS', 1)
    with pytest.raises(previews.PreviewUnavailable) as failure:
        previews.render('4 -2 0 0 4 2 1\n4 -2 0 1 4 2 1', None)
    assert failure.value.model.count('3001.dat') == 1
    assert base64.b64decode(failure.value.png).startswith(b'\x89PNG')
    monkeypatch.setattr(previews, '_render_png', Mock(side_effect=OSError('private')))
    with pytest.raises(previews.PreviewUnavailable) as failure:
        previews.render('4 -2 0 0 4 2 1', None)
    assert '3001.dat' in failure.value.model and failure.value.png is None
    assert 'private' not in failure.value.reason


def test_repeat_paid_request_replays_and_unfinished_work_never_debits(monkeypatch):
    actor = str(uuid4())
    req = request()
    rpc = AsyncMock(return_value=[{'title': 'Previous'}])
    generate = AsyncMock(return_value=[{'title': 'New'}]*3)
    monkeypatch.setattr(sets.billing, 'rpc', rpc)
    monkeypatch.setattr(sets, 'generate_set', generate)
    connection = Mock(is_disconnected=AsyncMock(return_value=False))
    assert asyncio.run(sets.paid_set(req, actor, connection)) == [{'title': 'Previous'}]
    generate.assert_not_awaited()
    rpc.return_value = []
    connection.is_disconnected.return_value = True
    with pytest.raises(HTTPException) as exc:
        asyncio.run(sets.paid_set(req, actor, connection))
    assert exc.value.status_code == 499
    assert all(call.kwargs['p_ideas'] is None for call in rpc.await_args_list)
    connection.is_disconnected.return_value = False
    asyncio.run(sets.paid_set(req, actor, connection))
    assert rpc.await_args.kwargs == dict(p_user=actor, p_live=sets.billing.live_mode(),
        p_count=3, p_id=str(req.request_id), p_ideas=generate.return_value)


def mock_ideas(monkeypatch, count=3):
    async def pages():
        yield json.dumps([{'title': f'Brick {i}', 'prompt': f'Build a brick no. {i}'} for i in range(count)])
    monkeypatch.setattr(sets, 'suggestions', AsyncMock(side_effect=lambda _: pages()))
    report = AsyncMock()
    monkeypatch.setattr(sets.owner_alerts, 'report', report)
    return report


def test_missing_ideas_are_reported_and_full_sets_do_not_alert(monkeypatch):
    report = mock_ideas(monkeypatch)
    monkeypatch.setattr(sets, 'idea_preview', AsyncMock(return_value={'ldr': 'model', 'png': 'image'}))
    results = asyncio.run(sets.generate_set(request(credits=10, parts_inventory=STOCK)))
    assert len(results) == 3
    assert '6 missing ideas' in report.await_args.args[1]
    results = asyncio.run(sets.generate_set(request()))
    assert [i['prompt'][-1] for i in results] == ['0', '1', '2']
    report.assert_awaited_once()


def test_partial_render_charges_once_and_reports_prompts_and_outputs(monkeypatch):
    report = mock_ideas(monkeypatch)
    req = request(prompt='My tower api_key=secret', accept_partial=True)
    preview = AsyncMock(side_effect=[{'ldr': 'first', 'png': 'png1'},
                                    previews.PreviewUnavailable('Render failed', 'second'),
                                    previews.PreviewUnavailable('Sketch failed'),
                                    {'ldr': 'third', 'png': 'png3'}])
    monkeypatch.setattr(sets, 'idea_preview', preview)
    async def bill(name, **kwargs):
        return kwargs['p_ideas'] or []
    rpc = AsyncMock(side_effect=bill)
    monkeypatch.setattr(sets.billing, 'rpc', rpc)
    result = asyncio.run(sets.paid_set(req, 'owner', Mock(is_disconnected=AsyncMock(return_value=False))))
    assert [i['ldr'] for i in result] == ['first', 'second', 'third']
    assert [i.get('preview_failed') for i in result] == [None, True, None]
    assert rpc.await_count == 2 and rpc.await_args.kwargs['p_count'] == 3
    assert rpc.await_args.kwargs['p_ideas'] == result
    report.assert_awaited_once()
    subject, detail, incident = report.await_args.args
    assert subject == sets.owner_alerts.PIP_PREVIEW_FAILURE and str(req.request_id) in incident
    assert '2 of 3' in detail and 'My tower' in detail and 'secret' not in detail
    assert 'Build a brick no. 1' in detail and 'Render failed' in detail
    files = {a['filename']: a['content'] for a in report.await_args.kwargs['attachments']}
    assert files['preview-1.png'] == 'png1' and files['preview-3.png'] == 'png3'
    assert base64.b64decode(files['preview-2.ldr']) == b'second'


@pytest.mark.parametrize('mode', ['provider', 'legacy'])
def test_zero_success_or_incompatible_old_client_never_debits(monkeypatch, mode):
    report = mock_ideas(monkeypatch, 1)
    if mode == 'provider':
        monkeypatch.setattr(sets, 'suggestions', AsyncMock(side_effect=RuntimeError('private detail')))
    preview = AsyncMock(return_value={'ldr': 'ok', 'png': 'ok'} if mode == 'legacy' else {})
    monkeypatch.setattr(sets, 'idea_preview', preview)
    rpc = AsyncMock(return_value=[])
    monkeypatch.setattr(sets.billing, 'rpc', rpc)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(sets.paid_set(request(accept_partial=mode != 'legacy'), 'owner', Mock()))
    assert exc.value.status_code == (409 if mode == 'legacy' else 503)
    rpc.assert_awaited_once()
    assert rpc.await_args.kwargs['p_ideas'] is None
    report.assert_awaited_once()
    assert 'private detail' not in report.await_args.args[1]


def test_every_render_fails_but_all_prompts_are_returned_free(monkeypatch):
    from src.requests import buildBuddy
    report = mock_ideas(monkeypatch)
    monkeypatch.setattr(sets, 'idea_preview', AsyncMock(return_value={}))
    monkeypatch.setattr(buildBuddy, 'limit_buddy_requests', Mock())
    monkeypatch.setattr(sets.billing, 'local_unmetered', lambda: False)
    rpc = AsyncMock(return_value=[])
    monkeypatch.setattr(sets.billing, 'rpc', rpc)
    response = asyncio.run(buildBuddy.build_suggestions(request(accept_partial=True), Mock(),
                           {'user_id': str(uuid4()), 'authenticated': True}))
    data = json.loads(response.body)
    assert response.status_code == 200 and data['credits'] == 0
    assert len(data['ideas']) == 3 and all(i['preview_failed'] for i in data['ideas'])
    assert all('png' not in i and 'ldr' not in i for i in data['ideas'])
    rpc.assert_awaited_once()
    assert rpc.await_args.kwargs['p_ideas'] is None
    report.assert_awaited_once()
    assert '0 of 3' in report.await_args.args[1]


def test_timeout_keeps_completed_work_even_if_alert_fails(monkeypatch):
    report = mock_ideas(monkeypatch)
    report.side_effect = RuntimeError()
    async def preview(spec):
        if spec.prompt.endswith('1'):
            await asyncio.Event().wait()
        return {'ldr': spec.prompt, 'png': 'image'}
    monkeypatch.setattr(sets, 'idea_preview', preview)
    monkeypatch.setattr(sets, '_SET_TIMEOUT', 0.05)
    results = asyncio.run(sets.generate_set(request()))
    assert [i['prompt'][-1] for i in results if not i.get('preview_failed')] == ['0', '2']
    assert results[1]['preview_failed'] and 'ldr' not in results[1]
    assert 'Timed out' in report.await_args.args[1]


def test_closes_visual_gaps_without_spending_extra_parts_or_splitting_groups():
    from pip_agent.kit import Build, IDENTITY, Placement

    build = Build([Placement('3005', 4, (x, 0, 0), IDENTITY) for x in (0, 20, 40, 100, 120)])
    shapes = Mock()
    shapes.get.return_value.boxes = [(-10, 0, -10, 10, 24, 10)]
    previews.close_gaps(build, shapes)
    assert [p.position[0] for p in build.placements] == [0, 20, 40, 60, 80]
    assert all(p.color == 4 and p.matrix == IDENTITY for p in build.placements)
