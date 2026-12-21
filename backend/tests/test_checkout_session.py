import asyncio
import json
from collections import Counter
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from src.requests import createCheckoutSession as checkout
from src.requests import getPrice as price_module
from src.utils.parts_catalog import PartsCatalog
from src.requests.getPrice import GetPriceResponse, PartPriceDetail
from src.utils.order_pricing import price_order


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv('STRIPE_SECRET_KEY', 'test-secret')
    monkeypatch.setenv('SITE_URL', 'https://example.com')
    monkeypatch.setenv('API_MODE', 'local')
    row = {'status': 'completed', 'user_type': 'authenticated', 'user_id': 'owner',
           'name': 'Test Frog', 'parts_list_csv_url': 'https://example.com/parts.csv'}
    storage = AsyncMock(return_value=row)
    monkeypatch.setattr(checkout, 'generation_storage', SimpleNamespace(get_generation=storage, client=Mock(),
        store_order_parts_snapshot=AsyncMock(return_value='https://example.com/snapshot.csv')))
    quote = GetPriceResponse(generation_id='g', total_price=50, total_parts=240,
                            total_weight=0.1, unique_part_types=1, parts_breakdown=[PartPriceDetail(part_id='3001.dat', color_id=4,
                                sku='red', quantity=240, unit_price=.2, total_price=48)], message='quote', order_pricing=price_order(50, .1))
    monkeypatch.setattr(checkout, 'get_price', AsyncMock(return_value=quote))
    create = Mock(return_value=SimpleNamespace(id='cs', url=None, client_secret='client-secret'))
    monkeypatch.setattr(checkout.stripe.checkout.Session, 'create', create)
    track = Mock()
    monkeypatch.setattr(checkout, 'track_api_call', track)
    monkeypatch.setattr(checkout, 'track_error', Mock())
    return storage, create, track


def run(**kwargs):
    return asyncio.run(checkout.create_checkout_session(checkout.CreateCheckoutSessionRequest(generationId='g', **kwargs),
        {'authenticated': True, 'user_id': 'owner'}))


def test_custom_checkout_uses_server_price_and_preserves_fulfillment(setup):
    _, create, _ = setup
    result = run(uiMode='custom', priceCents=1, brickowlCartId='cart')
    params = create.call_args.kwargs
    assert params['line_items'][0]['price_data']['unit_amount'] == 6250
    assert params['line_items'][0]['price_data']['product_data']['name'] == 'Test Frog'
    assert params['ui_mode'] == 'custom'
    assert params['payment_method_types'] == ['card']
    assert params['return_url'] == 'https://example.com/success?session_id={CHECKOUT_SESSION_ID}'
    assert 'success_url' not in params and 'cancel_url' not in params
    assert params['metadata'].items() >= {'generationId': 'g', 'partsListCsvUrl': 'https://example.com/snapshot.csv', 'brickowlCartId': 'cart', 'shipInstructionsPostcard': 'false'}.items()
    assert params['shipping_address_collection'] == {'allowed_countries': ['US']}
    assert result.client_secret == 'client-secret' and result.price_data.total_price == 50


def test_guest_purchase_records_its_browser_identity(setup):
    _, create, _ = setup
    asyncio.run(checkout.create_checkout_session(checkout.CreateCheckoutSessionRequest(generationId='g'),
        {'authenticated': False, 'user_id': 'guest_hash', 'guest_user_id': 'guest_hash'}))
    metadata = create.call_args.kwargs['metadata']
    assert metadata['buyerGuestId'] == 'guest_hash' and 'buyerAccountId' not in metadata


def test_hosted_checkout_retains_redirects_and_does_not_track_contact(setup):
    _, create, track = setup
    create.return_value = SimpleNamespace(id='cs', url='https://checkout.stripe.com/test')
    result = run(customerEmail='builder@example.com')
    params = create.call_args.kwargs
    assert params['ui_mode'] == 'hosted'
    assert params['cancel_url'] == 'https://example.com/order'
    assert params['customer_email'] == 'builder@example.com'
    assert 'return_url' not in params
    assert result.client_secret is None
    assert 'builder@example.com' not in str(track.call_args)


