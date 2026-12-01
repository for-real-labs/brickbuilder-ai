from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.utils import order_inventory as module
from src.requests.partsInventory import router
from src.utils.auth import get_optional_identity


@pytest.fixture
def setup(monkeypatch):
    generation = {'id': 'model-1', 'name': 'Red car', 'user_id': 'owner', 'user_type': 'authenticated',
                  'parts_list_csv_url': 'https://example.com/changed.csv'}
    order = {'id': 42, 'generation_id': 'model-1', 'cancelled': False,
             'parts_list_csv_url': 'https://storage.example/storage/v1/object/public/generations/generations/model-1/parts_list_1.csv'}
    query = Mock()
    for method in ('select', 'eq', 'limit'):
        getattr(query, method).return_value = query
    download = Mock(return_value=b'LdrawId,LDrawColorId,Qty\n3001.dat,4,8\n')
    storage = SimpleNamespace(client=SimpleNamespace(table=Mock(return_value=query),
        storage=SimpleNamespace(from_=Mock(return_value=SimpleNamespace(download=download)))),
        get_generation=AsyncMock(return_value=generation))
    monkeypatch.setattr(module, 'generation_storage', storage)
    monkeypatch.setattr(module, 'execute_query', AsyncMock(return_value=SimpleNamespace(data=[order])))
    app = FastAPI(); app.include_router(router)
    identity = {'user_id': 'owner', 'authenticated': True}
    app.dependency_overrides[get_optional_identity] = lambda: identity
    return TestClient(app), order, generation, download, identity


def test_order_snapshot_is_used_instead_of_current_model(setup):
    client, _, _, download, _ = setup
    response = client.get('/parts-inventory/orders/42')
    assert response.status_code == 200
    assert response.json()['inventory'] == {'name': 'Red car (Order #42)', 'source': 'order',
        'parts': [{'part_id': '3001', 'color_id': 4, 'quantity': 8}]}
    download.assert_called_once_with('generations/model-1/parts_list_1.csv')


def test_another_accounts_order_is_never_downloaded(setup):
    client, _, _, download, identity = setup
    identity['user_id'] = 'other'
    assert client.get('/parts-inventory/orders/42').status_code == 404
    download.assert_not_called()


@pytest.mark.parametrize('url', ['', 'https://evil.example/parts.csv',
    'https://storage.example/storage/v1/object/public/generations/generations/other/parts.csv',
    'https://storage.example/storage/v1/object/public/generations/generations/model-1/%2e%2e/parts.csv'])
def test_missing_or_unsafe_snapshot_cannot_fall_back_to_latest_model(setup, url):
    client, order, _, download, _ = setup
    order['parts_list_csv_url'] = url
    assert client.get('/parts-inventory/orders/42').status_code == 422
    download.assert_not_called()


def test_cancelled_order_is_not_available(setup):
    client, order, _, download, _ = setup
    order['cancelled'] = True
    assert client.get('/parts-inventory/orders/42').status_code == 409
    download.assert_not_called()


def test_bad_snapshot_fails_without_partial_inventory(setup):
    client, _, _, download, _ = setup
    download.return_value = b'LdrawId,LDrawColorId,Qty\n3001,4,-1\n'
    assert client.get('/parts-inventory/orders/42').status_code == 422
    download.side_effect = OSError('unavailable')
    assert client.get('/parts-inventory/orders/42').status_code == 503


def test_guest_order_requires_its_original_browser_identity(setup):
    client, _, generation, _, identity = setup
    generation.update(user_type='anonymous', user_id='guest-proof')
    identity.update(authenticated=False, user_id='guest-proof')
    assert client.get('/parts-inventory/orders/42').status_code == 200
    identity['user_id'] = 'other-guest'
    assert client.get('/parts-inventory/orders/42').status_code == 404


def test_combined_snapshot_uses_buyer_identity_and_counts_paid_quantities(monkeypatch):
    import asyncio
    identity = {'authenticated': True, 'user_id': 'buyer', 'user_email': 'Foo@example.com'}
    rows = [
        {'id': 1, 'generation_id': 'g', 'buyer': 'buyer', 'units': '2', 'parts_list_csv_url': '/g/order_parts_checksum.csv'},
        {'id': 2, 'generation_id': 'g', 'buyer': None, 'email': 'foo@EXAMPLE.com', 'units': '3', 'parts_list_csv_url': '/g/parts_list.csv'},
        {'id': 3, 'buyer': 'other', 'email': 'Foo@example.com'},
        {'id': 4, 'buyer': 'buyer', 'cancelled': True},
    ]
    query = Mock()
    for method in ('select', 'order', 'eq', 'range', 'is_', 'ilike'):
        getattr(query, method).return_value = query
    monkeypatch.setattr(module, 'generation_storage', SimpleNamespace(client=SimpleNamespace(table=lambda _: query)))
    monkeypatch.setattr('src.utils.buyer_orders.execute_query', AsyncMock(side_effect=[
        SimpleNamespace(data=[rows[0], rows[3]]), SimpleNamespace(data=[rows[1], rows[2]])]))
    read = AsyncMock(return_value=b'LdrawId,LDrawColorId,Qty\n3001.dat,4,2\nTotal qty,Total Weight,\n2,0.1,')
    monkeypatch.setattr(module, '_order_csv', read)
    assert asyncio.run(module.purchased_parts(identity)) == {('3001', 4): 8}
    assert read.await_count == 2
    query.eq.assert_called_once_with('shipping_info->>buyer_account_id', 'buyer')
    query.is_.assert_called_once_with('shipping_info->>buyer_account_id', 'null')


def test_purchased_inventory_requires_an_authenticated_buyer():
    import asyncio
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        asyncio.run(module.purchased_parts({'authenticated': False, 'user_id': 'guest'}))
    assert exc.value.status_code == 401


@pytest.mark.parametrize('selection, expected', [([2], 3), ([], 0), ([1, 1, 2], 5)])
def test_selected_orders_only_contribute_once(monkeypatch, selection, expected):
    import asyncio
    async def orders(identity):
        for number in (1, 2):
            yield {'id': number, 'generation_id': 'g', 'generations': {'name': 'Car'},
                   'units': number + 1, 'parts_list_csv_url': '/g/parts.csv'}
    monkeypatch.setattr(module, '_buyer_orders', orders)
    monkeypatch.setattr(module, '_order_csv', AsyncMock(return_value=b'LdrawId,LDrawColorId,Qty\n3001,4,1'))
    counts, choices = asyncio.run(module.purchased_inventory({}, selection))
    assert counts['3001', 4] == expected
    assert choices == [{'id': 2, 'name': 'Car'}, {'id': 1, 'name': 'Car'}]
    with pytest.raises(module.HTTPException) as error:
        asyncio.run(module.purchased_inventory({}, [99]))
    assert error.value.status_code == 409
