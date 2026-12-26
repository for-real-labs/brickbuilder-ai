"""Opt-in experimental one-by-one workflow. No production selector until qualified."""

from decimal import Decimal
from time import monotonic, process_time

import numpy as np
from src.utils.parts_catalog import PartsCatalog
from src.utils.supplier_catalog import catalog_path

from .. import large_parts, refinement
from ..assembly.wheels import WheelFits
from ..focus_plan import StopBuild
from ..geometry import expand, placement, sections
from . import assembly, build, dimensions, interfaces, plan, replay, review
from .ledger import CAPS, Meter
from .studies import MOUNTS


def supplier_aliases(studio, inventory):
    """Only the explicit supplier's same-SKU, same-color identity mapping is safe."""
    if inventory is not None or "4073.dat" not in studio.lib.files:
        return set()
    lines = studio.lib.files["4073.dat"].read_text().splitlines()
    refs = [placement(line) for line in lines if line.startswith("1 ")]
    if (
        len(refs) != 1
        or refs[0].name != "6141.dat"
        or refs[0].color != 16
        or (refs[0].xyz.any() or not np.array_equal(refs[0].rotation, np.eye(3)))
    ):
        return set()
    supplier = PartsCatalog.load(catalog_path())
    return {
        c
        for (pid, c), lot in supplier.parts.items()
        if pid == "4073" and ("6141", c) in supplier.parts and supplier.parts["6141", c].sku == lot.sku
    }


def _revise(session, studio, ref, refs, layout, tasks, index, feedback, guidance, aliases):
    """Rebuild the affected suffix in isolation. Never mutate the checkpoint."""
    changed = build.design(
        session,
        studio,
        ref,
        refs,
        layout,
        tasks[:index],
        guidance,
        aliases,
        old=tasks[index],
        feedback=feedback,
    )
    updated = [*tasks[:index], changed]
    for later in tasks[index + 1 :]:
        name = layout.modules[len(updated)].name
        updated.append(assembly.check_task(studio, updated, later.groups, name, later.code, later.option))
        interfaces.reservations(studio, updated, layout)
    return updated


def _checkpoint(studio, directory, tasks):
    source = assembly.model(tasks)
    studio.ws.write("model.mpd", source)
    temp = directory / "candidate.mpd"
    temp.write_text(source)
    temp.replace(directory / "draft.mpd")
    for i, task in enumerate(tasks):
        (directory / f"task_{i}.py").write_text(task.code)


def run(
    client, studio, prompt, directory, *, on_event=None, inventory=None, larger_parts=False, sculpt=False
):
    session = Meter(client, directory, on_event)
    session.sculpt = sculpt
    start_cpu, start = process_time(), monotonic()
    refinement.prepare(studio, {}, inventory)
    studio.dual_resolution = True
    studio.profiles.pair_tests = {}
    studio.profiles.wheels = WheelFits(studio.lib, gears=True)
    guidance = "\n" + large_parts.GUIDANCE if larger_parts else ""
    aliases = supplier_aliases(studio, inventory)
    interfaces.setup(studio)
    tasks = []
    try:
        ref, refs, layout = plan.prepare(session, studio, prompt, guidance, sculpt=sculpt)
        studio.require_lift = layout.lift
        for i, task in enumerate(layout.modules):
            if on_event:
                on_event("premium_section", {"number": i + 1, "total": len(layout.modules)})
            try:
                result = build.design(session, studio, ref, refs, layout, tasks, guidance, aliases)
            except build.TaskFailure as exc:
                if not tasks or not any(
                    term in exc.detail
                    for term in ("Combined model", "section boundary", "slide into place", "reserved stud")
                ):
                    raise
                parent = next(
                    (k for k, t in enumerate(layout.modules[:i]) if any(to == i for to, *_ in t.reserve)),
                    i - 1,
                )
                revised = _revise(
                    session,
                    studio,
                    ref,
                    refs,
                    layout,
                    tasks,
                    parent,
                    f"Clear and brace the mounting interface for {task.brief}. Failure: {exc.detail}",
                    guidance,
                    aliases,
                )
                result = build.design(session, studio, ref, refs, layout, revised, guidance, aliases)
                tasks = revised
            tasks.append(result)
            _checkpoint(studio, directory, tasks)
            session.event(
                accepted=len(tasks), units=len(result.units), parts=sum(len(t.parts) for t in tasks)
            )
        source, guide = assembly.final(studio, tasks, layout.lift)
        (directory / "draft.ldr").write_text(guide)
        approved, target, change = review.evaluate(session, studio, ref, layout, tasks)
        if (
            not approved
            and target is not None
            and 0 <= target < len(tasks)
            and (
                session.ledger.spent("repair") + Decimal("0.045") <= CAPS["repair"]
                and session.ledger.spent("final_review") + Decimal("0.040") <= CAPS["final_review"]
            )
        ):
            updated = _revise(session, studio, ref, refs, layout, tasks, target, change, guidance, aliases)
            source, guide = assembly.final(studio, updated, layout.lift)
            approved, _, _ = review.evaluate(session, studio, ref, layout, updated, recheck=True)
            if approved:
                _checkpoint(studio, directory, updated)
                (directory / "draft.ldr").write_text(guide)
        if not approved:
            raise StopBuild("visual_approval_required")
        # Verify the writer's actual order and arrows, independently of the
        # alternate sequence that the general model inspector can find.
        # Recheck the serialized winner after any parent edits and remounts.
        if limits := getattr(layout, "max_span_ldu", None):
            dimensions.require(studio.lib, expand(sections(source)), limits)
        session.event(verified_steps=replay.verify(studio.profiles, source, guide))
        studio.ws.write("model.mpd", source)
        studio.publish_model(notes="Independently checked and assembled in the illustrated order.")
        studio.instructions = guide + "".join(dict.fromkeys("".join(refs.credits.values()).splitlines(True)))
    except (StopBuild, ValueError, KeyError) as exc:
        if not tasks and (directory / "checked.mpd").exists() and not (directory / "draft.mpd").exists():
            source = (directory / "checked.mpd").read_text()
            (directory / "draft.mpd").write_text(source)
            studio.ws.write("model.mpd", source)
            if (directory / "checked.ldr").is_file():
                (directory / "draft.ldr").write_text((directory / "checked.ldr").read_text())
        session.event(stop=str(exc)[:500])
    if MOUNTS in studio.ws.references:
        (directory / "pair-mounts.json").write_text(studio.ws.references[MOUNTS])
    session.event(elapsed_s=round(monotonic() - start, 3), host_cpu_s=round(process_time() - start_cpu, 3))
    return session.finish(studio)
