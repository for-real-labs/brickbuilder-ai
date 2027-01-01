"""Persist workshop decisions and serve their evidence only to the generation owner."""

import asyncio
import hashlib
import json
import logging
import os
import re
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import Response

from .authorization import require_generation_access
from .storage_upload import upload_artifact

logger = logging.getLogger(__name__)
BUCKET = "generation-output"
MEDIA = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp", "gif": "image/gif"}
IMAGE = re.compile(r"[0-9a-f]{64}\.(png|jpg|webp|gif)")


def _image(path: Path, root: Path):
    file = (root / path).resolve()
    if not file.is_relative_to(root) or file.stat().st_size > 24 * 1024 * 1024:
        raise ValueError("Invalid review file")
    data = file.read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        ext = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        ext = "jpg"
    elif data.startswith((b"GIF89a", b"GIF87a")):
        ext = "gif"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        ext = "webp"
    else:
        raise ValueError("Unknown review image type")
    return hashlib.sha256(data).hexdigest() + "." + ext, data, MEDIA[ext]


async def archive_review(storage, generation_id: str, root: Path) -> dict:
    """Finish the bounded uploads while the job still owns its temporary files."""
    root = root.resolve()
    record = root / "build-notes.json"
    if record.is_symlink() or record.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("Invalid review record")
    notes = json.loads(await asyncio.to_thread(record.read_text, encoding="utf-8"))
    bucket = storage.client.storage.from_(BUCKET)
    site = os.environ.get("SITE_URL", "https://brickbuilder.ai").rstrip("/")
    slots = asyncio.Semaphore(4)

    async def store(image):
        # Never publish a scratch path, service key, or expiring signature.
        source = image.pop("link", "")
        async with slots:
            try:
                name, data, mime = await asyncio.to_thread(_image, source, root)
                await upload_artifact(bucket, path=f"{generation_id}/review/{name}",
                                      file=data, content_type=mime)
                image["link"] = f"{site}/review-image/{generation_id}/{name}"
            except Exception as exc:
                image["unavailable"] = True
                logger.warning("Review image unavailable for %s (%s)", generation_id, type(exc).__name__)

    images = notes.get("images", [])
    await asyncio.gather(*(store(image) for image in images))
    missing = notes.get("missing_images", 0) + sum(1 for r in images if r.get("unavailable"))
    if missing:
        notes["missing_images"] = missing
    return notes


async def review_image(storage, generation_id: str, image: str, auth_info: dict) -> Response:
    if storage is None:
        raise HTTPException(status_code=503, detail="Generation storage is unavailable")
    match = IMAGE.fullmatch(image)
    if not match:
        raise HTTPException(status_code=404, detail="Review image not found")
    generation = await storage.get_generation(generation_id)
    if not generation:
        raise HTTPException(status_code=404, detail="Generation not found")
    require_generation_access(generation, auth_info)
    try:
        bucket = storage.client.storage.from_(BUCKET)
        data = await asyncio.to_thread(bucket.download, f"{generation_id}/review/{image}")
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Review image not found") from exc
    return Response(data, media_type=MEDIA[match.group(1)],
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


def saved_review(row: dict) -> dict:
    selection = row.get("example_selection")
    notes = selection.get("visual_review") if isinstance(selection, dict) else None
    return notes if isinstance(notes, dict) else {}


async def viewer_notes(storage, generation_id: str, auth_info: dict) -> dict:
    """Return a compact owner-only view. Images use the existing private route."""
    if storage is None:
        raise HTTPException(503, "Generation storage is unavailable")
    row = await storage.get_generation(generation_id)
    if not row or row.get("deleted_at"):
        raise HTTPException(404, "Generation not found")
    require_generation_access(row, auth_info)
    notes = saved_review(row)
    versions = []
    for key, candidate in notes.get("candidates", {}).items():
        views = {}
        for image in notes.get("images", []):
            name = image.get("link", "").split("/")[-1]
            if not IMAGE.fullmatch(name):
                continue
            for view in image.get("views", []):
                directory, _, label = view.partition("/")
                if directory == key or (directory == "final" and key == notes.get("selected")):
                    views[label.rsplit(".", 1)[0]] = f"/review-image/{generation_id}/{name}"
        versions.append({
            "id": key,
            "selected": key == notes.get("selected"),
            "parts": candidate.get("parts"),
            "valid": candidate.get("valid"),
            "problem": candidate.get("problem"),
            "review": candidate.get("review") or (
                notes.get("final_review", {}).get("note") if key == notes.get("selected") else None
            ),
            "views": views,
        })
    return {"versions": versions, "history": notes.get("tool_history", [])}
