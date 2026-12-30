"""Bounded line edits. A bad patch never replaces the previous candidate."""

import re

from .design import CONTRACT, QUALITY
from .vision import ask


def extract(text):
    match = re.search(r"```(?:python|py)?[ \t]*\n(.*?)(?:\n```|\Z)", text, re.DOTALL)
    return (match[1] if match else text).strip() + "\n"


def patch(code, response):
    lines = code.splitlines()
    edits = re.findall(
        r"^<<< (\d+) (\d+)\n(.*?)^>>>[ \t]*$", response, re.MULTILINE | re.DOTALL
    )
    if not edits:
        raise ValueError("No edits")
    limit = len(lines)
    for first, last, body in sorted(edits, key=lambda row: int(row[0]), reverse=True):
        start, end = int(first), int(last)
        if not 1 <= start <= end <= limit:
            raise ValueError("Overlapping or invalid patch ranges")
        lines[start - 1 : end] = body.splitlines()
        limit = start - 1
    return "\n".join(lines) + "\n"


def revise(run, photos, code, feedback, folder, cap, iteration):
    numbered = "\n".join(f"{i}|{line}" for i, line in enumerate(code.splitlines(), 1))
    views = [folder / (name + ".png") for name in ("front", "angle")]
    rendered = all(path.is_file() for path in views)
    visual = (
        "First images are target photos, LAST TWO are actual renders of your current code. "
        "Compare component proportions, silhouette and visible missing details."
        if rendered
        else "Repair the script so it runs. Check similar errors throughout."
    )
    prompt = (
        QUALITY
        + CONTRACT
        + visual
        + """
If there are more than 20 faults, redesign structurally broken sections from their mounts outward
using sheet, frame and put. Simplify internals. Preserve the visible forms and layer detail.
Use integer-grid vertical stacks, repeated 11211 studs every 5 plates and a shaped continuous
sheet in their side frame for mounting swept details. Anchor each rotated piece at one measured
stud on a 4073 riser. Recompute positions from THAT anchor, never eyeball a gap. No arbitrary
rotation except yaw on stud pivots. Never butt side by side as the only connection.
Prioritize getting all major assemblies physically connected over microdetail.
Resolve all faults using the smallest edits to preserve design complexity. Check repeated patterns
and fix their generators. Never disable validation, never discard whole sections. When valid already,
improve likeness while retaining all mechanical connections. Output ONLY one or more line edits using
inclusive original line numbers. No markdown, no line prefixes in replacement text. Example replacing
lines 8 through 9 with one line, preserving indentation:
<<< 8 9
    put('3024',0,0,0,0)
>>>
"""
        + feedback
        + "\nCurrent script:\n"
        + numbered
    )
    answer = ask(
        run,
        f"edit-{iteration}",
        prompt,
        [*photos, *views] if rendered else [],
        cap,
        model="sonnet",
        tokens=18000,
    )
    return patch(code, answer)
