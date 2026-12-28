"""Account for the exact image inputs of each model call, without saving message text."""

import base64
import hashlib
import re
from pathlib import Path

from .paths import REF, RUNS, write_json


class ImageBlock(dict):
    """The path is local metadata. Only the dict's image fields go on the wire."""

    def __init__(self, path, **fields):
        super().__init__(**fields)
        self.path = Path(path)


def label(block, root):
    path = getattr(block, "path", None)
    if not path:
        return "image"
    if path.is_relative_to(root):
        return path.relative_to(root).as_posix()
    if path.is_relative_to(REF):
        return "catalog/" + path.name
    return "user photo"


def capture(run, phase, call, messages):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,70}", run):
        return
    root = RUNS / run
    if not root.is_dir():
        return
    folder = root / "evidence"
    images = []
    for message in messages:
        blocks = message.get("content")
        if not isinstance(blocks, list):
            continue
        for block in blocks:
            if block.get("type") != "image":
                continue
            source = block["source"]
            raw = base64.b64decode(source["data"], validate=True)
            if source["media_type"] != "image/png" or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Unexpected image type")
            key = hashlib.sha256(raw).hexdigest()
            path = folder / f"{key}.png"
            if not path.exists():
                folder.mkdir(exist_ok=True)
                path.write_bytes(raw)
            images.append({"key": key, "view": label(block, root)})
    if images:
        write_json(folder / f"{int(call)}.json", {"phase": phase, "images": images})
