"""Local, isolated job entry point. One job per process."""

import argparse
import difflib
import json
import os
from pathlib import Path

from pip_premium_chatgpt.engine import provider
from pip_premium_chatgpt.engine.paths import RUNS, write_json

from . import (
    MAX_USD,
    TARGET_USD,
    contour_fit,
    deck_fit,
    depth_fit,
    face_fit,
    inventory,
    inventory_pool,
    loop_repair,
    multiview,
    neck_fit,
    pivot_fit,
    plumage,
    rib_fit,
    sweep_fit,
)
from .design import design, predictions
from .fixtures import describe as describe_mounts
from .fixtures import mounting_notes
from .footprint import searches
from .outline import describe, outline
from .proportions import propose
from .revision import extract, revise, sculpt
from .variants import course_variants
from .vision import TruncatedReply, compare, study
from .workshop import Workshop


def generate(photos, cap, rounds, run="engineer", *, fit_pivots=True, parts_csv=None):
    if not 0 < cap <= MAX_USD or not 0 <= rounds <= 20:
        raise ValueError("Use a budget through $1.90 and 0–20 revisions.")
    stock = inventory.read(parts_csv) if parts_csv else None
    evidence = inventory.describe(stock)
    root = RUNS / run
    root.mkdir(parents=True, exist_ok=False)
    workshop = Workshop()
    data = {
        "agent": "pip-engineer",
        "target_usd": min(TARGET_USD, cap),
        "budget": cap,
        "attempts": [],
        "accepted": None,
    }
    try:
        if stock:
            workshop.allowed_ids = frozenset(pid for pid, _ in stock)
            data["inventory"] = [[pid, color, n] for (pid, color), n in stock.items()]
            brief = study(run, photos, min(0.11, cap), evidence)
        else:
            brief = study(run, photos, min(0.09, cap))
        brief = inventory.allowed_brief(brief, stock)
        (root / "study.txt").write_text(brief)
        plan = "\n".join(
            line
            for line in brief.splitlines()
            if line.strip(" #*-")
            .upper()
            .startswith(("BODY", "FACING", "LEFT", "RIGHT", "JOINTS"))
        )
        data["spatial_plan"] = plan or brief[:1500]
        (root / "spatial-plan.txt").write_text(data["spatial_plan"])
        data["predicted_ids"] = predictions(brief)
        data["footprint_matches"] = searches(brief)
        if stock:
            available = {pid for pid, _ in stock}
            data["footprint_matches"] = {
                pid: desc
                for pid, desc in data["footprint_matches"].items()
                if pid in available
            }
            for line in evidence.splitlines():
                pid, _, desc = line.partition(" ")
                if pid in available and ("Windscreen " in desc or "Canopy " in desc):
                    data["footprint_matches"].setdefault(
                        pid, line + " at yaw 90 for a vertical panel"
                    )
        if data["footprint_matches"]:
            workshop.footprint_matches = data["footprint_matches"]
        data["tested_mounts"] = (
            mounting_notes(data["footprint_matches"], workshop)
            if data["footprint_matches"]
            else {}
        )
        draft = design(
            run,
            photos,
            brief + describe_mounts(data["tested_mounts"]) + evidence,
            min(0.65, cap * 0.72),
        )
        (root / "draft.txt").write_text(draft)
        try:
            iterate(
                workshop,
                root,
                photos,
                run,
                cap,
                rounds,
                extract(draft),
                data,
                reserve=min(0.27, cap * 0.25) if fit_pivots else 0,
            )
        except (provider.BudgetError, TruncatedReply) as exc:
            if data["accepted"] is None:
                raise
            data["revision_stop"] = str(exc)
        if fit_pivots and data["accepted"] is not None and not data.get("near_replica"):
            # Leave room to compare qualified candidates even after an expensive repair.
            review_cap = min(
                cap, max(TARGET_USD, provider.spend(run) / provider.USD + 0.22)
            )
            finish_accepted(workshop, root, photos, run, review_cap, data)
    except (provider.BudgetError, provider.ProviderError) as exc:
        data["stopped"] = str(exc)
    finally:
        data["cost_usd"] = provider.spend(run) / provider.USD
        data["calls"] = [
            {
                "phase": row["phase"],
                "model": row["model"],
                "status": row["status"],
                "cost_usd": row["charged"] / provider.USD,
            }
            for row in provider.calls(run)
        ]
        if data["accepted"] is not None:
            record_parts(root, data)
            data["final_views"] = multiview.review(root)
            if data["final_views"] and multiview.flat(data["final_views"]["angles"]):
                data["near_replica"] = False
            if stock:
                from pip_premium_chatgpt.engine.ldraw import load

                data["inventory_usage"] = inventory.usage(
                    stock, load(root / "model.ldr")
                )
        write_json(root / "report.json", data)
    return data


