"""Check a transcribed instruction ledger against a reconstructed LDraw model and Pip's export."""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))
if __name__ == "__main__":
    os.environ.setdefault("LDRAW_DIR", str(Path.home() / "ldraw"))

from pip_premium_chatgpt.engine import audit, ldraw
from pip_premium_chatgpt.engine.portfolio import fingerprint


def reconcile(source, exported, graph, ledger):
    """Map one-based source occurrences to checked placements even if replay reordered them."""
    if not isinstance(ledger, list) or not ledger:
        raise ValueError("Provide a list of installation steps")
    if fingerprint(source) != fingerprint(exported):
        raise ValueError("The reconstructed model differs from the checked export")
    destinations = defaultdict(deque)
    for i, part in enumerate(exported, 1):
        destinations[part.line()].append(i)
    mapping = {i: destinations[part.line()].popleft() for i, part in enumerate(source, 1)}
    seen, refs = set(), set()
    steps = []
    sections = defaultdict(list)
    for row in ledger:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(k), str) and row[k].strip() for k in ("ref", "section")
        ):
            raise ValueError("Each step needs a page/step reference and section")
        ref, section = row["ref"].strip(), row["section"].strip()
        if ref in refs:
            raise ValueError(f"{ref}: use a distinct reference for each repeated unit")
        refs.add(ref)
        ids = row.get("placements")
        if (
            not isinstance(ids, list)
            or not ids
            or any(type(i) is not int or i not in mapping for i in ids)
            or len(set(ids)) != len(ids)
            or seen.intersection(ids)
        ):
            raise ValueError(f"{ref}: invalid or repeated source placement")
        seen.update(ids)
        actual = Counter(f"{source[i - 1].part}/{source[i - 1].color}" for i in ids)
        expected = row.get("parts")
        if (
            not isinstance(expected, dict)
            or any(type(n) is not int or n <= 0 for n in expected.values())
            or actual != expected
        ):
            raise ValueError(f"{ref}: callout inventory differs from placements {dict(actual)}")
        placed = [mapping[i] for i in ids]
        sections[section].extend(placed)
        steps.append({"ref": ref, "section": section, "parts": dict(actual), "placements": placed})
    if len(seen) != len(source):
        raise ValueError(f"Missing source placements {sorted(set(mapping) - seen)[:12]}")
    # These are final assembly contacts, including connections made in later steps.
    for step in steps:
        group = set(step["placements"])
        step["contacts_to_other_steps"] = sorted(
            [i, j + 1] for i in group for j in graph[i - 1] if j + 1 not in group
        )
    return {
        "ordered_sha256": fingerprint(exported, ordered=True),
        "sections": dict(sections),
        "steps": steps,
    }


def trace(source, revision, ledger):
    if source.suffix.lower() not in {".ldr", ".mpd"} or source.stat().st_size > 16 * 1024**2:
        raise ValueError("Use an LDR or MPD reconstruction up to 16 MiB")
    review = json.loads((revision / "review.json").read_text())
    if not review.get("export_verified") or review.get("matches_approved") is False:
        raise ValueError("Resolve the failed review before tracing instructions")
    checked = audit.replay_files(revision)
    audit.verify(revision, checked=checked)
    exported, _, graph, _ = checked
    result = reconcile(ldraw.load(source), exported, graph, ledger)
    if result["ordered_sha256"] != review.get("ordered_sha256"):
        raise ValueError("Review and export refer to different placement orders")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Reconstructed LDR or MPD in source order")
    parser.add_argument("revision", type=Path, help="Directory produced by review_build.py")
    parser.add_argument("ledger", type=Path, help="Private step and part transcription in JSON")
    args = parser.parse_args()
    try:
        result = trace(args.source, args.revision, json.loads(args.ledger.read_text()))
    except (ValueError, OSError, RuntimeError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
