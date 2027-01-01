"""Compact, factual build records. Never copy raw provider messages or private paths."""

import hashlib
import json
import re
from pathlib import Path

from .paths import write_json
from .refinement import fit
from .techniques import library


def read(file):
    return json.loads(file.read_text()) if file.is_file() else {}


def keep(row, *keys):
    return {
        k: row[k]
        for k in keys
        if k in row and row[k] is not None and row[k] not in ("", [], {})
    }


def pictures(root):
    """Map many views/phases to each exact image. Keep the final views and source originals too."""
    files, index = {}, {}
    root = root.resolve()
    missing = 0

    def add(file, name, phase):
        nonlocal missing
        if not file.is_file() or not file.resolve().is_relative_to(root):
            missing += 1
            return
        key = hashlib.sha256(file.read_bytes()).hexdigest()
        files[key] = file
        record = index.setdefault(key, {"views": [], "seen_in": []})
        if name not in record["views"]:
            record["views"].append(name)
        if phase and phase not in record["seen_in"]:
            record["seen_in"].append(phase)

    calls = sorted((root / "evidence").glob("*.json"), key=lambda f: int(f.stem))
    for call in calls:
        row = read(call)
        for item in row["images"]:
            if re.fullmatch("[0-9a-f]{64}", item["key"]):
                add(call.parent / (item["key"] + ".png"), item["view"], row["phase"])
    for folder in ("inputs", "final"):
        for file in sorted((root / folder).glob("*")):
            if file.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
                add(file, file.relative_to(root).as_posix(), None)
    # A failed or last-turn candidate may never have reached another model call.
    if (root / "tool-log.json").is_file():
        covered = {view for row in index.values() for view in row["views"]}
        for version in read(root / "attempt.json").get("variants", {}):
            if not re.fullmatch(r"v[0-9]+", version):
                continue
            if not any(view.startswith(version + "/") for view in covered):
                file = root / version / "angle.png"
                if file.is_file():
                    add(file, f"{version}/angle.png", None)
    return index, files, missing


def reason_rows(root, applied):
    sources = {}
    cues = {}
    evidence = {}
    for path in sorted((root / "techniques").glob("*.json")):
        if not re.fullmatch(r"(draft|vision-\d+)", path.stem):
            continue
        plan = read(path)
        shown = plan.get("shown", {})
        for k, ids in shown.items():
            sources.setdefault(k, set()).update(ids)
        for option in plan.get("options", []):
            for match in option["ranked"]:
                key = match["id"]
                if option["target"] in shown.get(key, ()):
                    cues.setdefault(key, set()).update(match["matches"])
                    if (
                        match.get("similarity") is not None
                        or "parts" in match
                        or "successes" in match
                    ):
                        evidence[key] = dict(
                            target=option["target"],
                            **keep(match, "similarity", "parts", "successes"),
                        )
    used = []
    for raw in applied:
        row = keep(raw, "id", "why", "basis", "verified_by")
        key = row["id"]
        if key in sources:
            row["suggested_for"] = sorted(sources[key])
        if key in cues:
            row["matched_cues"] = sorted(cues[key])
        if key in evidence:
            row["retrieval"] = evidence[key]
        if example := library().get(key, {}).get("example"):
            row["example"] = example
        used.append(row)
    return used


