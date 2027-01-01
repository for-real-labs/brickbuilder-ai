"""One generation comprises all model calls, retries, repairs and selection."""

import json
import logging
import time
from dataclasses import fields

from . import body_study, materials, refinement, regions, targets
from .designer import Design, Options, extract
from .export import export
from .paths import RUNS, write_json
from .proportions import alternatives
from .provider import USD, BudgetError, ProviderError, calls, spend
from .repair import construct
from .review import choose, critique, eligible, revise, stage


def load_design(run, *, lookup=True):
    req = json.loads((RUNS / run / "request.json").read_text())
    d = Design(
        Options(**{f.name: req[f.name] for f in fields(Options) if f.name in req}), lookup=lookup
    )
    targets.restore(d)
    if (d.path / "system.txt").is_file():
        d.sys = (d.path / "system.txt").read_text()
    if (d.path / "study-base.json").is_file():
        d.sys = (d.path / "study-system.txt").read_text()
        if (d.path / "study-review.json").is_file():
            d.target = json.loads((d.path / "study-review.json").read_text())
    return d


def summary(design, records, chosen, draft, seconds, errors, *, size=1200):
    out = design.path
    t = time.monotonic()
    for name in ("payload-fit.json", "section-fits.json", "assembly-candidates.json"):
        (out / name).unlink(missing_ok=True)
    if chosen and draft and draft.ready() and eligible(records[chosen]):
        if design.o.workshop and draft.changes:
            from .assembly_payload import automate

            try:
                chosen, draft = automate(out, chosen, draft, records)
            except Exception:
                logging.getLogger(__name__).warning(
                    "Retaining original after fitting failed", exc_info=True
                )
        previous = (chosen, draft)
        if design.o.workshop:
            from .section_motion import finish

            try:
                chosen, draft = finish(
                    out, chosen, draft, records, getattr(design, "target", [])
                )
            except Exception:
                logging.getLogger(__name__).warning(
                    "Keeping verified draft after section evaluation failed",
                    exc_info=True,
                )
        from .study_edits import check_source

        check_source(out, draft.report)
        try:
            export(draft, out / "final", targets.display_name(design), size=size)
        except Exception:
            if chosen != "motion" or previous[0] == chosen:
                raise
            logging.getLogger(__name__).warning(
                "Restoring original after section export failed", exc_info=True
            )
            chosen, draft = previous
            (out / "section-fits.json").unlink(missing_ok=True)
            export(draft, out / "final", targets.display_name(design), size=size)
        (out / "final" / "design.lua").write_text(
            (out / str(chosen) / "design.lua").read_text()
        )
    else:
        chosen = None

    def brief(info):
        return {
            k: info[k]
            for k in (
                "valid",
                "completion",
                "errors",
                "parts",
                "components",
                "joints",
                "clutch_points",
                "weak_links",
                "stability_margin_ldu",
                "changes",
                "body_study",
                "invention",
            )
            if k in info
        }

    usage = {}
    for row in calls(design.o.run):
        u = json.loads(row["usage"] or "null") or {}
        detail = u.get("output_tokens_details") or {}
        usage[row["phase"]] = dict(
            model=row["model"],
            status=row["status"],
            output_limit=row["max_tokens"],
            output_tokens=u.get("output_tokens"),
            thinking_tokens=detail.get("thinking_tokens"),
            usd=row["charged"] / USD,
        )
    result = dict(
        run=design.o.run,
        case=design.o.case,
        strategy=design.o.strategy,
        model=design.o.model,
        effort=design.o.effort,
        history=design.o.history,
        cache=design.o.cache,
        variants={k: brief(v) for k, v in records.items()},
        selected=chosen,
        finished=bool(chosen),
        cost_usd=spend(design.o.run) / USD,
        usage=usage,
        seconds=round(seconds + time.monotonic() - t, 3),
        errors=errors,
    )
    write_json(out / "attempt.json", result)
    if design.o.workshop:
        from . import notes

        try:
            notes.save(out)
        except (OSError, ValueError, KeyError, TypeError):
            logging.getLogger(__name__).exception("Unable to archive build notes")
    if chosen and (out.parent.parent / "approved-assemblies.json").is_file():
        try:
            from .assembly_library import collect

            if batch := collect(draft):
                write_json(out / "assembly-candidates.json", batch)
        except Exception:
            logging.getLogger(__name__).warning(
                "Assembly capture skipped", exc_info=True
            )
    return result


