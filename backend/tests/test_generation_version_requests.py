import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from src.requests import getGenerationsByImage as history
from src.requests import updateModel as manual
from src.requests import promptEditModel as image_edit
from src.requests import llmToBricks as llm
from src.requests import getGeneration as generation_endpoint
from src.requests import restoreGeneration as restore
from src.utils.generation_storage import GenerationStorage


@pytest.mark.parametrize("owner_type", ["anonymous", "authenticated"])
def test_restore_only_copies_snapshot_data_and_retries_the_same_insert(monkeypatch, owner_type):
    source_id = str(uuid4())
    source = {"id": source_id, "generation_id": "model", "user_id": "owner", "user_type": owner_type,
              "status": "completed", "endpoint": "novaToBricks", "ldr_url": "geometry", "parts_list_csv_url": "parts",
              "restored_from_id": "original-artifacts", "has_parts_inventory": True,
              "is_community": True, "ordered": True, "notification_email": "owner@example.com", "ai_usage": {}}
    rows = {source_id: source}
    lookup = AsyncMock(side_effect=rows.get)
    storage = SimpleNamespace(get_generation=lookup, client=Mock(), ensure_generation_preview=AsyncMock())
    insert = storage.client.table.return_value.insert

    async def commit_then_lose_response(_):
        revision = insert.call_args.args[0]
        rows[revision["id"]] = {**revision, "endpoint": source["endpoint"], "restored_from_id": source["restored_from_id"]}
        raise ConnectionError("response lost")

    monkeypatch.setattr(restore, "generation_storage", storage)
    monkeypatch.setattr(restore, "execute_query", commit_then_lose_response)
    request = restore.RestoreGenerationRequest(request_id=uuid4())
    auth = {"user_id": "owner", "authenticated": owner_type == "authenticated"}
    restored = asyncio.run(restore.restore_generation(source_id, request, auth))
    assert asyncio.run(restore.restore_generation(source_id, request, auth)) == restored
    insert.assert_called_once()
    snapshot = insert.call_args.args[0]
    assert snapshot["id"] == restored.generation_id
    assert snapshot["generation_id"] == "model" and snapshot["restored_from_id"] == source_id
    assert snapshot["endpoint"] == "updateModel" and snapshot["status"] == "completed"
    assert snapshot["ldr_url"] == "geometry" and snapshot["parts_list_csv_url"] == "parts"
    assert snapshot["has_parts_inventory"] and snapshot["notification_seen"]
    assert not snapshot["is_community"]
    assert {"ordered", "notification_email", "ai_usage"}.isdisjoint(snapshot)
    storage.ensure_generation_preview.assert_awaited_once_with({**snapshot, "restored_from_id": "original-artifacts"})


@pytest.mark.parametrize("user,status,has_geometry,expected", [
    (None, "completed", True, 401), ("other", "completed", True, 404),
    ("owner", "failed", True, 409), ("owner", "completed", False, 409),
])
def test_restore_rejects_unowned_or_unusable_versions(monkeypatch, user, status, has_geometry, expected):
    storage = SimpleNamespace(client=Mock(), get_generation=AsyncMock(return_value={
        "user_id": "owner", "user_type": "authenticated", "status": status,
        "ldr_url": "geometry" if has_geometry else None,
    }))
    monkeypatch.setattr(restore, "generation_storage", storage)
    with pytest.raises(HTTPException) as error:
        asyncio.run(restore.restore_generation(str(uuid4()), restore.RestoreGenerationRequest(request_id=uuid4()),
                                               {"user_id": user, "authenticated": True}))
    assert error.value.status_code == expected
    storage.client.table.assert_not_called()


@pytest.mark.parametrize("owner_type", ["anonymous", "authenticated"])
def test_history_uses_shared_id_for_image_free_model_and_scopes_owner(monkeypatch, owner_type):
    source = {"id": "revision", "generation_id": "root", "user_id": "owner", "user_type": owner_type}
    row = {**source, "version": 3, "prompt": "rover", "detail_level": 30,
           "endpoint": "llmToBricks", "created_at": "2026-09-30", "status": "completed", "generation_duration_seconds": 50}
    storage = SimpleNamespace(get_generation=AsyncMock(return_value=source),
                              get_generation_versions=AsyncMock(return_value=[row]))
    monkeypatch.setattr(history, "generation_storage", storage)
    result = asyncio.run(history.get_generations_by_image(
        history.GetGenerationsByImageRequest(generation_id="revision"),
        {"user_id": "owner", "authenticated": owner_type == "authenticated"}))
    assert result.generations[0].version == 3
    assert result.generations[0].generation_duration_seconds == 50
    storage.get_generation_versions.assert_awaited_once_with(
        generation_id="root", user_id="owner", user_type=owner_type)
    with pytest.raises(HTTPException) as error:
        asyncio.run(history.get_generations_by_image(
            history.GetGenerationsByImageRequest(generation_id="revision"),
            {"user_id": "other", "authenticated": owner_type == "authenticated"}))
    assert error.value.status_code == 404
    assert storage.get_generation_versions.await_count == 1