def mechanism_decisions(root, final):
    """Only claim a transfer from final, replayed geometry, never from a suggestion."""
    from .donor_fit import FAMILIES

    fits = read(root / "section-fits.json")
    shortlist = read(root / "bearing-options.json") or []
    reservations = read(root / "bearing-plan.json").get("trials", [])
    reserved = [
        r for r in final.get("changes", []) if r.get("action") == "reserved bearing"
    ]
    offered = read(root / "assembly-options.json") or []
    plan = read(root / "section-plan.json") or []
    options = {r["key"]: r for r in [*offered, *shortlist]}
    shown = {r["key"] for r in offered}
    used = {r["donor"] for r in fits.get("installed", []) if r.get("donor")}
    used.update(r["key"] for r in reserved)
    for row in reservations:
        options.setdefault(row["key"], {"ids": row["parts"], "section": row["section"]})
        if row["proof"]:
            shown.add(row["key"])
    if cover := fits.get("cover"):
        used.add(cover["source"])
    for row in final.get("assembly_transfers", []):
        if row.get("installed"):
            used.add(row.get("resolved", row["key"]))
    payload = read(root / "payload-fit.json")
    attempts = fits.get("attempts", []) + payload.get("attempts", [])
    for pose in payload.get("poses", []):
        used.add(pose["source"])
    keys = list(
        dict.fromkeys(
            [
                *options,
                *(k for r in plan for k in r["candidates"]),
                *(r["key"] for r in attempts if r.get("key")),
                *sorted(used),
            ]
        )
    )
    summary = []
    for key in keys:
        item = options.get(key, {})
        checks = [r for r in attempts if r.get("key") == key]
        reasons = list(dict.fromkeys(r["reason"] for r in checks))
        reasons.extend(
            r["reason"]
            for r in final.get("assembly_transfers", [])
            if r.get("key") == key and r.get("reason")
        )
        ids = item.get("ids") or next(
            (r["parts"] for r in checks if r.get("parts")), []
        )
        same_interface = [
            r["section"]
            for r in fits.get("connections", [])
            if ids and r["parts"][0] == ids[0] and r["parts"][1] in ids
        ]
        if key in used:
            status = "installed"
        elif any("parts" in r for r in checks):
            status = "tested and declined"
        elif reasons:
            status = "not selected"
        elif not fits:
            status = "no final fitting record"
        elif key not in options:
            status = "outside shortlist"
        else:
            status = "no recorded fitting attempt"

            role = FAMILIES.get((item.get("ids") or [""])[0])
            if role:
                relevant = [
                    s
                    for s in fits.get("sections", {}).values()
                    if role in s["functions"]
                ]
                reasons.extend(
                    sorted(
                        {
                            s["decision"]
                            for s in relevant
                            if s.get("decision") != "installed"
                        }
                    )
                )
                if not relevant:
                    reasons.append("no final section matched this movement")
                elif not reasons:
                    reasons.append("another placement selected")
            elif item.get("ids"):
                reasons.append("no automatic adapter for this interface")
        summary.append(
            {
                "key": key,
                "source": key.partition(":")[0],
                "section": item.get("section"),
                "parts": ids,
                "matching_interfaces_in_build": same_interface,
                "targets": item.get("targets", [])
                or [r["section"] for r in plan if key in r["candidates"]],
                "shown_to_designer": key in shown,
                "status": status,
                "reasons": list(dict.fromkeys(reasons)),
            }
        )
    return summary


