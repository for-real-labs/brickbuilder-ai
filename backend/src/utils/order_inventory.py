"""Resolve an owned order's saved BOM without fetching arbitrary URLs."""
import asyncio
import logging
import re
from collections import Counter
from urllib.parse import unquote, urlparse

from fastapi import HTTPException

from .authorization import require_generation_access
from .database import execute_query
from .generation_storage import generation_storage
from .parts_catalog import parts_csv_inventory
from .parts_inventory import MAX_UPLOAD_BYTES, parse_inventory

logger = logging.getLogger(__name__)


async def inventory_from_order(order_id: int, auth_info: dict) -> dict:
    if not auth_info.get('user_id'):
        raise HTTPException(401, 'Sign in to view your previous orders.')
    try:
        result = await execute_query(generation_storage.client.table('orders')
            .select('id,generation_id,cancelled,parts_list_csv_url').eq('id', order_id).limit(1))
    except Exception:
        logger.exception('Order inventory lookup failed')
        raise HTTPException(503, 'Could not load this order. Please try again.') from None
    order = next(iter(result.data or []), None)
    if not order:
        raise HTTPException(404, 'Order not found')
    generation = await generation_storage.get_generation(order['generation_id'], include_deleted=True)
    if not generation:
        raise HTTPException(404, 'Order not found')
    require_generation_access(generation, auth_info)
    if order.get('cancelled'):
        raise HTTPException(409, 'This order was cancelled. Choose another order or upload a parts list.')

    data = await _order_csv(order['generation_id'], order.get('parts_list_csv_url'))
    try:
        inventory = await asyncio.to_thread(parse_inventory, 'order.csv', data)
        inventory.name = f"{generation.get('name') or generation.get('prompt') or 'Your model'} (Order #{order_id})"[:200]
        inventory.source = 'order'
        # Revalidate the generated label as well as the stored quantities.
        inventory = type(inventory).model_validate(inventory.model_dump())
    except ValueError:
        raise HTTPException(422, 'This order’s saved parts list could not be read exactly. Upload its original parts list instead.') from None
    return {'inventory': inventory.model_dump(), 'unavailable': []}


async def _order_csv(generation_id, url):
    # Use the snapshot recorded at checkout, never a later version of the model.
    path = unquote(urlparse(url or '').path)
    markers = ('/storage/v1/object/public/generations/', '/local-storage/generations/')
    relative = next((path.split(marker, 1)[1] for marker in markers if marker in path), '')
    if (not relative.startswith(f"generations/{generation_id}/")
            or '..' in relative.split('/') or '\\' in relative or not relative.endswith('.csv')):
        raise HTTPException(422, 'This order has no saved parts list. Upload its original parts list instead.')
    try:
        data = await asyncio.to_thread(generation_storage.client.storage.from_('generations').download, relative)
    except Exception:
        logger.warning('Saved order parts list unavailable for generation %s', generation_id)
        raise HTTPException(503, 'This order’s parts list is unavailable. Try again or upload it manually.') from None
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, 'This order’s parts list exceeds the 16 MB upload limit.')
    return data


async def _buyer_orders(identity):
    user_id = identity.get('user_id')
    if not identity.get('authenticated') or identity.get('is_anonymous') or not user_id or identity.get('is_developer'):
        raise HTTPException(401, 'Sign in to use parts from previous orders.')
    email = (identity.get('user_email') or '').strip()
    fields = ('id,generation_id,generations(name),parts_list_csv_url,cancelled,buyer:shipping_info->>buyer_account_id,'
              'email:shipping_info->>email,units:shipping_info->>model_quantity')

    def query():
        return generation_storage.client.table('orders').select(fields).order('id')
    searches = [query().eq('shipping_info->>buyer_account_id', user_id)]
    if email:
        # Escape PostgREST LIKE wildcards. Check the actual email again before using the order.
        pattern = re.sub(r'([\\%_])', r'\\\1', email)
        searches.append(query().is_('shipping_info->>buyer_account_id', 'null').ilike('shipping_info->>email', pattern))
    for search in searches:
        offset = 0
        while True:
            rows = (await execute_query(search.range(offset, offset + 99))).data or []
            for row in rows:
                buyer = row.get('buyer')
                legacy_match = not buyer and email and (row.get('email') or '').casefold() == email.casefold()
                if not row.get('cancelled') and (buyer == user_id or legacy_match):
                    yield row
            if len(rows) < 100:
                break
            offset += len(rows)


async def purchased_inventory(identity, selected_order_ids=None):
    """Combine paid order snapshots, counting each purchase once even when kits share parts."""
    owned = Counter()
    orders = []
    selected = None if selected_order_ids is None else set(selected_order_ids)
    async for order in _buyer_orders(identity):
        orders.append({'id': order['id'], 'name': (order.get('generations') or {}).get('name')})
        if selected is not None and order['id'] not in selected:
            continue
        url = order.get('parts_list_csv_url')
        if not url:
            # Early checkouts referenced only the exact purchased generation.
            generation = await generation_storage.get_generation(order['generation_id'], include_deleted=True)
            url = (generation or {}).get('parts_list_csv_url')
        data = await _order_csv(order['generation_id'], url)
        text = data.decode('utf-8-sig')
        # Early exports appended two spreadsheet summary rows after the parts.
        text = re.split(r'^Total qty,Total Weight,', text, maxsplit=1, flags=re.MULTILINE)[0]
        parts = parts_csv_inventory(text)
        if not parts:
            raise ValueError('Empty order parts list')
        # Checkout snapshots already contain the combined quantities for every kit.
        units = 1 if '/order_parts_' in url else int(order.get('units') or 1)
        owned.update({part: count * units for part, count in parts.items()})
    if selected and selected.difference(order['id'] for order in orders):
        raise HTTPException(409, 'One of your selected orders is no longer available.')
    return owned, sorted(orders, key=lambda order: order['id'], reverse=True)


async def purchased_parts(identity):
    owned, _ = await purchased_inventory(identity)
    return owned
