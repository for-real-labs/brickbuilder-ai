"""Pip's two visual editing passes on a complete, indexed vehicle example."""
from __future__ import annotations

from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
import re
import time

import numpy as np

from .agent import RunResult
from .examples.vehicle_workshop import apply_workshop_plan, workshop
from .detail_seating import draft_script
from .examples.vehicle_accessories import seating_feedback, workshop_options
from .examples.full_vehicle import VEHICLES, Source, cut_review, inventory_text, load_vehicle
from .examples.vehicle_parts import pack_vehicle_parts
from .kit import Build, to_ldraw
from .openai_provider import OpenAIClient
from .provider import BudgetExhausted, ProviderError, estimate_tokens
from .render import LeoCadRenderer, RenderError
from .session import MODEL_FILE

SYSTEM = """You are Pip editing a complete real LDraw vehicle. The user's description is the design brief.
Keep the donor's proportions, complex mechanisms, original placements, patterned parts, and all unrelated features.
Use the source images and measured inventory to make the smallest effective changes. For an open-top vehicle
preserve the windshield glass, frame and header at their original height, mirrors, seats, beltline, trunk lid and hinges,
wheels and arches, lights, grille, stripes and badges. Remove roof glass, pillars and their exposed mounting
stacks even when they belong to the main body. Inspect clip-on latches at the top of the windscreen:
remove exposed roof catches but keep the header rail. At the rear window, remove the glass and its raised
mounting tabs/pads, including sideways plates that project above the rear deck. Keep the low transverse bulkhead
and its returns around the rear seats. A nominally tall brick installed horizontally often forms that low trim:
use the supplied WORLD extents to distinguish horizontal trim from raised posts. Never guess new attachment points. For a plain blue request
choose conventional bright blue unless a shade is specified. Respond only with JSON:
{"reason":"brief rationale","colors":{"original color":new integer color},"remove_sections":["exact name"],
"remove_ids":[source placement IDs],"add":[{"part":"part id","c":integer color,"xyz":[x,y,z],"mat":[nine numbers]}]}.
Changes always refer to the original source. Removing a section removes its descendants. Colors apply to retained
source parts. LDraw colors include 0 black, 1 blue, 4 red, 15 white, 19 tan and 272 dark blue.
A model with all requested features already present can use empty edits."""


CAR_SYSTEM = """You are Pip customizing a complete real vehicle using the customer's brief, measured source
placements and images. Keep the donor's recognizable chassis, running gear and all unrelated details.
Build the requested physical feature. Use a listed fitting ID when it implements the design; each has been tested
on this exact car. Choose its position from the original render and the stated XYZ (negative Y is up).
Alternatively remove named sections or IDs and add fully specified, stock LDraw placements for a custom design.
If asked for one car from a two-car set, remove the other named car section. Return only JSON:
{"reason":"design rationale","colors":{},"remove_sections":[],"remove_ids":[],"add":[],"fitting":"ID"}.
Omit fitting for freeform edits. Each add is {"part":"ID","c":integer,"xyz":[x,y,z],"mat":[9 numbers]}.
For a livery change use "paintwork":{"from":"original color name","to":"requested color name"}.
Use the color names in the brief. LDraw numeric codes also work.
This repaints the stocked brickwork (plates, tiles, bricks, slopes, body panels and Technic beams) in that source color.
It keeps glass, wheels, mechanical parts and any mold unavailable in the chosen finish in their original colors.
For a paint-only brief use paintwork alone, leaving additions and removals empty.
Use colors for a requested whole-color replacement. When matching a photo, use its visible body and trim colors. Otherwise retain the original finish unless the user requested paint.
A listed conversion already includes its described geometry and colors. Select its fitting ID without repeating individual placements.
A structural request must change physical geometry."""


def _structural_request(query, *, open_top=False):
    if re.search(r"\b(add|install|remove|fit|mount|replace|convert|reshape|shorten|extend|widen|lengthen|lower|raise)\b"
                 r"(?!\s+(?:the\s+)?(?:color|colour|paint|finish)\b)", query, re.I):
        return True
    if re.search(r"\b(paint|repaint|recolor|recolour|colou?r|painted)\b", query, re.I):
        return False
    return (bool(re.search(r"\b(custom|wing|intake|light bar|equipment box)\b", query, re.I))
            or (not open_top and bool(re.search(r"\b(roadster|convertible)\b", query, re.I))))


