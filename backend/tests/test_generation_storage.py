import asyncio
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.utils import generation_previews
from src.utils.generation_storage import GenerationStorage


def test_render_generation_preview_keeps_geometry_and_strips_external_metadata(monkeypatch):
    source = b"0 FILE model.ldr\n0 !TEXMAP START PLANAR 0 0 0 1 0 0 0 0 1 external.png\n" \
             b"1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 STEP\n0 NOFILE\n"
    monkeypatch.setattr(generation_previews, "find_leocad", lambda: "leocad")

    def render(command, **kwargs):
        assert "--viewpoint" in command and kwargs["timeout"] == 25
        model = Path(command[-1]).read_text()
        assert "3001.dat" in model and "0 FILE model.ldr" in model
        assert "!TEXMAP" not in model and "0 STEP" not in model
        Image.new("RGBA", (480, 480), (255, 0, 0, 255)).save(command[command.index("--image") + 1])

    monkeypatch.setattr(generation_previews.subprocess, "run", render)
    assert generation_previews.render_generation_preview(source).startswith(b"\x89PNG\r\n\x1a\n")


def test_render_generation_preview_rejects_exponential_submodel_expansion():
    def placement(reference):
        return f"1 4 0 0 0 1 0 0 0 1 0 0 0 1 {reference}\n"

    sections = [f"0 FILE model-{index}.ldr\n" + placement(f"model-{index + 1}.ldr") * 2 for index in range(21)]
    sections.append("0 FILE model-21.ldr\n" + placement("3001.dat"))
    with pytest.raises(ValueError, match="too complex to render"):
        generation_previews.render_generation_preview("".join(sections).encode())


class FakeCommunityQuery:
    def __init__(self, client):
        self.client = client
        self.filters = []
        self.ordering = []
        self.range_values = None

    def select(self, _fields):
        self.fields = _fields
        return self

    def eq(self, key, value):
        self.filters.append((key, value))
        return self

    def in_(self, key, values):
        self.filters.append((key, tuple(values)))
        return self

    def order(self, key, desc=False):
        self.ordering.append((key, desc))
        return self

    def range(self, start, end):
        self.range_values = (start, end)
        return self

    def execute(self):
        if any(key == "like_count" for key, _desc in self.ordering):
            raise Exception('column "like_count" does not exist')

        return type("Result", (), {
            "data": [
                {"id": "generation-2", "created_at": "2026-09-26T00:00:00Z"},
                {"id": "generation-1", "created_at": "2026-09-25T00:00:00Z"},
            ]
        })()


class FakeCommunityClient:
    def __init__(self):
        self.queries = []

    def table(self, table_name):
        assert table_name == "generations"
        query = FakeCommunityQuery(self)
        self.queries.append(query)
        return query


def test_get_community_generations_falls_back_to_recent_when_like_count_is_missing():
    client = FakeCommunityClient()
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = client

    result = asyncio.run(storage.get_community_generations(limit=2, offset=0, sort="top"))

    assert [row["id"] for row in result] == ["generation-2", "generation-1"]
    assert len(client.queries) == 2
    assert ("like_count", True) in client.queries[0].ordering
    assert client.queries[1].ordering == [("created_at", True)]
    assert "like_count" not in client.queries[1].fields.split(",")
    assert "*" not in client.queries[0].fields
    assert "notification_email" not in client.queries[0].fields


def test_store_preview_image_uploads_png_and_saves_its_url():
    updates = []

    class FakeUpdate:
        def __init__(self, data):
            self.data = data

        def eq(self, key, value):
            updates.append((self.data, key, value))
            return self

        def execute(self):
            return self

    class FakeTable:
        def update(self, data):
            return FakeUpdate(data)

    class FakeClient:
        def table(self, table_name):
            assert table_name == "generations"
            return FakeTable()

    uploads = []

    async def fake_upload(content, path, content_type):
        uploads.append((content, path, content_type))
        return "https://example.com/preview.png"

    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = FakeClient()
    storage._upload_file_to_storage = fake_upload

    url = asyncio.run(storage.store_preview_image("generation-1", b"png"))

    assert url == "https://example.com/preview.png"
    content, path, content_type = uploads[0]
    assert (content, content_type) == (b"png", "image/png")
    assert path.startswith("generations/generation-1/preview_image_") and path.endswith(".png")
    assert updates == [({"preview_image_url": url}, "id", "generation-1")]