def describe(root):
    """Keep requested changes, decisions and verified improvements separate."""
    attempt = read(root / "attempt.json")
    target = read(root / "target.json")
    refs = read(root / "body-study/coupe-example.json") or read(
        root / "body-study/coupe-skipped.json"
    )
    plan = read(root / "feature-studies.json")
    iterations = read(root / "refinement.json")
    selected = attempt.get("selected")
    rows = {k: read(root / k / "validation.json") for k in attempt.get("variants", {})}
    final = rows.get(selected, {})
    body = read(
        root / final.get("body_study", {}).get("basis", "body-study") / "decision.json"
    )
    for_image = keep(refs, "title", "source", "reason", "assembly_replayed", "search")
    sections = [
        keep(r, "region", "file", "ids", "lesson", "technique", "image", "search")
        for r in refs.get("sections", [])
    ]
    covered = {i for r in sections for i in r.get("ids", [])}
    studies = {
        str(f["id"]): f["references"]
        for f in plan.get("features", [])
        if f["id"] not in covered and f.get("references")
    }
    revisions = {
        p.stem: read(p) for p in sorted((root / "techniques").glob("vision-*.json"))
    }
    notes = {
        "version": 1,
        "revision_studies": {
            k: v["studies"] for k, v in revisions.items() if v.get("studies")
        },
        **keep(attempt, "selected", "finished", "cost_usd"),
        "subject": target.get("subject", ""),
        "example": for_image,
        "sections": sections,
        "catalog_by_target": studies,
        "construction_studies": plan.get("studies", {}),
        "construction_plan": read(root / "construction-plan.json"),
        "bearing_plan": read(root / "bearing-plan.json"),
        "reserved_bearings": [
            r for r in final.get("changes", []) if r.get("action") == "reserved bearing"
        ],
        "mechanism_decisions": mechanism_decisions(root, final),
        "section_plan": read(root / "section-plan.json"),
        "section_fits": read(root / "section-fits.json"),
        "payload_fit": read(root / "payload-fit.json"),
        "assembly_options": read(root / "assembly-options.json"),
        "assembly_transfers": final.get("assembly_transfers"),
        "study_edits": read(root / "study-edits.json"),
        "study_adaptation": final.get("study_adaptation"),
        "figure_edits": read(root / "figure-edits.json"),
        "targets": {str(f["id"]): f["section"] for f in target.get("features", [])},
        **keep(final, "figure", "figure_adaptation"),
        "geometry": keep(body, "config", "reason", "tested"),
        "techniques": reason_rows(root, final.get("techniques", [])),
        "offered": {
            f.stem: read(f).get("shown", {})
            for f in sorted((root / "techniques").glob("*.json"))
            if re.fullmatch(r"(draft|vision-\d+)", f.stem)
        },
        "checks": {
            **keep(
                final,
                "parts",
                "components",
                "wheel_sets",
                "rims",
                "clip_hinges",
                "changes",
            ),
            **keep(
                final.get("assembly", {}), "replay_verified", "verified_connections"
            ),
        },
        "candidates": {},
        "reviews": [],
        "stop": iterations.get("stop", ""),
    }
    for k, row in rows.items():
        for change in row.get("changes", []):
            requested = change.get("action") == "mount request"
            failed = change.get("action") == "part preference" and change.get(
                "failures"
            )
            if requested or failed:
                gap = keep(
                    change,
                    "part",
                    "intent",
                    "section",
                    "color",
                    "xzy",
                    "direction",
                    "seat",
                    "requested_host",
                    "failures",
                    "used",
                    "used_color",
                    "supports",
                    "proposed_alternative",
                )
                gap.update(
                    candidate=k,
                    selected=k == selected,
                    source="agent request" if requested else "placement check",
                )
                notes.setdefault("part_gaps", []).append(gap)
        summary = keep(row, "valid", "parts", "completion", "rims")
        summary.update(keep(row, "figure"))
        if row.get("errors"):
            summary["problem"] = str(row["errors"][0])[:200]
        if row.get("body_study", {}).get("preserved") is False:
            summary["outline_rejected"] = True
        if row.get("weak_links"):
            summary["weak_links"] = len(row["weak_links"])
        notes["candidates"][k] = summary
    grades = {}
    for step in iterations.get("rounds", []):
        n, base, request = step["index"], step["base"], step["request"]
        chosen = step.get("selected", base)
        folder = root / "rounds" / str(n)
        ballot = read(folder / "selection.json")
        ranking = read(folder / "ranking.json").get("scores", {})
        decision = keep(
            step,
            "index",
            "base",
            "selected",
            "sections",
            "reason",
            "retry",
            "error",
            "remaining",
            "shared",
        )
        decision["observed"] = request.get("note", "")
        decision["requested"] = [
            keep(c, "id", "observed", "action") for c in request.get("checks", [])
        ]
        if request.get("reopen"):
            decision["reopened"] = request["reopen"]
        if step.get("study"):
            decision["body_choice"] = read(root / step["study"] / "decision.json").get(
                "config", {}
            )
        options = {}
        previous = {r["id"] for r in rows[base].get("techniques", [])}
        for key in step.get("candidates", []):
            if key == base:
                continue
            current = {r["id"] for r in rows[key].get("techniques", [])}
            change = ranking.get(key, {})
            result = keep(change, "excluded")
            if key in ballot:
                result.update(keep(ballot[key], "note", "error"))
            if current - previous:
                result["technique_reasons"] = [
                    keep(r, "id", "why", "basis")
                    for r in rows[key].get("techniques", [])
                    if r["id"] in current - previous
                ]
            if rows[key].get("valid"):
                if current - previous:
                    result["added"] = sorted(current - previous)
                if previous - current:
                    result["removed"] = sorted(previous - current)
            verdict = change.get("progress", {})
            result.update(keep(verdict, "improved", "regressed", "obscured"))
            if key == "stock":
                result["packing"] = keep(
                    read(root / "stock-trial.json"), "section", "saved", "tint"
                )
            options[key] = result
        decision["edits"] = options
        if chosen != base and chosen in ballot:
            # An improvement may still be partial. Only label full visible matches fixed.
            ids = set(options.get(chosen, {}).get("improved", []))
            decision["fixed"] = [
                c["id"]
                for c in ballot[chosen].get("checks", [])
                if c["id"] in ids and fit(c) == 4
            ]
        if ballot and not ballot.get(chosen, {}).get("error"):
            grades = ballot
        notes["reviews"].append(decision)
    winner = (grades or read(root / "selection.json")).get(selected, {})
    if not winner and selected:
        winner = read(root / f"critique-{selected.lstrip('v')}.json")
    notes["final_review"] = keep(winner, "note", "repair_ids", "error")
    if retrieval := read(root / "retrieval.json"):
        from .experience import verified

        notes["retrieval"] = retrieval
        groups = {
            "index": "embeddings-indexed-",
            "queries": "embeddings-queries-",
            "expansion": "search-expand-",
            "technique_selection": "search-pick-",
            "visual_references": "example-selection",
        }
        if usage := attempt.get("usage"):
            retrieval["cost_usd"] = {
                name: round(
                    sum(
                        row["usd"]
                        for phase, row in usage.items()
                        if phase.startswith(prefix)
                    ),
                    9,
                )
                for name, prefix in groups.items()
            }
        notes["verified_applications"] = verified(notes, final, winner, target, refs)
    return {k: v for k, v in notes.items() if v not in ("", {}, [], None)}


