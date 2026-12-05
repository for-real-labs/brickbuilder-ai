"""Durable operational email to the BrickBuilder owner."""
import asyncio
import hashlib
import logging
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

import httpx

from . import auth
from .database import execute_query

logger = logging.getLogger(__name__)


def production():
    return os.getenv('RAILWAY_ENVIRONMENT_NAME') == 'production' and os.getenv('API_MODE') == 'production'


def email_detail(row):
    detail = row['detail']
    if row['subject'] not in ('Generation failed', 'Pip validation failed') or not detail.startswith('Reason: '):
        return detail
    reason, separator, links = detail.partition('\n\n')
    # Provider errors can echo credentials or signed storage URLs. Keep the job link below the reason.
    reason = re.sub(r'https?://\S+', '[URL omitted]', reason)
    reason = re.sub(r'(?i)\bBearer +[^\s,;]+|\bsk-[\w-]+', '[redacted]', reason)
    reason = re.sub(r"""(?i)(["']?(?:api[_-]?key|access[_-]?token|password|secret)["']?\s*[:=]\s*)("[^"]*"|'[^']*'|[^\s,;]+)""",
                    r'\1[redacted]', reason)
    return reason[:1608] + separator + links


async def send(row):
    key = hashlib.sha256(row['incident'].encode()).hexdigest()
    async with httpx.AsyncClient(timeout=15) as http:
        response = await http.post('https://api.resend.com/emails', headers={
            'Authorization': 'Bearer ' + os.environ['RESEND_API_KEY'], 'Idempotency-Key': 'owner-failure/' + key,
        }, json={'from': 'BrickBuilder <no-reply@info.brickbuilder.ai>', 'to': ['jake@brickbuilder.ai'],
                 'subject': 'BrickBuilder: ' + row['subject'], 'text': email_detail(row)})
        response.raise_for_status()
        if not response.json().get('id'):
            raise ValueError('Missing email receipt')


async def report(subject, detail, incident=None):
    if not production():
        return
    row = {'incident': incident or str(uuid4()), 'subject': subject, 'detail': detail}
    try:
        await execute_query(auth.supabase_client.table('owner_failure_alerts').upsert(
            row, on_conflict='incident', ignore_duplicates=True))
    except Exception:
        # Order storage itself may be down. Use the same email key on either path.
        try:
            await send(row)
        except Exception as exc:
            logger.error('Owner alert could not be queued or emailed (%s)', type(exc).__name__)
            return False
    return True


async def deliver_one(client):
    result = await execute_query(client.rpc('claim_owner_failure_alert', {}))
    if not result.data:
        return False
    row = result.data[0]
    await send(row)
    await execute_query(client.table('owner_failure_alerts').update({
        'sent_at': datetime.now(timezone.utc).isoformat()
    }).eq('incident', row['incident']).eq('lease', row['lease']))
    return True


def start_owner_alert_worker(client):
    if not client or not production():
        return None

    async def run():
        while True:
            try:
                if await deliver_one(client):
                    continue
            except Exception as exc:
                logger.warning('Owner failure email delivery unavailable (%s)', type(exc).__name__)
            await asyncio.sleep(15)

    return asyncio.create_task(run())
