"""Render one private revision with Pip's checks. Never write to the shared library."""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND))
if __name__ == "__main__":
    os.environ.setdefault("LDRAW_DIR", str(Path.home() / "ldraw"))

from pip_premium_chatgpt.engine import (  # noqa: E402
    audit,
    build,
    export,
    import_review,
    ldraw,
    physical,
    render,
    repair,
    techniques,
)
from pip_premium_chatgpt.engine.portfolio import fingerprint  # noqa: E402


def placements(parts):
    """Canonical export rows preserve duplicates, color, location and rotation."""
    return sorted(part.line() for part in parts)


def read_model(path):
    if path.suffix.lower() not in {".ldr", ".mpd"}:
        raise ValueError("Expected a .ldr or .mpd model")
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("LDraw input exceeds 16 MiB")
    return ldraw.load(path)


def load_draft(source, methods):
    if source.suffix.lower() == ".lua":
        if source.stat().st_size > 640000:
            raise ValueError("Oversized Lua input")
        return repair.construct(source.read_text(encoding="utf-8"), repair=False, methods=methods)
    parts = import_review.canonicalize(read_model(source))
    report, _, order, _ = physical.analyze(parts)
    return build.Draft(parts, report, order, [], report, parts)


def clusters(graph, limit=36):
    """Fallback for flat exports. These connected groups need visual interpretation."""
    unseen = set(range(len(graph)))
    while unseen:
        queue = deque([min(unseen)])
        group = []
        while queue and len(group) < limit:
            i = queue.popleft()
            if i not in unseen:
                continue
            unseen.remove(i)
            group.append(i)
            queue.extend(sorted(graph[i], key=lambda j: (-graph[i][j], j)))
        yield group


def extract(out, draft, summary, before):
    parts, _, graph, _ = audit.replay_files(out)
    labels = defaultdict(deque)
    for p in draft.parts:
        labels[p.line()].append(p.section.split(" / ")[0] or "Main")
    groups = defaultdict(list)
    for i, p in enumerate(parts):
        groups[labels[p.line()].popleft()].append(i)
    split = len(groups) == 1 and (
        len(parts) > 36 or next(iter(groups)).lower().endswith((".ldr", ".mpd"))
    )
    if split:
        groups = {f"Group {j}": ids for j, ids in enumerate(clusters(graph), 1)}
    previous = Counter(placements(read_model(before))) if before else None
    changed = set()
    if previous is not None:
        for i, p in enumerate(parts):
            if previous[p.line()]:
                previous[p.line()] -= 1
            else:
                changed.add(i)
    methods = {key: techniques.library()[key] for key in summary["executed_techniques"]}
    details = {
        "placement_sha256": summary["placement_sha256"],
        "ordered_sha256": summary["ordered_sha256"],
        "grouping": "connected regions" if split else "source sections",
        "executed_in_whole_build": methods,
        "sections": [],
    }
    if previous is not None:
        details["removed_or_replaced"] = list(previous.elements())
    for label, ids in groups.items():
        selected = set(ids)
        edges = [[i + 1, j + 1] for i in ids for j in graph[i] if j not in selected]
        module = [parts[i] for i in ids]
        low, high = ldraw.bounds(module)
        counts = Counter(p.part for p in module)
        matches = {}
        for key, method in methods.items():
            cues = techniques.words(label) & techniques.words(method["feature"])
            ids_in_common = counts.keys() & set(method.get("parts", ()))
            if cues or ids_in_common:
                matches[key] = {"cues": sorted(cues), "shared_parts": sorted(ids_in_common)}
        row = {
            "label": label,
            "placements": sorted(i + 1 for i in ids),
            "connections_to_host": edges,
            "inventory": dict(counts),
            "bounds_ldu": [low.round(2).tolist(), high.round(2).tolist()],
            "possible_techniques": matches,
        }
        if previous is not None:
            row["changed_placements"] = sorted(i + 1 for i in selected & changed)
        details["sections"].append(row)
    # Prioritize the changed areas when a flat export has many small groups.
    ranked = sorted(
        details["sections"],
        key=lambda s: (-len(s.get("changed_placements", [])), -len(s["placements"])),
    )
    for n, item in enumerate(ranked[:16], 1):
        item["preview"] = f"section-{n:02}.png"
        render.render([parts[i - 1] for i in item["placements"]], "angle", 384).save(
            out / item["preview"]
        )
    (out / "extraction.json").write_text(json.dumps(details, indent=2) + "\n")


def review(source, out, match=None, before=None):
    if out.exists():
        raise FileExistsError("Use a new output directory for each revision")
    methods = []
    try:
        draft = load_draft(source, methods)
    except ValueError as exc:
        if source.suffix.lower() not in {".ldr", ".mpd"}:
            raise
        details = import_review.diagnose(read_model(source))
        details["assembly_error"] = str(exc)
        out.mkdir(mode=0o700, parents=True)
        (out / "diagnostics.json").write_text(json.dumps(details, indent=2) + "\n")
        raise
    rows = placements(draft.parts)
    report = draft.report
    summary = {
        "placement_sha256": fingerprint(draft.parts),
        "parts": len(rows),
        "sections": dict(Counter(p.section for p in draft.parts if p.section)),
        "executed_techniques": sorted(set(methods)),
        "valid": report["valid"],
        "errors": report["errors"],
        "weak_links": report["weak_links"],
        "replay_verified": bool((report.get("assembly") or {}).get("replay_verified")),
        "matches_approved": None if match is None else rows == placements(read_model(match)),
        "export_verified": False,
    }
    out.mkdir(mode=0o700, parents=True)
    if (
        draft.ready()
        and summary["valid"]
        and summary["replay_verified"]
        and not summary["weak_links"]
    ):
        export.export(draft, out, display="Model review", size=960)
        audit.verify(out)
        exported = read_model(out / "model.ldr")
        if placements(exported) != rows:
            raise ValueError("Export changed the reviewed placements")
        summary["export_verified"] = True
        summary["ordered_sha256"] = fingerprint(exported, ordered=True)
        render.views(draft.parts, out, names=("side", "top"))
        extract(out, draft, summary, before)
    else:
        render.views(draft.parts, out, names=("angle", "front", "rear", "side", "top"))
    (out / "review.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Workshop Lua, LDR or MPD file")
    parser.add_argument("--out", type=Path, required=True, help="New private revision directory")
    parser.add_argument("--match", type=Path, help="Compare against approved LDR or MPD placements")
    parser.add_argument(
        "--before", type=Path, help="Highlight changes from an earlier LDraw revision"
    )
    args = parser.parse_args()
    try:
        result = review(args.source, args.out, args.match, args.before)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return 0 if result["export_verified"] and result["matches_approved"] is not False else 1


if __name__ == "__main__":
    sys.exit(main())
