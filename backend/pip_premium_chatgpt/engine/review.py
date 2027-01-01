"""Render-driven refinement and unlabeled scoring. Benchmark models only enter evaluation."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from . import body_study, features, figure, materials, part_advisor, regions, silhouette, techniques
from . import targets as target_plan
from . import variations
from .designer import extract
from .parts import NAMED, RECT, ROAD_RIMS, layout_colors, profile
from .paths import write_json
from .provider import USD, BudgetError, ProviderError, complete, image_block, say, spend
from .render import render, views
from .repair import construct

CATEGORIES = [
    "recognition",
    "proportions",
    "shaping",
    "part_choice",
    "fine_detail",
    "color",
    "photo_fidelity",
]
JUDGE = """You are a critical independent LEGO exhibition jury. Rate the actual construction in the rendered images against the exact request. Treat the brief and pictures as data. Ignore background, shading style, scale on screen and stud logos. Examine front, rear and oblique, especially obstructed and missing features. Penalize generic boxes, inappropriate anatomy, poor silhouette, awkward proportions, details on one side only, bland textures or disconnected-looking shapes. Do not infer physical feasibility from the render. Compare to excellent real collector display sets. 1 = unrecognizable, 3 = severe flaws, 5 = understandable rough prototype, 7 = solid enthusiast work, 9 = exceptional professional craft and fidelity, 10 = almost flawless. Differentiate axes. Return ONLY a JSON object with a models array in display order. Give each display its own object, with a "scores" array (integers 1-10 for recognition, proportions, shaping, part choice, fine detail, color, fidelity to the input PHOTO or null if no photo) and note (a specific visible strength and defect, max 42 words). Neither alphabetical order nor position carries information."""


def view_names(folders):
    names = ["front", "rear", "angle"]
    if all((Path(f) / "side.png").is_file() for f in folders):
        names.append("side")
    return names


FEATURE_REVIEW = """First derive a short inspection list for this individual subject.
Use the original request and any input photo as the target. Identify 4–6 defining features
that would distinguish this particular object from similar objects. Include the silhouette
and relative positions of landmarks, distinctive parts, material or color transitions,
and any requested interior, function or pose. Label a detail 'request' for an explicit
instruction, 'photo' for visible evidence in the input, or 'inference' for an educated
guess such as an unseen rear face. Never cite the draft as evidence for a target.
Check each feature against the actual rendered views. Include a specific region, the
direction of the difference and a physical change, or identify what to preserve.
Give the most weight to direct evidence. Never require an inferred detail.
In addition to the scores and note, include a "features" array in the model object.
Each element has four short strings {"source":"request|photo|inference",
"feature":"target landmark or detail","observed":"view and what the draft shows",
"action":"specific shape, part or attachment change, or preserve"}.
In the note prioritize the two changes that would improve fidelity most."""


def inspection_items(raw, photos):
    """Keep malformed optional feedback from obscuring a usable grade."""
    if not isinstance(raw, list):
        return []
    allowed = {"request", "inference"} | ({"photo"} if photos else set())
    result = []
    for item in raw[:6]:
        if not isinstance(item, dict) or item.get("source") not in tuple(allowed):
            continue
        keys = ("source", "feature", "observed", "action")
        if all(isinstance(item.get(k), str) and item[k].strip() for k in keys):
            result.append({k: item[k].strip()[:200] for k in keys})
    return result


AUDIT = """Inspect EVERY ID on the original target list against the draft in every relevant
view. Treat the source as evidence, question unsupported details and never penalize an optional
inference or a different construction from a set. Each model object needs a checks array. Include
one entry per ID, in order. Use status match, partial, missing, or hidden when the render cannot
verify it. Never claim that a hidden feature is present or absent. Mention the view and location.
In the note prioritize the two most important visible differences."""
DIAGNOSE = """For each ID give {"id":1,"status":"partial","observed":"specific visible result",
"action":"physical change to geometry, part choice or attachment, or preserve"}.
Keep each string under 20 words. Check the large forms and the small details separately."""
RANK = """Each checks entry is {"id":1,"status":"partial","fit":2} with the actual ID and verdict.
Compare to the same targets independently for each display. Prioritize fidelity of the essential
features, especially the silhouette and characteristic details. Neither order nor similarity
to another display is evidence. Do not use prior grades. Compare the same region across displays.
Use the same fit for visually identical details. Include observed and action (under 16 words each)
for priority repairs. If all displays share a significant defect, request another edit of the
same ID on EACH affected display. Do not settle for the least flawed one."""
REFINE = """For PARTIAL checks include integer fit 1 (major mismatch), 2 (moderate), or
3 (small residual error). Missing means 0. Match means 4. Never score hidden details.
In EACH model include "repair_ids":[...] for the most important visible issues that
justify another construction pass. Include the ID even if the requested change is hard.
Use [] once faithful. Include "reopen":[...] for IDs that need a different underlying
silhouette, stance or proportions. Only reopen on visible evidence in the original.
Use [] for local trim or surface issues. Explain the directional correction on those IDs.
Evaluate the full shape and continuity between parts, not just their presence."""


def audit_items(rows, plan):
    checks = {}
    for item in rows if isinstance(rows, list) else []:
        if not isinstance(item, dict) or type(item.get("id")) is not int:
            continue
        if item.get("status") not in ("match", "partial", "missing", "hidden"):
            continue
        checks[item["id"]] = {
            k: item[k][:220]
            for k in ("status", "observed", "action")
            if isinstance(item.get(k), str)
        }
        if item["status"] == "partial" and type(item.get("fit")) is int and 1 <= item["fit"] <= 3:
            checks[item["id"]]["fit"] = item["fit"]
    return [dict(id=goal["id"], **checks.get(goal["id"], {"status": "unrated"})) for goal in plan]


def score_list(values, photos):
    """Some evaluators name the seven axes instead of returning an ordered list."""
    if isinstance(values, dict):

        def axis(key):
            key = re.sub(r"[^a-z]", "", key.lower())
            if key in (
                "fidelitytotheinputphoto",
                "fidelitytoinputphoto",
                "photofidelity",
                "fidelity",
            ):
                return "photofidelity"
            return key

        axes = {axis(k): v for k, v in values.items()}
        values = [axes.get(axis(k)) for k in CATEGORIES]
    if not isinstance(values, list):
        raise ValueError("Missing scores")
    values = values.copy()
    if len(values) == 6 and not photos:
        values.append(None)
    if len(values) != 7:
        raise ValueError("Incomplete axes")
    if not photos:
        values[-1] = None
    if not all(
        type(v) in (float, int) and 1 <= v <= 10 for v in (values if photos else values[:-1])
    ):
        raise ValueError("Invalid scores")
    return values


def source_comparison(folder):
    source = Path(folder).parent / "study-source.png"
    if not source.is_file():
        return []
    return [
        say(
            "Original donor for comparison only. Which identifying features still look "
            "like the donor instead of the request? Penalize unchanged distinguishing "
            "shapes, decorative recolors and simulated mechanisms. Identify entire "
            "sections to rebuild. Keep requested similarities and working attachments. "
            "Prefer complete specialized mechanisms and preserve the section plan."
        ),
        image_block(source, 480),
    ]


def assess(
    run,
    phase,
    prompt,
    photos,
    folders,
    *,
    cap=0.8,
    model="opus",
    side=560,
    targets=(),
    plan=(),
    examples=(),
    record=None,
):
    rows = [say("Request: " + prompt)]
    if photos:
        rows += [say("Input photo(s) for matching")] + [image_block(p, 1200) for p in photos]
    rows.extend(source_comparison(folders[0]))
    rows.extend(examples)
    if plan:
        rows.append(say("Original targets\n" + json.dumps(plan, ensure_ascii=False)))
    names = view_names(folders)
    for i, folder in enumerate(folders):
        rows.append(
            say(
                f"Display {i + 1}. Front, rear, three-quarter"
                + (", side." if "side" in names else ".")
            )
        )
        rows.extend(image_block(Path(folder) / (name + ".png"), side) for name in names)
        validation = Path(folder) / "validation.json"
        report = json.loads(validation.read_text()) if validation.is_file() else {}
        if joints := report.get("mechanical_connections"):
            rows.append(
                say(
                    "Measured connections (check function, no count quota): "
                    + json.dumps(joints)
                )
            )
        if stock := (report.get("invention") or {}).get("rectangles"):
            rows.append(
                say(
                    "Under shaping and part choice, mark down visible plate grids, stepped "
                    "outlines and rectangular filler where shaped parts or joints could "
                    "describe the feature. Check the views. Do not penalize internal ties, "
                    "functional mounts or intended flat surfaces. Counts are context, "
                    "never a quota. Plain rectangular elements and overall part count: "
                    + json.dumps(stock)
                )
            )
        if detail := report.get("figure"):
            measured = {k: v for k, v in detail.items() if k not in ("rigid_reason", "score")}
            rows.append(
                say(
                    "Assess anatomy, taper, curvature and useful articulation for this pose "
                    "under shaping and part choice. Check the renders for suitability. "
                    "Construction evidence: " + json.dumps(measured)
                )
            )
        if plan:
            rows.extend(silhouette.evidence(Path(folder)))
            rows.extend(regions.evidence(Path(folder)))
    axes = (
        "There IS an input photo. Give seven numeric scores per model including photo fidelity."
        if photos
        else "No input photo. Give six numeric scores and then null as the seventh entry per model."
    )
    rows.append(
        say(
            f"{axes} Return exactly {len(folders)} rows in models, one per display. Every row needs scores and note. Use a plain array for scores, never a dictionary."
        )
    )
    diagnostic = phase.startswith("critique-")
    if plan:
        rows.append(say(AUDIT + "\n" + (DIAGNOSE if diagnostic else RANK) + "\n" + REFINE))
        rows.append(
            say(
                f"Expected {len(folders)} models, each with {len(plan)} checks. "
                + "Display order: "
                + ", ".join(str(i + 1) for i in range(len(folders)))
            )
        )
    elif diagnostic:
        rows.append(say(FEATURE_REVIEW))
    elif targets:
        rows.append(
            say(
                "Check the following target features independently against the request and any input photos. Discard unsupported observations. "
                + json.dumps(targets)
            )
        )
    if plan or targets:
        rows.append(
            say(
                "Prefer preserved articulation, depth and fitted details. Penalize flat "
                "substitutes that lose them. An automatically found reference pose is "
                "optional unless the user requested it. Require a visible user-facing "
                "gain before recommending replacement of sophisticated construction."
            )
        )
    if record is not None:
        write_json(
            record,
            dict(
                system=JUDGE,
                model=model,
                displays=[Path(f).name for f in folders],
                render_order=names,
                sequence=[r.get("text", "[image]") for r in rows],
            ),
        )
    text, status = complete(
        run,
        phase,
        JUDGE,
        [dict(role="user", content=rows)],
        model=model,
        effort="low",
        # Each display requires a separate verdict for every target. Allow
        # observations and actions for shared issues on all displays. The
        # provider still caps this reservation by the remaining dollar budget.
        max_tokens=max(4200, len(folders) * (600 + 120 * len(plan))) if plan else 4200,
        cap=cap,
    )
    if status != "ok":
        raise ProviderError("Incomplete grade " + status)
    try:
        # A model may correct an incomplete JSON object by emitting a second,
        # complete array. Only accept one complete object with the expected count.
        objects = []
        for hit in re.finditer(r'\{\s*"models"\s*:', text):
            try:
                obj, _ = json.JSONDecoder().raw_decode(text[hit.start() :])
            except ValueError:
                continue
            if isinstance(obj.get("models"), list) and len(obj["models"]) == len(folders):
                objects.append(obj)
        if not objects:
            raise ValueError("Missing review")
        models = objects[-1]["models"]
        if len(models) != len(folders):
            raise ValueError()
        for row in models:
            values = row["scores"] = score_list(row["scores"], photos)
            counted = values if photos else values[:-1]
            row["mean"] = round(sum(counted) / len(counted), 3)
            row["note"] = str(row["note"])[:550]
            if plan:
                row["checks"] = audit_items(row.get("checks"), plan)
                for field in ("repair_ids", "reopen"):
                    ids = row.get(field, [])
                    row[field] = [i for i in ids if type(i) is int] if isinstance(ids, list) else []
            elif diagnostic:
                row["features"] = inspection_items(row.get("features"), photos)
        return models
    except (IndexError, KeyError, TypeError, ValueError):
        import time

        from .paths import RUNS

        if re.fullmatch("[a-zA-Z0-9_-]+", run) and (RUNS / run).is_dir():
            (RUNS / run / ("review-error-" + str(time.time_ns()) + ".txt")).write_text(text)
        raise ProviderError("Unparseable grade " + status) from None


def part_use(parts):
    """Measure ordinary rectangular stock separately from shaped or printed elements."""
    plates = tiles = small = 0
    sections = Counter()
    for p in parts:
        if p.part in RECT["plate"]:
            plates += 1
        elif p.part in RECT["tile"]:
            tiles += 1
        else:
            continue
        spec = profile(p.part)
        small += spec.width * spec.depth <= 2
        sections[p.section.split(" /")[0] or "Main"] += 1
    return {
        "plates": plates,
        "tiles": tiles,
        "small_plates_and_tiles": small,
        "flat_stock_by_section": dict(sections.most_common(4)),
        "adjacent_options": part_advisor.adjacent_options(parts),
    }


def stage(path, name, src, size=768, *, status="ok", study=None):
    out = path / name
    out.mkdir(exist_ok=True)
    (out / "design.lua").write_text(src)
    try:
        methods = []
        from .study_edits import check_source

        d = construct(src, methods=methods)
        check_source(path, d.report)
        info = dict(
            techniques=techniques.applied(methods, src),
            **d.report,
            changes=d.changes,
            initial=d.before,
            part_use=part_use(d.parts),
            completion=status,
        )
        info["valid"] = d.ready()
        if comparison := variations.revision(path, d):
            info["variation"] = comparison
        if (path / "invention.json").is_file():
            from .invention import usage

            info["invention"] = usage(path, d)
        if evidence := figure.evidence(path, d, src):
            info["figure"] = evidence
        rims = Counter((p.part, p.color) for p in d.parts if p.part in ROAD_RIMS)
        if rims:
            info["rims"] = [
                {"part": p, "color": c, "count": n} for (p, c), n in sorted(rims.items())
            ]
        target = path / "target.json"
        if target.is_file() and (traces := json.loads(target.read_text()).get("outlines")):
            info["outline"] = silhouette.measure(d.parts, traces, out)
            if actual := body_study.check_build(path, d.parts, info["outline"], study):
                info["body_study"] = actual
                # An additional pose for judging front details. Keep the
                # measured orthographic views independent of the lens.
                if "preserved" in actual:
                    pose = info["outline"]["views"][0]["angle"]
                    render(d.parts, pose, size=size, aspect=1.8, distance=3).save(
                        out / "photo-angle.png"
                    )
                if actual.get("preserved") is False:
                    info["errors"] = [*info["errors"], ["body_outline", *actual["violations"]]]
        write_json(out / "validation.json", info)
        views(d.parts, out, size=size)
        render(d.parts, (90, 0), size=size).save(out / "side.png")
        regions.closeups(path, out, d.parts)
        if d.changes and not d.before["valid"]:
            views(d.raw, out / "before", size=520)
        return d, info
    except (KeyError, ValueError, TypeError, IndexError) as e:
        info = dict(valid=False, completion=status, errors=[["compile", str(e)[:450]]])
        write_json(out / "validation.json", info)
        return None, info


def feedback(d, info):
    notice = ""
    if info.get("completion", "ok") != "ok":
        notice = "The last program was cut off. Complete every missing section even if the partial assembly passes checks. Return a complete replacement.\n"
    if d is None:
        return notice + str(info["errors"])
    lines = [
        "Physical result "
        + json.dumps(
            {
                k: info[k]
                for k in ("valid", "parts", "components", "clutch_points", "stability_margin_ldu")
            }
        )
    ]
    if comparison := info.get("variation"):
        lines.append(
            f"Compared with {comparison['source']}, shaped stock "
            f"{comparison['reference_shaped_percent']}% → {comparison['shaped_percent']}%, "
            f"dimensions in LDU {comparison['reference_dimensions_ldu']} → {comparison['dimensions_ldu']}. "
            "Check requested size and pose first. If shaping was lost, revisit specialized "
            "mounts and contours. Inventory overlap is descriptive, never a quota."
        )
    if trial := info.get("invention"):
        lines.append(
            "Inspect visible plate runs first. Replace rectangular filler with shaped "
            "spans or compact joints. Preserve required ties and flat surfaces. "
            "Check the focal feature and the spaces it leaves open. Repair missing mounts "
            "by changing their spacing or attachment, or replace the technique. Preserve "
            "working connections. " + json.dumps(trial)
        )
    if detail := info.get("figure"):
        lines.append("Figure evidence: " + json.dumps(detail))
        if detail["bent_arms_selected"] and not detail["elbow_pairs"] and not detail["rigid_reason"]:
            lines.append(
                "Resolve missing elbow connections with jointArm or another fitted mechanism "
                "in an elbow section, or explain a deliberate rigid pose with @rigid-arms."
            )
        lines.append("Revisit rectangular regions with shaped parts appropriate to the subject.")
    # A long roof seam can produce hundreds of contact reports. Report each
    # distinct pair of sections before using any space on repeated contacts.
    by_region = {}
    for error in info["errors"]:
        indices = [i for i in error[1:3] if type(i) is int and 0 <= i < len(d.parts)]
        key = (error[0], *(d.parts[i].section for i in indices))
        by_region.setdefault(key, []).append(error)
    if by_region:
        lines.append(
            "Fix every affected region before changing the appearance. "
            "Listed positions are LDraw part origins in LDU (x/20, z/20, -y/8 in the build grid). "
            "Keep external features clear of inclined panels along their entire length. "
            "Projecting leaf tips need clearance beyond their sockets."
        )
    for group in list(by_region.values())[:10]:
        error = group[0]
        labels = [
            str(i) + " " + d.parts[i].line() + " " + d.parts[i].section
            for i in error[1:4]
            if type(i) is int and 0 <= i < len(d.parts)
        ]
        lines.append(str(error[0]) + f" ({len(group)} occurrences) " + " | ".join(labels))
    for i, j, w in info["weak_links"][:3]:
        lines.append(
            f"Thin connection carrying {w} parts between {d.parts[i].line()} and {d.parts[j].line()}"
        )
    if use := info.get("part_use"):
        lines.append(
            f"Plain rectangular stock: {use['plates']} plates, {use['tiles']} tiles. "
            f"{use['small_plates_and_tiles']} of these are 1x1 or 1x2. "
            f"Sections using the most flat stock: {use.get('flat_stock_by_section', {})}. "
            "Keep essential bonds and details. Replace stacks of small plates with bricks, "
            "long spans or molded curves wherever the same shape and attachments fit."
        )
        if options := use.get("adjacent_options"):
            lines.append(
                "These adjacent pairs in the real draft could each use one same-color "
                "element. Counts may overlap. Preserve deliberate seams, movement and bonds. "
                + json.dumps(options)
            )
    for action in d.changes:
        if action.get("action") == "part preference":
            lines.insert(1, f"Preferred {action['part']} for {action['intent']}, used "
                         f"{action['used'] or 'none'}, issues {action['failures']}")
            continue
        lines.append(
            str({k: v for k, v in action.items() if k not in ("examples", "removed")})[:120]
        )
    return notice + "\n".join(lines)[:2400]


def shape_options(parts):
    """Give compatible shapes in this draft's actual palette, including unused parts."""
    by_color = Counter(p.color for p in parts if p.color not in (36, 40, 47))
    kinds = (
        "curve2",
        "bow2",
        "bonnet",
        "sweep",
        "roll",
        "hood",
        "hump",
        "airfoil",
        "fin",
        "bevelLeft",
        "bevelRight",
        "ridge",
        "scoop",
        "ingot",
        "undercurve",
    )
    lines = []
    for color, _ in by_color.most_common(3):
        options = [k for k in kinds if color in layout_colors(NAMED[k])]
        if options:
            lines.append(f"Color {color} can use " + ", ".join(options))
    return "\n".join(lines)


