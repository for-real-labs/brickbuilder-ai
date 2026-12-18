"""Email-safe, responsive order confirmation rendering."""
import json
from html import escape
from urllib.parse import urlencode, urlsplit

PET_NAMES = {'pip': 'Pip', 'nib': 'Nib', 'clik': 'Clik'}


def is_safe_preview(preview):
    try:
        parsed = urlsplit(preview)
        return parsed.scheme == 'https' and bool(parsed.hostname) and not parsed.username
    except (ValueError, TypeError):
        return False


def model_preview_image(preview, title):
    if not is_safe_preview(preview):
        return ''
    return f'<img src="{escape(preview, quote=True)}" alt="{escape(title, quote=True)} model preview" width="536" style="display:block;width:100%;max-width:536px;height:auto;border:0;border-radius:12px;">'


def order_email_button(label, url, color):
    return f'<tr><td align="center" bgcolor="{color}" style="border-radius:8px;"><a href="{escape(url, quote=True)}" style="display:block;padding:16px 12px;background:{color};color:#ffffff;text-decoration:none;border-radius:8px;font-size:16px;line-height:1.4;font-weight:bold;">{label}</a></td></tr><tr><td height="12"></td></tr>'


def order_email_content(order_id, generation_id, generation, pet_id=None, *, instruction_key=None, cart_kits=()):
    from .instruction_links import instruction_link

    model_url = 'https://brickbuilder.ai/?' + urlencode({'id': generation_id, 'exact': '1'})
    instructions_url = instruction_link(generation_id, instruction_key) if instruction_key else model_url + '&instructions=1'
    title = ' '.join(str(generation.get('name') or 'Your custom brick model').split())[:120]
    image = model_preview_image(generation.get('preview_image_url') or '', title)
    buttons = ''
    for label, url, color in [('View your model', model_url, '#1e293b'), ('View building instructions', instructions_url, '#ef4444')]:
        buttons += order_email_button(label, url, color)
    cart_links = []
    for kit_id, kit_name, quantity in cart_kits:
        label = f"{quantity} × {' '.join(kit_name.split())[:120]}"
        url = instruction_link(kit_id, instruction_key)
        cart_links.append((label, url))
    if cart_links:
        buttons = ''.join(
            f'<tr><td style="padding:8px 4px;"><strong>{escape(label)}</strong><br>'
            f'<a href="{escape(url, quote=True)}">View building instructions</a></td></tr>'
            for label, url in cart_links
        )
    text_links = ('\n'.join(f"{label}: {url}" for label, url in cart_links) if cart_links else
                  f"View your model: {model_url}\nView building instructions: {instructions_url}")
    content = f'''<h1 style="margin:0 0 12px;font-size:28px;line-height:1.2;">Order confirmed!</h1>
<p style="margin:0 0 24px;color:#475569;font-size:16px;line-height:1.7;">We've received your order. Please allow <strong>8–12 business days</strong> for your bricks to arrive.</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f8fafc;border-radius:12px;"><tr><td style="padding:12px;">{image}
<h2 style="margin:16px 4px 8px;font-size:20px;line-height:1.4;overflow-wrap:anywhere;">{escape(title)}</h2>
<p style="margin:0 4px 12px;color:#64748b;font-size:13px;overflow-wrap:anywhere;">Order #{escape(str(order_id))}</p></td></tr></table>
<p style="margin:24px 0 16px;color:#475569;font-size:15px;line-height:1.6;">Take another look at your model or open your step-by-step building instructions.</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0">{buttons}</table>'''
    html = render_order_email('Your BrickBuilder order is confirmed',
                              'Your bricks are one step closer. Explore your model and building instructions.',
                              content, pet_id)
    return {'html': html, 'text': f"Order confirmed!\n\n{title}\nOrder #{order_id}\n\nPlease allow 8–12 business days for your bricks to arrive.\n\n{text_links}\n\nHappy building!\nThe BrickBuilder Team\nSupport: support@brickbuilder.ai",
            'reply_to': 'support@brickbuilder.ai'}