@pytest.mark.parametrize("module, function, edit_request", [
    (manual, "update_model", manual.UpdateModelRequest(generation_id="source", xyzrgb_content="0 0 0 255 0 0")),
    (image_edit, "prompt_edit_model", image_edit.PromptEditModelRequest(generation_id="source", edit_prompt="blue roof")),
    (llm, "llm_to_bricks", llm.LlmToBricksRequest(generation_id="source", prompt="blue roof")),
])
def test_all_edit_requests_pass_parent_and_actual_owner_id(monkeypatch, module, function, edit_request):
    storage = SimpleNamespace(create_generation=AsyncMock(return_value="edit"),
                              store_model_file=AsyncMock(), update_status=AsyncMock())
    monkeypatch.setattr(module, "generation_storage", storage)
    if module is llm:
        monkeypatch.setattr(module, "_background_tasks", set())
    monkeypatch.setattr(module, "handle_auth_and_tracking", lambda **_: {
        "user_email": "owner@example.com", "is_anonymous": False, "is_developer": True})
    parent = {"processed_image_url": "image", "detail_level": 30}
    lookup = "_load_edit_source" if module is llm else "get_generation_or_404"
    monkeypatch.setattr(module, lookup, AsyncMock(return_value=parent))
    def start(_id, coro):
        coro.close()
        return Mock()
    monkeypatch.setattr(module, "start_generation_task", start)
    response = asyncio.run(getattr(module, function)(edit_request, {"authenticated": True, "user_id": "owner"}))
    assert response.generation_id == "edit"
    assert storage.create_generation.await_args.kwargs["edit_generation_id"] == "source"
    assert storage.create_generation.await_args.kwargs["user_id"] == "owner"


@pytest.mark.parametrize("status_filter, table", [(None, "latest_generations"), (["processing"], "generations")])
def test_storage_selects_latest_models_but_each_active_job(status_filter, table):
    query = Mock()
    for method in ["select", "eq", "in_", "is_", "order", "range"]:
        getattr(query, method).return_value = query
    query.execute.return_value = SimpleNamespace(data=[{"id": "latest"}], count=1)
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=Mock(return_value=query))
    assert asyncio.run(storage.get_user_generations("owner", "authenticated", limit=3, offset=4, status_filter=status_filter)) == [{"id": "latest"}]
    assert asyncio.run(storage.count_user_generations("owner", "authenticated", status_filter=status_filter)) == 1
    assert all(call.args == (table,) for call in storage.client.table.call_args_list)
    query.range.assert_called_once_with(4, 6)
    query.eq.assert_any_call("user_id", "owner")
    query.eq.assert_any_call("user_type", "authenticated")


def test_history_storage_keeps_versions_beyond_postgrest_page_limit():
    query = Mock()
    for method in ["select", "eq", "is_", "order", "range"]:
        getattr(query, method).return_value = query
    query.execute.side_effect = [SimpleNamespace(data=[{"version": v} for v in range(501, 1, -1)]),
                                 SimpleNamespace(data=[{"version": 1}])]
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=Mock(return_value=query))
    rows = asyncio.run(storage.get_generation_versions("root", "owner", "anonymous"))
    assert [row["version"] for row in rows] == list(range(501, 0, -1))
    assert [call.args for call in query.range.call_args_list] == [(0, 499), (500, 999)]
    query.eq.assert_any_call("generation_id", "root")
    query.eq.assert_any_call("user_id", "owner")
    query.eq.assert_any_call("user_type", "anonymous")


def test_streaming_llm_edit_uses_the_same_parent_and_owner_contract(monkeypatch):
    storage = SimpleNamespace(create_generation=AsyncMock(return_value="stream-edit"))
    monkeypatch.setattr(llm, "generation_storage", storage)
    monkeypatch.setattr(llm, "_load_edit_source", AsyncMock())
    monkeypatch.setattr(llm, "handle_auth_and_tracking", lambda **_: {
        "is_anonymous": False, "is_developer": True, "user_email": "owner@example.com"})
    async def start():
        stream = await llm.llm_to_bricks_stream(
            llm.LlmToBricksRequest(generation_id="source", prompt="blue roof"),
            {"authenticated": True, "user_id": "owner"})
        event = await anext(stream)
        await stream.aclose()
        return event
    assert '"generation_id": "stream-edit"' in asyncio.run(start())
    assert storage.create_generation.await_args.kwargs["edit_generation_id"] == "source"
    assert storage.create_generation.await_args.kwargs["user_id"] == "owner"


