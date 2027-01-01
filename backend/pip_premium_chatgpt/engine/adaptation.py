"""Validate editable assembly programs, returning precise mount failures for repairs."""


def problem_sites(built, issues):
    """Translate solver indices back into coordinates and original removal IDs."""
    meta = built.report["study_adaptation"]
    removed = set(meta["removed"])
    original = [i for i in range(1, meta["original"] + 1) if i not in removed]
    weak = built.report["weak_links"][:6]
    targets = {i for row in issues for i in row[1:] if type(i) is int}
    targets.update(i for row in weak for i in row[:2])
    sites = []
    for i in sorted(targets)[:28]:
        if 0 <= i < len(built.parts):
            part = built.parts[i]
            role = f"source {original[i]}" if i < len(original) else "addition"
            sites.append(f"{i}={part.part} {role} at {part.xyz.round(2).tolist()}")
    if weak:
        sites.append(
            "Six or more parts depend on a single stud. Tie in a second stud across each weak seam."
        )
    return "\n".join(sites)


def fit(design, items, source, kind, retry):
    from . import parts, provider
    from .designer import extract
    from .paths import write_json
    from .repair import construct

    history = []
    attempts = []
    phase_name = "fresh" if retry else "draft"
    for i in range(5 if kind == "study" else 4):
        phase = phase_name if not i else f"{phase_name}-fit-{i}"
        try:
            answer, status = design.call(
                phase,
                items,
                context=history,
                maximum=min(design.o.max_tokens, 26000 if kind == "study" else 24000),
                **(
                    {"model": "sonnet"}
                    if kind == "study" and getattr(design.o, "model", "") == "opus"
                    else {}
                ),
                effort="low",
                limit=design.o.cap - min(0.24, design.o.cap / 5),
            )
        except ValueError as exc:
            if not str(exc).startswith("No model text"):
                raise
            code, status = "", "max_tokens"
            attempts.append({"phase": phase, "verified": False, "problem": str(exc)})
            items = [
                *items,
                provider.say(
                    "Write a compact edit now. Use a few measured attachment sites and preserve compatible sections."
                ),
            ]
            continue
        except provider.BudgetError:
            if not attempts:
                raise
            break
        code = extract(answer)
        history.extend(
            [
                {"role": "user", "content": items},
                {"role": "assistant", "content": answer},
            ]
        )
        design.ctx = history
        try:
            built = construct(code)
            if (
                kind + "_adaptation" not in built.report
                or built.report[kind + "_adaptation"]["source"] != source
            ):
                raise ValueError("Use the adaptation command")
            issues = built.report["errors"][:15]
            if built.ready() and status == "ok":
                attempts.append(
                    {"phase": phase, "parts": len(built.parts), "verified": True}
                )
                break
            involved = {
                built.parts[j].part
                for e in issues
                for j in e[1:]
                if type(j) is int and 0 <= j < len(built.parts)
            }
            mounts = []
            for n in sorted(involved)[:6]:
                if n in parts.APPROVED:
                    spec = parts.profile(n)
                    mounts.append(
                        f"{n} unrotated LDU socket centers {spec.sockets[:12].tolist()} studs with normals {spec.studs[:12].tolist()}"
                    )
            problem = (
                f"Errors (indices start at 0 after omissions): {issues}; weak links {built.report['weak_links'][:6]}. Part index to ID: "
                + (
                    problem_sites(built, issues)
                    if kind == "study"
                    else " ".join(f"{j}:{p.part}" for j, p in enumerate(built.parts))
                )
                + "\n"
                + "\n".join(mounts)
            )
        except ValueError as exc:
            problem = str(exc)[:500]
        attempts.append({"phase": phase, "verified": False, "problem": problem})
        items = [
            provider.say(
                "Repair your complete Lua program. Resolve all failed mounts. Simplify failing features if needed while retaining distinctive additions. "
                + problem
            )
        ]
    write_json(
        design.path / f"{kind}-edits.json", {"source": source, "attempts": attempts}
    )
    return code, status