def review_stock(workshop, source, winner, photos, run, cap, data):
    """Compare geometry after local fitting, including any change in depth."""
    if not photos or photos[0] is None:
        return winner
    depth = depth_fit.candidate(workshop, winner, source / "depth-fit")
    choices = [source] if winner == source else [source, winner]
    if depth:
        choices.append(depth)
        body = contour_fit.candidate(workshop, depth, source / "body-fit")
        if body:
            choices.append(body)
    swept = sweep_fit.candidate(
        workshop, source, source / "swept-fit", data.get("spatial_plan", "")
    )
    if swept:
        choices.append(swept)
    shaped = rib_fit.candidate(workshop, choices[-1], source / "rib-fit")
    if shaped:
        choices.append(shaped)
    face = face_fit.candidate(workshop, choices[-1], source / "face-fit", photos[0])
    if face:
        choices.append(face)
    pool = inventory_pool.candidate(workshop, choices[-1], source / "pool-fit")
    if pool:
        choices.append(pool)
    chin = face_fit.chin_candidate(workshop, choices[-1], source / "chin-fit")
    if chin:
        choices.append(chin)
    feathers = plumage.candidate(
        workshop, choices[-1], source / "plumage-fit", photos[0]
    )
    if feathers:
        choices.append(feathers)
        neck = neck_fit.candidate(workshop, feathers, source / "neck-fit")
        if neck:
            choices.append(neck)
        extended = plumage.longer_candidate(workshop, choices[-1], source / "span-fit")
        if extended:
            choices.append(extended)
    if len(choices) == 1:
        return source
    checks = [multiview.review(folder) for folder in choices]
    data["stock_views"] = {
        folder.name: check for folder, check in zip(choices, checks, strict=True)
    }
    metrics = [outline(photos[0], folder) for folder in choices]
    eligible = [
        i for i, c in enumerate(checks) if c and not multiview.flat(c["angles"])
    ]
    for folder, metric in zip(choices, metrics, strict=True):
        if metric:
            data["stock_fits"][folder.name] = metric["iou"]
    if eligible and choices.index(winner) not in eligible:
        winner = next(
            (choices[i] for i in reversed(eligible) if choices[i] != pool),
            choices[eligible[-1]],
        )
    if provider.spend(run) / provider.USD + 0.04 <= cap:
        try:
            verdict = compare(run, photos, choices, cap, metrics)
        except (provider.BudgetError, provider.ProviderError) as exc:
            data["stock_review_stop"] = str(exc)
        else:
            data["stock_review"] = verdict
            lines = verdict.strip().splitlines()
            if len(lines) >= 2 and lines[0] in {
                str(i + 1) for i in range(len(choices))
            }:
                index = int(lines[0]) - 1
                if not eligible or index in eligible:
                    winner = choices[index]
                    data["near_replica"] = lines[1].strip() == "NEAR" and bool(eligible)
    return winner


