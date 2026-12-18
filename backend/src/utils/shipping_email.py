"""Render a verified shipping update. The CLI reads JSON from stdin and does not send mail."""
import json
import re
import sys
from html import escape
from urllib.parse import urlencode
from uuid import UUID

from .order_email import model_preview_image, order_email_button, render_order_email

SUPPORT_ADDRESS = 'support@brickbuilder.ai'
TRACKING_URL_PATTERN = r'https://t\.17track\.net/en#nums=([A-Z0-9]{8,40})'
TRACKING_AVAILABLE = 'tracking_available'
OUT_FOR_DELIVERY = 'out_for_delivery'
DELIVERED = 'delivered'

STAGES = {
    TRACKING_AVAILABLE: (
        'has shipped', 'Tracking is available!',
        'You can follow your package using the tracking link below.',
    ),
    OUT_FOR_DELIVERY: (
        'is out for delivery', 'Your order is out for delivery!',
        'Your carrier has marked your package out for delivery.',
    ),
    DELIVERED: (
        'was delivered', 'Your order was delivered!',
        'Your carrier marked your package delivered. If you can’t find it, reply to this email and we’ll help.',
    ),
}


def _model_card(model, delivered):
    generation_id = str(UUID(model['generation_id']))
    title = ' '.join((model.get('name') or 'Your custom brick model').split())[:120]
    image = model_preview_image(model.get('preview_image_url') or '', title)
    if not image:
        raise ValueError('A verified model preview is required.')
    model_url = 'https://brickbuilder.ai/?' + urlencode({'id': generation_id, 'exact': '1'})
    links = []
    if delivered:
        key = model.get('instruction_key')
        if key is not None and not re.fullmatch(r'[A-Za-z0-9_-]{43}', key):
            raise ValueError('Invalid order instruction key.')
        instructions_url = model_url + '&instructions=1'
        if key:
            instructions_url += '#access=' + key
        links.append(('View building instructions', instructions_url, '#ef4444'))
    links.append(('View your model', model_url, '#1e293b'))
    buttons = ''.join(order_email_button(*link) for link in links)
    html = f'''<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f8fafc;border-radius:12px;margin-bottom:16px;">
<tr><td style="padding:12px;">{image}<h2 style="margin:16px 4px 8px;font-size:20px;line-height:1.4;overflow-wrap:anywhere;">{escape(title)}</h2></td></tr>
<tr><td style="padding:0 12px;"><table role="presentation" width="100%" cellspacing="0" cellpadding="0">{buttons}</table></td></tr></table>'''
    return html, [title, *(f'{label}: {url}' for label, url, _ in links)]


def shipping_email_content(order_id, stage, tracking_url, models, *, delivery_detail=None):
    order_number = str(order_id)
    if not order_number.isascii() or not order_number.isdecimal() or int(order_number) < 1:
        raise ValueError('A valid BrickBuilder order number is required.')
    tracking = re.fullmatch(TRACKING_URL_PATTERN, tracking_url)
    if not tracking:
        raise ValueError('A verified 17TRACK parcel URL is required.')
    if stage not in STAGES or not models:
        raise ValueError('A shipping stage and at least one verified model are required.')

    status, heading, message = STAGES[stage]
    subject = f'Your BrickBuilder order #{order_number} {status}'
    delivered = stage == DELIVERED
    detail = ' '.join((delivery_detail or '').split())[:200] if delivered else ''
    tracking_label = 'View delivery details' if delivered else 'Track your package'
    tracking_html = f'''<table role="presentation" width="100%" cellspacing="0" cellpadding="0">
{order_email_button(tracking_label, tracking_url, '#1e293b' if delivered else '#ef4444')}</table>
<p style="margin:0 0 16px;color:#64748b;font-size:13px;">Tracking number {tracking[1]}</p>'''
    tracking_text = [f'{tracking_label}: {tracking_url}', f'Tracking number {tracking[1]}']
    cards = [_model_card(model, delivered) for model in models]
    model_html = ''.join(html for html, _ in cards)
    model_text = [line for _, lines in cards for line in lines]
    detail_html = f'<p style="margin:0 0 16px;color:#475569;line-height:1.6;">{escape(detail)}</p>' if detail else ''
    sections = model_html + tracking_html if delivered else tracking_html + model_html
    content = f'''<h1 style="margin:0 0 12px;font-size:28px;line-height:1.2;">{heading}</h1>
<p style="margin:0 0 8px;color:#64748b;font-size:14px;">Order #{order_number}</p>
<p style="margin:0 0 16px;color:#475569;font-size:16px;line-height:1.7;">{message}</p>
{detail_html}{sections}'''
    text_sections = model_text + tracking_text if delivered else tracking_text + model_text
    text = '\n'.join([subject, '', message, *([detail] if detail else []), '', *text_sections,
                      '', 'Happy building!', 'The BrickBuilder Team', f'Support: {SUPPORT_ADDRESS}'])
    return {'subject': subject, 'html': render_order_email(subject, message, content, 'pip'),
            'text': text, 'reply_to': SUPPORT_ADDRESS}


if __name__ == '__main__':
    try:
        print(json.dumps(shipping_email_content(**json.load(sys.stdin))))
    except (KeyError, TypeError, ValueError):
        sys.exit('Could not render the shipping email. Check the verified order, tracking and model inputs.')
