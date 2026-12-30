"""Validate editable assembly programs, returning precise mount failures for repairs."""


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
                effort="low",
                limit=design.o.cap - min(0.24, design.o.cap / 5),
            )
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
                + " ".join(
                    f"{j}:{p.part}"
                    for j, p in enumerate(built.parts)
                    if kind == "figure"
                    or p.part in involved
                    or j >= len(built.parts) - 80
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
