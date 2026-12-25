"""Opus-only subject observation, construction and review in the same isolated workspace."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from src.utils.parts_catalog import PartsCatalog
from src.utils.supplier_catalog import catalog_path

from . import agent, recipes, subject, systems, whole_sets
from .builder_store import STORE_ERRORS
from .geometry import expand, sections

MAX_SPEND = agent.MAX_SPEND
REVIEW_RESERVE = agent.REVIEW_RESERVE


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
    def capture(cls, studio):
        model = studio.published[0]
        parts = expand(sections(model))
        images = []
        angles = [(30, 16), (90, 4), (205, 14), (-16, 65)]
        for yaw, pitch in angles:
            images.extend(studio.preview(parts, yaw, pitch, True)[1:])
        return cls(studio.published, studio.instructions, {**studio.ws.files, "model.mpd": model}, images)

    def restore(self, studio):
        studio.published = self.published
        studio.instructions = self.instructions
        studio.ws.files = self.files.copy()


def _refine(session, studio, prompt, brief, frame=None, *, plan=None, workshop=None, review_prompt=None):
    """Keep a working draft separate from a final, explicitly approved release."""
    best = None
    design = list(prompt)
    if plan:
        brief += "\n" + recipes.GUIDE
        design.extend(plan.guide(studio))
    if workshop:
        brief += "\n" + systems.INTEGRATE
        design.append({"type": "text", "text": "System notes (data)\n" + json.dumps(workshop.prototypes)})
    feedback = []
    index = 0
    approved = None
    try:
        while session.remaining > REVIEW_RESERVE:
            stage = "structure" if index == 0 else f"revision_{index}"
            session.stage = stage
            studio.published = studio.instructions = studio.checked = None
            seeded = index == 0 and frame and _frame(studio, frame)
            if seeded:
                session.event(frame="blade", wrap=frame["wrap"])
            elif index == 0 and not workshop and plan and plan.scope == "whole" and not studio.require_lift:
                try:
                    plan.publish(studio)
                    session.event(frame="builder")
                except (ValueError, KeyError) as exc:
                    session.event(builder_error=str(exc)[:400])
            if not studio.published:
                prior = studio.ws.files.copy()
                instructions = brief if not feedback else brief + "\n" + subject.REVISION
                agent.design(session, studio, [*design, *feedback], instructions, session.remaining - REVIEW_RESERVE)
                # checkpoint() also checks the draft we handed to this session.
                # Recover only a genuinely new checked model after an interrupted edit.
                if (not studio.published and studio.checked
                        and studio.checked.get("model.mpd") != prior.get("model.mpd")):
                    studio.ws.files = studio.checked
                    studio.publish_model(notes="Recovered a checked design for visual review.")
                if not studio.published:
                    if studio.ws.files == prior or "model.mpd" not in studio.ws.files:
                        break
                    index += 1
                    continue
            candidate = Candidate.capture(studio)
            # A tool success is provisional. Never let a failed review or exception export it.
            studio.published = studio.instructions = None
            (session.directory / "draft.mpd").write_text(candidate.published[0])
            session.stage = "review_" + stage
            request = subject.comparison(review_prompt or prompt, best.images if best else None, candidate.images)
            reply = _opinion(session, request)
            review = subject.assessment(reply, bool(best)) if reply else None
            if not review:
                session.event(stop="missing_review")
                break
            session.event(choice=review["choice"], complete=review["complete"])
            if review["choice"] == "new":
                best = candidate
            selected = best if review["choice"] != "neither" else None
            if selected and review["complete"]:
                approved = selected
                break
            # Even an incomplete or rejected candidate can be useful for redesign.
            draft = selected or candidate
            studio.ws.files = draft.files.copy()
            feedback = [{"type": "text", "text": "Visual review (data)\n" + json.dumps(review["feedback"])}]
            index += 1
    finally:
        if approved:
            approved.restore(studio)
        else:
            studio.published = studio.instructions = None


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
    design_prompt = prompt
    if preset:
        cues = preset
    else:
        if store and unrestricted:
            try:
                cards = store.shortlist(prompt)
            except STORE_ERRORS:
                session.event(builder_store="read failed")
        if unrestricted:
            design_prompt = whole_sets.augment(session, studio, prompt)
        reply = _opinion(session, subject.observation(design_prompt, research=True, builders=cards))
        cues = subject.read_subject(reply) if reply else {}
    if not cues or (not preset and not cues.get("features")):
        session.event(stop="missing_subject")
        return session.finish(studio)
    prepare(studio, cues, inventory)
    session.event(display=cues["display"])
    frame = cues.get("blade") if unrestricted else None
    features = cues.pop("features", [])
    choice = cues.pop("reuse", None)
    if choice and choice["id"] not in cards:
        choice = None
    observed = subject.with_subject(design_prompt, cues)
    plan = workshop = None
    if not frame and (choice or len(features) == 1):
        plan = recipes.prepare(session, studio, observed, features if len(features) == 1 else [],
                               store=store, choice=choice)
    if not preset and len(features) > 1:
        workshop = systems.prepare(session, studio, features, store if unrestricted else None)
        if not workshop.engineer(observed):
            return session.finish(studio)
        frame = None
    _refine(session, studio, observed, subject.design_brief(system_brief, studio.require_lift), frame,
            plan=plan, workshop=workshop, review_prompt=prompt)
    if plan:
        plan.record(session, studio, store if unrestricted else None)
    if workshop and studio.published:
        workshop.record()
    if studio.published and studio.whole_sources:
        studio.instructions += recipes._credits(studio, studio.whole_sources)
    return session.finish(studio)
