"""Fetch only catalogued LDraw models. Never give the guest or a prompt a URL primitive."""

import re
from time import monotonic

import httpx

from .references import placement_text

HOST = "https://library.ldraw.org"
MAX_BYTES = 3_000_000


def _read(client, path, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise ValueError("Reference time limit")
    with client.stream("GET", HOST + path, timeout=min(3, remaining)) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_raw():
            if monotonic() > deadline or len(data) + len(chunk) > MAX_BYTES:
                raise ValueError("Reference limit")
            data.extend(chunk)
    return data.decode("utf-8-sig")


def _path(client, links, filename, deadline):
    # A set can have alternate models. The first thumbnail may show a different one.
    if not re.fullmatch(r"\d+-\d+[a-zA-Z0-9_-]*\.mpd", filename):
        return None
    stem = re.escape(filename[:-4])
    media = re.escape(HOST) + r"/media/omr_models/(\d+)/"
    match = re.fullmatch(media + f"conversions/{stem}-thumb.png", links.get("preview_url", ""))
    if not match:
        page = re.fullmatch(re.escape(HOST) + r"(/omr/sets/\d+)", links.get("source_url", ""))
        if not page:
            return None
        html = _read(client, page[1], deadline)
        match = re.search(media + stem + r'\.png[?"]', html)
    if match:
        return f"/media/omr_models/{match[1]}/{filename}"


def _rows(text):
    # The bundled annotations differ from the upstream comments. Bind every
    # placement, section, attribution and license to the reviewed archive.
    return [
        " ".join(line.lower().split()) for line in text.splitlines()
        if line.lower().startswith(("0 file ", "0 author:", "0 !license ", "1 ", "1\t"))
    ]


def fetch(shelf, key, bundled, deadline):
    """Return verified placement data and provenance, falling back to the local copy."""
    links = getattr(shelf, "presented", {}).get(key, {})
    if links.get("source_url", "").startswith(HOST + "/omr/sets/"):
        try:
            with httpx.Client(
                headers={"Accept-Encoding": "identity", "User-Agent": "BrickBuilder-Pip/1.0"},
                follow_redirects=False, trust_env=False,
            ) as client:
                path = _path(client, links, shelf.paths[key]["file"], deadline)
                if path:
                    model = placement_text(_read(client, path, deadline))
                    rows = _rows(model)
                    if rows and rows == _rows(bundled):
                        # Only pass validated rows to geometry parsing. All names,
                        # titles and reference text in the guest stay from the shelf.
                        return "\n".join(rows), HOST + path
        except (httpx.HTTPError, ValueError):
            pass
    return bundled, None
