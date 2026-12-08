import asyncio
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock
import httpx

import pytest
from fastapi import HTTPException

from src.requests import estimatePrice, getPrice
from src.utils.parts_catalog import PartsCatalog
from test_parts_catalog import CATALOG, PLACEMENT


@pytest.fixture(autouse=True)
def hosted_pricing_by_default(monkeypatch):
    monkeypatch.setattr(getPrice.auth, 'LOCAL_DB_ENABLED', False)


def test_local_quote_sends_only_inventory_and_uses_hosted_pricing(monkeypatch):
    monkeypatch.setattr(getPrice.auth, 'LOCAL_DB_ENABLED', True)
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(
        get_generation=AsyncMock(return_value={'status': 'completed', 'ldr_url': 'local', 'endpoint': 'pipModelCall'}),
        download_file_from_storage=AsyncMock(return_value=PLACEMENT.encode())))
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    calls = []

    async def post(url, *, json):
        calls.append((url, json))
        result = await getPrice.local_order_quote(getPrice.LocalOrderQuoteRequest.model_validate(json))
        return httpx.Response(200, request=httpx.Request('POST', url), json=result.model_dump())

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None

    monkeypatch.setattr(Client, 'post', staticmethod(post), raising=False)
    monkeypatch.setattr(getPrice.httpx, 'AsyncClient', Client)
    quote = asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='local-id', quantity=2), {}))
    assert calls == [(getPrice.HOSTED_QUOTE_URL, {'generation_id': 'local-id', 'quantity': 2,
                      'shipping_country': 'US', 'parts': [{'part_id': '3001', 'color': 4, 'quantity': 1}]})]
    assert quote.total_parts == 2 and quote.order_pricing is not None


def test_ldr_estimate_uses_color_price_without_brickowl_key(monkeypatch):
    monkeypatch.delenv('BRICKOWL_API_KEY', raising=False)
    monkeypatch.setattr(estimatePrice, 'map_ldraw_to_lego_color', lambda color: 21)
    monkeypatch.setattr('src.utils.supplier_catalog.get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    result = asyncio.run(estimatePrice.estimate_price(estimatePrice.EstimatePriceRequest(
        ldr_content=PLACEMENT + '\n' + PLACEMENT.replace('1 4 ', '1 36 ', 1), user_email='test@example.com'), {}))
    assert result.total_price == '0.37' and result.currency == 'USD' and result.parts_count == 2
    assert result.unmapped_parts == 0 and result.cart_id is None
    assert {part.ldraw_color_id for part in result.parts_list} == {4, 36}


@pytest.mark.parametrize('missing', [('3001', 0), ('9999', 4)])
def test_pricing_never_substitutes_a_default_price_or_returns_a_partial_total(monkeypatch, missing):
    monkeypatch.setattr('src.utils.supplier_catalog.get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value={
        'endpoint': 'novaToBricks', 'parts_list_csv_url': 'https://example.com/parts.csv'})))
    monkeypatch.setattr(getPrice, 'fetch_csv_content', AsyncMock(return_value=
        f'LdrawId,LDrawColorId,Qty\n3001.dat,4,1\n{missing[0]}.dat,{missing[1]},2\n'))
    with pytest.raises(HTTPException) as error:
        asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='g'), {}))
    assert error.value.status_code == 422
    model = PLACEMENT + '\n' + PLACEMENT.replace('3001.dat', missing[0] + '.dat').replace('1 4 ', f'1 {missing[1]} ', 1)
    with pytest.raises(HTTPException) as error:
        asyncio.run(estimatePrice.estimate_price(estimatePrice.EstimatePriceRequest(
            ldr_content=model, user_email='test@example.com'), {}))
    assert error.value.status_code == 422


def test_catalog_unavailability_never_reverts_to_estimated_ten_cent_prices(monkeypatch):
    def unavailable(): raise FileNotFoundError()
    monkeypatch.setattr('src.utils.supplier_catalog.get_supplier_catalog', unavailable)
    with pytest.raises(HTTPException) as error:
        asyncio.run(estimatePrice.estimate_price(estimatePrice.EstimatePriceRequest(
            ldr_content=PLACEMENT, user_email='test@example.com'), {}))
    assert error.value.status_code == 503


def test_saved_bom_quote_includes_verified_member_pricing_for_destination(monkeypatch):
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value={
        'endpoint': 'novaToBricks', 'parts_list_csv_url': 'https://example.com/parts.csv'})))
    monkeypatch.setattr(getPrice, 'fetch_csv_content', AsyncMock(return_value='LdrawId,LDrawColorId,Qty\n3001.dat,4,1\n'))
    eligible = AsyncMock(return_value=20)
    monkeypatch.setattr(getPrice, 'get_member_discount_percent', eligible)
    identity = {'authenticated': True, 'user_id': 'verified-owner'}
    result = asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='g', shipping_country='gb'), identity))
    eligible.assert_awaited_once_with(identity)
    assert result.order_pricing.shipping_country == 'GB'
    assert result.order_pricing.member_discount_percent == 20
    assert result.order_pricing.parts_cents == round(result.total_price * 100)


