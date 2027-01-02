import asyncio
import base64

import pytest
from pydantic import ValidationError

from src.requests.estimatePrice import EstimatePriceRequest
from src.requests.getPrice import calculate_price
from src.requests import getPrice as get_price_module
from src.requests.getPrice import GetPriceRequest
from src.utils.parts_catalog import PartsCatalog, parts_csv_inventory
from src.requests.ldrToMpd import LdrToMpdRequest, extract_last_step_from_ldr
from src.requests.textToBricks import TextToBricksRequest
from src.requests.updateImagePreview import UpdateImagePreviewRequest
from src.requests.updateUsername import UpdateUsernameRequest


CATALOG = "part_id,color_id,name,sku,unit_price,weight_kg\n3001,4,Brick 2 x 4,A,0.15,0.00219\n2456,4,Brick 2 x 6,B,0.22,0.003\n"


def test_parts_csv_preserves_colors_and_rejects_invalid_rows():
    csv_text = "LdrawId,LDrawColorId,Qty,Weight\n3001.dat,4,2,1.5\n3001.dat,4,3,1.5\n3001.dat,0,1,1.5\n"
    assert parts_csv_inventory(csv_text) == {("3001", 4): 5, ("3001", 0): 1}
    with pytest.raises(ValueError):
        parts_csv_inventory(csv_text + "3003.dat,4,nope,nope\n")


def test_calculate_price_uses_exact_colors_prices_and_supplier_weights():
    total, details, weight = calculate_price({("3001", 4): 4, ("2456", 4): 2}, PartsCatalog.from_csv(CATALOG))
    assert total == 1.04
    assert [detail.part_id for detail in details] == ["3001.dat", "2456.dat"]
    assert details[0].unit_price == 0.15
    assert weight == pytest.approx(4 * .00219 + 2 * .003)


@pytest.mark.parametrize("endpoint", ["llmToBricks", "claudeToBricks", "novaToBricks", "imageToBricks"])
def test_get_price_uses_supplier_prices_for_every_generation_mode(monkeypatch, endpoint):
    monkeypatch.setattr(get_price_module.auth, "LOCAL_DB_ENABLED", False)
    class FakeStorage:
        async def get_generation(self, _generation_id):
            return {"endpoint": endpoint, "parts_list_csv_url": "https://example.com/parts.csv"}

    async def fake_fetch(_url):
        return "LdrawId,LDrawColorId,Qty,Weight\n3001.dat,4,4,1\n2456.dat,4,2,1\n"

    monkeypatch.setattr(get_price_module, "generation_storage", FakeStorage())
    monkeypatch.setattr(get_price_module, "fetch_csv_content", fake_fetch)
    monkeypatch.setattr(get_price_module, "track_api_call", lambda **_kwargs: None)
    monkeypatch.setattr(get_price_module, "get_supplier_catalog", lambda: PartsCatalog.from_csv(CATALOG))
    response = asyncio.run(get_price_module.get_price(GetPriceRequest(generation_id="generation-1"), {}))
    assert response.total_parts == 6
    assert response.total_price == 1.04
    assert response.total_weight == pytest.approx(.01476)
    assert 'exclude shipping' in response.message


def test_extract_last_step_handles_explicit_implicit_and_no_steps():
    first = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 a.dat"
    last = "1 4 1 0 0 1 0 0 0 1 0 0 0 1 b.dat"
    assert extract_last_step_from_ldr(f"{first}\n0 STEP\n{last}") == last + "\n"
    assert extract_last_step_from_ldr(f"{first}\n{last}") == first + "\n" + last + "\n"
    assert extract_last_step_from_ldr(f"{first}\n0 STEP") == first + "\n"


def test_generation_status_returns_the_original_creation_timestamp(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from src.requests import getGeneration as module
    started = '2026-10-01T18:00:00+00:00'
    row = {'id': 'g', 'user_id': 'owner', 'user_type': 'authenticated', 'status': 'completed', 'created_at': started, 'generation_duration_seconds': 32.5}
    monkeypatch.setattr(module, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value=row)))
    result = asyncio.run(module.get_generation(module.GetGenerationRequest(generation_id='g'),
        {'authenticated': True, 'user_id': 'owner'}))
    assert result.created_at == started
    assert result.generation_duration_seconds == 32.5


def test_shared_in_progress_generation_omits_creation_timestamp(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from src.requests import getGeneration as module
    row = {'id': 'g', 'user_id': 'owner', 'user_type': 'authenticated', 'status': 'processing', 'created_at': '2026-10-01T18:00:00Z'}
    monkeypatch.setattr(module, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value=row)))
    result = asyncio.run(module.get_generation(module.GetGenerationRequest(generation_id='g'),
        {'authenticated': True, 'user_id': 'other'}))
    assert result.status == 'processing'
    assert result.created_at is None