def finish_accepted(workshop, root, photos, run, cap, data):
    from .fit import fit_candidates

    source = root / f"v{data['accepted']}"
    if data.get("inventory"):
        from .stock_fit import refine

        selection = refine(workshop, source, photos[0], data["inventory"])
        winner, metrics = selection or (source, {})
        data["stock_fits"] = metrics
        winner = review_stock(workshop, source, winner, photos, run, cap, data)
        if winner != source:
            data["pose_folder"] = winner.name
            data["pose_selected"] = True
            data["pose_outline"] = outline(photos[0], winner)
            (root / "model.ldr").write_bytes((winner / "model.ldr").read_bytes())
    if provider.spend(run) / provider.USD + 0.04 <= cap:
        candidates = (
            []
            if data.get("stock_fits")
            else fit_candidates(workshop, source, photos[0])
        )
        if candidates:
            select_pose(root, source, candidates, photos, run, cap, data)
        if (
            not data.get("near_replica")
            and provider.spend(run) / provider.USD + 0.07 <= cap
        ):
            finish_design(workshop, root, source, photos, run, cap, data)
        if (
            not data.get("near_replica")
            and provider.spend(run) / provider.USD + 0.14 <= cap
        ):
            refine_details(workshop, root, source, photos, run, cap, data)
        if (
            not data.get("near_replica")
            and provider.spend(run) / provider.USD + 0.05 <= cap
        ):
            refine_layout(workshop, root, source, photos, run, cap, data)


def record_parts(root, data):
    """Count only the winning export, including any subsequent fitting changes."""
    folder = root / f"v{data['accepted']}"
    for key in ("detail_folder", "surface_folder", "pose_folder"):
        if data.get(key):
            folder = folder / data[key]
            break
    path = folder / "parts.json"
    if not path.is_file():
        return
    counts = json.loads(path.read_text())["counts"]
    data["selected_parts"] = {
        "folder": str(folder.relative_to(root)),
        "predictions": {
            k: counts[k] for k in data.get("predicted_ids", []) if k in counts
        },
        "footprint_matches": {
            k: counts[k] for k in data.get("footprint_matches", {}) if k in counts
        },
    }


def refine_details(workshop, root, source, photos, run, cap, data):
    from .accents import detail_candidates
    from .fan_shell import candidates as fan_candidates
    from .span import candidate as span_candidate

    current = data.get("surface_folder") or data.get("pose_folder")
    incumbent = source / current if current else source
    critique = (
        data.get("surface_review", {}).get("pose_comparison")
        or data.get("pose_comparison")
        or data.get("comparison", "")
    )
    candidates = detail_candidates(workshop, incumbent, photos, run, cap, critique)
    if photos:
        span = span_candidate(workshop, source, incumbent / "span", photos[0])
        if span:
            candidates.append(span)
        candidates.extend(
            fan_candidates(
                workshop, candidates[-1] if candidates else incumbent, incumbent
            )
        )
    if not candidates:
        return
    review = {"predicted_ids": data.get("predicted_ids", [])}
    select_pose(root, incumbent, candidates, photos, run, cap, review)
    data["detail_review"] = review
    if review.get("near_replica"):
        data["near_replica"] = True
    if review.get("pose_selected"):
        data["detail_folder"] = str(
            (incumbent / review["pose_folder"]).relative_to(source)
        )