def test_create_generation_persists_mode_and_inherits_it_for_non_generating_revisions():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    records = []
    class Table:
        def insert(self, row):
            records.append(row)
            return self
        def execute(self): return SimpleNamespace(data=[records[-1]])
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=lambda name: Table())
    storage.get_generation = AsyncMock(return_value={'id': 'source', 'generation_id': 'model', 'user_id': 'owner', 'user_type': 'authenticated', 'endpoint': 'novaToBricks', 'mode': 'all_parts'})
    storage.get_original_model_titles = AsyncMock(return_value={'model': 'Lakehouse'})
    for endpoint, mode in [('novaToBricks', 'all_parts'), ('llmToBricks', 'basic_bricks'), ('textToBricks', 'basic_bricks')]:
        asyncio.run(storage.create_generation('owner', 'authenticated', 'model', 40, endpoint=endpoint))
        assert records[-1]['mode'] == mode
    asyncio.run(storage.create_generation('owner', 'authenticated', 'edit', 40, endpoint='updateModel', edit_generation_id='source'))
    assert records[-1]['generation_id'] == 'model' and records[-1]['mode'] == 'all_parts'
    assert records[-1]['name'] == 'Lakehouse'
    storage.get_original_model_titles.assert_awaited_once_with('owner', 'authenticated', ['model'])


@pytest.mark.parametrize('endpoint', ['llmToBricks', 'novaToBricks', 'updateModel', 'resizeModel', 'promptEditModel'])
@pytest.mark.parametrize('user_type', ['anonymous', 'authenticated'])
def test_completed_edit_starts_independent_root_for_editor(endpoint, user_type):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    records = []
    class Table:
        def insert(self, row): records.append(row); return self
        def execute(self): return SimpleNamespace(data=[records[-1]])
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=lambda name: Table())
    storage.get_generation = AsyncMock(return_value={'id': 'source', 'generation_id': 'original-root',
        'user_id': 'owner', 'user_type': 'authenticated', 'status': 'completed', 'is_community': False,
        'name': 'Castle'})
    result = asyncio.run(storage.create_generation('guest-editor', user_type, 'blue roof', 40,
        endpoint=endpoint, edit_generation_id='source'))
    assert records[-1]['generation_id'] == result and result != 'original-root'
    assert records[-1]['name'] == 'Castle' and records[-1]['user_id'] == 'guest-editor'
    assert records[-1]['user_type'] == user_type
    assert not records[-1].get('is_community')
    assert storage.get_generation.return_value['user_id'] == 'owner'


@pytest.mark.parametrize("validate", [True, False])
def test_shared_draft_creates_a_new_root_without_the_creators_private_fields(validate):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from src.utils.pip_drafts import DRAFT_ERROR

    storage = GenerationStorage.__new__(GenerationStorage)
    table = Mock()
    table.insert.return_value.execute.return_value = SimpleNamespace(data=[])
    storage.client = SimpleNamespace(table=lambda _: table)
    storage.get_generation = AsyncMock(return_value={
        'id': 'draft', 'generation_id': 'creator-model', 'user_id': 'creator', 'user_type': 'authenticated',
        'status': 'failed', 'model_used_3d': 'pip-agent', 'endpoint': 'pipModelCall',
        'error_message': DRAFT_ERROR, 'name': 'Private title', 'example_edit_prompt': 'Private edit suggestion',
    })
    asyncio.run(storage.create_generation('viewer', 'authenticated', 'Validate draft', 40, endpoint='pipModelCall',
        edit_generation_id='draft', validation_source_id='draft' if validate else None, generation_id='job'))
    row = table.insert.call_args.args[0]
    assert row['user_id'] == 'viewer'
    assert row['id'] == row['generation_id'] == 'job'
    assert row['validation_source_id' if validate else 'forked_from_id'] == 'draft'
    assert 'name' not in row and 'example_edit_prompt' not in row
    assert ('forked_from_id' if validate else 'validation_source_id') not in row


def test_input_attribution_distinguishes_inputs_and_preserves_origin_on_edits():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import pytest
    records = []
    class Table:
        def insert(self, row): records.append(row); return self
        def execute(self): return SimpleNamespace(data=[records[-1]])
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=lambda name: Table())
    for endpoint, kind in [('textToBricks', 'text'), ('imageToBricks', 'image'),
                           ('glbToBricks', 'glb'), ('objToBricks', 'obj'), ('uploadLdraw', 'ldraw')]:
        asyncio.run(storage.create_generation('owner', 'authenticated', 'model', 40, endpoint=endpoint))
        assert records[-1]['input_type'] == kind
    asyncio.run(storage.create_generation('owner', 'authenticated', 'model', 40,
        endpoint='novaToBricks', input_type='image', entry_page='/photo-to-lego'))
    assert records[-1]['input_type'] == 'image' and records[-1]['entry_page'] == '/photo-to-lego'
    asyncio.run(storage.create_generation('owner', 'authenticated', 'mesh', 30,
        endpoint='objToBricks', input_type='obj', input_format='obj', entry_page='/obj-to-lego'))
    assert records[-1]['input_type'] == 'obj' and records[-1]['input_format'] == 'obj'
    assert records[-1]['entry_page'] == '/obj-to-lego'
    storage.get_generation = AsyncMock(return_value={'id': 'source', 'user_id': 'owner',
        'user_type': 'authenticated', 'input_type': 'ldraw', 'input_format': 'io'})
    asyncio.run(storage.create_generation('owner', 'authenticated', 'edit', 40,
        endpoint='novaToBricks', input_type='text', edit_generation_id='source', entry_page='/generated-model'))
    assert records[-1]['input_type'] == 'ldraw' and records[-1]['input_format'] == 'io'
    assert records[-1]['entry_page'] == '/generated-model'
    asyncio.run(storage.create_generation('owner', 'authenticated', 'model', 40,
        entry_page='/image-to-lego?token=private'))
    assert records[-1]['entry_page'] is None
    with pytest.raises(ValueError):
        asyncio.run(storage.create_generation('owner', 'authenticated', 'model', 40, input_type='spoof'))


