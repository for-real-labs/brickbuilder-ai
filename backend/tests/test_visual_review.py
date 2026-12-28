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
