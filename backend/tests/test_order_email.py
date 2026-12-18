from pathlib import Path

import pytest

from src.utils.order_email import order_email_content
from src.utils.shipping_email import shipping_email_content


@pytest.mark.parametrize('pet', ['pip', 'nib', 'clik'])
def test_confirmation_includes_model_preview_and_selected_pet(pet):
    content = order_email_content(12, 'model/123', {'name': 'Moon <Rocket>', 'preview_image_url': 'https://example.com/preview.png?a=1&b=2'}, pet)
    html = content['html']
    assert 'Moon &lt;Rocket&gt;' in html
    assert 'https://example.com/preview.png?a=1&amp;b=2' in html
    assert f'/pets/email/{pet}.png' in html
    assert Path(f'../frontend/public/pets/email/{pet}.png').read_bytes().startswith(b'\x89PNG')
    assert 'id=model%2F123&amp;exact=1&amp;instructions=1' in html
    assert 'View your model: https://brickbuilder.ai/?id=model%2F123&exact=1' in content['text']


@pytest.mark.parametrize('preview', [None, '', 'javascript:alert(1)', 'data:image/png;base64,abc', 'http://example.com/x', 'https://[broken'])
def test_missing_or_unsafe_preview_keeps_links_without_broken_image(preview):
    content = order_email_content('<unsafe>', 'g', {'preview_image_url': preview}, '../bad')
    assert '<img' not in content['html']
    assert '&lt;unsafe&gt;' in content['html']
    assert 'View building instructions' in content['html']


MODEL_ID = '84167665-0dc7-4088-a76f-96007dc98373'
TRACKING_URL = 'https://t.17track.net/en#nums=YT2633501002174876'
MODEL = {'generation_id': MODEL_ID, 'name': 'Olive <Cicada>',
         'preview_image_url': 'https://example.com/cicada.png?a=1&b=2'}


@pytest.mark.parametrize('stage,subject', [
    ('tracking_available', 'Your BrickBuilder order #135 has shipped'),
    ('out_for_delivery', 'Your BrickBuilder order #135 is out for delivery'),
    ('delivered', 'Your BrickBuilder order #135 was delivered'),
])
def test_shipping_emails_include_model_preview_link_and_tracking(stage, subject):
    delivery_model = dict(MODEL, instruction_key='a' * 43)
    message = shipping_email_content(135, stage, TRACKING_URL, [delivery_model],
                                     delivery_detail='Left at <mailbox>.')
    model_url = f'https://brickbuilder.ai/?id={MODEL_ID}&amp;exact=1'
    instructions_url = model_url + '&amp;instructions=1#access=' + 'a' * 43
    html = message['html']
    assert message['subject'] == subject
    assert message['reply_to'] == 'support@brickbuilder.ai'
    assert f'href="{TRACKING_URL}"' in html
    assert 'Tracking number YT2633501002174876' in html
    assert 'https://example.com/cicada.png?a=1&amp;b=2' in html
    assert 'Olive &lt;Cicada&gt;' in html
    assert f'href="{model_url}"' in html
    assert '/pets/email/pip.png' in html
    if stage == 'delivered':
        assert html.index(f'href="{instructions_url}"') < html.index(f'href="{model_url}"')
        assert message['text'].index('View building instructions:') < message['text'].index('View your model:')
        assert 'Left at &lt;mailbox&gt;.' in html
    else:
        assert 'View building instructions' not in html
        assert '#access=' not in html
        assert 'mailbox' not in html


def test_delivered_email_supports_older_orders_without_an_access_key():
    html = shipping_email_content(135, 'delivered', TRACKING_URL, [MODEL])['html']
    assert f'id={MODEL_ID}&amp;exact=1&amp;instructions=1"' in html
    assert '#access=' not in html


@pytest.mark.parametrize('overrides', [
    {'tracking_url': 'https://t.17track.net/en'},
    {'tracking_url': 'https://other.example/en#nums=YT2633501002174876'},
    {'models': []},
    {'models': [dict(MODEL, generation_id='another model')]},
    {'models': [dict(MODEL, preview_image_url='javascript:alert(1)')]},
    {'models': [dict(MODEL, instruction_key='bad-key')]},
])
def test_shipping_email_rejects_invalid_order_assets(overrides):
    args = dict(order_id=135, stage='delivered', tracking_url=TRACKING_URL, models=[MODEL])
    with pytest.raises(ValueError):
        shipping_email_content(**(args | overrides))


def test_delivery_email_keeps_each_bundled_model_with_its_own_instructions():
    second_id = '1fc45040-0c10-4300-9914-9464d55ed92b'
    models = [MODEL, {'generation_id': second_id, 'name': 'Dog', 'preview_image_url': 'https://example.com/dog.png'}]
    html = shipping_email_content(135, 'delivered', TRACKING_URL, models)['html']
    for model_id in (MODEL_ID, second_id):
        model_url = f'https://brickbuilder.ai/?id={model_id}&amp;exact=1'
        assert html.index(f'href="{model_url}&amp;instructions=1"') < html.index(f'href="{model_url}"')
    assert 'https://example.com/dog.png' in html