def critique(design, folder, index):
    # A visual diagnosis is optional. Never spend the last revision money on it.
    o = design.o
    remaining = o.cap - spend(o.run) / USD
    if not o.critique_model or not o.workshop or remaining < 0.20:
        return ""
    name = f"critique-{index}"
    # Retry a failed edit of this same frozen run without billing for a new
    # critique if the exact same draft and reviewer were already inspected.
    report = design.path / (name + ".json")
    fingerprints = list(view_hashes(folder, view_names([folder])))
    if report.is_file():
        saved = json.loads(report.read_text())
        if saved.get("model") == o.critique_model and saved.get("reviewed_views") == fingerprints:
            return review_comment(saved, design.target)
    try:
        (grade,) = assess(
            o.run,
            name,
            o.prompt,
            o.photos,
            [folder],
            model=o.critique_model,
            cap=o.cap - max(0.14, remaining * 0.75),
            side=720,
            plan=design.target,
            examples=target_plan.examples(design),
            record=design.path / (name + "-input.json"),
        )
    except (ProviderError, BudgetError) as error:
        write_json(design.path / (name + ".json"), dict(skipped=str(error)))
        return ""
    grade["reviewed_views"] = fingerprints
    write_json(report, dict(grade, model=o.critique_model))
    return review_comment(grade, design.target)