@pytest.mark.parametrize('mode', ['hosted', 'custom', 'embedded', 'elements'])
def test_physical_orders_allow_stripe_validated_promotion_codes(setup, mode):
    _, create, _ = setup
    run(uiMode=mode)
    assert create.call_args.kwargs['allow_promotion_codes'] is True
    assert create.call_args.kwargs['line_items'][0]['price_data']['unit_amount'] == 6250


@pytest.mark.parametrize('identity', [
    {}, {'authenticated': False, 'user_id': 'guest'},
    {'authenticated': True, 'user_id': 'other'},
])
def test_unlisted_completed_model_can_be_ordered_by_any_visitor(setup, identity):
    storage, create, _ = setup
    storage.return_value['is_community'] = False
    result = asyncio.run(checkout.create_checkout_session(
        checkout.CreateCheckoutSessionRequest(generationId='g', uiMode='elements'), identity))
    assert result.session_id == 'cs'
    create.assert_called_once()
    assert checkout.get_price.call_args.args[1] == identity
    assert storage.return_value['user_id'] == 'owner'


def test_unfinished_model_cannot_be_ordered(setup):
    storage, create, _ = setup
    storage.return_value['status'] = 'processing'
    with pytest.raises(HTTPException) as error:
        run()
    assert error.value.status_code == 400
    create.assert_not_called()


@pytest.mark.parametrize('kwargs', [{'quantity': 0}, {'quantity': 100}, {'quantity': 1.5}, {'quantity': True}, {'priceCents': 0}, {'uiMode': 'invalid'}, {'customerEmail': 'bad'}])
def test_validates_checkout_request(kwargs):
    with pytest.raises(ValidationError):
        checkout.CreateCheckoutSessionRequest(**kwargs)


def test_checkout_refuses_catalog_only_quote():
    quote = GetPriceResponse(generation_id='g', total_price=50, total_parts=1,
                            total_weight=.1, unique_part_types=1, message='catalog only')
    with pytest.raises(HTTPException):
        checkout.checkout_price_cents(quote)


@pytest.mark.parametrize('percent,parts,discount', [(0, 12500, 0), (20, 10000, 2500)])
def test_member_price_is_baked_into_line_item_so_promos_stack(setup,percent,parts,discount):
    checkout.get_price.return_value.order_pricing = price_order(100, 1, 'GB', member_discount_percent=percent)
    _, create, _ = setup
    result = run(uiMode='elements', priceCents=1)
    params = create.call_args.kwargs
    assert params['line_items'][0]['price_data']['unit_amount'] == parts
    assert params['allow_promotion_codes'] is True
    assert 'discounts' not in params
    assert params['shipping_options'][0]['shipping_rate_data']['fixed_amount']['amount'] == 1242
    assert params['metadata']['memberDiscountCents'] == str(discount)
    assert params['metadata']['memberDiscountPercent'] == str(percent)
    assert result.price_data.order_pricing.member_discount_percent == percent


def test_guest_owner_can_order_without_an_account(setup):
    storage, create, _ = setup
    storage.return_value.update(user_id='guest', user_type='anonymous')
    asyncio.run(checkout.create_checkout_session(checkout.CreateCheckoutSessionRequest(generationId='g'),
        {'authenticated': False, 'user_id': 'guest'}))
    create.assert_called_once()


def test_missing_parts_list_never_creates_a_payment(setup):
    storage, create, _ = setup
    storage.return_value['parts_list_csv_url'] = None
    with pytest.raises(HTTPException) as error:
        run()
    assert error.value.status_code == 400
    create.assert_not_called()

@pytest.mark.parametrize('mode', ['embedded', 'elements'])
def test_previous_checkout_clients_survive_the_deployment(setup, mode):
    _, create, _ = setup
    result = run(uiMode=mode)
    params = create.call_args.kwargs
    assert params['ui_mode'] == mode
    assert params['return_url'] == 'https://example.com/success?session_id={CHECKOUT_SESSION_ID}'
    assert params['allowed_payment_method_types' if mode == 'elements' else 'payment_method_types'] == ['card']
    assert result.client_secret == 'client-secret'
    if mode == 'embedded':
        assert params['redirect_on_completion'] == 'if_required'
    else:
        assert params['stripe_version'] == '2026-09-30.endive'