def run(opts):
    design = Design(opts)
    design.start()
    return generate(design)


def generate(design, *, prior_seconds=0, resume_draft=False):
    """Run from a newly started design or a saved pre-draft inspection."""
    opts = design.o
    if (design.path / "draft.lua").exists() or (design.path / "attempt.json").exists():
        raise ValueError("A drafting attempt already exists")
    if opts.persistent:
        from . import studio

        if resume_draft or not opts.workshop or opts.strategy != "G":
            raise ValueError("Persistent editing requires a fresh Premium workshop job")
        return studio.generate(design)
    saved = None
    if resume_draft:
        # Replaying the actual response avoids billing the draft twice when
        # the process stops between provider completion and local compilation.
        history = calls(opts.run)
        phases = [
            row["phase"]
            for row in history
            if not row["phase"].startswith(("search-", "embeddings-"))
        ]
        if phases not in (
            ["target", "body-selection", "draft"],
            ["target", "body-selection", "example-selection", "draft"],
            ["target", "draft"],
            ["draft"],
        ):
            raise ValueError("No single draft to resume")
        if history[-1]["phase"] != "draft" or history[-1]["status"] not in {"ok", "max_tokens"}:
            raise ValueError("Draft response not available")
        saved = ((design.path / "draft.txt").read_text(), history[-1]["status"])
        prior_seconds = max(prior_seconds, sum(row["seconds"] for row in history))
    start = time.monotonic() - prior_seconds
    records, drafts = {}, {}
    errors = []
    code = ""
    info = None
    draft = None
    # Reserve one visual pass on E/G and one format retry if there is no usable program.
    for j in range(1, opts.revisions + 2):
        try:
            if j == 1:
                try:
                    if saved:
                        text, status = saved
                        if not text.strip():
                            raise ValueError("No model text. Stop status " + status)
                        code = extract(text)
                    else:
                        code, status = design.draft()
                except ValueError as e:
                    if not opts.workshop or not str(e).startswith("No model text"):
                        raise
                    errors.append(dict(phase="draft", error=str(e)))
                    code, status = design.draft(retry=True)
                    (design.path / "fresh.lua").write_text(code)
                (design.path / "draft.lua").write_text(code)
            else:
                if eligible(info) and opts.strategy not in "EG":
                    break
                if not code:
                    break
                if opts.workshop and eligible(info):
                    if design.target and opts.critique_model:
                        chosen = refine(design, records, drafts, j - 1, errors)
                        return summary(
                            design,
                            records,
                            chosen,
                            drafts.get(chosen),
                            time.monotonic() - start,
                            errors,
                        )
                    if spend(opts.run) / USD > opts.cap - 0.085:
                        break
                prior = design.path / f"v{j - 1}"
                # Revert an unsuccessful edit to the last mechanically valid program.
                options = {}
                if opts.workshop and not eligible(info):
                    for key in reversed(records):
                        if not eligible(records[key]):
                            continue
                        stable = design.path / key
                        src = (stable / "design.lua").read_text()
                        if "passengerFrame(" in src or regions.sections(src):
                            options["rejected"] = prior
                            prior, code, draft, info = stable, src, drafts[key], records[key]
                        break
                code, status = revise(design, code, draft, info, prior, j - 1, **options)
            key = f"v{j}"
            if status != "ok":
                errors.append({"phase": key, "status": status})
            draft, info = stage(design.path, key, code, status=status)
            records[key] = info
            drafts[key] = draft
            if j > 1 and not eligible(info):
                salvage(design.path, key, j - 1, records, drafts)
        except (ProviderError, BudgetError, ValueError) as exc:
            errors.append({"phase": f"v{j}", "error": str(exc)[:300]})
            break
    alternatives(design, records, drafts)
    materials.trial(design, records, drafts)
    chosen = choose(design, list(records), records)
    return summary(design, records, chosen, drafts.get(chosen), time.monotonic() - start, errors)


