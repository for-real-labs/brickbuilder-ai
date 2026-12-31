"""Inspect a checked export privately. Render each detachable joint and its tested pose."""

import argparse
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))
if __name__ == "__main__":
    os.environ.setdefault("LDRAW_DIR", str(Path.home() / "ldraw"))

from pip_premium_chatgpt.engine import (
    audit,
    functional,
    opportunities,
    render,
    section_motion,
)
from pip_premium_chatgpt.engine.portfolio import fingerprint


def inspect(folder, out, goal="travel"):
    if out.exists():
        raise FileExistsError(out)
    if goal not in opportunities.GOALS:
        raise ValueError("Unsupported motion goal")
    checked = audit.replay_files(folder)
    audit.verify(folder, checked=checked)
    parts, report, graph, _ = checked
    # LDraw flattens names. Test the same proposed action on each candidate
    # independently, without attributing any of them to a named feature.
    model = [replace(p, section="payload") for p in parts]
    draft = SimpleNamespace(parts=model, report=report)
    pairs = section_motion.pairs_of(model, report, graph)
    groups = list(section_motion.bearing_groups(model, pairs, graph))
    paths = []
    observations = section_motion.measure(
        draft,
        graph,
        paths=paths,
        limit=4 * len(groups),
        features=[{"section": "payload", "goal": goal}],
    )
    tested = {tuple(sorted(path[0].items())): path for path in paths}
    out.mkdir(parents=True, mode=0o700)
    records = []
    for number, ((mounts, ids), observation) in enumerate(
        zip(groups, observations, strict=True), 1
    ):
        stem = f"joint-{number:02}"
        hardware = set(mounts) | set(mounts.values())
        support = {i for j in mounts.values() for i in graph[j]} - hardware - set(ids)
        # A false-color detail makes the mating surfaces visible even when
        # the attached load hides them. Never export these diagnostic colors.
        detail = [
            replace(parts[i], color=4 if i in mounts else 1) for i in sorted(hardware)
        ]
        render.render(detail, size=512).save(out / f"{stem}-joint.png")
        render.render([parts[i] for i in sorted(set(ids) | hardware)], size=640).save(
            out / f"{stem}-load.png"
        )
        row = {
            "joint": number,
            "mounts": [
                {
                    "fixed": host + 1,
                    "moving": leaf + 1,
                    "parts": [parts[host].part, parts[leaf].part],
                }
                for leaf, host in mounts.items()
            ],
            "support_contacts": sorted(i + 1 for i in support),
            "payload": sorted(i + 1 for i in ids if i not in mounts),
            "motion": {k: v for k, v in observation.items() if k != "section"},
            "status": "unverified",
        }
        path = tested.get(tuple(sorted(mounts.items())))
        if path:
            row["status"], row["evidence"] = functional.check(goal, model, path)
            pose = section_motion.model_with_pose(parts, path[1])
            row["alternate"] = f"{stem}-pose.png"
            render.render(pose, size=800).save(out / row["alternate"])
        records.append(row)
    results = {
        "ordered_sha256": fingerprint(parts, ordered=True),
        "goal": goal,
        "pairs_found": len(pairs),
        "groups": records,
    }
    (out / "joints.json").write_text(json.dumps(results, indent=2) + "\n")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--goal", choices=sorted(opportunities.GOALS), default="travel")
    args = parser.parse_args()
    result = inspect(args.revision, args.out, args.goal)
    print(f"{len(result['groups'])} detachable groups. See {args.out / 'joints.json'}")
