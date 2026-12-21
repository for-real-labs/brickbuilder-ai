"""Authenticate the original supplier even when Gmail forwards through Resend."""
import re
from datetime import timezone
from email import policy
from email.parser import BytesParser

import dkim

DOMAIN = 'email.send.brickwith.com'


def parse_notice(raw, mailbox):
    message = BytesParser(policy=policy.default).parsebytes(raw)
    if any(len(message.get_all(key, [])) != 1 for key in ('Subject', 'From', 'Date', 'To')):
        return None
    if ([a.addr_spec.lower() for a in message['From'].addresses] != ['noreply@' + DOMAIN]
            or [a.addr_spec.lower() for a in message['To'].addresses] != [mailbox.lower()]):
        return None
    match = re.fullmatch(r'Order ([0-9]{18}) (shipped|delivered)\.?', str(message['Subject']))
    if not match:
        return None
    for index, signature in enumerate(message.get_all('DKIM-Signature', [])):
        fields = dict(part.strip().split('=', 1) for part in signature.split(';') if '=' in part)
        signed = {name.strip().lower() for name in fields.get('h', '').split(':')}
        if (fields.get('d') == DOMAIN and 'l' not in fields
                and {'subject', 'from', 'to', 'date'} <= signed
                and dkim.DKIM(raw, timeout=3).verify(idx=index)):
            break
    else:
        raise ValueError('Unverified supplier signature')
    supplier_id, stage = match.groups()
    body = message.get_body(preferencelist=('plain', 'html'))
    text = ' '.join(re.sub('<[^>]+>', ' ', body.get_content()).split()) if body else ''
    phrase = 'has been shipped' if stage == 'shipped' else 'has been successfully delivered'
    if f'Your Brickwith order {supplier_id} {phrase}' not in text:
        raise ValueError('Inconsistent shipment notice')
    return supplier_id, stage, message['Date'].datetime.astimezone(timezone.utc)