def test_legacy_llm_request_name_is_only_an_input_alias():
    request = llm.LlmToBricksRequest(source_generation_id="old", prompt="blue roof")
    assert request.generation_id == "old"
    assert "source_generation_id" not in request.model_dump()


@pytest.mark.parametrize("owner,community,expected_model", [
    ("owner", False, "root"), ("other", True, None), ("other", False, None),
])
def test_generation_creation_retains_model_identity_and_records_only_cross_owner_source(owner, community, expected_model):
    query = Mock()
    query.insert.return_value = query
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = SimpleNamespace(table=Mock(return_value=query))
    storage.get_generation = AsyncMock(return_value={
        "id": "old", "generation_id": "root", "user_id": owner, "user_type": "authenticated",
        "name": "Moon Rover", "status": "completed", "is_community": community,
    })
    id = asyncio.run(storage.create_generation("owner", "authenticated", "blue roof", 30, edit_generation_id="old"))
    payload = query.insert.call_args.args[0]
    assert payload["generation_id"] == (expected_model or id)
    assert payload["name"] == "Moon Rover"
    assert payload.get("forked_from_id") == (None if expected_model else "old")
    assert "source_generation_id" not in payload


@pytest.mark.parametrize("source", [None, {"id": "private", "user_id": "other", "user_type": "authenticated"}])
def test_generation_creation_rejects_missing_or_private_revision(source):
    storage = GenerationStorage.__new__(GenerationStorage)
    storage.client = Mock()
    storage.get_generation = AsyncMock(return_value=source)
    with pytest.raises(ValueError):
        asyncio.run(storage.create_generation("owner", "authenticated", "blue roof", 30, edit_generation_id="private"))
    storage.client.table.assert_not_called()


@pytest.mark.parametrize("previous", [None, {"id": "previous"}])
def test_cancelled_version_returns_computed_completed_fallback_without_parent_column(monkeypatch, previous):
    row = {"id": "cancelled", "generation_id": "root", "version": 4, "user_id": "owner",
           "user_type": "authenticated", "status": "cancelled"}
    storage = SimpleNamespace(get_generation=AsyncMock(return_value=row),
                              get_previous_completed_generation=AsyncMock(return_value=previous))
    monkeypatch.setattr(generation_endpoint, "generation_storage", storage)
    result = asyncio.run(generation_endpoint.get_generation(
        generation_endpoint.GetGenerationRequest(generation_id="cancelled"),
        {"user_id": "owner", "authenticated": True}))
    assert result.previous_completed_generation_id == (previous["id"] if previous else None)
    assert result.model_generation_id == "root" and result.version == 4
    assert "source_generation_id" not in result.model_dump()


def test_model_response_includes_saved_example_and_duration_without_private_usage(monkeypatch):
    store = SimpleNamespace(get_generation=AsyncMock(return_value={
        'id': 'g', 'status': 'completed', 'name': 'Fish', 'example_edit_prompt': 'Make the fins blue',
        'max_parts': 37, 'generation_duration_seconds': 90, 'tokens_used': 12000, 'ai_usage': {'private': True},
    }))
    monkeypatch.setattr(generation_endpoint, 'generation_storage', store)
    response = asyncio.run(generation_endpoint.get_generation(generation_endpoint.GetGenerationRequest(generation_id='g'), {}))
    assert response.example_edit_prompt == 'Make the fins blue'
    assert response.generation_duration_seconds == 90
    assert response.max_parts == 37
    assert 'ai_usage' not in response.model_dump() and 'tokens_used' not in response.model_dump()