def refine(design, records, drafts, first, errors):
    """Keep the best verified program until a targeted revision visibly beats it."""
    opts, root = design.o, design.path
    base = f"v{first}"
    trace = {"limit": opts.revisions, "start": base, "rounds": []}
    plan = design.target
    prior = None
    retry_study = None
    rejected = None

    def finish(reason):
        trace.update(selected=base, stop=reason)
        write_json(root / "refinement.json", trace)
        return base

    if not critique(design, root / base, first):
        # The independent reviewer may be unavailable. Keep the already valid
        # model instead of spending the last comparison budget on a blind edit.
        return finish("No independent diagnosis available")
    grade = json.loads((root / f"critique-{first}.json").read_text())
    request = refinement.request(plan, grade)
    for i in range(first, opts.revisions + 1):
        if not request["focus"] and refinement.diagnosed(plan, grade):
            if not trace["rounds"]:
                choose(design, [base], records)
            return finish("No significant visible defects requested")
        if opts.cap - spend(opts.run) / USD < (0.27 if "opus" in opts.selection_model else 0.17):
            return finish("Remaining budget reserved for a verified result")
        study = retry_study or root / records[base].get("body_study", {}).get("basis", "body-study")
        retry_study = None
        step = {"index": i, "base": base, "request": request}
        trace["rounds"].append(step)
        if request["reopen"] and (study / "decision.json").exists():
            study = body_study.reopen(
                design,
                study,
                {
                    "round": i,
                    "base": base,
                    "note": request["note"],
                    "issues": [r for r in request["checks"] if r["id"] in request["reopen"]],
                },
            )
            step["study"] = str(study.relative_to(root))
        key = f"v{i + 1}"
        earlier = set(records)
        code = (root / base / "design.lua").read_text()
        review = dict(request, prior_attempt=prior)
        write_json(root / "refinement.json", trace)
        try:
            src, status = revise(
                design,
                code,
                drafts[base],
                records[base],
                root / base,
                i,
                rejected=rejected,
                review=review,
                study=study,
            )
            drafts[key], records[key] = stage(root, key, src, status=status, study=study)
        except (ProviderError, BudgetError, ValueError) as exc:
            step["error"] = str(exc)[:300]
            errors.append({"phase": key, "error": step["error"]})
            if isinstance(exc, ValueError):
                prior = {"failed": step["error"]}
                step.update(selected=base, reason="Edit rejected before construction")
                retry_study = study
                request = dict(request, reopen=[])
                continue
            return finish("Revision unavailable")
        if status != "ok":
            errors.append({"phase": key, "status": status})
        rejected = None
        if not eligible(records[key]):
            salvage(root, key, i, records, drafts, study=study)
            rejected = root / key
        if i == first:
            alternatives(design, records, drafts)
        if i == opts.revisions:
            # Only pack an active design. A failed edit cannot re-enter the
            # contest later under a different name through stock consolidation.
            active = {k: v for k, v in records.items() if k == base or k not in earlier}
            materials.trial(design, active, drafts)
            records.update(active)
        edits = [k for k in records if k not in earlier]
        step["candidates"] = [base, *edits]
        patch = root / f"vision-{i}-patch.json"
        if patch.exists():
            step["sections"] = json.loads(patch.read_text())["changed"]
        prior = {
            "candidate": key,
            "sections": step.get("sections", []),
            "problems": records[key].get("errors", [])[:3],
        }
        if not any(eligible(records[k]) for k in edits):
            step.update(selected=base, reason="No eligible alternative")
            # Retry the failed construction on the same basis. There is no new
            # visual evidence to justify charging for the same silhouette vote.
            retry_study = study
            request = dict(request, reopen=[])
            continue
        task = {"base": base, "focus": request["focus"]} if request["focus"] else None
        winner = choose(
            design,
            step["candidates"],
            records,
            challenge=task,
            phase="selection" if i == first else f"selection-{i}",
        )
        ballot = refinement.save_vote(design, i)
        grades = ballot.get("selection", {})
        if not winner or winner not in grades or grades[winner].get("error"):
            step.update(selected=base, reason="No comparison available")
            return finish("No verified visual improvement")
        grade = grades[winner]
        others = [g for k, g in grades.items() if k != winner]
        prior["note"] = grades.get(key, {}).get("note", "")
        prior["verdict"] = ballot.get("ranking", {}).get("scores", {}).get(key, {}).get("progress")
        step.update(selected=winner, result=prior)
        base = winner
        request = refinement.request(plan, grade, others)
        step["remaining"] = request["focus"]
        step["shared"] = request["shared"]
        if not request["focus"]:
            return finish("No further significant repairs identified")
        if i < opts.revisions:
            # The ballot already inspects each target and recommends actions.
            # Pass its findings forward without billing for the same images again.
            rejected = None if winner == key else rejected
            inputs = ballot.get("selection-inputs", {})
            inspected = dict(
                zip(inputs.get("candidates", []), inputs.get("digests", []), strict=True)
            )
            write_json(
                root / f"critique-{i + 1}.json",
                dict(
                    grade,
                    model=opts.selection_model,
                    source=f"rounds/{i}/selection.json",
                    reviewed_views=inspected.get(base),
                    candidate=base,
                ),
            )
    return finish("Configured revision limit reached")