def workshop_history(root, notes):
    """Index bounded, owner-facing decisions without copying program or tool output."""
    calls = read(root / "tool-log.json")
    if not isinstance(calls, list) or not calls:
        return
    decisions = iter(read(root / "design-notes.json") or [])
    candidates = notes["candidates"]
    ballot = read(root / "selection.json")
    history = []
    pending = []
    for row in calls:
        tool = row["tool"]
        result = row.get("result", "")
        version = row.get("version")
        entry = keep(row, "turn", "tool")
        if result.startswith("Error:"):
            entry["failed"] = True
            if tool in {"edit_script", "fit_section"}:
                for previous in pending:
                    previous["reverted"] = True
                pending.clear()
        elif row.get("target") and re.fullmatch(r"[\w :.,+-]{1,120}", row["target"]):
            entry["target"] = row["target"]
        elif tool == "notes":
            if decision := next(decisions, ""):
                entry["decision"] = decision[:800]
        elif tool == "fit_section":
            # Successful fit results contain only the section, anchors and donor.
            match = re.fullmatch(
                r"(?:Applied|Appended) ([\w: .-]{1,320})\. Run and check connections before accepting\.",
                result,
            )
            if match:
                entry["fit"] = match[1]
        elif tool == "view_image":
            entry["views"] = [
                v for v in result.split() if v in {"front", "rear", "angle", "side", "custom"}
            ]
        if tool == "finish_model" and not entry.get("failed"):
            version = read(root / "studio-result.json").get("requested") or version
        if version in candidates:
            entry["version"] = version
            if tool == "run_script":
                entry["valid"] = candidates[version].get("valid")
                for previous in pending:
                    previous["version"] = version
                pending.clear()
            elif tool == "restore":
                pending.clear()
        elif tool in {"edit_script", "fit_section", "notes"} and not entry.get("failed"):
            pending.append(entry)
        history.append(entry)

    notes["tool_history"] = history
    for version, candidate in candidates.items():
        candidate["tool_indices"] = [
            i for i, call in enumerate(history) if call.get("version") == version
        ]
        candidate["image_indices"] = [
            i for i, image in enumerate(notes["images"])
            if any(view.startswith(version + "/") for view in image["views"])
        ]
        if verdict := ballot.get(version, {}).get("note"):
            candidate["review"] = verdict[:800]


def save(root):
    root = Path(root)
    notes = describe(root)
    index, files, missing = pictures(root)
    notes["images"] = [
        {**record, "link": files[key].relative_to(root.resolve()).as_posix()}
        for key, record in index.items()
    ]
    if missing:
        notes["missing_images"] = missing
    workshop_history(root, notes)
    write_json(root / "build-notes.json", notes)
    if used := notes.get("verified_applications"):
        from .experience import remember

        remember(notes["retrieval"]["scope"], used, read(root / "request.json"))
    return notes