@pytest.mark.parametrize('selected', [True, False])
def test_checkout_charges_for_postcard_only_when_selected(setup, selected):
    _, create, track = setup
    result = run(uiMode='elements', shipInstructionsPostcard=selected, priceCents=1)
    params = create.call_args.kwargs
    assert params['metadata']['shipInstructionsPostcard'] == str(selected).lower()
    kit, *add_ons = params['line_items']
    assert kit['price_data']['unit_amount'] == 6250
    assert add_ons == ([{'price_data': {'currency': 'usd',
                                       'product_data': {'name': 'Instructions postcard', 'metadata': {'brickbuilder_item': 'instructions_postcard'}},
                                       'unit_amount': 400}, 'quantity': 1}] if selected else [])
    shipping_cents = params['shipping_options'][0]['shipping_rate_data']['fixed_amount']['amount']
    assert shipping_cents == result.price_data.order_pricing.shipping_cents
    assert track.call_args.kwargs['request_data']['priceCents'] == 6250 + shipping_cents + (400 if selected else 0)


@pytest.mark.parametrize('value', ['true', 1, None, {'selected': True}])
def test_postcard_choice_requires_a_boolean(value):
    with pytest.raises(ValidationError):
        checkout.CreateCheckoutSessionRequest(shipInstructionsPostcard=value)


SHIPPING_CONTACT = {'name': ' Test Builder ', 'address': {'line1': ' 123 Main ', 'line2': None, 'city': ' Edinburgh ', 'state': '', 'postal_code': ' EH1 1AA ', 'country': 'GB'}}


@pytest.mark.parametrize('country', sorted(checkout.SHIPPING_COUNTRY_CODES))
def test_every_brickwith_destination_can_be_provided_to_checkout(setup, country):
    _, create, track = setup
    region = 'Test Region' if country in checkout.SHIPPING_COUNTRIES_REQUIRING_REGION else ''
    contact = {**SHIPPING_CONTACT, 'address': {**SHIPPING_CONTACT['address'], 'country': country.lower(), 'state': region}}
    result = run(uiMode='elements', shippingAddress=contact, argentinaTaxId='20123456786' if country == 'AR' else None,
                 deliveryPhone='050 123 4567')
    params = create.call_args.kwargs
    assert 'shipping_address_collection' not in params
    shipping = params['payment_intent_data']['shipping']
    assert shipping['address']['country'] == country
    assert shipping['name'] == 'Test Builder'
    assert shipping['address']['line1'] == '123 Main'
    assert shipping['address']['state'] == region
    assert shipping.get('phone') == ('+971501234567' if country == 'AE' else None)
    assert '050 123 4567' not in str(track.call_args)
    assert '+971501234567' not in str(params['metadata'])
    assert params['phone_number_collection'] == {'enabled': False}
    assert params['metadata']['shippingAddressProvided'] == 'true'
    assert result.shipping_address_provided is True
    assert '123 Main' not in str(track.call_args)
    assert 'Test Builder' not in str(params['metadata'])


@pytest.mark.parametrize('phone', [None, '', '000000000', '+1 202 555 0100', '050 123 4567 ext 5'])
def test_uae_requires_a_delivery_phone_before_creating_payment(setup, phone):
    _, create, _ = setup
    contact = {**SHIPPING_CONTACT, 'address': {**SHIPPING_CONTACT['address'], 'country': 'AE', 'state': 'Abu Dhabi'}}
    with pytest.raises(HTTPException) as error:
        run(uiMode='elements', shippingAddress=contact, deliveryPhone=phone)
    assert error.value.status_code == 400
    assert error.value.detail == 'Enter a UAE phone number for delivery.'
    create.assert_not_called()


