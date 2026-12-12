import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.requests import getPrice
from src.utils.parts_catalog import PartsCatalog, PartsUnavailable
from src.utils.imported_kit import imported_inventory, estimated_inventory

PLACEMENT = '1 {} 0 0 0 1 0 0 0 1 0 0 0 1 {}'
RED = '0 !COLOUR Red CODE 4 VALUE #B40000 EDGE #333333'
FACE = '3 16 0 0 0 1 0 0 0 1 0'
CATALOG = PartsCatalog.from_csv(
    'part_id,color_id,name,sku,unit_price,weight_kg,max_quantity\n'
    '3001,4,Red Brick,red,0.20,0.003,5\n'
    '3001,1,Blue Brick,blue,0.15,0.003,100\n'
)


def test_counts_repeated_submodels_with_inherited_color_and_ignores_unused_sections():
    sub = PLACEMENT.format(4, 'Sub Model.ldr')
    child = PLACEMENT.format(16, '3001.dat')
    assert imported_inventory(f'0 FILE root.ldr\n{sub}\n{sub}\n0 FILE Sub Model.ldr\n{child}\n0 FILE unused.dat\n{child}') == {('3001', 4): 2}


def test_cannot_quote_custom_geometry_as_supplier_parts():
    with pytest.raises(PartsUnavailable):
        imported_inventory(f'0 FILE model.ldr\n{PLACEMENT.format(4, "3001.dat")}\n0 FILE 3001.dat')


@pytest.fixture
def packed_model(monkeypatch, tmp_path):
    monkeypatch.setenv('LDRAW_DIR', str(tmp_path))
    (tmp_path / 'parts').mkdir()
    (tmp_path / 'p').mkdir()
    (tmp_path / 'LDConfig.ldr').write_text(RED + '\n')
    (tmp_path / 'parts' / '3001.dat').write_text(PLACEMENT.format(16, 'face.dat') + '\n')
    (tmp_path / 'p' / 'face.dat').write_text(FACE + '\n')
    return '\n'.join([
        '0 FILE model.ldr', RED, PLACEMENT.format(4, '3001.dat'),
        '0 FILE 3001.dat', PLACEMENT.format(16, 'p/face.dat'),
        '0 FILE p/face.dat', FACE,
    ])


@pytest.mark.parametrize('original,replacement,error', [
    (RED, RED.replace('#B40000', '#00FF00'), 'Custom colors'),
    (FACE, FACE.replace('1 0 0', '2 0 0'), 'Custom or transformed geometry'),
    ('0 FILE p/face.dat', '0 FILE face.dat\n0 FILE p/face.dat', 'Conflicting embedded part'),
])
def test_packed_model_rejects_overrides_of_library_geometry_and_colors(packed_model, original, replacement, error):
    with pytest.raises(PartsUnavailable, match=error):
        imported_inventory(packed_model.replace(original, replacement))


def test_embedded_primitive_cannot_override_indirect_library_dependency(packed_model):
    body = packed_model.replace('0 FILE 3001.dat\n' + PLACEMENT.format(16, 'p/face.dat') + '\n', '')
    with pytest.raises(PartsUnavailable, match='Custom or transformed geometry'):
        imported_inventory(body.replace(FACE, FACE + '\n' + FACE))


def test_imported_studio_export_quotes_verified_parts_without_conversion(monkeypatch, packed_model):
    monkeypatch.setattr(getPrice.auth, 'LOCAL_DB_ENABLED', False)
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(
        get_generation=AsyncMock(return_value={'endpoint': 'uploadLdraw', 'status': 'completed', 'ldr_url': 'packed'}),
        download_file_from_storage=AsyncMock(return_value=packed_model.encode())))
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: CATALOG)
    monkeypatch.setattr(getPrice, 'get_member_discount_percent', AsyncMock(return_value=0))
    quote = asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='g'), {}))
    assert quote.conversion_credits is None
    assert quote.message == 'Exact catalog match'
    assert quote.total_parts == 1
    assert quote.total_price == .20


def test_estimate_keeps_exact_parts_and_can_use_a_mold_variant_but_never_a_partial_bom():
    assert estimated_inventory({('3001', 4): 5, ('3001a', 1): 1}, CATALOG) == {('3001', 4): 5, ('3001', 1): 1}
    assert estimated_inventory({('3001', 4): 5, ('99999', 4): 1}, CATALOG) is None


@pytest.mark.parametrize('identity', [{}, {'authenticated': True, 'user_id': 'other'}, {'authenticated': True, 'user_id': 'owner'}])
@pytest.mark.parametrize('color,credits,price', [(4, None, .20), (25, 20, .20)])
def test_price_checks_import_source_and_marks_substitutions_as_estimates(monkeypatch, color, credits, price, identity):
    monkeypatch.setattr(getPrice.auth, "LOCAL_DB_ENABLED", False)
    source = {'user_type': 'authenticated', 'user_id': 'owner', 'endpoint': 'uploadLdraw',
              'status': 'completed', 'ldr_url': 'saved-source'}
    monkeypatch.setattr(getPrice, 'generation_storage', SimpleNamespace(
        get_generation=AsyncMock(return_value=source),
        download_file_from_storage=AsyncMock(return_value=PLACEMENT.format(color, '3001.dat').encode())))
    monkeypatch.setattr(getPrice, 'get_supplier_catalog', lambda: CATALOG)
    monkeypatch.setattr(getPrice, 'get_member_discount_percent', AsyncMock(return_value=0))
    quote = asyncio.run(getPrice.get_price(getPrice.GetPriceRequest(generation_id='g'),
        identity))
    assert quote.conversion_credits == credits
    assert quote.total_price == price
