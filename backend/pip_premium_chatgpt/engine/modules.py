"""D trial. The three programs see only the shared mechanical interface contract."""

from .designer import extract
from .provider import say


def modular(design):
    common = design.input()
    brief = """Write a concise shared mechanical blueprint for THREE independent Lua designers.
No executable code. Each will receive this exact contract and will build ONLY their assigned module.
Plan an outstanding high-detail object. Use the specified grid and available parts.
Define front +z, coordinate bounds, color keys, shape silhouettes, interfaces, and unambiguous ownership of every attachment. Choose a split primarily by horizontal layer boundaries with each module in its own nonoverlapping y range. Define at least 4 exact mating studs x,z and their plane at each interface. Keep the compact scale appropriate for the subject, including any width constraint. Divide the work evenly. List modules 1, 2, 3 with no overlapping places. Preserve the full brief. Keep this under 1200 words."""
    sys = design.sys.replace(
        "Output one fenced lua code block containing the COMPLETE executable program.",
        "Provide a written mechanical contract.",
    ).split("The Lua environment")[0]
    plan, status = design.call(
        "contract", common + [say(brief)], system=sys, limit=design.o.cap * 0.2
    )
    if status != "ok":
        raise ValueError("Incomplete mechanical contract: " + status)
    programs = []
    for i in range(1, 4):
        task = f"""Shared interface contract\n{plan}\nEngineer ONLY module {i}, using absolute grid coordinates. The other two modules are separate files. Do not call them. No duplicate foundations or interface parts. Include intricate design, contours and colors. Make sure the load-bearing connections exist at the exact coordinates in the contract. Do not return anything. Finish a complete self-contained Lua snippet for your module. Keep its code under 3300 text tokens."""
        text, status = design.call(
            f"module-{i}", common + [say(task)], limit=design.o.cap * (0.2 + i * 0.2)
        )
        body = extract(text)
        (design.path / f"module-{i}.lua").write_text(body)
        if status != "ok":
            raise ValueError(f"Incomplete module {i}: {status}")
        programs.append("do\n" + body + "\nend")
    full = "\n".join(programs)
    (design.path / "draft.txt").write_text(full)
    return full, status