@pytest.mark.parametrize('value', [None, '2012345678', '2012345678x', 20123456786])
def test_argentina_requires_a_valid_customs_id_before_creating_payment(setup, value):
    _, create, _ = setup
    contact = {**SHIPPING_CONTACT, 'address': {**SHIPPING_CONTACT['address'], 'country': 'AR'}}
    with pytest.raises(HTTPException, match='11-digit') as error:
        run(uiMode='elements', shippingAddress=contact, argentinaTaxId=value)
    assert error.value.status_code == 400
    create.assert_not_called()


def test_argentina_customs_id_is_saved_privately_before_payment_is_returned(setup):
    _, create, track = setup
    table = checkout.generation_storage.client.table
    contact = {**SHIPPING_CONTACT, 'address': {**SHIPPING_CONTACT['address'], 'country': 'AR'}}
    result = run(uiMode='elements', shippingAddress=contact, argentinaTaxId='20-12345678-6')
    table.assert_called_once_with('order_customs_ids')
    table.return_value.insert.assert_called_once_with(
        {'stripe_session_id': 'cs', 'argentina_tax_id': '20123456786'},
    )
    table.return_value.insert.return_value.execute.assert_called_once()
    assert result.argentina_tax_id_saved
    assert '12345678' not in str(create.call_args)
    assert '12345678' not in str(track.call_args)
    assert '12345678' not in result.model_dump_json()


def test_argentina_payment_cannot_continue_if_customs_id_storage_fails(setup):
    client = checkout.generation_storage.client
    client.table.return_value.insert.return_value.execute.side_effect = RuntimeError('Unavailable')
    contact = {**SHIPPING_CONTACT, 'address': {**SHIPPING_CONTACT['address'], 'country': 'AR'}}
    with pytest.raises(HTTPException) as error:
        run(uiMode='elements', shippingAddress=contact, argentinaTaxId='20123456786')
    assert error.value.status_code == 500


def test_other_destinations_do_not_store_a_customs_id(setup):
    result = run(uiMode='elements', shippingAddress=SHIPPING_CONTACT, argentinaTaxId='20123456786')
    checkout.generation_storage.client.table.assert_not_called()
    assert not result.argentina_tax_id_saved


def test_legacy_selector_only_contains_supported_stripe_codes(setup):
    _, create, _ = setup
    result = run(uiMode='hosted')
    assert create.call_args.kwargs['shipping_address_collection']['allowed_countries'] == ['US']
    assert result.shipping_address_provided is False


def test_frontend_and_backend_share_the_verified_brickwith_country_snapshot():
    import json
    from pathlib import Path
    frontend_rows = json.loads((Path(__file__).resolve().parents[2] / 'frontend/src/data/shippingCountries.json').read_text())
    assert frontend_rows == checkout.SHIPPING_COUNTRIES
    assert len(checkout.SHIPPING_COUNTRY_CODES) == 249


@pytest.mark.parametrize('country', ['US', 'ca', 'AU', 'JP', 'BR'])
@pytest.mark.parametrize('state', [{}, {'state': None}, {'state': ''}, {'state': '  '}])
def test_checkout_rejects_missing_required_shipping_region_before_creating_payment(setup, country, state):
    _, create, _ = setup
    address = {key: value for key, value in SHIPPING_CONTACT['address'].items() if key != 'state'}
    contact = {**SHIPPING_CONTACT, 'address': {**address, 'country': country, **state}}
    with pytest.raises(ValidationError, match='Enter a state or province'):
        run(uiMode='elements', shippingAddress=contact)
    create.assert_not_called()


@pytest.mark.parametrize('country', ['GB', 'DE'])
def test_shipping_region_can_be_omitted_when_not_used(country):
    address = {key: value for key, value in SHIPPING_CONTACT['address'].items() if key != 'state'}
    assert checkout.ShippingAddress(**{**address, 'country': country}).state is None


@pytest.mark.parametrize('change', [
    {'country': 'XX'}, {'line1': '   '}, {'city': ''}, {'postal_code': '   '}, {'phone': '123'},
])
def test_shipping_address_rejects_invalid_or_unexpected_fields(change):
    contact = {**SHIPPING_CONTACT, 'address': {**SHIPPING_CONTACT['address'], **change}}
    with pytest.raises(ValidationError):
        checkout.CreateCheckoutSessionRequest(shippingAddress=contact)