def salvage(path, key, index, records, drafts, *, study=None):
    """Try independent edits locally when a combined patch breaks the build."""
    file = path / f"vision-{index}-patch.json"
    if not file.is_file():
        return
    patch = json.loads(file.read_text())
    if len(patch["changed"]) < 2:
        return
    original = (path / patch["base"] / "design.lua").read_text()
    revised = (path / key / "design.lua").read_text()
    offsets = regions.sections(revised)
    accepted = []
    settings = {"study": study} if study else {}
    for n, name in enumerate(patch["changed"], 1):
        start, _, end = offsets[name]
        trial, _ = regions.apply(original, revised[start:end])
        label = f"{key}-edit{n}"
        drafts[label], records[label] = stage(path, label, trial, **settings)
        if eligible(records[label]):
            accepted.append(revised[start:end].rstrip())
    # Two safe edits can interfere, e.g. an eave reaching a new tree.
    # Compile the pair before it can be considered or reused.
    if 1 < len(accepted) < len(patch["changed"]):
        trial, _ = regions.apply(original, "\n".join(accepted))
        label = f"{key}-combined"
        drafts[label], records[label] = stage(path, label, trial, **settings)


def finalize_initial(name):
    """Join asynchronous A–F measurements. No idle time or rating cost in latency."""
    d = load_design(name)
    out = d.path
    if (out / "attempt.json").exists():
        return json.loads((out / "attempt.json").read_text())
    start = time.monotonic()
    records, drafts, errors = {}, {}, []
    seconds = 0
    statuses = {}
    for kind in ("initial", "retry", "vision"):
        path = out / (kind + ".json")
        if path.exists():
            log = json.loads(path.read_text())
            statuses[{"initial": "v1", "retry": "retry", "vision": "v2"}[kind]] = log.get(
                "status", "ok"
            )
            seconds += log["seconds"]
            if log.get("error"):
                errors.append(dict(phase=kind, error=log["error"]))
    if d.o.strategy == "E" and not (out / "vision.json").exists():
        raise ValueError("Vision trial unfinished")
    if d.o.strategy == "D" and not (out / "retry.json").exists():
        raise ValueError("Modular trial unfinished")
    names = ["draft", "retry", "vision-1"]
    for key, source in zip(("v1", "retry", "v2"), names, strict=True):
        path = out / (source + ".lua")
        if not path.exists():
            continue
        text = path.read_text()
        if (out / key / "validation.json").exists() and (
            out / key / "design.lua"
        ).read_text() == text:
            info = json.loads((out / key / "validation.json").read_text())
            draft = construct(text) if info["valid"] else None
        else:
            draft, info = stage(out, key, text, status=statuses.get(key, "ok"))
        info["completion"] = statuses.get(key, info.get("completion", "ok"))
        records[key], drafts[key] = info, draft
    chosen = choose(d, list(records), records)
    return summary(
        d, records, chosen, drafts.get(chosen), seconds + time.monotonic() - start, errors
    )
