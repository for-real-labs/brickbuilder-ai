import asyncio
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.requests import brickwith
from src.utils import brickwith_notice

SUPPLIER = '123456789012345678'
MAILBOX = 'merchant@example.com'
NOTICE = f"""From: Brickwith Official <noreply@email.send.brickwith.com>
To: {MAILBOX}
Subject: Order {SUPPLIER} shipped
Date: Sun, 20 Dec 2026 07:09:10 +0000
DKIM-Signature: d=email.send.brickwith.com; h=From:To:Subject:Date;

Your Brickwith order {SUPPLIER} has been shipped and is now on its way to you!
""".encode()


def test_supplier_signature(monkeypatch):
    verify = MagicMock()
    monkeypatch.setattr(brickwith_notice.dkim, 'DKIM', verify)
    assert brickwith_notice.parse_notice(NOTICE, MAILBOX)[:2] == (SUPPLIER, 'shipped')
    assert brickwith_notice.parse_notice(NOTICE, 'someone@example.com') is None
    for invalid in [NOTICE.replace(b'From:To:Subject:', b'From:To:'),
                    NOTICE.replace(b'has been shipped', b'has been packed'),
                    NOTICE.replace(b'd=email.', b'd=evil.')]:
        with pytest.raises(ValueError):
            brickwith_notice.parse_notice(invalid, MAILBOX)
    verify.return_value.verify.return_value = False
    with pytest.raises(ValueError):
        brickwith_notice.parse_notice(NOTICE, MAILBOX)


def test_unsigned_webhook(monkeypatch):
    app = FastAPI()
    app.include_router(brickwith.router)
    monkeypatch.setenv('BRICKWITH_WEBHOOK_SECRET', 'whsec_dGVzdA==')
    assert TestClient(app).post('/webhooks/brickwith', json={}).status_code == 400


def test_hold(monkeypatch):
    monkeypatch.setenv('BRICKWITH_HELD_SUPPLIER_IDS', SUPPLIER)
    db = MagicMock()
    asyncio.run(brickwith.process(db, None, (SUPPLIER, 'shipped', datetime.now(timezone.utc))))
    db.rpc.assert_not_called()


def test_verified_buyer_and_retry(monkeypatch):
    model = str(uuid4())
    order = dict(shipping_info={'email': 'buyer@example.com'}, generation_id=model,
                 tracking_url='https://t.17track.net/en#nums=YT12345678')
    pending = dict(provider_id=None, started_at=datetime.now(timezone.utc).isoformat())
    rows = [[pending], [order], [dict(id=model, name='Test', preview_image_url='https://example.com/x')],
            [], [dict(pending, provider_id='sent')]]
    execute = AsyncMock(side_effect=[SimpleNamespace(data=data) for data in rows])
    monkeypatch.setattr(brickwith, 'execute_query', execute)
    http = AsyncMock()
    http.post.return_value = httpx.Response(200, json={'id': str(uuid4())},
                                           request=httpx.Request('POST', 'https://api.resend.com/emails'))
    for _ in range(2):
        asyncio.run(brickwith.notify(MagicMock(), http, 9, SUPPLIER, 'delivered'))
    http.post.assert_awaited_once()
    request = http.post.call_args.kwargs
    assert request['json']['to'] == ['buyer@example.com']
    assert request['headers']['Idempotency-Key'] == f'shipping/9/{SUPPLIER}/delivered'


def test_missing_tracking_keeps_pending_delivery(monkeypatch):
    execute = AsyncMock(side_effect=[
        SimpleNamespace(data=[dict(provider_id=None, started_at=datetime.now(timezone.utc).isoformat())]),
        SimpleNamespace(data=[dict(tracking_url=None)])])
    monkeypatch.setattr(brickwith, 'execute_query', execute)
    http = AsyncMock()
    with pytest.raises(brickwith.HTTPException) as error:
        asyncio.run(brickwith.notify(MagicMock(), http, 9, SUPPLIER, 'shipped'))
    assert error.value.status_code == 503
    http.post.assert_not_called()


def test_signed_webhook(monkeypatch):
    import base64
    import hmac
    import time

    app = FastAPI()
    app.include_router(brickwith.router)
    monkeypatch.setenv('BRICKWITH_WEBHOOK_SECRET', 'whsec_dGVzdA==')
    monkeypatch.setenv('RESEND_API_KEY', 'test')
    receive = AsyncMock(return_value=None)
    monkeypatch.setattr(brickwith, 'receive', receive)
    stamp = str(int(time.time()))
    body = '{"type":"email.received"}'
    digest = hmac.digest(b'test', f'event.{stamp}.{body}'.encode(), 'sha256')
    headers = {'svix-id': 'event', 'svix-timestamp': stamp,
               'svix-signature': 'v1,' + base64.b64encode(digest).decode()}
    client = TestClient(app)
    assert client.post('/webhooks/brickwith', content=body, headers=headers).status_code == 200
    assert client.post('/webhooks/brickwith', content=body + ' ', headers=headers).status_code == 400
    receive.assert_awaited_once()