def test_import_estimate_cannot_be_ordered_even_if_a_parts_list_is_attached(setup):
    storage, create, _ = setup
    storage.return_value['endpoint'] = 'uploadLdraw'
    checkout.get_price.return_value.conversion_credits = 20
    with pytest.raises(HTTPException) as error:
        run()
    assert error.value.status_code == 409
    create.assert_not_called()


def test_exact_imported_kit_pins_the_validated_bom(setup):
    from src.requests.getPrice import PartPriceDetail
    storage, create, _ = setup
    storage.return_value['endpoint'] = 'uploadLdraw'
    checkout.get_price.return_value.parts_breakdown = [
        PartPriceDetail(part_id='3001.dat', color_id=4, quantity=2, sku='red',
                        unit_price=0.10, total_price=0.20)]
    snapshot = AsyncMock(return_value='https://example.com/verified.csv')
    checkout.generation_storage.store_order_parts_snapshot = snapshot
    run()
    assert snapshot.call_args.args[2].splitlines() == ['Part,Color,ProductId,ElementId,Quantity,LdrawId,LDrawColorId,Qty', ',,red,,2,3001.dat,4,2']
    assert create.call_args.kwargs['metadata']['partsListCsvUrl'] == 'https://example.com/verified.csv'


@pytest.mark.parametrize('pet', ['pip', 'nib', 'clik'])
def test_checkout_preserves_selected_pet(setup, pet):
    _, create, _ = setup
    run(petId=pet)
    assert create.call_args.kwargs['metadata']['petId'] == pet


def test_checkout_rejects_unknown_pet():
    with pytest.raises(ValidationError):
        checkout.CreateCheckoutSessionRequest(petId='../other')


def test_checkout_requotes_for_the_submitted_destination(setup):
    run(uiMode='elements', shippingAddress={**SHIPPING_CONTACT, 'address': {**SHIPPING_CONTACT['address'], 'country': 'PL'}})
    request, identity = checkout.get_price.call_args.args
    assert request.shipping_country == 'PL'
    assert identity['user_id'] == 'owner'

@pytest.mark.parametrize('selected', [True, False])
def test_multiple_kits_pin_combined_parts_and_charge_combined_quote(setup, selected):
    from src.requests.getPrice import PartPriceDetail
    _, create, _ = setup
    quote = checkout.get_price.return_value
    quote.parts_breakdown = [PartPriceDetail(part_id='3001.dat', color_id=4,
        quantity=6, sku='red', unit_price=.1, total_price=.6)]
    quote.order_pricing = price_order(.6, .0132)
    snapshot = AsyncMock(return_value='https://example.com/combined.csv')
    checkout.generation_storage.store_order_parts_snapshot = snapshot
    run(quantity=3, priceCents=1, shipInstructionsPostcard=selected)
    assert checkout.get_price.call_args.args[0].quantity == 3
    assert snapshot.call_args.args[2].splitlines() == ['Part,Color,ProductId,ElementId,Quantity,LdrawId,LDrawColorId,Qty', ',,red,,6,3001.dat,4,6']
    params = create.call_args.kwargs
    assert params['metadata']['quantity'] == '3'
    assert params['metadata']['partsListCsvUrl'] == 'https://example.com/combined.csv'
    assert params['line_items'][0]['price_data']['unit_amount'] == quote.order_pricing.parts_cents
    assert params['line_items'][0]['quantity'] == 1
    assert sum(item['price_data']['unit_amount'] * item['quantity'] for item in params['line_items']) == (
        quote.order_pricing.parts_cents + (400 if selected else 0))
    assert params['shipping_options'][0]['shipping_rate_data']['fixed_amount']['amount'] == quote.order_pricing.shipping_cents


