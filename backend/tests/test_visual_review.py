"""Permanent image links use generation ownership and existing private storage."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from src.utils.visual_review import archive_review, review_image


def test_photo_is_private_and_not_copied_from_an_untrusted_path(tmp_path, monkeypatch):
    root = tmp_path / "build"
    root.mkdir()
    png = b"\x89PNG\r\n\x1a\nrender"
    (tmp_path / "outside.png").write_bytes(png)
    (root / "view.png").write_bytes(png)
    (root / "symlink.png").symlink_to(tmp_path / "outside.png")
    images = [{"link": name} for name in ("view.png", "../outside.png", "symlink.png")]
    (root / "build-notes.json").write_text(json.dumps({"images": images, "selected": "v1"}))
    bucket = Mock()
    bucket.download.return_value = png
    storage = Mock()
    storage.client.storage.from_.return_value = bucket
    storage.get_generation = AsyncMock(return_value={"user_type": "authenticated", "user_id": "owner",
                                                     "is_community": True, "status": "completed"})
    monkeypatch.setenv("SITE_URL", "https://example.test/")
    saved = asyncio.run(archive_review(storage, "job", root))
    storage.client.storage.from_.assert_called_once_with("generation-output")
    assert saved["selected"] == "v1" and saved["missing_images"] == 2
    assert "outside" not in str(saved) and str(tmp_path) not in str(saved)
    url = saved["images"][0]["link"]
    assert url.startswith("https://example.test/review-image/job/") and "?" not in url
    file = url.split("/")[-1]
    bucket.upload.assert_called_once_with(path=f"job/review/{file}", file=png,
                                          file_options={"content-type":"image/png","upsert":"true"})
    owner = {"authenticated":True, "user_id":"owner"}
    for who, image in [({},file), (dict(owner,user_id="other"),file), (owner,"../problem.png")]:
        with pytest.raises(HTTPException) as blocked:
            asyncio.run(review_image(storage,"job",image,who))
        assert blocked.value.status_code==404
    bucket.download.assert_not_called()
    response=asyncio.run(review_image(storage,"job",file,owner))
    assert response.body==png and "no-store" in response.headers["cache-control"]
    bucket.download.assert_called_once_with(f"job/review/{file}")


def test_one_upload_failure_keeps_the_notes_and_marks_the_missing_view(tmp_path):
    (tmp_path/"frame.png").write_bytes(b"\x89PNG\r\n\x1a\nrender")
    (tmp_path/"build-notes.json").write_text(json.dumps({"images":[{"link":"frame.png"}],
                                                        "techniques":[{"id":"slim-arch","why":"Tight opening"}]}))
    bucket = Mock()
    bucket.upload.side_effect = RuntimeError("Failed")
    store=SimpleNamespace(client=SimpleNamespace(storage=SimpleNamespace(from_=lambda _:bucket)))
    saved=asyncio.run(archive_review(store,"job",tmp_path))
    assert saved["missing_images"]==1 and saved["images"]==[{"unavailable": True}]
    assert saved["techniques"][0]["why"]=="Tight opening"


def test_version_history_survives_archive_without_raw_output(tmp_path):
    from pip_premium_chatgpt.engine import notes

    def save(name, value):
        (tmp_path / name).write_text(json.dumps(value))

    save("attempt.json", {"selected": "v1", "variants": {"v1": {}, "v2": {}, "v3": {}}})
    save("design-notes.json", ["Start with wheels", "v2 interferes with steering"])
    save("selection.json", {"v2": {"note": "Fender touches wheel", "debug": "SECRET"}})
    save("studio-result.json", {"requested": "v1"})
    save("tool-log.json", [
        {"turn": 1, "tool": "notes", "result": "Saved"},
        {"turn": 1, "tool": "edit_script", "result": "SECRET"},
        {"turn": 1, "tool": "run_script", "version": "v1"},
        {"turn": 2, "tool": "fit_section", "result": "Applied wheel 2 swivel demo:abc. Run and check connections before accepting."},
        {"turn": 2, "tool": "run_script", "version": "v2"},
        {"turn": 2, "tool": "view_image", "version": "v2", "result": "front side"},
        {"turn": 3, "tool": "notes", "version": "v2", "result": "Saved"},
        {"turn": 3, "tool": "read_script", "version": "v2", "target": "v1", "result": "SECRET"},
        {"turn": 3, "tool": "finish_model", "version": "v2"},
    ])
    for version in ("v1", "v2"):
        (tmp_path / version).mkdir()
        (tmp_path / version / "angle.png").write_bytes(b"\x89PNG\r\n\x1a\n" + version.encode())
    notes.save(tmp_path)
    store = Mock()
    result = asyncio.run(archive_review(store, "job", tmp_path))
    assert "SECRET" not in str(result)
    history = result["tool_history"]
    assert len(history) == 9 and history[-1]["version"] == "v1"
    assert history[7]["target"] == "v1"
    assert history[0]["decision"] == "Start with wheels"
    assert history[3]["fit"] == "wheel 2 swivel demo:abc"
    assert history[6]["decision"] == "v2 interferes with steering"
    trial = result["candidates"]["v2"]
    assert trial["tool_indices"] == [3, 4, 5, 6, 7]
    assert trial["review"] == "Fender touches wheel"
    image = result["images"][trial["image_indices"][0]]
    assert image["views"] == ["v2/angle.png"] and "/review-image/job/" in image["link"]
    assert result["candidates"]["v3"]["image_indices"] == []


def test_viewer_notes_only_return_owner_metadata_and_private_links():
    from src.utils.visual_review import viewer_notes

    image = 'a' * 64 + '.png'
    review = {
        'selected': 'v2', 'candidates': {'v1': {'valid': False}, 'v2': {'parts': 12}},
        'images': [{'views': ['v2/front.png'], 'link': 'https://example.test/review-image/job/' + image},
                   {'views': ['v1/rear.png'], 'unavailable': True},
                   {'views': ['v2/detail.png'], 'link': 'https://example.test/SECRET'}],
        'tool_history': [{'turn': 1, 'version': 'v2', 'tool': 'notes', 'decision': 'Fit swivel'}],
        'final_review': {'note': 'Smooth neck'}, 'debug': 'SECRET',
    }
    row = {'user_id': 'owner', 'user_type': 'authenticated', 'is_community': True,
           'example_selection': {'visual_review': review}}
    storage = Mock()
    storage.get_generation = AsyncMock(return_value=row)
    owner = {'user_id': 'owner', 'authenticated': True}
    with pytest.raises(HTTPException) as blocked:
        asyncio.run(viewer_notes(storage, 'job', {**owner, 'user_id': 'visitor'}))
    assert blocked.value.status_code == 404
    saved = asyncio.run(viewer_notes(storage, 'job', owner))
    assert saved['history'] == review['tool_history']
    assert saved['versions'][1]['views'] == {'front': '/review-image/job/' + image}
    assert saved['versions'][1]['review'] == 'Smooth neck'
    assert saved['versions'][0]['views'] == {} and 'SECRET' not in str(saved)
    storage.client.storage.from_.assert_not_called()