def refine_layout(workshop, root, source, photos, run, cap, data):
    """Re-register the winning assembly, then compare only qualified proposals."""
    from . import (
        bridge_fit,
        drop_fit,
        fan_pivot,
        finishes,
        hinge_deck,
        layout,
        ornaments,
        paired_tips,
        reconstruct,
        ridge,
        skin_fit,
        wedge_fit,
    )
    from .display_height import highlights, ripples

    folder = (
        data.get("detail_folder")
        or data.get("surface_folder")
        or data.get("pose_folder")
    )
    incumbent = source / folder if folder else source
    active = incumbent
    alternatives = []
    for name, propose_fit, args in (
        ("mold", skin_fit.candidate, (data.get("tested_mounts"),)),
        ("compact", drop_fit.candidate, ()),
        ("covers", bridge_fit.candidate, ()),
        ("tips", paired_tips.candidate, ()),
        ("ornament", ornaments.candidate, ()),
        ("layout", layout.candidate, (photos[0],)),
    ):
        if name in ("tips", "ornament") and not ornaments.allowed(data):
            continue
        option = propose_fit(workshop, active, incumbent / name, *args)
        if option:
            alternatives.append(option)
            active = option
    if alternatives and (active / "build.py").is_file():
        counts = json.loads((active / "parts.json").read_text())["counts"]
        if "6162" not in counts and "3070b" in counts:
            pool = ripples(workshop, active, incumbent / "pool")
            if pool:
                active = highlights(workshop, pool, incumbent / "waves") or pool
                alternatives.append(active)
    finished = finishes.candidate(workshop, active, incumbent / "finished")
    if finished:
        alternatives.append(finished)
    clad = fan_pivot.candidate(workshop, finished or active, incumbent / "fairing")
    if clad:
        alternatives.append(clad)
    seated = hinge_deck.candidate(
        workshop, clad or finished or active, incumbent / "deck"
    )
    if seated:
        alternatives.append(seated)
    start = alternatives[-1] if alternatives else incumbent
    shaped = wedge_fit.finish(workshop, start, incumbent, photos[0])
    if shaped != start:
        alternatives.append(shaped)
    if alternatives:
        alternatives.extend(ridge.candidates(workshop, alternatives[-1]))
    if alternatives and alternatives[0].name == "mold":
        registered = reconstruct.from_mold(workshop, alternatives[0], photos[0], data)
        if registered != alternatives[0]:
            alternatives.append(registered)
    combined = reconstruct.combine(workshop, root, shaped, photos[0], data)
    if combined:
        alternatives.append(combined)
    if not alternatives:
        return
    review = {"predicted_ids": data.get("predicted_ids", [])}
    select_pose(root, incumbent, alternatives, photos, run, cap, review)
    data["layout_review"] = review
    if review.get("near_replica"):
        data["near_replica"] = True
    if review.get("pose_selected"):
        chosen = next(p for p in alternatives if p.name == review["pose_folder"])
        data["detail_folder"] = str(chosen.relative_to(source))


def finish_design(workshop, root, source, photos, run, cap, data):
    from .finish import finishes

    incumbent = source / data["pose_folder"] if data.get("pose_selected") else source
    candidates = finishes(workshop, incumbent)
    if not candidates:
        return
    review = {"predicted_ids": data.get("predicted_ids", [])}
    select_pose(root, incumbent, candidates, photos, run, cap, review)
    data["surface_review"] = review
    if review.get("near_replica"):
        data["near_replica"] = True
    if review.get("pose_selected"):
        data["surface_folder"] = str(
            (incumbent / review["pose_folder"]).relative_to(source)
        )


def loses_depth(source, selected):
    if source == selected or not (selected / "views.png").exists():
        return False
    current = multiview.review(source)
    proposed = multiview.review(selected)
    return bool(
        current
        and proposed
        and not multiview.flat(current["angles"])
        and multiview.flat(proposed["angles"])
    )


def select_pose(root, source, candidates, photos, run, cap, data):
    choices = [source, *candidates]
    data["pose_options"] = [str(path.relative_to(root)) for path in choices]
    measurements = [outline(photos[0], path) for path in choices]
    data["pose_outlines"] = measurements
    verdict = compare(run, photos, choices, cap, measurements)
    data["pose_comparison"] = verdict
    rows = verdict.strip().splitlines()
    if len(rows) < 2 or rows[0].strip() not in {
        str(n + 1) for n in range(len(choices))
    }:
        return
    selected = choices[int(rows[0]) - 1]
    if loses_depth(source, selected):
        data["near_replica"] = False
        return
    data["near_replica"] = rows[1].strip() == "NEAR"
    data["pose_selected"] = selected != source
    if selected != source:
        data["pose_folder"] = selected.name
        data["pose_metrics"] = json.loads((selected / "fit.json").read_text())
        data["pose_outline"] = measurements[choices.index(selected)]
        counts = json.loads((selected / "parts.json").read_text())["counts"]
        data["pose_predictions"] = {
            k: counts[k] for k in data.get("predicted_ids", []) if k in counts
        }
        (root / "model.ldr").write_bytes((selected / "model.ldr").read_bytes())