def test_checkout_failure_logs_stripe_request_and_reason_without_payment_data(setup, caplog):
    _, create, _ = setup
    error = RuntimeError('Private card or customer details must not reach logs')
    error.code = 'parameter_invalid_empty'
    error.param = 'line_items'
    error.request_id = 'req_support123'
    create.side_effect = error
    with pytest.raises(HTTPException) as failure:
        run()
    assert failure.value.status_code == 500
    assert 'parameter_invalid_empty' in caplog.text
    assert 'req_support123' in caplog.text
    assert 'generation=g' in caplog.text
    assert 'Private card' not in caplog.text


def test_missing_parts_checkout_requotes_and_snapshots_only_the_selected_purchase(setup):
    _, create, _ = setup
    quote = checkout.get_price.return_value
    run(missingPartsOnly=True, priceCents=quote.order_pricing.total_cents)
    assert checkout.get_price.await_args.args[0].missing_only
    assert create.call_args.kwargs['metadata']['buyerAccountId'] == 'owner'
    assert create.call_args.kwargs['metadata']['missingPartsOnly'] == 'true'
    assert '3001.dat,4,240' in checkout.generation_storage.store_order_parts_snapshot.await_args.args[2]


def test_missing_parts_checkout_rejects_a_changed_price_and_an_empty_basket(setup):
    _, create, _ = setup
    with pytest.raises(HTTPException, match='price has changed'):
        run(missingPartsOnly=True, priceCents=1)
    checkout.get_price.return_value.total_parts = 0
    with pytest.raises(HTTPException, match='already own'):
        run(missingPartsOnly=True, priceCents=1)
    create.assert_not_called()


def test_elements_checkout_keeps_buyer_email_before_the_first_payment_attempt(setup):
    _, create, track = setup
    run(uiMode='elements', shippingAddress=SHIPPING_CONTACT, customerEmail='buyer@example.com')
    assert create.call_args.kwargs['customer_email'] == 'buyer@example.com'
    assert 'buyer@example.com' not in str(track.call_args)


@pytest.mark.parametrize('source', [None, 'original'])
def test_order_draft_without_public_csv_snapshots_quoted_parts(setup, source):
    from src.utils.pip_drafts import DRAFT_ERROR
    storage, create, _ = setup
    storage.return_value.update(status='failed', model_used_3d='pip-agent', validation_source_id=source,
                                error_message=DRAFT_ERROR, parts_list_csv_url=None)
    result = asyncio.run(checkout.create_checkout_session(checkout.CreateCheckoutSessionRequest(generationId='g'), {}))
    assert result.session_id == 'cs'
    assert create.call_args.kwargs['metadata']['partsListCsvUrl'] == 'https://example.com/snapshot.csv'
    assert create.call_args.kwargs['line_items'][0]['price_data']['product_data']['name'] == 'Custom brick model'
    assert '3001.dat,4,240' in checkout.generation_storage.store_order_parts_snapshot.await_args.args[2]


FIRST_MODEL = '11111111-1111-4111-8111-111111111111'
SECOND_MODEL = '22222222-2222-4222-8222-222222222222'
CART_BUYER = {'authenticated': True, 'user_id': 'buyer'}


@pytest.fixture
def cart_catalog(monkeypatch):
    rows = {model: {
        'status': 'completed', 'user_type': 'authenticated', 'user_id': 'buyer',
        'name': 'Test model', 'parts_list_csv_url': f'https://example.com/{model}.csv',
    } for model in [FIRST_MODEL, SECOND_MODEL]}
    load = AsyncMock(side_effect=rows.get)
    monkeypatch.setattr(price_module, 'generation_storage', SimpleNamespace(get_generation=load))
    fetch_csv = AsyncMock(return_value='LdrawId,LDrawColorId,Qty\n3001,4,10\n')
    monkeypatch.setattr(price_module, 'fetch_csv_content', fetch_csv)
    monkeypatch.setattr(price_module.auth, 'LOCAL_DB_ENABLED', False)
    monkeypatch.setattr(price_module, 'get_member_discount_percent', AsyncMock(return_value=20))
    catalog = PartsCatalog.from_csv('part_id,color_id,sku,unit_price,weight_kg,max_quantity\n3001,4,red,0.20,0.0022,60\n')
    monkeypatch.setattr(price_module, 'get_supplier_catalog', lambda: catalog)
    return rows, fetch_csv