@pytest.mark.parametrize('quantity', [1, 3, 99])
def test_quantity_scales_parts_cost_and_weight_before_shipping(monkeypatch, quantity):
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value={
        'endpoint': 'novaToBricks', 'parts_list_csv_url': 'https://example.com/parts.csv'})))
    monkeypatch.setattr(getPrice, 'fetch_csv_content', AsyncMock(return_value='LdrawId,LDrawColorId,Qty\n3001.dat,36,2\n'))
    monkeypatch.setattr(getPrice, 'get_member_discount_percent', AsyncMock(return_value=20))
    single = asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='g'), {}))
    result = asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='g', quantity=quantity), {}))
    assert result.total_parts == 2 * quantity
    assert result.parts_breakdown[0].quantity == 2 * quantity
    assert result.total_price == pytest.approx(single.total_price * quantity)
    assert result.total_weight == pytest.approx(single.total_weight * quantity)
    assert result.order_pricing == getPrice.price_order(result.total_price, result.total_weight, member_discount_percent=20)


@pytest.mark.parametrize('all_owned', [False, True])
def test_missing_part_quote_accounts_for_quantity_color_and_owned_counts(monkeypatch, all_owned):
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value={
        'endpoint': 'pipModelCall', 'parts_list_csv_url': 'snapshot'})))
    monkeypatch.setattr(getPrice, 'fetch_csv_content', AsyncMock(return_value=
        'LdrawId,LDrawColorId,Qty\n3001.dat,4,2\n3001.dat,36,1\n'))
    monkeypatch.setattr(getPrice, 'purchased_inventory', AsyncMock(return_value=(Counter({
        ('3001', 4): 10, ('3001', 36): 2 if all_owned else 1}), [{'id': 1}])))
    monkeypatch.setattr(getPrice, 'get_member_discount_percent', AsyncMock(return_value=20))
    request = getPrice.GetPriceRequest(generation_id='model', quantity=2, shipping_country='GB', compare_owned=True)
    full = asyncio.run(getPrice.get_price(request, {}))
    partial = asyncio.run(getPrice.get_price(request.model_copy(update={'missing_only': True}), {}))
    assert full.total_parts == 6
    assert full.missing_parts == partial.missing_parts
    assert partial.total_parts == (0 if all_owned else 1)
    assert partial.missing_parts.owned_count + partial.total_parts == 6
    if all_owned:
        assert partial.missing_parts.total_cents == 0 and partial.parts_breakdown == []
    else:
        assert [(p.part_id, p.color_id, p.quantity) for p in partial.parts_breakdown] == [('3001.dat', 36, 1)]
        assert partial.order_pricing == getPrice.price_order(partial.total_price, partial.total_weight, 'GB', member_discount_percent=20)


@pytest.mark.parametrize('validation_source', [None, 'original'])
def test_draft_quote_uses_selected_geometry_even_with_an_older_csv(monkeypatch, validation_source):
    from src.utils.pip_drafts import DRAFT_ERROR
    draft = {'id': 'draft', 'status': 'failed', 'model_used_3d': 'pip-agent', 'error_message': DRAFT_ERROR,
             'validation_source_id': validation_source, 'parts_list_csv_url': 'stale'}
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value=draft)))
    monkeypatch.setattr(getPrice, 'read_draft_model', AsyncMock(return_value=PLACEMENT))
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    request = getPrice.GetPriceRequest(generation_id='draft', quantity=2)
    quote = asyncio.run(getPrice.get_price(request, {}))
    assert [(p.part_id, p.color_id, p.quantity) for p in quote.parts_breakdown] == [('3001.dat', 4, 2)]
    assert quote.order_pricing is not None

    getPrice.read_draft_model.return_value = None
    with pytest.raises(HTTPException) as error:
        asyncio.run(getPrice.get_price(request, {}))
    assert error.value.status_code == 409


def test_private_agent_draft_can_only_be_priced_by_its_owner(monkeypatch):
    draft = {'id': 'draft', 'status': 'failed', 'endpoint': 'novaToBricks',
             'user_type': 'authenticated', 'user_id': 'owner',
             'error_message': 'Instruction verification failed. Download the unverified draft and its failed checks.'}
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value=draft)))
    monkeypatch.setattr(getPrice, 'read_draft_model', AsyncMock(return_value=PLACEMENT))
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: PartsCatalog.from_csv(CATALOG))
    monkeypatch.setattr(getPrice, 'get_member_discount_percent', AsyncMock(return_value=0))
    request = getPrice.GetPriceRequest(generation_id='draft')
    with pytest.raises(HTTPException) as error:
        asyncio.run(getPrice.get_price(request, {}))
    assert error.value.status_code == 404
    getPrice.read_draft_model.assert_not_awaited()
    assert asyncio.run(getPrice.get_price(request, {'authenticated': True, 'user_id': 'owner'})).total_parts == 1