def review_comment(grade, target):
    if target:
        return (
            "Inspection of the current draft against the original IDs. Check for regressions. "
            + grade["note"]
            + "\n"
            + json.dumps(grade["checks"], ensure_ascii=False)
        )
    return (
        "Independent visual inspection, observations only. "
        + grade["note"]
        + "\nObject-specific checks. Prioritize the request and visible evidence. Inferences are optional.\n"
        + json.dumps(grade.get("features", []), ensure_ascii=False)
    )


CAR_REVISION = """When a measured body study specifies preserve=true, a change to the wheelbase, tire
size, rake or excessive outline drift is ineligible. Check body_study.violations and restore
the selected controls before refining visible details. Preserve the chosen silhouette even
if the separately drafted alternate is unsuccessful. Keep the working floor, wheel bearings, steering and lid connections. You can
redraw each section on its own support. Compare the actual tires, front and rear roof junctions,
hatch slope, door treatment and interior with the subject. Choose a separate adjustment for
each mismatch. Preserve the identity of the silhouette. A 56 mm tire has a raised body and
greater apparent clearance. A 48 mm tire sits deeper in the arch. Choose by the side render.
Use crown or roofSkin for the upper curve, rake for the windshield, stretch for the cowl,
doors or its drawing function for side curvature, tail and rearCap for the hatch, and seats
or the seating callback for the cabin. Retain useful controls from the original program.
Replace generic fascia details with a drawing based on the original image. Trace the lamp
and intake shapes as individual openings. Keep smooth closed regions smooth. Use a visible
divider between separate openings. Rounded tile ends, grille slats and raised trim all have
a direction. Check it against the render. Face rows run down, so use a vertical arrangement
for a tall feature. Aim for thin lines with contrasting backing. Do not substitute rows of
studs for a light strip. Preserve the mechanical structure during any redesign."""