def _geometry(rows):
    return Counter((p.part, tuple(round(v, 4) for v in (*p.position, *p.matrix))) for p in rows)


REVISION_SYSTEM = """You are editing the customer's current car. You can remove complete named source assemblies
and individual donor IDs. The numbered inventory only represents installed pieces. Return the same JSON edit plan.
Choose the most specific requested assemblies and retain their neighbors. Distinguish front seats from the rear
seat and the entire bonnet from its raised air intake. Remove an entire target assembly with its supports and
trim when that is requested; keep neighboring panels unless the user requests them too.
A removed scoop is covered with a flush, stock-matched continuation of the bonnet stripes. Return open_panel:true
only if the user explicitly requests an opening with the engine exposed. Review the new front, rear and cabin renders before confirming. """


_BODY_MOLDS = re.compile(
    r"^(?:plate|tile|slope|brick|panel|wedge|door|curved|arch|car mudguard|wing|technic (?:beam|panel|fairing))\b",
    re.I,
)


def _paint_color(value, palette):
    if isinstance(value, str):
        wanted = value.casefold().replace("gray", "grey").replace(" ", "_")
        value = next((code for code, color in palette.items()
                      if color.name.casefold().replace("gray", "grey") == wanted), None)
    if type(value) is not int or value in (16, 24) or value not in palette or palette[value].transparent:
        raise ValueError("Choose an opaque LDraw paint color")
    return value


def paint_bodywork(build, paint, bench):
    """Apply the livery to eligible molds available in the requested supplier finish."""
    if not isinstance(paint, dict):
        raise ValueError("Paintwork needs an original and a destination color")
    palette = bench.library.colors()
    before, after = (_paint_color(paint.get(key), palette) for key in ("from", "to"))
    if before == after:
        raise ValueError("Choose two different body colors")
    rows = []
    changed = 0
    for row in build.placements:
        if (row.color == before and _BODY_MOLDS.match(bench.library.description(row.part).lstrip("~="))
                and bench.palette.allows(row.part, after)):
            row = replace(row, color=after)
            changed += 1
        rows.append(row)
    if not changed:
        raise ValueError("No stocked bodywork takes that finish")
    return replace(build, placements=rows), changed


class VehicleEditRefused(Exception):
    pass