def test_maximum_parts_persists_and_cannot_be_relaxed_on_subsequent_revisions():
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    records = []
    class Table:
        def insert(self, row):
            records.append(row)
            return self
        def execute(self): return SimpleNamespace(data=[records[-1]])
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=lambda _: Table())
    asyncio.run(storage.create_generation('owner', 'authenticated', 'Model', 40, endpoint='llmToBricks', max_parts=25))
    assert records[-1]['max_parts'] == 25
    for requested_limit in (None, 1000, 12):
        storage.get_generation = AsyncMock(return_value=records[-1])
        asyncio.run(storage.create_generation('owner', 'authenticated', 'Edit', 40,
            endpoint='llmToBricks', edit_generation_id=records[-1]['id'], max_parts=requested_limit))
        assert records[-1]['max_parts'] == (12 if requested_limit == 12 else 25)


@pytest.mark.parametrize(("configured", "requested", "expected"), [
    (None, None, None), (None, 1250, 1250), (None, 1000, 1000), (True, None, 1000),
])
def test_pip_storage_distinguishes_the_former_default_from_a_requested_limit(configured, requested, expected):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock

    source = {"id": "original", "name": "Model", "user_id": "owner", "user_type": "authenticated",
              "model_used_3d": "pip-agent", "max_parts": 1000, "max_parts_configured": configured}
    table = Mock()
    table.insert.return_value.execute.return_value = SimpleNamespace(data=[])
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=lambda _: table)
    storage.get_generation = AsyncMock(return_value=source)
    asyncio.run(storage.create_generation("owner", "authenticated", "Edit", 40, endpoint="pipModelCall",
                                          model_3d="pip-agent", edit_generation_id="original", max_parts=requested))
    row = table.insert.call_args.args[0]
    assert row["max_parts"] == expected
    assert bool(row.get("max_parts_configured")) is (expected == 1000)


@pytest.mark.parametrize("part,color,sku", [("4073", 46, "GDS-615-130"), ("3001", 999, None)])
@pytest.mark.parametrize("verify", [False, True])
def test_pip_saves_every_piece_with_or_without_a_supplier_sku(monkeypatch, part, color, sku, verify):
    from unittest.mock import AsyncMock, Mock
    from src.utils.parts_catalog import parts_csv_inventory

    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = Mock()
    storage._upload_file_to_storage = AsyncMock(return_value="saved.csv")
    monkeypatch.setattr("src.utils.generation_storage.execute_query", AsyncMock())
    placement = f"1 {color} 0 0 0 1 0 0 0 1 0 0 0 1 {part}.dat\n"
    model = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n" + placement * 2
    url = asyncio.run(storage.store_parts_list_csv("build", model, raise_on_error=True, supplier_parts=True,
                                                   verify_inventory=verify))
    assert url == "saved.csv"
    csv = storage._upload_file_to_storage.await_args.kwargs["file_content"]
    assert parts_csv_inventory(csv) == {("3001", 4): 1, (part, color): 2}
    if sku:
        assert sku in csv
    else:
        assert "ProductId" not in csv


@pytest.mark.parametrize("sku", [True, False])
def test_verified_export_blocks_same_count_color_swap_before_upload(monkeypatch, sku):
    from unittest.mock import AsyncMock

    storage = GenerationStorage.__new__(GenerationStorage)
    storage._upload_file_to_storage = AsyncMock()
    color = 4 if sku else 999
    model = f"1 {color} 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
    formatter = "brickwith_csv" if sku else "generate_parts_list_csv"
    monkeypatch.setattr("src.utils.generation_storage." + formatter,
                        lambda _: "LdrawId,LDrawColorId,Qty\n3001.dat,15,1\n")
    with pytest.raises(ValueError, match="CSV differs"):
        asyncio.run(storage.store_parts_list_csv("build", model, raise_on_error=True,
                                                  supplier_parts=True, verify_inventory=True))
    storage._upload_file_to_storage.assert_not_awaited()