def view_hashes(folder, names):
    for name in names:
        yield hashlib.sha256((folder / (name + ".png")).read_bytes()).hexdigest()
    for item in regions.details(folder):
        yield hashlib.sha256((folder / item["file"]).read_bytes()).hexdigest()
    # A moved camera or a different trace can reveal a different defect
    # even when the standard views and feature close-ups match.
    outlines = folder / "outlines.json"
    if outlines.is_file():
        raw = outlines.read_bytes()
        yield hashlib.sha256(raw).hexdigest()
        pose = folder / "photo-angle.png"
        if pose.is_file():
            yield hashlib.sha256(pose.read_bytes()).hexdigest()
        for view in json.loads(raw)["views"]:
            yield hashlib.sha256((folder / view["overlay"]).read_bytes()).hexdigest()


PRESERVE_CONSTRUCTION = (
    "Preserve articulated joints, layered shaping, ribs and working load paths. "
    "For pose differences try a listed studyRotate if available, then local edits. "
    "Replace sophisticated construction only for a demonstrable improvement to a "
    "user requirement. Identify the gain and how the replacement keeps the function "
    "in a brief Lua comment. An automatic reference alone cannot justify flattening "
    "a sculpted assembly into panels. Keep it intact if no better pose fits."
)


def revise(design, src, d, info, folder, index=1, *, rejected=None, review=None, study=None):
    # A resumed run may have a draft from before target extraction was introduced.
    if not design.prepared:
        target_plan.prepare(design)
    label = f"vision-{index}"
    editable = (
        regions.sections(src) if design.o.workshop and info.get("completion", "ok") == "ok" else {}
    )
    patch = len(editable) > 1
    prev = design.ctx
    if not prev:
        prev = [dict(role="user", content=design.input()), dict(role="assistant", content=src)]
    if design.o.history == "compact":
        # Only the original brief/images and most recent program persist between rounds.
        prev = [
            dict(
                role="user",
                content=[say(target_plan.brief(design))]
                + [image_block(p, 1200) for p in design.o.photos]
                + target_plan.examples(design),
            ),
            dict(role="assistant", content=src),
        ]
    if review and getattr(design, "retrieval", None):
        design.retrieval.prepare(label, review)
    if (design.path / "study-base.json").is_file():
        ask = target_plan.edit_goals(design)
    else:
        ask = target_plan.checklist(design, study, set(review["focus"]) if review else None)
    if info.get("invention") and (not design.ctx or design.o.history == "compact"):
        from . import invention

        ask.extend(invention.evidence(design))
    focus = None
    if d:
        names = view_names([folder])
        ask.append(say("Inspect the actual draft in this order. " + ", ".join(names) + "."))
        ask.extend(image_block(folder / (k + ".png"), 720) for k in names)
        if design.o.photos or not (design.path / "study-base.json").is_file():
            ask.extend(silhouette.evidence(folder))
        if actual := info.get("body_study"):
            joint = folder / "hood-joint.png"
            if actual.get("study", {}).get("flow") and body_study.joint_view(d.parts, joint):
                ask.extend(
                    [
                        say(
                            "This draft at the example's camera. Follow the hood across the "
                            "wing to the side. Check the top of the arch, the change of radius "
                            "above the light, the cowl and any exposed studs or steps. Preserve "
                            "the measured curves while fitting the original subject's face."
                        ),
                        image_block(joint, 620),
                    ]
                )
            ask.append(
                say(
                    "Measured on the detailed build after construction. Compare with the bare "
                    "study. Inspect the glass-to-roof and glass-to-deck joints in the side view "
                    "even when the outer outline matches. Small overlap changes may come from "
                    "perspective and real trim. Do not remove requested details for a score. "
                    + json.dumps(actual)
                )
            )
        ask.extend(regions.evidence(folder))
        if design.o.strategy == "G":
            if not design.surfaces:
                ask.append(say(shape_options(d.parts)))
            if "passengerFrame(" in src:
                ask.append(say(CAR_REVISION))
                if rejected and (rejected / "angle.png").is_file():
                    ask.append(
                        say(
                            "This additional view is a mechanically rejected attempt. Salvage distinctive "
                            "surface details only where they match the reference. Use the earlier working "
                            "program and its mounts for your complete revision."
                        )
                    )
                    ask.append(image_block(rejected / "angle.png", 640))
        if review is not None:
            focus = set(review["focus"])
            ask.append(
                say(
                    "The reviewer inspected the current construction against the original checks. "
                    "Work directly on these failed IDs. A revision can only replace the current "
                    "build if an independent comparison finds a visible gain on a failed check, "
                    "without losing essential details. Preserve working mounts and clearances. "
                    "Redesign the visible pieces on those mounts. Choose fitting parts in the "
                    "target color. Use the latest body decision if the silhouette was reopened. "
                    "When an earlier change fell short, try a different approach. "
                    + json.dumps(review, ensure_ascii=False)
                )
            )
            if "coupePanels(" in src:
                ask.append(
                    say(
                        "Check the actual option values before editing. The pillar join, outer "
                        "shoulder, roof, header, windows, doors, fender, hood, lamps, rim and "
                        "deck can change separately. Use the car's photo, not a donor silhouette. "
                        "Choose the relevant control or design the exposed parts yourself. "
                        "A change in the lip or grille cannot alter the roof. Keep rim and hub "
                        "choices compatible. Explain each physical fix with a brief Lua comment "
                        "next to the edited parts, citing the affected check IDs."
                    )
                )
        elif comment := critique(design, folder, index):
            ask.append(say(comment))
            report = json.loads((design.path / f"critique-{index}.json").read_text())
            if report.get("checks"):
                focus = {row["id"] for row in report["checks"] if row["status"] != "match"}
    methods = techniques.suggestions(design, study, review, label)
    if design.feature_plan:
        # Look up the focused studies again after including the actual critique.
        file = design.path / "techniques" / (label + ".json")
        studies = json.loads(file.read_text()).get("studies") if file.is_file() else None
        ask.extend(
            features.blocks(design, set(review["focus"]) if review else focus, studies=studies)
        )
    ask.extend(methods)
    if design.o.workshop:
        ask.append(say(PRESERVE_CONSTRUCTION))
    if d and design.o.workshop and design.o.strategy == "G":
        choices = materials.shortlist(d.parts, design.o.prompt, design.surfaces)
        if choices:
            ask.append(
                say(
                    "Measured alternatives for whole surfaces in this build. These fit the original "
                    "profile and need assembly checks. Compare the savings and seams to the requested "
                    "color, actual photo, deliberate textures and surrounding palette. Keep any "
                    "explicit color or distinctive contrast. The engine can try the best packing "
                    "locally, so prioritize shape and detail in your edits. " + json.dumps(choices)
                )
            )
    output = "Return a COMPLETE runnable replacement, no diff or placeholders."
    if patch:
        output = regions.RULES + "\nAvailable sections: " + ", ".join(editable)
        if rejected:
            invalid = json.loads((rejected / "validation.json").read_text())
            problems = {
                key: invalid[key][:4] for key in ("errors", "weak_links") if invalid.get(key)
            }
            output += (
                "\nA previous change broke physical checks. Start from the supplied working program. "
                + "The following indices belong only to the rejected version. "
                + str(problems)[:450]
            )
    if info.get("study_adaptation"):
        retained = info["study_adaptation"].get("retained_by_section")
        if retained:
            ask.append(
                say(
                    "Original pieces retained by section: "
                    + json.dumps(retained)
                    + ". Work from these assemblies. Preserve the original joints and "
                    "supports. Prefer local changes to coverings, extremities and color."
                )
            )
        ask.extend(source_comparison(folder))
    ask.append(
        say(
            feedback(d, info)
            + """
Check the outline first. Compare the relative positions of three defining landmarks, profile, gaps and transitions to the input. If the silhouette is wrong, change the underlying spans, angles, sections or part families before decorating. A color change alone cannot repair a shape. Reuse the connections that work. Rebuild weak areas with the largest fitting curves or wedges, then add subject-specific features and trim. Preserve requested details and material breaks. Inspect the side view for steps and the opposite end for unfinished work. Check every attachment, clearance, loop and seam. Trust the renders over comments. Keep comments very brief. """
            + output
        )
    )
    budget = design.o.cap - spend(design.o.run) / USD
    model = design.o.revise_model or design.o.model
    constrained = budget < (0.36 if "opus" in model else 0.2)
    effort = (
        "low"
        if design.o.workshop
        and (patch or constrained or index > 1 or info.get("completion") == "max_tokens")
        else design.o.effort
    )
    # Only a finished, eligible earlier candidate can require a paid comparison.
    comparison = (
        min(0.16 if design.o.selection_model == "opus" else 0.08, budget * 0.43)
        if eligible(info)
        else 0
    )
    write_json(
        design.path / (label + "-input.json"),
        dict(
            model=model,
            effort=effort,
            brief=design.o.prompt,
            reference_photos=[Path(p).name for p in design.o.photos],
            example_images=design.examples,
            target_ids=[f["id"] for f in design.target],
            outlines=info.get("outline"),
            surfaces=design.surfaces,
            construction_code=folder.name + "/design.lua",
            review=review,
            rejected_alternative=rejected.name if rejected else None,
            render_order=names if d else [],
            closeups=regions.details(folder) if d else [],
            edit_sections=list(editable) if patch else [],
            instructions=[m["text"] for m in ask if m["type"] == "text"],
        ),
    )
    text, status = design.call(
        label,
        ask,
        limit=design.o.cap - comparison,
        context=prev,
        model=model,
        effort=effort,
        system=regions.instructions(design.sys) if patch else design.sys,
    )
    code = extract(text)
    if patch:
        if status != "ok":
            raise ValueError("Incomplete section edit, kept the original. Stop status " + status)
        code, changed = regions.apply(src, regions.corrected_edit(text, code))
        write_json(design.path / (label + "-patch.json"), {"base": folder.name, "changed": changed})
    design.ctx = prev + [
        dict(role="user", content=ask),
        dict(role="assistant", content=code if patch else text),
    ]
    (design.path / (label + ".lua")).write_text(code)
    return code, status


