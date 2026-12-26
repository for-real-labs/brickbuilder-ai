"""Hard physical spans for unambiguous overall limits in a customer brief."""

import re

import numpy as np

AXES = {"width": 0, "height": 1, "depth": 2}
UNITS = {"stud": 20, "plate": 8, "brick": 24, "ldu": 1}
NUMBERS = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
_VALUE = r"(?P<value>\d{1,5}(?:\.\d{1,3})?|" + "|".join(NUMBERS) + r")[ -]+(?P<unit>stud|plate|brick|ldu)s?"
_DIRECTION = r"(?P<axis>width|height|depth|length|wide|tall|high|deep|long)\b"
_DIRECTIONS = {
    "length": "depth",
    "long": "depth",
    "deep": "depth",
    "high": "height",
    "tall": "height",
    "wide": "width",
}
# Deliberately narrow. Never turn a wheel size, a component dimension,
# a preferred scale or a model-generated target into a whole-build limit.
_OVERALL = re.compile(
    r"^(?:(?:the )?(?:(?:entire|complete|assembled|whole|finished|final) )?(?:model|build|design|assembly|it)"
    r"(?: including .{1,100}?)? (?:must |should )?(?:fit within|be (?:at most|no more than)) |"
    r"(?:at most|no more than|fit within) )" + _VALUE + r"(?: (?:in |of )?|-)" + _DIRECTION
)
_MAXIMUM = re.compile(r"^max(?:imum)? (?:overall )?" + _DIRECTION + r"(?: is| of)?[ :=-]+" + _VALUE + r"\b")


def requested(content):
    """Read explicit, inclusive ceilings from text. Ignore photos and generated plans."""
    result = {}
    for block in content:
        if block["type"] != "text":
            continue
        for sentence in re.split(r"[.!?;\n]+(?!\d)", block["text"].lower()):
            line = " ".join(sentence.split())
            match = _MAXIMUM.match(line) or _OVERALL.match(line)
            if not match or line[match.end() :].lstrip(", ").split(" ", 1)[0] not in (
                "",
                "including",
                "overall",
            ):
                continue
            value, axis = match["value"], match["axis"]
            n = NUMBERS.index(value) + 1 if value in NUMBERS else float(value)
            axis = _DIRECTIONS.get(axis, axis)
            if n > 0:
                span = n * UNITS[match["unit"]]
                result[axis] = min(result.get(axis, span), span)
    return result


def spans(library, parts):
    """Exact world-space mesh extrema, including overhangs and non-grid turns."""
    cache = {}
    low = np.full(3, np.inf)
    high = -low
    ends = [[None, None] for _ in AXES]
    for part in parts:
        key = part.name, part.rotation.tobytes()
        if key not in cache:
            xyz = library.mesh(part.name)[0].reshape(-1, 3) @ part.rotation.T
            cache[key] = xyz.min(axis=0), xyz.max(axis=0)
        left, right = cache[key]
        a, b = part.xyz + left, part.xyz + right
        for index in AXES.values():
            if a[index] < low[index]:
                ends[index][0] = part.name
            if b[index] > high[index]:
                ends[index][1] = part.name
        low = np.minimum(low, a)
        high = np.maximum(high, b)
    if not np.isfinite(high - low).all():
        raise ValueError("No finite mesh bounds for the model.")
    return {name: (float(high[i] - low[i]), *ends[i]) for name, i in AXES.items()}


def require(library, parts, limits):
    if not limits:
        return
    measured = spans(library, parts)
    for axis, maximum in limits.items():
        actual, first, last = measured[axis]
        # LDraw transforms are rounded to the writer's decimal precision.
        if actual > maximum + 0.001:
            raise ValueError(
                f"Overall {axis} {actual / 20:.4f} studs exceeds the {maximum / 20:g} stud limit. "
                f"Move the outermost {first} and {last} inward. Include all projections."
            )
