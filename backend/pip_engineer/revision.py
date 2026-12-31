"""Bounded line edits. A bad patch never replaces the previous candidate."""

import ast
import re
import textwrap

from .design import contract_for
from .multiview import sheet
from .vision import ask


def extract(text):
    match = re.search(r"```(?:python|py)?[ \t]*\n(.*?)(?:\n```|\Z)", text, re.DOTALL)
    return (match[1] if match else text).strip() + "\n"


def compiles(lines):
    try:
        ast.parse("\n".join(lines))
    except (SyntaxError, ValueError, RecursionError):
        return False
    return True


def splice(lines, start, end, replacement):
    # A range edit may accidentally absorb its enclosing loop header, or add
    # indentation around an entire replacement block. Only fix parsable variants.
    def changed(body):
        return lines[:start] + body + lines[end:]

    result = changed(replacement)
    if compiles(result) or not compiles(lines):
        return result
    if (
        len(replacement) == 1
        and start
        and end == start + 1
        and replacement[0].strip().startswith("for ")
        and replacement[0].endswith(":")
        and " in " in replacement[0]
        and lines[start - 1]
        .strip()
        .startswith(replacement[0].strip().split(" in ")[0] + " in ")
    ):
        header = textwrap.indent(
            replacement[0].strip(),
            lines[start - 1][: len(lines[start - 1]) - len(lines[start - 1].lstrip())],
        )
        redirected = lines[: start - 1] + [header] + lines[start:]
        if compiles(redirected):
            return redirected
    if not replacement and lines[start].rstrip().endswith(":") and end == start + 1:
        return lines
    if (
        replacement
        and not replacement[0].rstrip().endswith(":")
        and lines[start].rstrip().endswith(":")
        and len(replacement[0]) - len(replacement[0].lstrip())
        > len(lines[start]) - len(lines[start].lstrip())
    ):
        restored = changed([lines[start], *replacement])
        if compiles(restored):
            return restored
    prefix = lines[start][: len(lines[start]) - len(lines[start].lstrip())]
    adjusted = changed(
        textwrap.indent(textwrap.dedent("\n".join(replacement)), prefix).splitlines()
    )
    return adjusted if compiles(adjusted) else result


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
        lines = splice(lines, start - 1, end, body.splitlines())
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
        contract_for(feedback)
        + visual
        + """
If there are more than 20 faults, redesign structurally broken sections from their mounts outward
using sheet, frame and put. Simplify internals. Preserve the visible forms and layer detail.
Use integer-grid vertical stacks, repeated 11211 studs every 5 plates and a shaped continuous
sheet in their side frame for mounting swept details. Anchor each rotated piece at one measured
stud on a listed round plate riser. Recompute positions from THAT anchor, never eyeball a gap. No arbitrary
rotation except yaw on stud pivots or a supported swivel joint. Never butt side by side as the only connection.
For mirrored side studs use pitch=90 on -Z, yaw=180,pitch=-90 on +Z so both normals point OUT.
If a projection crosses its parent, increase the round riser lift by enough plates to clear the
full half-depth of its parent. Shift a whole pivot and its support together if a shoulder collides.
Check curved slopes for the correct half-grid phase and high-end orientation. Seat foliage on
exposed round sockets, using measured attachment offsets. Keep fitted joint settings intact.
Prioritize getting all major assemblies physically connected over microdetail.
Keep repairs under 2500 words. Use the smallest edits to preserve design complexity. Check repeated patterns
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


def sculpt(run, photos, code, folder, diagnosis, cap, cycle):
    """Request a substantial localized redesign after a valid baseline."""
    numbered = "\n".join(f"{n}|{line}" for n, line in enumerate(code.splitlines(), 1))
    prompt = (
        contract_for(diagnosis)
        + """
You are improving an already connected design. First images are the target. The last image shows the design from the front, side, rear and three-quarter angles. Check projection, sweep and volume across all views. Implement the most visually consequential improvements identified
in the critique. Prioritize silhouette and high-contrast recognizable contours. Concentrate on the FIRST issue in the critique. Make substantial changes to that region only.
For a head or face, get the slope, contour, orientation, eye contrast, markings and carried objects
right. Use curved or tapered pieces instead of assembling straight bars. Try a pointed tooth
where a very long thin taper is needed. Keep the visible eye clear and the line of sight unblocked. Make bold changes to exposed surfaces while preserving the
load-bearing structure. For repeated details, vary taper, sweep, height and length using the
actual picture. Use the same mold language as the reference. Look for missing negative spaces,
overly wide gaps, rectangles instead of rounded organic forms, stiff poses, missing color patterns.
Some measured ways to achieve these:
* A slender pointed spike, snout, blade or claw: put('61406p05',0,3.5,0,0.5,-90,f=A)
seats its 1x2 plate on studs (0,0) and (0,1), then a thin curved tooth projects 7 studs along
local +X. Use a pivot stand at the root, with clearance for the tooth. Reflect by rotating the frame.
* Tapered vanes: put('47398',272,5.5,0,0,-90,f=A) is a narrow triangular plate with studs
along x=0..11 at z=1, x=0..6 at z=0 and x=0 at z=-1. 47397 flips z. 50304 and 50305 are
8-stud versions (x center 3.5), 54383 and 54384 6 (center 2.5). Root mounts at (0,0).
Layer the tapered edge with 61678 (4x1 curved, yaw -90) and tapered curved accents. Ensure
clearance between adjacent pivots by alternating depths. Shorten or lengthen for proportions.
* A smooth sculpted 6x1 shell: 42022 along local +X at yaw -90, center x=2.5, first two
studs left exposed on top, profile slopes down toward the tip. 15068 is 2x2 by 2 plates high.
* Make contours and markings using stacked colored curves, tiles and thin wedge plates.
Output ONLY edits to inclusive numbered ranges. No markdown. Use this exact syntax:
<<< 10 11
    put('3024',0,0,0,0)
>>>
Preserve original indentation. Do not repeat unchanged code.
Critique:\n"""
        + diagnosis
        + "\nScript:\n"
        + numbered
    )
    answer = ask(
        run,
        f"sculpt-{cycle}",
        prompt,
        [*photos, sheet(folder)],
        cap,
        tokens=16000,
    )
    return patch(code, answer)