@pytest.mark.parametrize("status", ["processing", "cancelled", "failed"])
@pytest.mark.parametrize("artifact", [None, "ldr", "mpd"])
def test_public_link_shows_status_and_saved_failed_geometry(monkeypatch, status, artifact):
    geometry = "0 Draft"
    row = {
        "id": "g", "user_id": "owner", "user_type": "authenticated", "status": status,
        "endpoint": "imageToBricks", "prompt": "Customer prompt", "error_message": "Internal details",
        "reference_images": {"front": "private-reference.jpg"},
        "ldr_url": "model.ldr" if artifact == "ldr" else None,
        "mpd_url": "model.mpd" if artifact == "mpd" else None,
    }
    storage = SimpleNamespace(get_generation=AsyncMock(return_value=row),
                              download_file_from_storage=AsyncMock(return_value=geometry.encode()))
    monkeypatch.setattr(generation_endpoint, "generation_storage", storage)
    response = asyncio.run(generation_endpoint.get_generation(
        generation_endpoint.GetGenerationRequest(generation_id="g"), {}))

    assert response.status == status
    assert response.is_unverified_draft == response.is_shared_draft == (status != "processing" and artifact is not None)
    assert response.ldr_content == (geometry if status != "processing" and artifact == "ldr" else None)
    assert response.mpd_url == ("model.mpd" if status != "processing" and artifact == "mpd" else None)
    assert response.error_message == ("This build failed and has no viewable model."
                                      if status == "failed" and artifact is None else None)
    assert response.prompt is None and not response.reference_images and not response.orderable


@pytest.mark.parametrize("status", ["started", "queued", "processing", "ldr_processing"])
@pytest.mark.parametrize("endpoint", ["novaToBricks", "llmToBricks"])
def test_polling_stale_generation_never_changes_its_status(monkeypatch, status, endpoint):
    row = {"id": "g", "user_id": "owner", "user_type": "authenticated",
           "status": status, "endpoint": endpoint, "updated_at": "2020-01-01T00:00:00+00:00"}
    storage = SimpleNamespace(get_generation=AsyncMock(return_value=row), update_status=AsyncMock())
    monkeypatch.setattr(generation_endpoint, "generation_storage", storage)
    response = asyncio.run(generation_endpoint.get_generation(
        generation_endpoint.GetGenerationRequest(generation_id="g"),
        {"user_id": "owner", "authenticated": True}))
    assert response.status == status
    assert response.error_message is None
    storage.update_status.assert_not_awaited()


@pytest.mark.parametrize('module,function,edit_request', [
    (manual, 'update_model', manual.UpdateModelRequest(generation_id='source', xyzrgb_content='0 0 0 255 0 0')),
    (image_edit, 'prompt_edit_model', image_edit.PromptEditModelRequest(generation_id='source', edit_prompt='blue roof')),
])
@pytest.mark.parametrize('authenticated', [True, False])
def test_shared_model_edit_creates_new_record_owned_by_editor(monkeypatch, module, function, edit_request, authenticated):
    from src.utils import authorization
    source = {'id': 'source', 'status': 'completed', 'user_id': 'creator', 'user_type': 'authenticated',
              'processed_image_url': 'saved-image', 'detail_level': 30, 'is_community': False}
    storage = SimpleNamespace(get_generation=AsyncMock(return_value=source),
                              create_generation=AsyncMock(return_value='fork'), update_status=AsyncMock(),
                              store_model_file=AsyncMock())
    monkeypatch.setattr(module, 'generation_storage', storage)
    monkeypatch.setattr(authorization, 'generation_storage', storage)
    monkeypatch.setattr(module, 'handle_auth_and_tracking', lambda **_: {
        'user_email': 'editor@example.com', 'is_anonymous': not authenticated, 'is_developer': False})
    def start(_id, coro):
        coro.close()
        return Mock()
    monkeypatch.setattr(module, 'start_generation_task', start)
    result = asyncio.run(getattr(module, function)(edit_request, {'authenticated': authenticated, 'user_id': 'editor'}))
    assert result.generation_id == 'fork'
    saved = storage.create_generation.call_args.kwargs
    assert saved['user_id'] == 'editor'
    assert saved['user_type'] == ('authenticated' if authenticated else 'anonymous')
    assert saved['edit_generation_id'] == 'source'
    assert source['user_id'] == 'creator'


