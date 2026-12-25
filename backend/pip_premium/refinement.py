"""Opus-only subject observation, construction and review in the same isolated workspace."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from anthropic import APIError

from src.utils.parts_catalog import PartsCatalog
from src.utils.supplier_catalog import catalog_path

from . import agent, recipes, subject
from .builder_store import STORE_ERRORS
from .geometry import expand, sections

MAX_SPEND = agent.MAX_SPEND
REVIEW_RESERVE = agent.REVIEW_RESERVE
MIN_REVISION = Decimal("0.18")


@lru_cache(maxsize=2)
def _catalog(path, modified):
    # Exclude Studio aliases. The physical placements in this studio are LDraw IDs.
    return PartsCatalog.load(path, id_column="part_id")


def prepare(studio, cues, inventory=None):
    if inventory is None:
        path = catalog_path()
        inventory = _catalog(path, path.stat().st_mtime_ns)
    colors = defaultdict(list)
    for part, shade in inventory.parts:
        if f"{part}.dat" in studio.lib.titles:
            colors[part].append(shade)
    studio.ws.references["refs/stock.json"] = json.dumps(colors, separators=(",", ":"))
    studio.ws.write("details.py", Path(__file__).with_name("details.py").read_text())
    studio.require_lift = cues.get("display") == "lift"
    previous = studio.validate_parts

    def validate(parts):
        if previous:
            previous(parts)
        inventory.validate(Counter((part.name.removesuffix(".dat"), part.color) for part in parts))

    studio.validate_parts = validate


def _frame(studio, parameters):
    """Try a measured frame in the guest. An unsuitable frame costs no design turn."""
    files = studio.ws.files.copy()
    studio.ws.write("build.py", "from blade import build\nbuild(**" + json.dumps(parameters) + ")\n")
    studio.ws.write("blade.py", Path(__file__).with_name("blade.py").read_text())
    try:
        studio.run_python(path="build.py")
        studio.publish_model(
            notes="Modular display selected from observed features. Check grip and flexibility in bricks."
        )
    except ValueError:
        studio.ws.files = files
        studio.ws.references.pop("refs/fit.json", None)
        return False
    return True


def retained(original, revised, lift, *, marked=False):
    """Limit optional polish to local changes, independently of the visual vote.

    Compare the object in its own coordinates so a large unchanged stand can't
    mask a replacement. A moved display or different MPD grouping is fine.
    """

    def signatures(model):
        parts = expand(sections(model), "object.ldr" if lift else None)
        colors = Counter(p.color for p in parts)
        poses = Counter((p.name, p.color, *p.xyz.round(3), *p.rotation.round(4).flat) for p in parts)
        return colors, poses

    old_colors, old_poses = signatures(original)
    new_colors, new_poses = signatures(revised)
    size = max(old_colors.total(), new_colors.total())
    if (old_colors & new_colors).total() < 0.75 * size:
        return False
    if marked:
        groups = sections(revised)
        relief = [p for p in expand(groups, "object.ldr") if p.name == "35787.dat"]
        if any(sum(p.xyz[2] * side > 0 for p in relief) < 3 for side in (-1, 1)):
            return False
        if sum(p.name == "35787.dat" for p in expand(groups, "stand.ldr")) < 3:
            return False
    return size < 10 or (old_poses & new_poses).total() >= 0.5 * size


def _opinion(session, request):
    count = session.count(request)
    maximum = agent.allowance(session.remaining, count)
    if maximum < 384:
        session.event(stop="budget")
        return None
    reply = session.send(request, count, maximum)
    if reply.stop_reason == "tool_use":
        return reply
    return None


@dataclass
class Candidate:
    published: tuple[str, str]
    instructions: str
    files: dict
    images: list

    @classmethod
    def capture(cls, studio, *, overhead=False):
        model = studio.published[0]
        parts = expand(sections(model))
        images = []
        angles = [(0, 0), (155, 14)]
        if overhead:
            angles.append((22, 65))
        for yaw, pitch in angles:
            images.extend(studio.preview(parts, yaw, pitch, True)[1:])
        return cls(studio.published, studio.instructions, {**studio.ws.files, "model.mpd": model}, images)

    def restore(self, studio):
        studio.published = self.published
        studio.instructions = self.instructions
        studio.ws.files = self.files.copy()


def _refine(session, studio, prompt, brief, frame=None, *, preset=False, plan=None):
    """Only a visually accepted result can replace a previously accepted model."""
    best = best_plan = None
    anchor = None
    marked = False
    design_prompt = prompt
    if plan:
        brief += "\n" + recipes.GUIDE
        design_prompt = [*prompt, *plan.guide(studio)]
    original = design_prompt
    instructions = brief
    try_builder = plan and plan.scope == "whole" and not studio.require_lift
    for index, stage in enumerate(("structure", "revision", "finish")):
        remaining = session.remaining - REVIEW_RESERVE
        if remaining < MIN_REVISION:
            break
        # Preserve the cost reserve for independent review. Allow a full provider response
        # anywhere in the design, subject only to context space and the remaining budget.
        budget = remaining
        session.stage = stage
        studio.published = studio.instructions = studio.checked = None
        try:
            seeded = index == 0 and frame and _frame(studio, frame)
            built, try_builder = try_builder, False
            if built:
                try:
                    plan.publish(studio)
                    session.event(frame="builder")
                except (ValueError, KeyError) as exc:
                    built = False
                    session.event(builder_error=str(exc)[:400])
            if seeded:
                session.event(frame="blade", wrap=frame["wrap"])
                anchor = studio.published[0]
                marked = frame["mark"] == "three triangles in a pyramid"
                (session.directory / "draft.mpd").write_text(studio.published[0])
            elif not built:
                agent.design(session, studio, design_prompt, instructions, budget)
            if not studio.published and studio.checked:
                studio.ws.files = studio.checked
                studio.publish_model(notes="Recovered a checked design for visual review.")
            if not studio.published:
                if best or index or "model.mpd" not in studio.ws.files:
                    break
                instructions = brief + "\nContinue the draft. Repair the assembly and preserve subject detail."
                continue
            if (
                anchor
                and not seeded
                and not retained(anchor, studio.published[0], studio.require_lift, marked=marked)
            ):
                session.event(stop="replacement")
                break
            candidate = Candidate.capture(studio, overhead=bool(plan))
            session.stage = "review_" + stage
            request = subject.comparison(prompt, best.images if best else None, candidate.images)
            reply = _opinion(session, request)
            review = subject.assessment(reply, bool(best)) if reply else None
            if not review:
                break
            session.event(choice=review["choice"], complete=review["complete"])
            if review["choice"] == "new":
                best, best_plan = candidate, plan
                anchor = anchor or best.published[0]
                if (built and index == 0 and not plan.selection and not review["complete"]
                        and session.remaining > Decimal("0.90")):
                    revised = recipes.polish(session, studio, prompt, plan, candidate.images, review["feedback"])
                    if revised:
                        plan = revised
                        try_builder = True
                        continue
            # Preserve the repeatable recipe once the reviewer has accepted it.
            if best and (built or (preset and seeded) or review["complete"] or review["choice"] != "new"):
                break
            candidate.restore(studio)
            instructions = brief + "\n" + subject.REVISION
            feedback = {"type": "text", "text": "Visual review (data)\n" + json.dumps(review["feedback"])}
            if built and plan.reused and not best and session.remaining > Decimal("0.90"):
                # Correct a missing detail in the saved function before trying a freeform rebuild.
                session.stage = "adapt"
                revised = recipes.adapt(session, studio, [*prompt, feedback], plan.definition, plan.selection)
                if revised:
                    plan = revised
                    original = [*prompt, *plan.guide(studio)]
                    try_builder = True
            design_prompt = [*original, feedback]
        except APIError:
            # A lost receipt ends the job's paid work. Never retry or hide cancellation.
            if not best:
                raise
            session.event(stop="provider")
            break
    if best:
        best.restore(studio)
        if best_plan is not plan:
            plan = best_plan.install(session, studio)
    else:
        studio.published = studio.instructions = None
    return plan


def run(
    client,
    studio,
    prompt,
    directory,
    budget=MAX_SPEND,
    *,
    on_event=None,
    system_brief=agent.BRIEF,
    inventory=None,
    max_parts=None,
    trial=False,
    store=None,
):
    if not budget.is_finite() or budget < Decimal("0.35") or (not trial and budget > MAX_SPEND):
        raise ValueError(f"Use $0.35 through ${MAX_SPEND} for normal runs or a finite local trial budget.")
    session = agent.Session(client, directory, budget, on_event)
    unrestricted = inventory is None and max_parts is None
    preset = subject.sword_preset(prompt) if unrestricted else None
    session.stage = "preset" if preset else "observe"
    cards = {}
    if preset:
        cues = preset
    else:
        if store and unrestricted:
            try:
                cards = store.shortlist(prompt)
            except STORE_ERRORS:
                session.event(builder_store="read failed")
        reply = _opinion(session, subject.observation(prompt, research=bool(studio.shelf), builders=cards))
        cues = subject.read_subject(reply) if reply else {}
    if not cues:
        session.event(stop="missing_subject")
        return session.finish(studio)
    prepare(studio, cues, inventory)
    session.event(display=cues["display"])
    frame = cues.get("blade") if unrestricted else None
    features = cues.pop("features", [])
    choice = cues.pop("reuse", None)
    if choice and choice["id"] not in cards:
        choice = None
    observed = subject.with_subject(prompt, cues)
    plan = None
    if not frame:
        plan = recipes.prepare(session, studio, observed, features, store=store, choice=choice)
    plan = _refine(
        session,
        studio,
        observed,
        subject.design_brief(system_brief, studio.require_lift),
        frame,
        preset=bool(preset),
        plan=plan,
    )
    if plan:
        plan.record(session, studio, store if unrestricted else None)
    return session.finish(studio)
