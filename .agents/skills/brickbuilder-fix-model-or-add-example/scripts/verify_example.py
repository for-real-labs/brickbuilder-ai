"""Check the approved export before any example registration. No network calls."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "backend"))
if __name__ == "__main__":
    os.environ.setdefault("LDRAW_DIR", str(Path.home() / "ldraw"))

import numpy as np
from pip_premium_chatgpt.engine import audit, opportunities
from pip_premium_chatgpt.engine.portfolio import fingerprint
from scripts.register_workshop_study import register
from src.utils.parts_catalog import PartsCatalog, flat_model_inventory
from src.utils.supplier_catalog import DEFAULT_CATALOG, get_supplier_catalog


def read_viewer(content):
    frontend = ROOT / "frontend"
    compiler = frontend / "node_modules/.bin/esbuild"
    if not compiler.is_file():
        raise ValueError(
            "Install the frontend dependencies with npm --prefix frontend ci"
        )
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / "reader.cjs"
        subprocess.run(
            [
                compiler,
                Path(__file__).with_name("check_reader.ts").resolve(),
                "--bundle",
                "--platform=node",
                "--log-level=error",
                f"--outfile={script}",
            ],
            cwd=frontend,
            check=True,
            timeout=60,
        )
        result = subprocess.run(
            ["node", script],
            input=content,
            text=True,
            stdout=subprocess.PIPE,
            check=True,
            timeout=90,
        )
    return json.loads(result.stdout)


def check_steps(viewer, parts, timeline):
    for i, (row, part) in enumerate(zip(viewer["parts"], parts, strict=True), 1):
        if (
            row["filename"] != part.part + ".dat"
            or row["colorCode"] != part.color
            or row.get("inverted")
            or not np.allclose(
                [row["x"], row["y"], row["z"]], part.xyz, atol=1e-6, rtol=0
            )
            or not np.allclose(row["matrix"], part.matrix.ravel(), atol=1e-7, rtol=0)
        ):
            raise ValueError(f"BrickBuilder placement mismatch at piece {i}")
    # The viewer can split a large authored step into smaller bench steps.
    roots = [step for step in timeline if step["start"] == 0]
    totals = [0] * len(roots)
    directions = set()
    last = 0
    for step in viewer["steps"]:
        n = step["root"]
        if not 1 <= n <= len(roots) or n not in (last, last + 1):
            raise ValueError("BrickBuilder step order mismatch")
        last = n
        totals[n - 1] += step["count"]
        if step["nested"]:
            continue
        move = roots[n - 1]
        if not step.get("direction") or step["direction"] != move["action"]:
            raise ValueError(f"Missing or incorrect direction for step {n}")
        if move["pull"] and not np.allclose(
            step.get("approach", []), move["pull"], atol=1e-6, rtol=0
        ):
            raise ValueError(f"Approach mismatch at step {n}")
        if (
            move["kind"] in {"join", "bearing", "wheel", "window"}
            and totals[n - 1] > 1
            and not (step["together"] or step["attachments"])
        ):
            raise ValueError(f"Lost preassembly at step {n}")
        directions.add(n)
    if len(directions) != len(roots) or sum(totals) != len(parts):
        raise ValueError("Incomplete BrickBuilder instructions")
    return totals


def verify(folder, brief=None):
    if brief is not None and brief.get("mode", "reviewed") != "reviewed":
        raise ValueError("Only reviewed examples can be registered through this skill")
    review = json.loads((folder / "review.json").read_text())
    if not all(
        review[k] is True for k in ("valid", "replay_verified", "export_verified")
    ) or (
        review.get("matches_approved") is False
        or review["weak_links"]
        or review["errors"]
    ):
        raise ValueError("Review failed or differs from the approved version")
    content = (folder / "model.ldr").read_text()
    inventory = flat_model_inventory(content)
    PartsCatalog.load(DEFAULT_CATALOG).validate(inventory)
    get_supplier_catalog().validate(inventory)
    stats = audit.verify(folder)
    parts, _, _, timeline = audit.replay_files(folder)
    for record in [review] + ([brief] if brief is not None else []):
        if record.get("ordered_sha256") != fingerprint(
            parts, ordered=True
        ) or record.get("placement_sha256") != fingerprint(parts):
            raise ValueError("Review or brief refers to different placements")
    if review["parts"] != len(parts) or sum(inventory.values()) != len(parts):
        raise ValueError("Inventory and review counts disagree")
    saved = json.loads((folder / "assembly.json").read_text())
    if not saved.get("viewer_markers"):
        raise ValueError("Regenerate this export with BrickBuilder step markers")
    viewer = read_viewer(content)
    totals = check_steps(viewer, parts, timeline)
    if totals != saved["main_steps"]:
        raise ValueError("BrickBuilder step sizes differ from assembly replay")
    print(
        f"Verified {len(parts)} Brickwith placements, {len(totals)} LDraw steps, "
        f"{len(viewer['steps'])} viewer steps and {stats['guide_steps']} guide steps."
    )
    return parts


def preview(parts, brief, *, metadata=False):
    """Exercise the real writer in isolation and inspect the proposed search records."""
    if brief.get("mode", "reviewed") != "reviewed":
        raise ValueError("Preview requires a reviewed brief")
    with TemporaryDirectory() as tmp:
        register(parts, brief, directory=Path(tmp))
        name = "reviewed-" + brief["id"]
        with ZipFile(Path(tmp) / f"{name}.zip") as archive:
            records = json.loads(archive.read("index.json"))
            if brief.get("sections_only") and (
                name in records or f"{name}.json" in archive.namelist()
            ):
                raise ValueError("Section-only archive contains the host")
    if metadata:
        # Read the writer's expanded labels and resolved part lists, including
        # defaults. Only annotate sections that actually made it into the archive.
        selections = {s["id"]: s["placements"] for s in brief["sections"]}
        for row in records.values():
            if row["kind"] == "section":
                row["placements"] = selections[row["section"]]
        return records
    return {
        kind: sorted(key for key, row in records.items() if row["kind"] == kind)
        for kind in ("model", "section", "lesson")
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--preview", type=Path, metavar="PRIVATE_BRIEF")
    action.add_argument("--register", type=Path, metavar="APPROVED_BRIEF")
    parser.add_argument(
        "--metadata", action="store_true",
        help="Show proposed records and section placement numbers with --preview",
    )
    args = parser.parse_args()
    if args.metadata and not args.preview:
        parser.error("--metadata requires --preview")
    path = args.preview or args.register
    brief = json.loads(path.read_text()) if path else None
    if path and not isinstance(brief, dict):
        parser.error("Expected a JSON study brief")
    parts = verify(args.revision, brief)
    if args.preview:
        print(json.dumps(preview(parts, brief, metadata=args.metadata), indent=2))
    elif args.register:
        register(parts, brief)
        print(
            f"Indexed {opportunities.refresh()} verified mounting options across Premium examples"
        )


if __name__ == "__main__":
    main()