@pytest.mark.parametrize("original_available", [True, False])
@pytest.mark.parametrize("link,draft", [("validation_source_id", True), ("forked_from_id", True), ("forked_from_id", False)])
def test_fork_history_includes_only_its_exact_public_source_after_root_deletion(monkeypatch, original_available, link, draft):
    owned = dict(id="edit2", generation_id="edit1", version=2, user_id="editor", user_type="authenticated",
                 status="completed", endpoint="novaToBricks", detail_level=30, prompt="blue roof",
                 created_at="2026-11-19", preview_image_url="edit.png")
    root = {**owned, "id": "edit1", "deleted_at": "2026-11-19",
            link: "shared-v3"}
    original = {**owned, "id": "shared-v3", "generation_id": "private-family", "version": 3,
                "user_id": "creator", "preview_image_url": "public.png", "ldr_url": "geometry"}
    if draft:
        from src.utils.pip_drafts import DRAFT_ERROR
        original.update(status="failed", model_used_3d="pip-agent", error_message=DRAFT_ERROR, prompt="Private prompt")
    lookup = AsyncMock(side_effect=lambda id, **_: {"edit2": owned, "edit1": root,
                       "shared-v3": original if original_available else None}.get(id))
    storage = SimpleNamespace(get_generation=lookup, get_generation_versions=AsyncMock(return_value=[owned]))
    monkeypatch.setattr(history, "generation_storage", storage)
    result = asyncio.run(history.get_generations_by_image(
        history.GetGenerationsByImageRequest(generation_id="edit2"), {"user_id": "editor", "authenticated": True}))
    assert [row.id for row in result.generations] == (["edit2", "shared-v3"] if original_available else ["edit2"])
    lookup.assert_any_await("edit1", include_deleted=True)
    storage.get_generation_versions.assert_awaited_once_with(
        generation_id="edit1", user_id="editor", user_type="authenticated")
    if original_available:
        source = result.generations[-1]
        assert source.is_fork_source and source.generation_id == "shared-v3"
        assert source.user_id is None and source.user_type is None and source.ldr_url is None
        if draft:
            assert source.is_unverified_draft and source.status == "failed"
            assert not source.preview_image_url and not source.prompt
        else:
            assert source.preview_image_url == "public.png"
    with pytest.raises(HTTPException) as error:
        asyncio.run(history.get_generations_by_image(
            history.GetGenerationsByImageRequest(generation_id="edit2"), {"user_id": "stranger", "authenticated": True}))
    assert error.value.status_code == 404
    assert storage.get_generation_versions.await_count == 1


def test_save_to_profile_copies_completed_model_once_without_source_account_data(monkeypatch):
    from src.requests import saveGeneration as save
    source_id, owner = str(uuid4()), str(uuid4())
    row = {'id': source_id, 'user_id': 'another-owner', 'user_type': 'authenticated',
           'status': 'completed', 'endpoint': 'pipModelCall', 'name': 'Castle',
           'ldr_url': 'geometry', 'parts_list_csv_url': 'parts', 'preview_image_url': 'preview',
           'original_image_url': 'private-reference', 'has_parts_inventory': True,
           'ordered': True, 'is_community': True, 'ai_usage': {'calls': []}}
    captured = {}

    async def get_generation(id, *, include_deleted=False):
        if id == source_id:
            return row
        if id == captured.get('id') and (include_deleted or not captured.get('deleted_at')):
            return captured
        return None

    table = Mock()
    table.insert.side_effect = lambda values: captured.update(values)
    table.update.side_effect = lambda values: (captured.update(values) or table)
    storage = SimpleNamespace(client=SimpleNamespace(table=lambda name: table), get_generation=get_generation)
    monkeypatch.setattr(save, 'generation_storage', storage)
    monkeypatch.setattr(save, 'execute_query', AsyncMock())
    monkeypatch.setattr(save.auth, 'LOCAL_DB_ENABLED', False)
    identity = {'authenticated': True, 'user_id': owner}
    assert not asyncio.run(save.get_profile_save_status(source_id, identity)).saved
    result = asyncio.run(save.save_generation(source_id, identity))
    assert asyncio.run(save.get_profile_save_status(source_id, identity)).saved
    assert not asyncio.run(save.get_profile_save_status(
        source_id, {'authenticated': True, 'user_id': str(uuid4())})).saved
    assert asyncio.run(save.save_generation(source_id, identity)).generation_id == result.generation_id
    table.insert.assert_called_once()
    assert captured['id'] == captured['generation_id'] == result.generation_id != source_id
    assert captured['saved_from_id'] == source_id and captured['user_id'] == owner
    assert captured['endpoint'] == 'pipModelCall' and captured['parts_list_csv_url'] == 'parts'
    assert captured['status'] == 'completed' and captured['is_community'] is False
    assert {'ai_usage', 'original_image_url', 'ordered', 'has_parts_inventory'}.isdisjoint(captured)
    captured['deleted_at'] = '2026-11-29T00:00:00Z'
    assert not asyncio.run(save.get_profile_save_status(source_id, identity)).saved
    assert asyncio.run(save.save_generation(source_id, identity)).generation_id == result.generation_id
    table.update.assert_called_once_with({'deleted_at': None})
    table.eq.assert_called_once_with('id', result.generation_id)
    table.eq.return_value.eq.assert_called_once_with('user_id', owner)
    assert asyncio.run(save.get_profile_save_status(source_id, identity)).saved
    assert row['user_id'] == 'another-owner' and 'deleted_at' not in row
    with pytest.raises(HTTPException) as error:
        asyncio.run(save.get_profile_save_status(source_id, {'is_anonymous': True}))
    assert error.value.status_code == 401