def run_vehicle_edit(example, query, session, client, bench, budget, references, on_event, *, max_seconds=None, revision=None, reduce_scale=False):
    source = load_vehicle(example)
    rules = workshop(example.set_id) if example.catalog else None
    fleet = bool(example.catalog and not rules)
    system = (CAR_SYSTEM if fleet else SYSTEM) + ("\n" + REVISION_SYSTEM if revision else "")
    title = example.title
    identity = example.set_id
    source_label = "Brickwith car" if fleet else "original donor"
    if rules:
        source_label = "current export" if revision else f"{example.catalog} hardtop"
    starter = {"asset": identity + ".mpd", "starter_sha256": rules["donor_sha256"]} if rules else {}
    donor_count = len(source.rows)
    if reduce_scale:
        from .examples.sian_scale import compact_sian
        compact = compact_sian(source, bench)
        source = Source(example, compact.placements, [("compact car", p.module) for p in compact.placements],
                        source.credit)
        title = "Compact Lamborghini Sián FKP 37"
    fittings = workshop_options(source, bench) if fleet and not reduce_scale else {}
    if fleet:
        starter = {"asset": identity + ".mpd", "starter_sha256": sha256((VEHICLES / (identity + ".mpd")).read_bytes()).hexdigest()}
    emit = on_event or (lambda kind, data: None)
    deadline = time.monotonic() + max_seconds if max_seconds else None
    limit = session.meta["settings"]["max_parts"]
    if revision:
        counts = {}
        for parent, _ in revision.values():
            section = source.rows[parent].module
            counts[section] = counts.get(section, 0) + 1
        info = "Installed physical pieces by section: " + json.dumps(counts)
        origin = Build([p for _, p in revision.values()], credits={source.credit}, cc_by_4=source.cc_by_4)
    else:
        info = inventory_text(source, query, bench.library)
        origin = Build(source.rows, credits={source.credit}, cc_by_4=source.cc_by_4)
    positions = np.array([p.position for p in origin.placements])
    bounds = (*positions.min(axis=0) - 40, *positions.max(axis=0) + 40)
    session.meta["settings"]["example_search"] = {"method": "current model" if revision else "full vehicle name", "set": identity,
                                                  "title": title, "parts": len(origin.placements),
                                                  "cost_usd": "0", **starter}
    session.meta["vehicle_start"] = identity
    session.save()

    def views(build, label, names):
        path = session.path(f"{label}.ldr")
        model = to_ldraw(build, title)
        path.write_text(pack_vehicle_parts(model) if isinstance(bench.renderer, LeoCadRenderer) else model,
                        encoding="utf-8")
        emit("tool_call", {"name": "render"})
        images = bench.renderer.render(path, session.path("renders"), names, bounds, prefix=label)
        return [session.image_block(i.path) for i in images]

    plan_tokens = 3500

    def decide(content, purpose):
        nonlocal plan_tokens
        if deadline and time.monotonic() >= deadline:
            raise BudgetExhausted("Vehicle edit reached the time limit")
        messages = [{"role": "user", "content": content}]
        # Reserve at least one token per UTF-8 byte for arbitrary customer text.
        # estimate_tokens separately reserves 6,000 tokens per bounded input image.
        reserve = len(system.encode()) + estimate_tokens(messages) + sum(
            len(block.get("text", "").encode()) for block in content
        )
        allowance = budget.output_allowance(reserve, plan_tokens, carried_context=False)
        send = client.send_once if isinstance(client, OpenAIClient) else client.send
        try:
            reply = send(system, [], session.inflate(messages), max_tokens=allowance)
        except ProviderError as exc:
            session.meta.setdefault("provider_errors", []).append(
                {"purpose": purpose, "error": str(exc), "usage": "unreported"}
            )
            session.save()
            raise
        budget.record(reply, carried=False)
        call = {**budget.calls[-1], "purpose": purpose}
        session.meta["usage"].append(call)
        session.save()
        emit("turn", {"step": len(session.meta["usage"]), "spent_usd": str(budget.spent), "usage": call})
        if reply.stop_reason == "refusal":
            raise VehicleEditRefused("The model declined the vehicle edit")
        answer = "".join(b.get("text", "") for b in reply.content).strip()
        if answer.startswith("```"):
            answer = answer.split("\n", 1)[-1].removesuffix("```").strip()
        try:
            return json.loads(answer)
        except json.JSONDecodeError as exc:
            if reply.stop_reason != "max_tokens":
                raise
            plan_tokens = 7000
            raise ValueError("The plan exceeded the output limit. Use a matching fitting ID or a smaller, complete "
                             "edit with only the defining changes") from exc

    brief = f"User request: {query}\nSelected source: {title} ({identity}, {source_label}).\n{info}"
    if fleet and example.open_top:
        brief += ("\nThe donor is already an open-top convertible. If its colors and geometry satisfy the brief, "
                  "return an empty edit plan to keep the approved build.")
    if reduce_scale:
        brief += (f"\nThe {donor_count}-piece donor has been rebuilt from its measured body at two-fifths scale. "
                  f"The current compact design has {len(source.rows)} pieces, four wheels, a sloped bonnet "
                  "and a molded windscreen. Keep the reduction and apply any further requested edits.")
    if fittings:
        brief += "\nChecked fittings (ID | kind | source support | section | installed XYZ in LDU):"
        brief += "\n" + "\n".join(f"{key} | {choice.describe()}" for key, choice in fittings.items())
    if rules and not revision:
        brief += "\nMeasured mounts (each retained source ID needs at least one of its listed supports): " + json.dumps(rules["required_mounts"])
    if rules and not revision and re.search(r"\b(convertible|cabriolet|open[ -]top|roadster)\b", query, re.I):
        brief += ("\nThe indexed roof section is the complete detachable hardtop with its pillars and rear glass. "
                  "Begin by detaching that full section. Leave numbered body supports installed unless the user "
                  "also requested cutting a separate assembly. The windshield, seatbacks and their mounts stay installed. "
                  f"For a flush convertible, the verified optional trim cuts are precisely {rules['convertible_trim']}. "
                  "These remove the roof attachment pads as a group. Other numbered body pieces support the car.")
    source_view = views(origin, "original", ("front-left",))
    content = [*references, *source_view, {"type": "text", "text": brief + "\nPlan the requested edit."}]
    plan = build = stats = None
    toolbox = bench.toolbox(session)
    report = None
    reviewed = False
    reason = "Vehicle edit could not be verified"
    refused = False
    for attempt in range(5):
        try:
            proposed = decide(content, "vehicle visual review" if build else "vehicle edit")
            if proposed == {"confirm": True} and build is not None:
                if report is not None and not report.ok:
                    raise ValueError("Correct the physical findings before confirming")
                reviewed = True
                break
            if rules:
                candidate, changes, candidate_rows = apply_workshop_plan(
                    source, rules, proposed, revision, bench, limit, query)
            else:
                if not isinstance(proposed, dict):
                    raise ValueError("Expected a full edit plan")
                expanded = proposed
                if fleet and proposed.get("fitting") is not None:
                    key = str(proposed["fitting"])
                    if key not in fittings:
                        raise ValueError("Choose a listed fitting ID")
                    expanded = fittings[key].apply(source, proposed)
                candidate, changes = source.edit(expanded, bench.library, limit)
                if fleet and "paintwork" in proposed:
                    if proposed.get("colors"):
                        raise ValueError("Choose either targeted bodywork paint or a whole-color change")
                    candidate, changes["recolored"] = paint_bodywork(candidate, proposed["paintwork"], bench)
                if (fleet and _structural_request(query, open_top=example.open_top)
                        and _geometry(candidate.placements) == _geometry(source.rows)):
                    raise ValueError("The request requires a physical change; the proposed geometry is unchanged")
        except VehicleEditRefused as exc:
            reason, refused = str(exc), True
            break
        except (BudgetExhausted, ProviderError) as exc:
            reason = str(exc)
            break
        except (TypeError, ValueError, KeyError) as exc:
            reason = f"Invalid vehicle edit plan: {str(exc)[:180]}"
            content = [*content, {"type": "text", "text": reason + ". Return a complete corrected plan."}]
            continue
        unchanged = build is not None and candidate.placements == build.placements
        if (rules or fleet) and not unchanged:
            report = toolbox.check_source_edit(candidate, draft_script(candidate), chassis_clearance=fleet)
        if (rules and not revision and report is not None and not report.ok and proposed.get("remove_sections") == ["roof"]
                and not proposed.get("add") and "convertible_trim" in rules):
            # Sol can mistake the low seatback support for a roof mount. Retry the measured
            # roof-only cut before presenting it to Sol for a fresh visual review.
            trim = rules["convertible_trim"] if proposed["remove_ids"] else []
            if set(proposed["remove_ids"]) != set(trim):
                fallback = {**proposed, "remove_ids": trim}
                alternative, counts, retained = apply_workshop_plan(source, rules, fallback, None, bench, limit, query)
                retry = toolbox.check_source_edit(alternative, draft_script(alternative))
                if retry.ok:
                    proposed, candidate, changes, candidate_rows = fallback, alternative, counts, retained
                    report, unchanged = retry, False
                else:
                    report = toolbox.check_source_edit(candidate, draft_script(candidate))
        if rules:
            rows = candidate_rows
        reviewed = unchanged and (report is None or report.ok)
        plan, build, stats = proposed, candidate, changes
        session.path(f"vehicle-plan-{attempt+1}.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
        if reviewed:
            break
        try:
            edited = views(build, f"edit-{attempt + 1}", ("front-left", "back-right", "top"))
        except RenderError as exc:
            reason = str(exc)
            break
        problems = ""
        if report is not None and not report.ok:
            problems = "\nCurrent physical findings: " + json.dumps(report.to_dict()["errors"][:5])
        if fleet:
            if problems and any(p.module == "added trim" for p in build.placements):
                problems += "\n" + seating_feedback(build, bench)
            review = (f"User request: {query}\nApplied plan: {json.dumps(plan)}. Review the new front, rear and "
                      "overhead views, position and silhouette. If the result satisfies the brief and physical checks "
                      'pass, return {"confirm":true}. Otherwise return a corrected complete plan.')
            content = [*references, *edited, {"type": "text", "text": brief + "\n" + review + problems}]
            continue
        if rules and not problems and (revision or attempt >= 1 or plan.get("remove_sections") == ["roof"]):
            content = [*references, *edited, {"type": "text", "text": f"User request: {query}\n"
                       f"Review the new front, rear and overhead views. Applied plan: {json.dumps(plan)}. "
                       'If complete return {"confirm":true}. Otherwise return a complete corrected plan.'}]
            continue
        if revision:
            content = [*references, *edited, {"type": "text", "text": brief + "\nReview front, rear and cabin. "
                       f"Measured stock substitutions and edits: {json.dumps(stats)}.{problems} Confirm or correct "
                       f"this edit plan relative to the current car: {json.dumps(plan)}"}]
            continue
        evidence = cut_review(source, plan, bench)
        content = [*references, *source_view, *edited, {"type": "text", "text": brief + "\n" + evidence + problems +
            "\nThe images show the original, then three views of the first edit. Inspect the changed area from "
            "all sides. Check for orphaned trim, posts or exposed roof anchors, missing details, and the requested colors. "
            "Confirm each removal against its position and section. Preserve the windshield header, rear deck and "
            "seatbacks. Check whether clips mate with handles on a retained opening panel. Keep those hinges. "
            "Remove base layers of deleted posts where they would leave isolated studs or steps on the cabin rim. "
            "Return the full final plan relative to the original. First plan: " + json.dumps(plan)}]
    else:
        # A final physical correction still needs its own visual review. This call cannot redesign the car.
        if fleet and build is not None and report is not None and report.ok:
            confirmation = [*references, *edited, {"type": "text", "text":
                f"User request: {query}\nApplied plan: {json.dumps(plan)}. Inspect this final revision. "
                'Return {"confirm":true} only if it satisfies the brief, otherwise {"confirm":false}.'}]
            try:
                reviewed = decide(confirmation, "vehicle visual review") == {"confirm": True}
            except (BudgetExhausted, ProviderError, VehicleEditRefused, ValueError) as exc:
                reason = str(exc)
    published = rejected = None
    if build is not None:
        if rules and all("roof" not in source.paths[parent] for parent, _ in rows.values()):
            title += " convertible"
        if fleet and str(plan.get("fitting")) in fittings:
            title += " with " + fittings[str(plan["fitting"])].kind
        session.meta["vehicle_edit"] = {**stats, "reason": plan["reason"], "visually_reviewed": reviewed}
        session.meta["title"] = title
        session.path("vehicle-plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
        if build.guide:
            session.path("source-instructions.mpd").write_text(build.guide.text, encoding="utf-8")
        session.path(MODEL_FILE).write_text(build.guide.text if build.guide else to_ldraw(build, title), encoding="utf-8")
        if report is None:
            report = toolbox.check_source_edit(build, draft_script(build))
        if reviewed and report.ok:
            toolbox.publish(title, plan["reason"])
            published = session.meta["published"][-1]
            published["vehicle_start"] = identity
            published["vehicle_edit"] = {
                "source": source_label, "set": identity, **starter,
                "source_parts": donor_count if reduce_scale else len(origin.placements),
                **({"scale": 0.4, "rebuilt_parts": len(source.rows)} if reduce_scale else {}), "output_parts": len(build.placements),
                "plan": plan, "changes": stats, "reviewed": reviewed,
            }
            reason = "Reviewed vehicle edit passed physical checks"
        else:
            if reviewed:
                reason = "Edited vehicle saved as a visual draft. Physical checks require review."
            rejected = toolbox.save_rejected(reason, unverified_design=True)
    status = "published" if published else "refused" if refused and not build else "failed"
    session.meta["status"] = status
    session.save()
    emit("done", {"status": status, "reason": reason})
    return RunResult(status, reason, len(session.meta["usage"]), budget.spent, published, rejected)