def test_saved_build_details_are_available_only_to_the_owner(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from src.requests import getGeneration as module

    row = {'id': 'g', 'user_id': 'owner', 'user_type': 'authenticated', 'status': 'completed',
           'endpoint': 'llmToBricks', 'prompt': 'A castle', 'max_parts': 125, 'model_used_3d': 'gpt-6.1-sol'}
    monkeypatch.setattr(module, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value=row)))
    request = module.GetGenerationRequest(generation_id='g')
    owner = asyncio.run(module.get_generation(request, {'user_id': 'owner', 'authenticated': True}))
    visitor = asyncio.run(module.get_generation(request, {'user_id': 'viewer', 'authenticated': True}))
    assert owner.build_details == module.BuildDetails(prompt='A castle', piece_limit=125, ai_model='gpt-6.1-sol')
    assert visitor.build_details is None
    row["example_selection"] = {"visual_review": {"candidates": {"v1": {"review": "PRIVATE"}}}}
    owner = asyncio.run(module.get_generation(request, {"user_id": "owner", "authenticated": True}))
    assert owner.build_details.has_notes and "PRIVATE" not in owner.model_dump_json()


def test_manual_recolor_preserves_model_structure_and_can_change_one_piece(monkeypatch):
    from types import SimpleNamespace
    from src.requests import recolorModel as module

    original = '\n'.join([
        '0 FILE main.ldr', '0 // Roof', '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat',
        '1 4 20 0 0 1 0 0 0 1 0 0 0 1 3001.dat', '0 STEP',
        '0 // Walls', '1 4 40 0 0 1 0 0 0 1 0 0 0 1 3001.dat',
        '0 FILE 3001.dat', '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat',
    ])
    candidate = SimpleNamespace(name='Brick', max_quantity=None)
    monkeypatch.setattr(module, 'get_supplier_catalog',
                        lambda: SimpleNamespace(parts={('3001', 4): candidate, ('3001', 2): candidate}))
    rows = module.recolor_groups(original)
    assert [(row.group, row.colors, row.placements) for row in rows] == [('Roof', [2], [2, 3]), ('Walls', [2], [6])]
    request = module.RecolorRequest(part='3001', group='Roof', color=4, replacement=2, placement=3)
    lines = original.splitlines()
    lines[3] = lines[3].replace('1 4 ', '1 2 ', 1)
    assert module.recolor_content(original, request) == '\n'.join(lines)
    assert module.recolor_content(original, request.model_copy(update={'placement': None})).count('1 2 ') == 2
    with pytest.raises(ValueError, match='unavailable'):
        module.recolor_content(original, request.model_copy(update={'replacement': 71}))


def test_recolor_editor_updates_only_one_copy_of_a_submodel(monkeypatch):
    from types import SimpleNamespace
    from src.requests import recolorModel as module

    matrix = "1 0 0 0 1 0 0 0 1"
    original = "\n".join([
        "0 FILE main.ldr", f"1 4 0 0 0 {matrix} tower.ldr", "0 STEP",
        f"1 1 80 0 0 {matrix} tower.ldr", "0 NOFILE",
        "0 FILE tower.ldr", f"1 16 0 0 0 {matrix} 3001.dat", "0 NOFILE",
    ])
    stocked = SimpleNamespace(name="Brick", max_quantity=None)
    unavailable = SimpleNamespace(name="Brick", max_quantity=0)
    monkeypatch.setattr(module, "get_supplier_catalog", lambda: SimpleNamespace(
        parts={("3001", 2): stocked, ("3001", 4): stocked, ("3001", 19): unavailable},
    ))
    editor = module.recolor_editor(original)
    assert [piece.color for piece in editor.pieces] == [4, 1]
    assert editor.palette == {"3001": [2, 4]}

    action = module.RecolorBatch(changes=[module.RecolorChange(placement=1, replacement=2)])
    updated = module.recolor_placements(original, action)
    assert "0 STEP" in updated
    assert f"1 4 0 0 0 {matrix} tower.ldr" in updated
    after = module.read_source_build(updated, 10).placements
    assert [(part.color, part.position[0]) for part in after] == [(4, 0), (2, 80)]
    with pytest.raises(ValueError, match="unavailable"):
        module.recolor_placements(original, module.RecolorBatch(
            changes=[module.RecolorChange(placement=1, replacement=19)],
        ))


