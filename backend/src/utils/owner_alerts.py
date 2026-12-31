"""Durable operational email to the BrickBuilder owner."""
import asyncio
import hashlib
import logging
import os
import re
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from postgrest.exceptions import APIError

from . import auth
from .database import execute_query
from .pip_drafts import VALIDATION_ADMIN_EMAIL

logger = logging.getLogger(__name__)
PIP_PREVIEW_FAILURE = 'Pip suggestions failed'
PIP_VALIDATION_SUCCESS = 'Pip validation succeeded'


def production():
    return os.getenv('RAILWAY_ENVIRONMENT_NAME') == 'production' and os.getenv('API_MODE') == 'production'


def email_detail(row):
    detail = row['detail']
    if row['subject'] not in ('Generation failed', 'Pip validation failed') or not detail.startswith('Reason: '):
        return detail
    reason, separator, links = detail.partition('\n\n')
    return redact(reason)[:1608] + separator + links


def redact(reason):
    # Provider errors and customer prompts can contain credentials or signed URLs.
    reason = re.sub(r'(?i)https?://\S+', '[URL omitted]', reason)
    reason = re.sub(r'(?i)\bBearer +[^\s,;]+|\bsk-[\w-]+', '[redacted]', reason)
    reason = re.sub(r"""(?i)(["']?(?:api[_-]?key|access[_-]?token|password|secret)["']?\s*[:=]\s*)("[^"]*"|'[^']*'|[^\s,;]+)""",
                    r'\1[redacted]', reason)
    return reason


async def send(row):
    key = hashlib.sha256(row['incident'].encode()).hexdigest()
    recipient = (VALIDATION_ADMIN_EMAIL if row['subject'] in (PIP_PREVIEW_FAILURE, PIP_VALIDATION_SUCCESS, "Pip assembly review")
                 else 'jake@brickbuilder.ai')
    message = {'from': 'BrickBuilder <no-reply@info.brickbuilder.ai>', 'to': [recipient],
               'subject': 'BrickBuilder: ' + row['subject'], 'text': email_detail(row)}
    if row.get('attachments'):
        message['attachments'] = row['attachments']
    async with httpx.AsyncClient(timeout=15) as http:
        response = await http.post('https://api.resend.com/emails', headers={
            'Authorization': 'Bearer ' + os.environ['RESEND_API_KEY'], 'Idempotency-Key': 'owner-failure/' + key,
        }, json=message)
        response.raise_for_status()
        if not response.json().get('id'):
            raise ValueError('Missing email receipt')


async def report(subject, detail, incident=None, *, attachments=None):
    if not production():
        return
    row = {'incident': incident or str(uuid4()), 'subject': subject, 'detail': detail}
    if attachments:
        row['attachments'] = attachments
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
    try:
        result = await execute_query(client.rpc('claim_owner_failure_alert', {'p_include_validation_success': True}))
    except APIError as exc:
        if exc.code != 'PGRST202':
            raise
        result = await execute_query(client.rpc('claim_owner_failure_alert', {}))
    if not result.data:
        return False
    row = result.data[0]
    await send(row)
    update = {'sent_at': datetime.now(timezone.utc).isoformat()}
    if row['subject'] == PIP_PREVIEW_FAILURE:
        update.update(attachments=None, detail='Pip suggestion report delivered.')
    await execute_query(client.table('owner_failure_alerts').update(update)
                        .eq('incident', row['incident']).eq('lease', row['lease']))
    return True


def start_owner_alert_worker(client):
    if not client or not production():
        return None

    async def run():
        next_digest = 0
        while True:
            now = asyncio.get_running_loop().time()
            if now >= next_digest:
                next_digest = now + 900
                try:
                    await execute_query(client.rpc("queue_pip_assembly_digest", {}))
                except Exception as exc:
                    logger.warning("Assembly digest unavailable (%s)", type(exc).__name__)
            try:
                if await deliver_one(client):
                    continue
            except Exception as exc:
                logger.warning('Owner failure email delivery unavailable (%s)', type(exc).__name__)
            await asyncio.sleep(15)

    return asyncio.create_task(run())