def judge(root, photos, run, cap, data, version):
    incumbent = data.get("accepted")
    choices = [version] if incumbent is None else [incumbent, version]

    def select(index):
        data["accepted"] = index
        (root / "model.ldr").write_bytes(
            (root / f"v{index}" / "model.ldr").read_bytes()
        )

    if photos:
        metrics = outline(photos[0], root / f"v{version}")
        if metrics:
            data.setdefault("outlines", {})[str(version)] = metrics
    try:
        verdict = compare(run, photos, [root / f"v{i}" for i in choices], cap)
    except (provider.ProviderError, provider.BudgetError):
        if incumbent is None:
            select(version)
            data["near_replica"] = False
        raise
    if incumbent is None:
        select(version)
    data["comparison"] = verdict
    lines = verdict.strip().splitlines()
    if len(lines) >= 2 and lines[0] in {str(i + 1) for i in range(len(choices))}:
        proposed = choices[int(lines[0]) - 1]
        if incumbent is not None and loses_depth(
            root / f"v{incumbent}", root / f"v{proposed}"
        ):
            data["near_replica"] = False
            return verdict
        select(proposed)
        data["near_replica"] = lines[1].strip() == "NEAR"
        if (
            data["near_replica"]
            and (root / f"v{data['accepted']}" / "views.png").exists()
        ):
            evidence = multiview.review(root / f"v{data['accepted']}")
            if multiview.flat(evidence["angles"]):
                data["near_replica"] = False
                data["comparison"] += (
                    "\nThe projecting tips or a whole fan lie in the front plane. Use swivel to restore depth."
                )
    return verdict