def render_order_email(title, preheader, content, pet_id):
    pet = ''
    if pet_id in PET_NAMES:
        name = PET_NAMES[pet_id]
        pet = f'''<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin-top:24px;background:#fff7ed;border-radius:12px;">
<tr><td width="96" style="padding:16px 0 16px 12px;"><img src="https://brickbuilder.ai/pets/email/{pet_id}.png" alt="{name}, your building buddy" width="84" style="display:block;width:84px;height:auto;border:0;"></td>
<td style="padding:16px 16px 16px 8px;color:#475569;font-size:14px;line-height:1.6;"><strong style="color:#1e293b;">{name} is ready to build with you.</strong><br>A little imagination. A lot of possibilities.</td></tr></table>'''
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)}</title></head>
<body style="margin:0;padding:0;background:#f8fafc;font-family:Arial,Helvetica,sans-serif;color:#1e293b;">
<div style="display:none;max-height:0;overflow:hidden;mso-hide:all;">{escape(preheader)}</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f8fafc;"><tr><td align="center" style="padding:32px 12px;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;">
<tr><td align="center" style="padding:0 0 24px;font-size:30px;letter-spacing:-1px;font-weight:800;"><span style="color:#ef4444;">BRICK</span>BUILDER</td></tr>
<tr><td style="background:#ffffff;border:1px solid #e2e8f0;border-top:6px solid #ef4444;border-radius:16px;padding:28px 20px;">
<p style="margin:0 0 12px;color:#ef4444;font-size:12px;font-weight:bold;letter-spacing:2px;">LET’S BUILD SOMETHING GREAT</p>
{content}
{pet}
<p style="margin:24px 0 0;color:#475569;font-size:15px;line-height:1.6;">Happy building!<br>The BrickBuilder Team</p>
</td></tr><tr><td align="center" style="padding:24px 12px;color:#64748b;font-size:13px;line-height:1.7;">Need a hand with your order?<br><a href="mailto:support@brickbuilder.ai" style="color:#ef4444;text-decoration:none;">support@brickbuilder.ai</a></td></tr>
</table></td></tr></table></body></html>'''


def _split_cents(total, weights):
    """Round cumulative shares so that the last line reconciles to Stripe exactly."""
    denominator = sum(weights)
    previous = cumulative = 0
    for weight in weights:
        cumulative += weight
        current = (total * cumulative + denominator // 2) // denominator
        yield current - previous
        previous = current


def owner_order_email(order_id, models, session, shipping_info):
    """One model link per kit. Stripe charges all kit parts as one line."""
    metadata = session.get('metadata') or {}
    total = session['amount_total']
    shipping = (session.get('shipping_cost') or {}).get('amount_total', int(metadata.get('shippingCents', 0)))
    postcard = shipping_info['receipt'].get('postcard_cents') or 0
    lines = (session.get('line_items') or {}).get('data') or []
    paid = lines[0]['amount_total'] if lines and 'amount_total' in lines[0] else total - shipping - postcard
    full = int(metadata.get('fullPartsCents', paid))
    member = int(metadata.get('memberDiscountCents', 0))
    weights = json.loads(metadata.get('kitPriceWeights', '[1]'))
    split = len(weights) == len(models) and sum(weights) > 0
    rows = []

    def row(label, cents):
        value = '' if cents is None else f'${cents / 100:,.2f}'
        rows.append(f'<tr><td style="padding:8px 0">{label}</td>'
                    f'<td align="right" style="white-space:nowrap">{value}</td></tr>')

    amounts = list(_split_cents(paid, weights)) if split else [None] * len(models)
    originals = list(_split_cents(full, weights)) if split else [None] * len(models)
    for (model_id, title, quantity), amount, original in zip(models, amounts, originals, strict=True):
        query = urlencode({'id': model_id, 'exact': '1'})
        label = f'<a href="https://brickbuilder.ai/?{escape(query)}">{quantity} × {escape(title)}</a>'
        if quantity > 1 and amount is not None and amount % quantity == 0 and not shipping_info.get('missing_parts_only'):
            label += f'<br><small>${amount // quantity / 100:,.2f} each</small>'
        if original is not None and original > amount:
            label += f'<br><small>${original / 100:,.2f} less ${(original - amount) / 100:,.2f} in discounts</small>'
        row(label, amount)
    if not split:
        row('Combined kits', paid)
    if member or full > paid:
        savings = [f'${full / 100:,.2f} before discounts']
        if member:
            savings.append(f'${member / 100:,.2f} member savings')
        if full - member > paid:
            savings.append(f'${(full - member - paid) / 100:,.2f} promo savings')
        row('<small>' + ' · '.join(savings) + '</small>', None)
    if postcard:
        row('Instructions postcard', postcard)
    method = shipping_info.get('shipping_method')
    row(f'{method.title()} shipping' if method else 'Shipping', shipping)
    row('<strong>Total paid</strong>', total)
    heading = 'Missing parts' if shipping_info.get('missing_parts_only') else 'Kits'
    return (f'<div style="font-family:Arial,sans-serif;max-width:560px">'
            f'<h2>Order #{escape(str(order_id))} · {heading}</h2>'
            f'<table style="width:100%;border-collapse:collapse">{"".join(rows)}</table></div>')