def cart_quote(*, quantity=2, second_quantity=3, second_id=SECOND_MODEL, **kwargs):
    return price_module.GetPriceRequest(
        generation_id=FIRST_MODEL, quantity=quantity,
        additional_kits=[{'generation_id': second_id, 'quantity': second_quantity}], **kwargs,
    )


def test_combined_checkout_charges_one_shipment_and_saves_the_combined_parts(setup, cart_catalog, monkeypatch):
    rows, _ = cart_catalog
    storage, create, _ = setup
    storage.return_value = rows[FIRST_MODEL]
    monkeypatch.setattr(checkout, 'get_price', price_module.get_price)
    result = asyncio.run(checkout.create_checkout_session(checkout.CreateCheckoutSessionRequest(
        generationId=FIRST_MODEL, quantity=2, additionalKits=[{'generation_id': SECOND_MODEL, 'quantity': 3}],
    ), CART_BUYER))

    quote = result.price_data
    assert quote.total_parts == 50 and quote.total_weight == .11
    assert [kit.total_parts for kit in quote.cart_kits] == [20, 30]
    params = create.call_args.kwargs
    assert params['shipping_options'][0]['shipping_rate_data']['fixed_amount']['amount'] == price_order(10, .11).shipping_cents
    assert len(params['shipping_options']) == 1
    assert params['line_items'][0]['price_data']['unit_amount'] == 1000
    assert json.loads(params['metadata']['cartKits']) == [[FIRST_MODEL, 2], [SECOND_MODEL, 3]]
    assert checkout.generation_storage.store_order_parts_snapshot.call_args.args[2].splitlines()[-1].endswith(',50')


def test_cart_missing_parts_are_applied_once_across_all_models(cart_catalog, monkeypatch):
    owned = AsyncMock(return_value=(Counter({('3001', 4): 30}), [{'id': 5}]))
    monkeypatch.setattr(price_module, 'purchased_inventory', owned)
    quote = asyncio.run(price_module.get_price(cart_quote(missing_only=True), CART_BUYER))
    assert quote.total_parts == 20
    assert quote.missing_parts.owned_count == 30
    assert [kit.quantity for kit in quote.cart_kits] == [2, 3]
    assert checkout.cart_price_weights(quote) == [4000000, 0]
    owned.assert_awaited_once()


@pytest.mark.parametrize('case, status', [('guest', 401), ('unowned', 404), ('quantity', 422), ('duplicate', 422)])
def test_cart_rejects_incompatible_selections(cart_catalog, case, status):
    rows, fetch = cart_catalog
    if case == 'unowned':
        rows[SECOND_MODEL]['user_id'] = 'someone-else'
    request = cart_quote(second_id=FIRST_MODEL if case == 'duplicate' else SECOND_MODEL,
                         second_quantity=5 if case == 'quantity' else 3)
    with pytest.raises(HTTPException) as error:
        asyncio.run(price_module.get_price(request, {} if case == 'guest' else CART_BUYER))
    assert error.value.status_code == status
    if case == 'unowned':
        assert all(SECOND_MODEL not in call.args[0] for call in fetch.call_args_list)


def test_fast_cart_uses_combined_weight_and_one_server_shipping_charge(setup, cart_catalog, monkeypatch):
    storage, create, _ = setup
    storage.return_value = cart_catalog[0][FIRST_MODEL]
    monkeypatch.setattr(checkout, 'get_price', price_module.get_price)
    displayed = asyncio.run(price_module.get_price(cart_quote(), CART_BUYER)).order_pricing
    assert displayed.shipping_options['fast'] == 694  # 110 g of parts, 126.5 g packed
    result = asyncio.run(checkout.create_checkout_session(checkout.CreateCheckoutSessionRequest(
        generationId=FIRST_MODEL, quantity=2, additionalKits=[{'generation_id': SECOND_MODEL, 'quantity': 3}],
        shippingMethod='fast', priceCents=1694,
    ), CART_BUYER))
    params = create.call_args.kwargs
    assert result.price_data.order_pricing.total_cents == 1694
    assert params['metadata']['shippingMethod'] == 'fast'
    assert json.loads(params['metadata']['kitPriceWeights']) == [4000000, 6000000]
    assert params['shipping_options'] == [{'shipping_rate_data': {
        'type': 'fixed_amount', 'fixed_amount': {'amount': 694, 'currency': 'usd'}, 'display_name': 'Fast shipping'}}]