def test_recolor_saves_a_free_version_from_the_servers_owned_model(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from uuid import uuid4
    from src.requests import recolorModel as module

    generation_id = uuid4()
    source = {'user_id': 'owner', 'status': 'completed', 'ldr_url': 'server-url', 'model_used_3d': 'pip-agent'}
    owned = AsyncMock(return_value=source)
    storage = SimpleNamespace(
        download_file_from_storage=AsyncMock(return_value=b'1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n'),
        create_generation=AsyncMock(return_value='revision'), store_model_file=AsyncMock(),
        store_parts_list_csv=AsyncMock(), update_status=AsyncMock(),
    )
    monkeypatch.setattr(module, 'get_owned_generation_or_403', owned)
    monkeypatch.setattr(module, 'generation_storage', storage)
    monkeypatch.setattr(module, 'get_supplier_catalog', lambda: SimpleNamespace(
        parts={('3001', 2): SimpleNamespace(name='Brick', max_quantity=None)}))
    request = module.RecolorRequest(part='3001', group='Model', color=4, replacement=2)
    auth = {'user_id': 'owner', 'authenticated': True}
    assert asyncio.run(module.recolor_model(generation_id, request, auth)).generation_id == 'revision'
    owned.assert_awaited_once_with(str(generation_id), auth)
    assert storage.create_generation.await_args.kwargs['edit_generation_id'] == str(generation_id)
    assert storage.create_generation.await_args.kwargs['endpoint'] == 'updateModel'
    assert storage.store_model_file.await_args.args[:2] == ('revision', '1 2 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n')
    storage.update_status.assert_awaited_once_with('revision', 'completed')


@pytest.mark.parametrize("bad", ["", "   "])
def test_ldr_request_rejects_empty_content(bad):
    with pytest.raises(ValidationError):
        LdrToMpdRequest(ldr_content=bad)


def test_estimate_price_request_validates_fields():
    valid = EstimatePriceRequest(ldr_content="1 brick", user_email="a@b.com")
    assert valid.condition == "usedg"
    for kwargs in ({"ldr_content": "", "user_email": "a@b.com"}, {"ldr_content": "x", "user_email": "bad"}, {"ldr_content": "x", "user_email": "a@b.com", "condition": "mint"}):
        with pytest.raises(ValidationError):
            EstimatePriceRequest(**kwargs)


def test_generation_request_models_normalize_and_validate():
    request = TextToBricksRequest(prompt="  a castle  ", model_option="c", prompt_option="b", voxelizer="obj2voxel")
    assert request.prompt == "a castle"
    for kwargs in ({"prompt": ""}, {"prompt": "x" * 1001}, {"prompt": "x", "model_option": "z"}, {"prompt": "x", "prompt_option": "z"}, {"prompt": "x", "voxelizer": "bad"}):
        with pytest.raises(ValidationError):
            TextToBricksRequest(**kwargs)


def test_image_preview_and_username_validators():
    encoded = base64.b64encode(b"png").decode()
    assert UpdateImagePreviewRequest(generation_id="g", image_base64=f"data:image/png;base64,{encoded}").image_base64 == encoded
    for value in ("not base64!", "data:broken"):
        with pytest.raises(ValidationError):
            UpdateImagePreviewRequest(generation_id="g", image_base64=value)
    assert UpdateUsernameRequest(username="  brick.builder-1 ").username == "brick.builder-1"
    for username in ("ab", "bad name", "x" * 31):
        with pytest.raises(ValidationError):
            UpdateUsernameRequest(username=username)


def test_generation_response_preserves_obj_origin_for_resize_controls(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from src.requests import getGeneration as module
    row = {'id': 'g', 'status': 'completed', 'endpoint': 'resizeModel', 'input_type': 'obj', 'detail_level': 30}
    monkeypatch.setattr(module, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value=row)))
    result = asyncio.run(module.get_generation(module.GetGenerationRequest(generation_id='g'), {'user_id': 'owner'}))
    assert result.input_type == 'obj' and result.detail_level == 30


@pytest.mark.parametrize('status,expected', [('completed', 'https://storage.example/model.glb'), ('processing', None)])
def test_generation_exposes_original_mesh_only_when_completed(monkeypatch, status, expected):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from src.requests import getGeneration as module
    row = {'id': 'mesh', 'status': status, 'user_id': 'owner', 'user_type': 'authenticated',
           'glb_url': 'https://storage.example/model.glb'}
    monkeypatch.setattr(module, 'generation_storage', SimpleNamespace(get_generation=AsyncMock(return_value=row)))
    result = asyncio.run(module.get_generation(module.GetGenerationRequest(generation_id='mesh'),
        {'authenticated': True, 'user_id': 'owner'}))
    assert result.glb_url == expected


@pytest.mark.parametrize('path', ['/image-to-3d', '/image-to-glb', '/image-to-obj', '/lego-instruction-generator'])
def test_public_entry_pages_preserve_attribution(path):
    from src.utils.generation_attribution import normalize_entry_page
    assert normalize_entry_page(path) == path
    assert normalize_entry_page(path + '?token=private') is None


def test_latest_entry_page_constraint_matches_the_backend_allowlist():
    import re
    from pathlib import Path
    from src.utils.generation_attribution import ENTRY_PAGES
    migrations = Path(__file__).resolve().parents[2] / 'supabase/migrations'
    constraints = [match for path in sorted(migrations.glob('*.sql'))
                   for match in re.findall(r'check\s*\(\s*entry_page\s+in\s*\(([^)]+)\)', path.read_text(), re.I)]
    constraint = constraints[-1]
    assert set(re.findall(r"'([^']+)'", constraint)) == ENTRY_PAGES
