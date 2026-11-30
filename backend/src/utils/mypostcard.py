"""Fulfill newly paid instruction postcards via the MyPostcard Print API."""
import asyncio
import base64
import hmac
import io
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pycountry
import stripe
import zxingcpp
from PIL import Image, ImageOps
from playwright.async_api import async_playwright

from .database import execute_query
from .instruction_links import instruction_key_hash, instruction_link

logger = logging.getLogger(__name__)
API = 'https://www.mypostcard.com/api/v1/'
MESSAGE = ("Your bricks will arrive shortly if they haven't already. Please allow 8-12 business days. "
           "Contact support@brickbuilder.ai with any questions! Happy Building!")


def postcard_enabled():
    enabled = (os.getenv('RAILWAY_ENVIRONMENT_NAME') == 'production'
            and os.getenv('API_MODE') == 'production'
            and os.getenv('MYPOSTCARD_ENABLED') == 'true')
    if enabled and (len(os.getenv('MYPOSTCARD_LINK_SECRET', '')) < 32 or not all(
        os.getenv('MYPOSTCARD_' + name) for name in ('API_KEY', 'USERNAME', 'PASSWORD', 'CAMPAIGN_ID')
    )):
        logger.error('MyPostcard configuration incomplete; new orders require manual postcards')
        return False
    return enabled


def postcard_key(session_id):
    # Recreate the paid QR across restarts without retaining a plaintext bearer link.
    digest = hmac.digest(os.environ['MYPOSTCARD_LINK_SECRET'].encode(), session_id.encode(), 'sha256')
    return base64.urlsafe_b64encode(digest).decode().rstrip('=')


def recipient(shipping):
    address = shipping['address']
    country = pycountry.countries.get(alpha_2=address.get('country') or '')
    if not country or not all((shipping.get('name'), address.get('city'),
                               address.get('line1'), address.get('postal_code'))):
        raise ValueError('Incomplete postcard address')
    return {'recipientName': shipping['name'], 'addressLine1': address['line1'],
            'addressLine2': address.get('line2') or '', 'city': address['city'],
            'state': address.get('state') or '', 'zip': address['postal_code'],
            'country': country.name, 'countryiso': country.alpha_2}


def print_photo(path, expected_link):
    with Image.open(path) as source:
        if source.format != 'PNG' or source.size != (1800, 1200):
            raise ValueError('Unexpected postcard export')
        photo = ImageOps.pad(source.convert('RGB'), (1748, 1240), color='white')
    qr = zxingcpp.read_barcode(photo, formats=zxingcpp.BarcodeFormat.QRCode)
    if not qr or qr.text != expected_link:
        raise ValueError('Postcard instruction QR mismatch')
    buffer = io.BytesIO()
    photo.save(buffer, format='PNG')
    return buffer.getvalue()


async def export_photo(generation_id, key):
    async with async_playwright() as playwright:
        browser_env = {name: os.environ[name] for name in ('HOME', 'PATH', 'LANG', 'TMPDIR', 'DISPLAY')
                       if name in os.environ}
        browser = await playwright.chromium.launch(args=['--enable-unsafe-swiftshader'], env=browser_env)
        try:
            page = await browser.new_page(service_workers='block')
            hosts = {'brickbuilder.ai', 'www.brickbuilder.ai', 'brickai-backend-production.up.railway.app',
                     'api.brickbuilder.ai', urlsplit(os.getenv('SUPABASE_URL', '')).hostname}

            async def artwork_requests(route):
                url = urlsplit(route.request.url)
                if url.scheme == 'https' and url.hostname in hosts:
                    await route.continue_()
                else:
                    await route.abort()

            await page.context.route('**/*', artwork_requests)
            page.set_default_timeout(90_000)
            await page.goto(instruction_link(generation_id, key, postcard=True), wait_until='domcontentloaded')
            await page.get_by_role('button', name='About the instructions post card').click()
            async with page.expect_download() as download:
                await page.get_by_role('button', name='Download postcard front (PNG)').click()
            path = await (await download.value).path()
            return await asyncio.to_thread(print_photo, Path(path), instruction_link(generation_id, key))
        finally:
            await browser.close()


async def place_order(http, token, photo, destination):
    response = await http.post(API + 'place_order', data={
        'api_key': os.environ['MYPOSTCARD_API_KEY'], 'auth_token': token,
        'campaign_id': os.environ['MYPOSTCARD_CAMPAIGN_ID'], 'product_code': 'J9GCU',
        'image_type': 'png', 'lang': 'en', 'email': 'jake@brickbuilder.ai', 'notification': '1',
        'job_data': json.dumps({'job_details': {'text': MESSAGE, 'textColor': 'black',
                                                'framecolor': 'clearframe'}, 'recipients': [destination]}),
    }, files={'photo': ('postcard.png', photo, 'image/png')})
    response.raise_for_status()
    receipt = response.json()
    job_id = int(receipt['job_id'])
    if response.status_code not in (200, 201) or receipt.get('success') is not True or job_id <= 0:
        raise ValueError('Missing postcard confirmation')
    return job_id


