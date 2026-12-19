import asyncio
import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
import zxingcpp
from PIL import Image

from src.utils import mypostcard as cards


@pytest.mark.parametrize('size', [(1748, 1240), (1800, 1200)])
def test_artwork_fills_front_and_checks_printed_link(tmp_path, size):
    url = 'https://brickbuilder.ai/?id=fixture&exact=1&instructions=1#access=fixture'
    source = Image.new('RGB', size, 'navy')
    qr = zxingcpp.create_barcode(url, zxingcpp.BarcodeFormat.QRCode)
    source.paste(Image.fromarray(zxingcpp.write_barcode_to_image(qr, scale=10)), (1050, 370))
    path = tmp_path / 'front.png'
    source.save(path)
    photo = Image.open(io.BytesIO(cards.print_photo(path, url)))
    assert photo.size == (1748, 1240)
    if size == photo.size:
        assert photo.tobytes() == source.tobytes()
    for corner in ((0, 0), (1747, 0), (0, 1239), (1747, 1239)):
        assert photo.getpixel(corner) == (0, 0, 128)
    assert photo.getpixel((0, 620)) == (0, 0, 128)
    assert photo.getpixel((1747, 620)) == (0, 0, 128)
    with pytest.raises(ValueError, match='QR mismatch'):
        cards.print_photo(path, url + 'wrong')


@pytest.mark.parametrize('status,job_id', [(201, 123), (200, '123')])
@pytest.mark.parametrize('environment,mode,campaign', [
    ('production', 'production', '382'), ('staging', 'production', '377'), ('production', 'local', '377'),
])
def test_print_api_request(monkeypatch, status, job_id, environment, mode, campaign):
    monkeypatch.setenv('RAILWAY_ENVIRONMENT_NAME', environment)
    monkeypatch.setenv('API_MODE', mode)
    # A stale campaign setting must never redirect a binding purchase.
    monkeypatch.setenv('MYPOSTCARD_CAMPAIGN_ID', 'unrelated')
    monkeypatch.setenv('MYPOSTCARD_API_KEY', 'key')
    destination = cards.recipient({'name': 'Builder', 'address': {'country': 'US', 'line1': 'Example',
                                  'line2': 'Apt 2', 'city': 'Chicago', 'state': 'IL', 'postal_code': '60601'}})
    response = httpx.Response(status, json={'success': True, 'job_id': job_id}, request=httpx.Request('POST', cards.API))
    http = SimpleNamespace(post=AsyncMock(return_value=response))
    assert asyncio.run(cards.place_order(http, 'token', b'photo', destination)) == 123
    fields = http.post.call_args.kwargs
    job = json.loads(fields['data']['job_data'])
    assert job['job_details']['text'] == cards.MESSAGE
    assert job['recipients'] == [{'recipientName': 'Builder', 'countryiso': 'US', 'country': 'United States',
                                 'addressLine1': 'Example', 'addressLine2': 'Apt 2', 'city': 'Chicago',
                                 'state': 'IL', 'zip': '60601'}]
    assert http.post.call_args.args == ('https://www.mypostcard.com/api/v1/place_order',)
    assert fields['data']['campaign_id'] == campaign
    assert fields['data']['product_code'] == 'J9GCU'
    assert fields['data']['job_option'] == 't6Ja0'
    assert fields['files']['photo'][1] == b'photo'


@pytest.mark.parametrize('case,last_state', [('success', 'sent'), ('lost_lease', None),
                         ('timeout', 'review'), ('render_failed', None), ('fourth_failure', 'review')])
def test_submission_boundary(monkeypatch, case, last_state):
    monkeypatch.setenv('MYPOSTCARD_LINK_SECRET', 'stable-secret')
    for name in ('API_KEY', 'USERNAME', 'PASSWORD'):
        monkeypatch.setenv('MYPOSTCARD_' + name, 'test')
    order = {'id': 123, 'postcard_attempts': 3 if case == 'fourth_failure' else 0,
             'stripe_session_id': 'cs_live_x', 'generation_id': 'model',
             'instructions_key_hash': cards.instruction_key_hash(cards.postcard_key('cs_live_x')),
             'shipping_info': {'instructions_postcard': True, 'instructions_postcard_size': '6x4in',
                               'name': 'Builder', 'address': {'country': 'GB', 'city': 'London',
                               'line1': 'Example', 'postal_code': 'SW1A 1AA'}}}
    client = MagicMock()
    transition = [] if case == 'lost_lease' else [order]
    db = AsyncMock(side_effect=[SimpleNamespace(data=data) for data in ([order], [order], transition, [order])])
    monkeypatch.setattr(cards, 'execute_query', db)
    photo = AsyncMock(return_value=b'photo')
    if case in ('render_failed', 'fourth_failure'):
        photo.side_effect = ValueError()
    monkeypatch.setattr(cards, 'export_photo', photo)
    http = MagicMock()
    http.__aenter__.return_value.post = AsyncMock(return_value=httpx.Response(
        200, json={'auth_token': 'token'}, request=httpx.Request('POST', cards.API)))
    monkeypatch.setattr(cards.httpx, 'AsyncClient', lambda **kwargs: http)
    place = AsyncMock(return_value=789)
    if case == 'timeout':
        place.side_effect = httpx.ReadTimeout('timeout')
    monkeypatch.setattr(cards, 'place_order', place)
    monkeypatch.setattr(cards.owner_alerts, 'report', AsyncMock())
    asyncio.run(cards.deliver_one(client))
    updates = [call.args[0] for call in client.table.return_value.update.call_args_list]
    assert place.await_count == int(case in ('timeout', 'success'))
    if last_state:
        assert updates[-1]['postcard_status'] == last_state
    if case == 'success':
        assert updates[-1]['postcard_job_id'] == 789
    if case in ('render_failed', 'fourth_failure'):
        assert {'postcard_status': 'submitting'} not in updates
