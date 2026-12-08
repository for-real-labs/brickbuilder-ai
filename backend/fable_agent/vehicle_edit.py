"""Pip's two visual editing passes on a complete, indexed vehicle example."""
from __future__ import annotations

import json
import time

import numpy as np

from .agent import RunResult
from .examples.vehicle_workshop import apply_workshop_plan, workshop
from .detail_seating import draft_script
from .examples.full_vehicle import cut_review, inventory_text, load_vehicle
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


REVISION_SYSTEM = """You are editing the customer's current car. You can remove complete named source assemblies
and individual donor IDs. The numbered inventory only represents installed pieces. Return the same JSON edit plan.
Choose the most specific requested assemblies and retain their neighbors. Distinguish front seats from the rear
seat and the entire bonnet from its raised air intake. Remove an entire target assembly with its supports and
trim when that is requested; keep neighboring panels unless the user requests them too.
A removed scoop is covered with a flush, stock-matched continuation of the bonnet stripes. Return open_panel:true
only if the user explicitly requests an opening with the engine exposed. Review the new front, rear and cabin renders before confirming. """


class VehicleEditRefused(Exception):
    pass


def run_vehicle_edit(example, query, session, client, bench, budget, references, on_event, *, max_seconds=None, revision=None):
    source = load_vehicle(example)
    rules = workshop(example.set_id) if example.catalog else None
    system = SYSTEM + ("\n" + REVISION_SYSTEM if revision else "")
    title = example.title
    identity = example.set_id
    source_label = "current export" if revision else f"{example.catalog} hardtop" if rules else "original donor"
    starter = {"asset": identity + ".mpd", "starter_sha256": rules["donor_sha256"]} if rules else {}
    emit = on_event or (lambda kind, data: None)
    deadline = time.monotonic() + max_seconds if max_seconds else None
    limit = session.meta["settings"]["max_parts"]
    if revision:
        counts = {}
        for parent, _ in revision.values():
            section = source.rows[parent].module
            counts[section] = counts.get(section, 0) + 1
        info = "Installed physical pieces by section: " + json.dumps(counts)
        origin = Build([p for _, p in revision.values()], credits={source.credit})
    else:
        info = inventory_text(source, query, bench.library)
        origin = Build(source.rows, credits={source.credit})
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

    def decide(content, purpose):
        if deadline and time.monotonic() >= deadline:
            raise BudgetExhausted("Vehicle edit reached the time limit")
        messages = [{"role": "user", "content": content}]
        # Reserve at least one token per UTF-8 byte for arbitrary customer text.
        # estimate_tokens separately reserves 6,000 tokens per bounded input image.
        reserve = len(system.encode()) + estimate_tokens(messages) + sum(
            len(block.get("text", "").encode()) for block in content
        )
        allowance = budget.output_allowance(reserve, 3500, carried_context=False)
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
        return json.loads(answer)

    brief = f"User request: {query}\nSelected source: {title} ({identity}, {source_label}).\n{info}"
    if rules and not revision:
        brief += "\nMeasured supplier-fit dependencies (retained source ID requires support ID): " + json.dumps(rules["required_mounts"])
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
                candidate, changes = source.edit(proposed, bench.library, limit)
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
        if rules and not unchanged:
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
        if rules and not problems and (revision or attempt >= 1):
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
    published = rejected = None
    if build is not None:
        if rules and all("roof" not in source.paths[parent] for parent, _ in rows.values()):
            title += " convertible"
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
                "source_parts": len(origin.placements), "output_parts": len(build.placements),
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
