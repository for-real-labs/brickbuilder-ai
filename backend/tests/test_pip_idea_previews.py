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


def test_partial_set_is_not_sold_and_order_is_preserved(monkeypatch):
    async def pages():
        yield json.dumps([{'prompt': 'Build a brick no. '+str(i)} for i in range(3)])
    monkeypatch.setattr(sets, 'suggestions', AsyncMock(side_effect=lambda _: pages()))
    monkeypatch.setattr(sets, 'idea_preview', AsyncMock(return_value={'ldr': 'model', 'png': 'image'}))
    with pytest.raises(HTTPException):
        asyncio.run(sets.generate_set(request(credits=10, parts_inventory=STOCK)))
    results = asyncio.run(sets.generate_set(request()))
    assert [i['prompt'][-1] for i in results] == ['0', '1', '2']


def test_closes_visual_gaps_without_spending_extra_parts_or_splitting_groups():
    from pip_agent.kit import Build, IDENTITY, Placement

    build = Build([Placement('3005', 4, (x, 0, 0), IDENTITY) for x in (0, 20, 40, 100, 120)])
    shapes = Mock()
    shapes.get.return_value.boxes = [(-10, 0, -10, 10, 24, 10)]
    previews.close_gaps(build, shapes)
    assert [p.position[0] for p in build.placements] == [0, 20, 40, 60, 80]
    assert all(p.color == 4 and p.matrix == IDENTITY for p in build.placements)
