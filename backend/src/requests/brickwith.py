"""Resend inbound notifications for Brickwith shipments."""
import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import resend
from fastapi import APIRouter, HTTPException, Request

from ..utils.brickwith_notice import parse_notice
from ..utils.database import execute_query
from ..utils.shipping_email import shipping_email_content

router = APIRouter()
logger = logging.getLogger(__name__)


async def receive(http, event):
    if event.get('type') != 'email.received':
        return None
    data = event['data']
    if os.environ['BRICKWITH_INBOUND_ADDRESS'].lower() not in [a.lower() for a in data['to']]:
        return None
    email_id = UUID(data['email_id'])
    response = await http.get(f'https://api.resend.com/emails/receiving/{email_id}')
    url = response.raise_for_status().json()['raw']['download_url']
    if httpx.URL(url).scheme != 'https':
        raise ValueError('Unexpected download URL')
    # Never forward API credentials to the signed storage URL.
    async with httpx.AsyncClient() as storage:
        raw = (await storage.get(url)).raise_for_status().content
    return await asyncio.to_thread(parse_notice, raw, os.environ['BRICKWITH_MAILBOX'])


async def notify(client, http, order_id, supplier_id, stage):
    def notices():
        return client.table('shipping_notices')

    def matching(query):
        return query.eq('order_id', order_id).eq('supplier_order_id', supplier_id).eq('stage', stage)

    pending = (await execute_query(matching(notices().select('provider_id,started_at')))).data
    if not pending or pending[0]['provider_id']:
        return
    # Uncertain sends outside Resend's 24h deduplication window need manual review.
    started = datetime.fromisoformat(pending[0]['started_at'].replace('Z', '+00:00'))
    if datetime.now(timezone.utc) - started >= timedelta(hours=23):
        logger.error('Review unresolved shipping email for order %s', order_id)
        return
    result = await execute_query(client.table('orders').select('shipping_info,generation_id,tracking_url')
        .eq('id', order_id).eq('supplier_order_id', supplier_id).eq('shipping_status', stage)
        .eq('cancelled', False).eq('fulfilled', True))
    if not result.data:
        return
    order = result.data[0]
    if not order.get('tracking_url'):
        logger.warning('Pending verified tracking link for order %s', order_id)
        raise HTTPException(503, 'Waiting for tracking')
    info = order['shipping_info']
    ids = list(dict.fromkeys(kit['generation_id'] for kit in info.get('cart_kits') or []))
    ids = ids or [order['generation_id']]
    rows = await execute_query(client.table('generations').select('id,name,preview_image_url').in_('id', ids))
    by_id = {row['id']: row for row in rows.data}
    models = [dict(by_id[key], generation_id=key) for key in ids]
    content = shipping_email_content(order_id, 'tracking_available' if stage == 'shipped' else stage,
                                     order['tracking_url'], models)
    payload = {'from': 'BrickBuilder <no-reply@info.brickbuilder.ai>', 'to': [info['email']], **content}
    response = await http.post('https://api.resend.com/emails', json=payload,
        headers={'Idempotency-Key': f'shipping/{order_id}/{supplier_id}/{stage}'})
    provider_id = str(UUID(response.raise_for_status().json()['id']))
    await execute_query(matching(notices().update({'provider_id': provider_id})))


async def process(client, http, notice):
    supplier_id, stage, observed = notice
    held = os.environ['BRICKWITH_HELD_SUPPLIER_IDS'].split(',')
    if supplier_id in {value.strip() for value in held}:
        logger.warning('Held supplier shipment skipped')
        return
    order_id = (await execute_query(client.rpc('apply_shipping_notice', {
        'supplier_id': supplier_id, 'new_stage': stage, 'observed': observed.isoformat(),
    }))).data
    if order_id:
        await notify(client, http, order_id, supplier_id, stage)
    else:
        logger.warning('Unmatched, conflicting or outdated shipping notice')


@router.post('/webhooks/brickwith')
async def webhook(request: Request):
    secret = os.getenv('BRICKWITH_WEBHOOK_SECRET')
    if not secret:
        raise HTTPException(503, 'Inbound mail disabled')
    try:
        payload = (await request.body()).decode()
        resend.Webhooks.verify({'payload': payload, 'webhook_secret': secret,
            'headers': {k: request.headers[f'svix-{k}'] for k in ('id', 'timestamp', 'signature')}})
        event = json.loads(payload)
    except (KeyError, ValueError, TypeError):
        raise HTTPException(400, 'Invalid webhook') from None
    try:
        from ..utils.generation_storage import generation_storage
        async with httpx.AsyncClient(headers={'Authorization': 'Bearer ' + os.environ['RESEND_API_KEY']}) as http:
            notice = await receive(http, event)
            if notice:
                await process(generation_storage.client, http, notice)
    except HTTPException:
        raise
    except Exception as error:
        logger.error('Shipping webhook failed (%s)', type(error).__name__)
        raise HTTPException(503, 'Retry shipping notice') from None
    return {'received': True}