def iterate(workshop, root, photos, run, cap, rounds, code, data, *, reserve=0):
    inventory_note = inventory.describe(
        {(pid, color): n for pid, color, n in data.get("inventory", [])}
    )
    if data.get("spatial_plan"):
        inventory_note += (
            "\nKeep the assembly consistent with this plan:\n" + data["spatial_plan"]
        )
    seen = set()
    previous = None
    courses = None
    stalled_edits = 0
    proportion_trial = None
    for version in range(rounds + 1):
        code = loop_repair.unique_script(workshop, pivot_fit.align(code))
        if code in seen:
            data["stopped"] = "Repeated design"
            break
        seen.add(code)
        folder = root / f"v{version}"
        review = workshop.review(code, folder)
        code, review = deck_fit.retry(workshop, code, folder, review)
        code, review = sweep_fit.retry_end(workshop, code, folder, review)
        if (
            version >= 2
            and not data.get("sweep_search")
            and not review.guide
            and "swivel(" in code
            and "frond(" in code
            and "fitted_swivel" not in code
            and "Additional transverse mesh" in review.feedback
            and "components. 0 overlaps." in review.feedback
        ):
            data["sweep_search"] = {"version": version, "before": review.faults}
            code, review = sweep_fit.retry(workshop, code, folder, review)
            data["sweep_search"]["after"] = review.faults
        seen.add(code)
        (folder / "feedback.txt").write_text(review.feedback)
        record = {
            "version": version,
            "parts": review.count,
            "steps": review.steps,
            "faults": review.faults,
            "cost_usd": provider.spend(run) / provider.USD,
        }
        if (folder / "parts.json").is_file():
            counts = json.loads((folder / "parts.json").read_text())["counts"]
            record["used_predictions"] = {
                pid: counts[pid]
                for pid in data.get("predicted_ids", [])
                if pid in counts
            }
        if version == proportion_trial:
            record["local_proportions"] = True
        data["attempts"].append(record)
        print(record, flush=True)
        if review.guide:
            (folder / "model.ldr").write_text(review.guide)
            verdict = judge(root, photos, run, cap, data, version)
            (folder / "verdict.txt").write_text(verdict)
        if review.guide or version == proportion_trial:
            if data.get("near_replica") or version == rounds:
                break
            selected = root / f"v{data['accepted']}"
            metrics = data.get("outlines", {}).get(str(data["accepted"]))
            selected_code = (selected / "build.py").read_text()
            if metrics and proportion_trial is None:
                proportion_trial = -1
                variant = propose(workshop, selected_code, photos[0], metrics)
                if variant and variant not in seen:
                    proportion_trial = version + 1
                    code = variant
                    continue
            # A failed local experiment never starts a paid repair chain.
            target = min(cap, TARGET_USD)
            if provider.spend(run) / provider.USD + reserve + 0.08 >= target:
                data["revision_stop"] = (
                    "Reserved remaining budget for fitting and review"
                )
                break
            try:
                code = sculpt(
                    run,
                    photos,
                    selected_code,
                    selected,
                    data["comparison"]
                    + describe(metrics)
                    + "\nPhoto footprint suggestions to reconsider if relevant:\n"
                    + "\n".join(data.get("footprint_matches", {}).values())
                    + describe_mounts(data.get("tested_mounts", {}))
                    + inventory_note,
                    target - reserve - 0.045,
                    version,
                )
            except ValueError as exc:
                data["stopped"] = str(exc)
                break
            previous = None
            courses = None
            continue
        if version >= rounds:
            break
        feedback = review.feedback
        if not previous or review.faults < previous[0].faults:
            stalled_edits = 0
        if previous and review.faults > previous[0].faults:
            failed = code
            review, code, folder = previous
            delta = difflib.unified_diff(code.splitlines(), failed.splitlines(), n=1)
            feedback = (
                review.feedback
                + "\nA rejected edit made the design worse. Try a different solution."
                + "\nRejected changes:\n"
                + "\n".join(delta)[:1800]
                + "\nResulting problems:\n"
                + feedback[:900]
            )
        else:
            previous = review, code, folder
        if "connected building order" in review.feedback:
            if courses is None:
                courses = course_variants(code)
            variant = next((v for v in courses if v not in seen), None)
            if variant:
                code = variant
                continue
        if data.get("accepted") is not None and stalled_edits >= 2:
            data["revision_stop"] = (
                "Two paid edits failed to reduce faults. Returning to verified geometry."
            )
            break
        try:
            repair_cap = (
                min(TARGET_USD, cap) - reserve
                if data.get("accepted") is not None
                else cap
            )
            code = revise(
                run,
                photos,
                code,
                feedback + inventory_note,
                folder,
                repair_cap,
                version,
            )
            stalled_edits += 1
        except ValueError as exc:
            data["stopped"] = str(exc)
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("photos", nargs="+", type=Path)
    parser.add_argument("--inventory", type=Path, help="LDraw part,color,quantity CSV")
    parser.add_argument("--budget", type=float, default=MAX_USD)
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument(
        "--fit-pivots",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Fit mounts and separate moving sections to a transparent reference",
    )
    args = parser.parse_args()
    if not os.getenv("PIP_STUDWORK_JOB") or not os.getenv("ANTHROPIC_API_KEY"):
        parser.error("Set PIP_STUDWORK_JOB to a fresh directory and ANTHROPIC_API_KEY.")
    provider.api_key = os.environ["ANTHROPIC_API_KEY"]
    data = generate(
        args.photos,
        args.budget,
        args.rounds,
        fit_pivots=args.fit_pivots,
        parts_csv=args.inventory,
    )
    print(data)
    if data["accepted"] is None:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
