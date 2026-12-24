"""A read-only index of locally supplied set and assembly descriptions."""

import re
from pathlib import Path


def matches(query, items, limit):
    words = set(re.findall(r"[a-z0-9]+", query.lower()))
    # Prefer whole words. Allow "wing" to find "wings" without matching "swing".
    words -= {"the", "and", "with", "that", "for", "in", "of", "a", "to"}
    results = []
    for key, title in items.items():
        text = (key + " " + title).lower()
        tokens = set(re.findall(r"[a-z0-9]+", text))
        score = sum(
            2 if word in tokens else 1
            for word in words
            if word in tokens or word + "s" in tokens or word.rstrip("s") in tokens
        )
        if score or not words:
            results.append((-score, len(title), key, title))
    return [(key, title) for _, _, key, title in sorted(results)[: min(40, max(1, limit))]]


class Shelf:
    """Only index files explicitly shared by the operator. Never resolve model-supplied paths."""

    def __init__(self, folder: Path):
        self.paths = {}
        self.descriptions = {}
        self.assemblies = {}
        for path in sorted(folder.iterdir()):
            if (
                path.suffix.lower() not in (".mpd", ".ldr")
                or path.is_symlink()
                or not path.is_file()
                or path.stat().st_size > 3_000_000
            ):
                continue
            key = f"refs/library/{len(self.paths) + 1}.mpd"
            text = placement_text(path.read_text(errors="replace"))
            if not re.search(r"^1[ \t]", text, re.MULTILINE):
                continue
            self.paths[key] = path
            names = re.findall(r"^0 FILE (.+)$", text, re.MULTILINE | re.IGNORECASE)
            comments = re.findall(r"^0 ([^!/\n][^\n]{1,300})$", text[:2500], re.MULTILINE)
            title = next((s for s in comments if not s.startswith(("FILE ", "Name:", "Author:"))), "")
            self.descriptions[key] = f"{path.stem} {title}"[:220]
            for name in names:
                self.assemblies[f"{key}#{name.lower().strip()}"] = self.descriptions[key]

    def load(self, key):
        path = self.paths[key]
        if path.is_symlink() or path.stat().st_size > 3_000_000:
            raise ValueError("Reference changed")
        return placement_text(path.read_text(errors="replace"))


def placement_text(text):
    """Keep assemblies and their original credits. Resolve .dat parts from the trusted library."""
    lines = []
    embedded = False
    for raw in text.splitlines():
        line = raw.strip()
        if line.upper().startswith("0 FILE "):
            embedded = line.lower().endswith(".dat")
        if not embedded and line and not line.startswith("0 //"):
            lines.append(line)
    return "\n".join(lines) + "\n"
