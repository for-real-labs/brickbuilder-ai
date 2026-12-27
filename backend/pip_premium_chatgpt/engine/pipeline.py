"""One generation comprises all model calls, retries, repairs and selection."""

import json
import time
from dataclasses import fields

from . import materials, regions, targets
from .designer import Design, Options, extract
from .export import export
from .paths import RUNS, write_json
from .proportions import alternatives
from .provider import USD, BudgetError, ProviderError, calls, spend
from .repair import construct
from .review import choose, eligible, revise, stage


def load_design(run, *, lookup=True):
    req = json.loads((RUNS / run / "request.json").read_text())
    d = Design(
        Options(**{f.name: req[f.name] for f in fields(Options) if f.name in req}), lookup=lookup
    )
    targets.restore(d)
    if (d.path / "system.txt").is_file():
        d.sys = (d.path / "system.txt").read_text()
    return d


def summary(design, records, chosen, draft, seconds, errors, *, size=1200):
    out = design.path
    t = time.monotonic()
    if chosen and draft and draft.ready() and eligible(records[chosen]):
        export(draft, out / "final", design.o.prompt, size=size)
        (out / "final" / "design.lua").write_text((out / str(chosen) / "design.lua").read_text())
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
                "outline",
                "body_study",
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
    saved = None
    if resume_draft:
        # Replaying the actual response avoids billing the draft twice when
        # the process stops between provider completion and local compilation.
        history = calls(opts.run)
        if [row["phase"] for row in history] not in (
            ["target", "body-selection", "draft"],
            ["target", "draft"],
            ["draft"],
        ):
            raise ValueError("No single draft to resume")
        if history[-1]["status"] not in {"ok", "max_tokens"}:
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
                    if j > 2 or spend(opts.run) / USD > opts.cap - 0.085:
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


def salvage(path, key, index, records, drafts):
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
    for n, name in enumerate(patch["changed"], 1):
        start, _, end = offsets[name]
        trial, _ = regions.apply(original, revised[start:end])
        label = f"{key}-edit{n}"
        drafts[label], records[label] = stage(path, label, trial)
        if eligible(records[label]):
            accepted.append(revised[start:end].rstrip())
    # Two safe edits can interfere, e.g. an eave reaching a new tree.
    # Compile the pair before it can be considered or reused.
    if 1 < len(accepted) < len(patch["changed"]):
        trial, _ = regions.apply(original, "\n".join(accepted))
        label = f"{key}-combined"
        drafts[label], records[label] = stage(path, label, trial)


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