def test_stale_postcard_requires_review_before_stripe(setup, caplog):
    _, create, _ = setup
    quote = checkout.get_price.return_value
    cents = quote.model_dump()['postcard_cents']
    assert cents == checkout.POSTCARD_PRODUCT['unit_amount']
    total = quote.order_pricing.total_cents + cents
    with caplog.at_level('INFO'), pytest.raises(HTTPException, match='postcard price changed') as error:
        run(shippingMethod='standard', shipInstructionsPostcard=True, customerEmail='buyer@example.com',
            postcardPriceCents=cents - 100, priceCents=total - 100)
    assert error.value.status_code == 409
    assert 'postcard price changed' in caplog.text and 'buyer@example.com' not in caplog.text
    create.assert_not_called()
    run(shippingMethod='standard', shipInstructionsPostcard=True, postcardPriceCents=cents, priceCents=total)
    create.assert_called_once()
    assert create.call_args.kwargs['line_items'][1]['price_data']['unit_amount'] == cents


def test_invalid_or_stale_shipping_never_starts_checkout(setup):
    _, create, _ = setup
    with pytest.raises(ValidationError):
        run(shippingMethod='express')
    with pytest.raises(HTTPException, match='shipping quote changed'):
        run(shippingMethod='fast', priceCents=1)
    checkout.get_price.return_value.order_pricing = price_order(50, .1, 'AE')
    with pytest.raises(HTTPException, match='Shipping method unavailable'):
        run(shippingMethod='fast')
    create.assert_not_called()


@pytest.mark.parametrize("owner, identity", [
    ({"buyerAccountId": "owner"}, {"authenticated": True, "user_id": "owner"}),
    ({"buyerGuestId": "guest"}, {"guest_user_id": "guest"}),
])
@pytest.mark.parametrize("status, payment, paid", [
    ("complete", "paid", True), ("complete", "no_payment_required", True),
    ("open", "paid", False), ("complete", "unpaid", False),
])
def test_kit_receipt_requires_completed_payment(monkeypatch, setup, owner, identity, status, payment, paid):
    session = {"mode": "payment", "livemode": False, "status": status, "payment_status": payment,
               "amount_total": 3400, "currency": "usd", "customer_email": "private@example.test",
               "metadata": {"generationId": "g", **owner}}
    monkeypatch.setattr(checkout.stripe_accounts, "retrieve_session", AsyncMock(return_value=("legacy", session)))
    result = asyncio.run(checkout.kit_checkout_result("cs_test_abc", identity))
    assert result == {"paid": paid, "amount_total": 3400, "currency": "usd"}


@pytest.mark.parametrize("override", [
    {"metadata": {"generationId": "g", "buyerAccountId": "another"}},
    {"metadata": {"generationId": "g", "buyerGuestId": "another"}},
    {"metadata": {"generationId": "g"}}, {"metadata": {"buyerAccountId": "owner"}},
    {"mode": "subscription"}, {"livemode": True},
])
def test_kit_receipt_hides_unrelated_sessions(monkeypatch, setup, override):
    session = {"mode": "payment", "livemode": False, "status": "complete", "payment_status": "paid",
               "metadata": {"generationId": "g", "buyerAccountId": "owner"}, **override}
    monkeypatch.setattr(checkout.stripe_accounts, "retrieve_session", AsyncMock(return_value=("legacy", session)))
    with pytest.raises(HTTPException) as error:
        asyncio.run(checkout.kit_checkout_result("cs_test_abc", {"authenticated": True, "user_id": "owner"}))
    assert error.value.status_code == 404
