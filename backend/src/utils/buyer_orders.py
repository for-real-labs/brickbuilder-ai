"""Buyer-scoped order history, including purchases of other builders' models."""
import re

from .database import execute_query


def owns_order(identity, account, email, guest=None):
    user_id = identity.get('user_id')
    if not user_id or identity.get('is_developer'):
        return False
    if account:
        return bool(identity.get('authenticated') and account == user_id)
    if not identity.get('authenticated'):
        return bool(guest and guest == user_id)
    account_email = (identity.get('user_email') or '').strip()
    return bool(account_email and email and email.strip().casefold() == account_email.casefold())


async def buyer_order_rows(client, identity, fields):
    user_id = identity.get('user_id')
    if not user_id or identity.get('is_developer'):
        return
    aliases = ('buyer:shipping_info->>buyer_account_id,email:shipping_info->>email,'
               'guest_buyer:shipping_info->>buyer_guest_id')

    def query():
        return client.table('orders').select(f'{fields},{aliases}').order('id', desc=True)

    if identity.get('authenticated'):
        searches = [query().eq('shipping_info->>buyer_account_id', user_id)]
        email = (identity.get('user_email') or '').strip()
        if email:
            pattern = re.sub(r'([\\%_])', r'\\\1', email)
            searches.append(query().is_('shipping_info->>buyer_account_id', 'null').ilike('shipping_info->>email', pattern))
    else:
        searches = [query().eq('shipping_info->>buyer_guest_id', user_id)]

    for search in searches:
        offset = 0
        while True:
            rows = (await execute_query(search.range(offset, offset + 99))).data or []
            for row in rows:
                # The local database adapter returns the underlying JSON document.
                shipping = row.get('shipping_info') or {}
                if owns_order(identity, row.get('buyer', shipping.get('buyer_account_id')),
                              row.get('email', shipping.get('email')), row.get('guest_buyer', shipping.get('buyer_guest_id'))):
                    yield row
            if len(rows) < 100:
                break
            offset += len(rows)