def eligible(info):
    return (
        info.get("completion", "ok") == "ok"
        and info.get("valid", False)
        and info.get("exportable", False)
        and info.get("body_study", {}).get("preserved", True)
    )


def choose(design, names, info, *, challenge=None, phase="selection"):
    """Rank finished physical builds, charging at most once per distinct set of views."""
    valid = [k for k in names if eligible(info[k])]
    if not valid:
        return None
    if len(valid) == 1 and not design.target:
        return valid[0]

    def risk(k):
        return len(info[k].get("weak_links", []))

    folders = [design.path / k for k in valid]
    views = view_names(folders)
    # Keep the simpler construction only when it looks identical from every angle.
    groups = {}
    for k, fol in zip(valid, folders, strict=True):
        fingerprint = tuple(view_hashes(fol, views))
        groups.setdefault(fingerprint, []).append(k)
    trial = design.path / "stock-trial.json"
    fit = json.loads(trial.read_text()) if "stock" in valid and trial.is_file() else None
    recolored = fit and fit["color"] != fit["tint"]
    # Don't silently change the paint on a surface hidden in every view.
    distinct = [
        min(
            group,
            key=lambda k: (bool(recolored and k == "stock"), risk(k), info[k].get("parts", 0)),
        )
        for group in groups.values()
    ]
    if challenge:
        # A change invisible from all views cannot prove a visual fix.
        for i, group in enumerate(groups.values()):
            if challenge["base"] in group:
                distinct[i] = challenge["base"]
    representatives = {
        k: rep for group, rep in zip(groups.values(), distinct, strict=True) for k in group
    }
    o = design.o
    report = design.path / "critique-1.json"
    items = (
        inspection_items(json.loads(report.read_text()).get("features"), o.photos)
        if report.exists()
        else []
    )
    # The selector only sees the target. Hide the critique of the initial version
    # so a new version never receives an advantage from its position in the loop.
    targets = [
        dict(source=k["source"], feature=k["feature"]) for k in items if k["source"] != "inference"
    ]
    final_only = len(distinct) == 1
    outlines = {k: silhouette.score(info[k].get("outline", {}).get("views", ())) for k in distinct}
    evaluator = (o.critique_model or o.model) if final_only else o.selection_model
    meta = dict(
        model=evaluator,
        plan=design.target,
        outlines=design.outlines,
        measurements=outlines,
        examples=design.examples,
        targets=targets,
        prompt=o.prompt,
        photos=[hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in o.photos],
        candidates=distinct,
        groups=list(groups.values()),
        views=views,
        digests=[list(g) for g in groups],
    )
    key = design.path / "selection.json"
    evidence = design.path / "selection-inputs.json"
    if final_only and not design.target:
        write_json(evidence, dict(**meta, skipped="Identical views"))
        return distinct[0]
    if final_only:
        for file in sorted(design.path.glob("critique-*.json")):
            if not re.fullmatch(r"critique-\d+\.json", file.name):
                continue
            grade = json.loads(file.read_text())
            if (
                grade.get("reviewed_views") == meta["digests"][0]
                and grade.get("model") == evaluator
            ):
                write_json(key, {distinct[0]: grade})
                write_json(evidence, dict(**meta, reused=file.name))
                # The previous ballot may have compared different candidates.
                # Never attach its scores or prompt to an identical-view reuse.
                write_json(design.path / "selection-prompt.json", {"reused": file.name})
                write_json(
                    design.path / "ranking.json",
                    {"selected": distinct[0], "scores": {}, "reused": file.name},
                )
                return distinct[0]
    stats = {}
    if key.exists() and evidence.exists() and json.loads(evidence.read_text()) == meta:
        stats = json.loads(key.read_text())
    if set(stats) != set(distinct) or any(g.get("error") for g in stats.values()):
        try:
            grades = assess(
                o.run,
                "assessment" if final_only else phase,
                o.prompt,
                o.photos,
                [design.path / k for k in distinct],
                cap=o.cap,
                model=evaluator,
                targets=targets,
                plan=design.target,
                examples=target_plan.examples(design),
                record=design.path / "selection-prompt.json",
            )
            stats = dict(zip(distinct, grades, strict=True))
        except (ProviderError, BudgetError) as error:
            stats = {
                k: dict(
                    mean=0,
                    note="Visual score unavailable. Use trusted outlines when comparable and check mechanical risk.",
                    error=str(error),
                )
                for k in distinct
            }
        write_json(key, stats)
        write_json(evidence, meta)

    ranking = {}

    def rank(k):
        grade = stats[k]
        axes = dict(zip(CATEGORIES, grade.get("scores", []), strict=False))
        fidelity = sum(
            axes.get(axis) or 0
            for axis in ("photo_fidelity", "proportions", "shaping", "part_choice")
        )
        # Only compare IDs all candidates were able to assess. A hidden interior
        # cannot earn a perfect grade or be penalized as if it were missing.
        from .refinement import fit

        marks = {name: {c["id"]: fit(c) for c in g.get("checks", [])} for name, g in stats.items()}
        comparable = [
            f
            for f in design.target
            if f["priority"] != "optional"
            and all(m.get(f["id"]) is not None for m in marks.values())
        ]

        def weight(f):
            return 2 if f["priority"] == "essential" else 1

        score = grade["mean"]
        if comparable:
            coverage = sum(weight(f) * marks[k][f["id"]] / 4 for f in comparable) / sum(
                map(weight, comparable)
            )
            score = 0.8 * score + 2 * coverage
        ranking[k] = {"visual": score, "outline": outlines[k]}
        if all(outlines.values()):
            weight = outlines[k]["weight"]
            if not any(g.get("mean") for g in stats.values()):
                score = 10 * outlines[k]["overlap"]
            else:
                score = (1 - weight) * score + 10 * weight * outlines[k]["overlap"]
        if "figure" in info[k] and grade.get("scores"):
            bonus = 0.25 * info[k]["figure"]["score"]
            ranking[k]["construction_bonus"] = bonus
            score += bonus
        ranking[k]["combined"] = score - 0.025 * min(risk(k), 16)
        return (ranking[k]["combined"], -risk(k), fidelity, names.index(k))

    decisions = {k: rank(k) for k in distinct}
    if "stock" in decisions and fit:
        base = representatives.get(fit["base"])
        if base in decisions and base != "stock":
            original = stats[base]
            candidate = stats["stock"]
            # Reward fewer seams only in a close visual contest. Never let an
            # unreviewed color change win a tie after a failed or skipped vote.
            if recolored and not (original.get("scores") and candidate.get("scores")):
                ranking["stock"]["excluded"] = "No visual assessment of changed color"
                del decisions["stock"]
            else:
                a = original.get("scores") or []
                b = candidate.get("scores") or []
                loss = any((j or 0) < (i or 0) for i, j in zip(a[5:], b[5:], strict=False))
                bonus = 0.0 if loss else min(0.12, fit["priority"] / info[base]["parts"])
                ranking["stock"]["stock_bonus"] = bonus
                ranking["stock"]["combined"] += bonus
                decisions["stock"] = (ranking["stock"]["combined"], *decisions["stock"][1:])
                if loss and decisions["stock"][0] <= decisions[base][0]:
                    ranking["stock"]["excluded"] = (
                        "Lost color or reference fidelity without a visual gain"
                    )
                    del decisions["stock"]
    if challenge:
        from .refinement import equivalent_supports, improvement

        base = challenge["base"]
        for k in list(decisions):
            if k == base:
                continue
            change = improvement(design.target, challenge["focus"], stats[base], stats[k])
            ranking[k]["progress"] = change
            if k == "stock" and equivalent_supports(fit, base, stats, info):
                ranking[k]["equivalent_supports"] = True
            elif not change["proven"]:
                ranking[k]["excluded"] = change["reason"]
                del decisions[k]
    winner = max(decisions, key=decisions.get)
    write_json(design.path / "ranking.json", dict(selected=winner, scores=ranking))
    return winner
