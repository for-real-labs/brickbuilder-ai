import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from src.utils import inventory_routing as route
from src.utils import lego_sets
from src.utils.saved_parts_inventory import InventorySnapshot, SavedListReference

CASTLE = dict(name='Medieval Horse Knight Castle', set_num='31168-1', inventory=[['3001', 4, 2]], imported_at='today')
OWNER = dict(authenticated=True, user_id=str(uuid4()), aal='aal2')


@pytest.fixture
def storage(monkeypatch):
    monkeypatch.setattr(lego_sets, 'ldraw_part_ids', lambda: {'3001'})
    client = MagicMock()
    client.table.return_value.select.return_value.in_.return_value.execute.return_value.data = [CASTLE]
    client.rpc.return_value.execute.return_value.data = [
        CASTLE, {'name': 'Castle Set', 'set_num': '9376-1'}, {'name': 'Knight', 'set_num': '2856225-1'},
        {'name': 'Castle', 'set_num': '375-2'}, {'name': 'Castle', 'set_num': '6075-1'},
    ]
    return SimpleNamespace(client=client)


@pytest.mark.parametrize('prompt,quantity', [
    ('With LEGO set #31168, imagine I have 6 full sets of this', 6),
    ('I have 8 full sets of Medieval Horse Knight Castle, #I31168', 8),
    ('Use two copies of set 31168-1', 2),
    ('Build a fortress from my Medieval Horse Knight Castle set', 1),
    ('Use set 31168, under 500 pieces', 1),
    ('Use 3x LEGO set 31168', 3),
    ('Use LEGO set 31168 x 4', 4),
])
def test_prompt_inventory(storage, prompt, quantity):
    inventory, sources = asyncio.run(route.infer_inventory(storage, prompt, OWNER))
    assert inventory.parts[0].quantity == 2 * quantity
    fields = route.design_fields([], sources)
    assert fields['selected_design_mode'] == 'regular'
    assert fields['pip_design_mode'] == 'existing_parts'
    assert fields['selected_inventory_sources'] == []
    assert fields['pip_inventory_sources'][0]['set_num'] == '31168-1'
    assert fields['pip_inventory_sources'][0]['copies'] == quantity


@pytest.mark.parametrize('prompt', ['Build a 500 piece castle', 'Do not use set #31168', 'A LEGO Porsche 911',
                                    'Use set 31168 and set 12345', 'Castle inspired by set 31168'])
def test_regular_fallback(storage, prompt):
    assert asyncio.run(route.infer_inventory(storage, prompt, OWNER)) == (None, [])


def test_list_lookup_is_owner_scoped_and_combines_exact_quantities(storage, monkeypatch):
    key = uuid4()
    query = storage.client.table.return_value.select.return_value
    query.eq.return_value.limit.return_value.execute.return_value.data = [{'id': str(key), 'name': 'Blue bin'}]
    stock = route.PartsInventory(name='Blue bin', parts=[dict(part_id='3001', color_id=4, quantity=3)])
    load = AsyncMock(return_value=InventorySnapshot(stock, SavedListReference(id=key, revision=1)))
    monkeypatch.setattr(route, 'load_owned_parts_list', load)
    prompt = 'Use two copies of set 31168 and my saved parts list Blue bin'
    inventory, sources = asyncio.run(route.infer_inventory(storage, prompt, OWNER))
    assert inventory.parts[0].quantity == 7
    query.eq.assert_called_once_with('owner_id', OWNER['user_id'])
    load.assert_awaited_once_with(storage, key, OWNER)
    assert sources[1].list_id == key
    assert asyncio.run(route.infer_inventory(storage, 'use my parts list', OWNER))[0] == stock
    assert asyncio.run(route.infer_inventory(storage, 'use my parts list Red bin', OWNER)) == (None, [])
    query.eq.return_value.limit.return_value.execute.return_value.data *= 2
    assert asyncio.run(route.infer_inventory(storage, 'use my parts list Blue bin', OWNER)) == (None, [])


def test_anonymous_cannot_read_lists(storage):
    assert asyncio.run(route.infer_inventory(storage, 'Use my parts list', {})) == (None, [])
    storage.client.table.assert_not_called()


def test_combined_limit(storage):
    CASTLE_BIG = dict(CASTLE, inventory=[['3001', 4, 60000]])
    storage.client.table.return_value.select.return_value.in_.return_value.execute.return_value.data = [CASTLE_BIG]
    with pytest.raises(HTTPException, match='copies'):
        asyncio.run(route.infer_inventory(storage, 'use two copies of set 31168', OWNER))