def pending(query):
    return (query.eq('postcard_status', 'pending').eq('cancelled', False)
            .or_('fulfilled.is.null,fulfilled.eq.false').is_('postcard_job_id', 'null')
            .eq('shipping_info->>instructions_postcard', 'true'))


async def deliver_one(client):
    now = datetime.now(timezone.utc)
    orders = client.table('orders')
    ready = pending(orders.select('id,postcard_attempts'))
    rows = await execute_query(ready.lte('postcard_available_at', now.isoformat())
                               .order('postcard_available_at').limit(1))
    if not rows.data:
        # A process can stop after the binding request and before saving its receipt.
        stale = await execute_query(orders.update({'postcard_status': 'review'})
                                    .eq('postcard_status', 'submitting')
                                    .lt('postcard_available_at', (now - timedelta(minutes=10)).isoformat()))
        for row in stale.data:
            await notify_review(row['id'], True)
        return False
    candidate = rows.data[0]
    order_id = candidate['id']
    attempt = candidate['postcard_attempts'] + 1
    # Reserve preparation for ten minutes. A crashed renderer can be reclaimed.
    claimed = await execute_query(pending(orders.update({
        'postcard_attempts': attempt,
        'postcard_available_at': (now + timedelta(minutes=10)).isoformat(),
    })).eq('id', order_id).eq('postcard_attempts', attempt - 1))
    if not claimed.data:
        return False
    order = claimed.data[0]
    submitted = False
    try:
        key = postcard_key(order['stripe_session_id'])
        if instruction_key_hash(key) != order['instructions_key_hash']:
            raise ValueError('Order instruction key changed')
        shipping = order['shipping_info']
        if shipping.get('instructions_postcard') is not True or shipping.get('instructions_postcard_size') != '6x4in':
            raise ValueError('Unexpected postcard selection')
        recipient(shipping)
        photo = await export_photo(order['generation_id'], key)
        async with httpx.AsyncClient(timeout=45) as http:
            auth = await http.post(API + 'auth', data={
                'api_key': os.environ['MYPOSTCARD_API_KEY'], 'username': os.environ['MYPOSTCARD_USERNAME'],
                'password': os.environ['MYPOSTCARD_PASSWORD'],
            })
            auth.raise_for_status()
            token = auth.json()['auth_token']
            if not token:
                raise ValueError('Missing postcard authorization')
            if order.get('stripe_payment_intent'):
                intent = await stripe.PaymentIntent.retrieve_async(
                    order['stripe_payment_intent'], expand=['latest_charge'], api_key=os.environ['STRIPE_SECRET_KEY_LIVE'])
                charge = intent.get('latest_charge') or {}
                if (intent.get('status') != 'succeeded' or not charge.get('paid')
                        or charge.get('amount_refunded') or charge.get('disputed')):
                    raise ValueError('Payment no longer eligible')

            # Only the current lease holder may cross the irreversible boundary.
            marked = await execute_query(pending(orders.update({'postcard_status': 'submitting'}))
                                         .eq('id', order_id).eq('postcard_attempts', attempt)
                                         .eq('instructions_key_hash', order['instructions_key_hash']))
            if not marked.data:
                return False
            submitted = True
            destination = recipient(marked.data[0]['shipping_info'])
            job_id = await place_order(http, token, photo, destination)
        logger.info('MyPostcard confirmed order %s, job %s', order_id, job_id)
        for retry in range(3):
            try:
                await execute_query(orders.update({'postcard_status': 'sent', 'postcard_job_id': job_id})
                                    .eq('id', order_id).eq('postcard_status', 'submitting'))
                break
            except Exception:
                if retry == 2:
                    raise
                await asyncio.sleep(2 ** retry)
    except Exception as exc:
        logger.warning('Postcard order %s attempt %s failed (%s)', order_id, attempt, type(exc).__name__)
        if submitted or attempt >= 4:
            changed = await execute_query(orders.update({'postcard_status': 'review'}).eq('id', order_id)
                                .eq('postcard_attempts', attempt)
                                .eq('postcard_status', 'submitting' if submitted else 'pending'))
            if changed.data:
                await notify_review(order_id, submitted)
    return True


async def notify_review(order_id, submitted):
    if not os.getenv('RESEND_API_KEY'):
        return
    state = ('MyPostcard may have received the submission. Check the B2B receipts before retrying.'
             if submitted else 'Postcard preparation failed before submission.')
    async with httpx.AsyncClient(timeout=20) as http:
        response = await http.post('https://api.resend.com/emails', headers={
            'Authorization': 'Bearer ' + os.environ['RESEND_API_KEY'],
            'Idempotency-Key': f'postcard-review/{order_id}',
        }, json={'from': 'BrickBuilder <no-reply@info.brickbuilder.ai>', 'to': ['jake@brickbuilder.ai'],
                 'subject': f'BrickBuilder order {order_id} postcard needs review', 'text': state})
        response.raise_for_status()


def start_postcard_worker(client):
    if not client or not postcard_enabled():
        return None

    async def run():
        while True:
            try:
                if await deliver_one(client):
                    continue
            except Exception as exc:
                logger.warning('Postcard queue unavailable (%s)', type(exc).__name__)
            await asyncio.sleep(30)

    return asyncio.create_task(run())
