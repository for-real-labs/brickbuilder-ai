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
from . import stripe_accounts

import stripe
import zxingcpp
from PIL import Image, ImageOps
from playwright.async_api import async_playwright

from . import owner_alerts
from .database import execute_query
from .instruction_links import instruction_key_hash, instruction_link

logger = logging.getLogger(__name__)
API = 'https://www.mypostcard.com/api/v1/'
# MyPostcard assigned these campaigns to BrickBuilder's B2B Print API account.
PREPAID_CAMPAIGN = '382'
SANDBOX_CAMPAIGN = '377'
MESSAGE = ("Your bricks will arrive shortly if they haven't already. Please allow 8-12 business days. "
           "Contact support@brickbuilder.ai with any questions! Happy Building!")


def postcard_enabled():
    enabled = owner_alerts.production() and os.getenv('MYPOSTCARD_ENABLED') == 'true'
    if enabled and (len(os.getenv('MYPOSTCARD_LINK_SECRET', '')) < 32 or not all(
        os.getenv('MYPOSTCARD_' + name) for name in ('API_KEY', 'USERNAME', 'PASSWORD')
    )):
        logger.error('MyPostcard configuration incomplete; prepaid fulfillment needs review')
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
        if source.format != 'PNG' or source.size not in ((1748, 1240), (1800, 1200)):
            raise ValueError('Unexpected postcard export')
        photo = source.convert('RGB')
        # Older frontend deployments export a wider canvas with spare side margins.
        if photo.size == (1800, 1200):
            photo = ImageOps.fit(photo, (1748, 1240), method=Image.Resampling.LANCZOS)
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
        'campaign_id': PREPAID_CAMPAIGN if owner_alerts.production() else SANDBOX_CAMPAIGN,
        'product_code': 'J9GCU', 'job_option': 't6Ja0',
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
        await execute_query(orders.update({'postcard_status': 'review'})
                                    .eq('postcard_status', 'submitting')
                                    .lt('postcard_available_at', (now - timedelta(minutes=10)).isoformat()))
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
                    order['stripe_payment_intent'], expand=['latest_charge'], api_key=stripe_accounts.secret_key(shipping.get('stripe_account', stripe_accounts.LEGACY), live=True))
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
            await execute_query(orders.update({'postcard_status': 'review'}).eq('id', order_id)
                                .eq('postcard_attempts', attempt)
                                .eq('postcard_status', 'submitting' if submitted else 'pending'))
        else:
            await owner_alerts.report('Postcard preparation failed',
                                      f'Order {order_id}: {type(exc).__name__} before submission. The worker will retry.',
                                      f'postcard-preparation/{order_id}')
    return True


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
                await owner_alerts.report('Postcard fulfillment worker failed',
                    f'Postcard queue processing failed ({type(exc).__name__}). Check the production worker logs.',
                    f'postcard-worker/{datetime.now(timezone.utc).date()}')
            await asyncio.sleep(30)

    return asyncio.create_task(run())


async def check_postage(client, http):
    now = datetime.now(timezone.utc)
    orders = client.table('orders')
    due = await execute_query(orders.select('id,postcard_job_id,postcard_available_at').lte(
        'postcard_check_at', now.isoformat()).order('postcard_check_at').limit(50))
    by_date = {}
    for row in due.data:
        # This lease timestamp is ten minutes after the start of the purchase attempt.
        day = datetime.fromisoformat(row['postcard_available_at']).date()
        by_date.setdefault(day, []).append(row)
    for day, rows in by_date.items():
        response = await http.post(API + 'request_orders', data={
            'api_key': os.environ['MYPOSTCARD_API_KEY'], 'username': os.environ['MYPOSTCARD_USERNAME'],
            'password': os.environ['MYPOSTCARD_PASSWORD'], 'date_from': (day - timedelta(days=1)).isoformat(),
            'date_to': min(now.date(), day + timedelta(days=1)).isoformat(),
        })
        response.raise_for_status()
        statuses = {str(item['job_id']): str(item['status']).lower().strip() for item in response.json()['orders']}
        for row in rows:
            job = str(row['postcard_job_id'])
            status = statuses.get(job, 'missing')
            next_check = (now + timedelta(hours=6)).isoformat()
            if status == 'delivered':
                next_check = None
            elif status not in {'success', 'received', 'accepted', 'queued', 'pending', 'processing',
                                'printing', 'printed', 'sent', 'shipped', 'posted', 'dispatched'}:
                # Unknown supplier states deserve review as well. Never resubmit a purchased job.
                detail = f"Check MyPostcard job {job} for order {row['id']}. Supplier status: {status[:100]}."
                if await owner_alerts.report('Postcard delivery needs review', detail,
                                             f'postcard-status/{job}/{status[:100]}') is False:
                    continue
            await execute_query(orders.update({'postcard_check_at': next_check,
                                               'postcard_postage_status': status[:100]})
                                .eq('id', row['id']).eq('postcard_job_id', row['postcard_job_id']))


def start_postage_monitor(client):
    if not client or not postcard_enabled():
        return None

    async def run():
        async with httpx.AsyncClient(timeout=30) as http:
            while True:
                try:
                    await check_postage(client, http)
                except Exception as exc:
                    await owner_alerts.report('Postcard status check failed',
                        f'MyPostcard status lookup failed ({type(exc).__name__}). Monitoring will retry.',
                        f'postcard-monitor/{datetime.now(timezone.utc).date()}')
                await asyncio.sleep(300)

    return asyncio.create_task(run())
