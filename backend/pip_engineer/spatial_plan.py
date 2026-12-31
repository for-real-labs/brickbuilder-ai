"""Compare inferred axes to measured projections. A single photo cannot prove hidden depth."""

import math
import re
from statistics import median

from .infill import bounds

NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
POINT = re.compile(
    r"\(\s*(" + NUMBER + r")\s*,\s*(" + NUMBER + r")\s*,\s*(" + NUMBER + r")\s*\)"
)
DIMENSIONS = re.compile(
    r"(\d+(?:\.\d+)?)\s*W\s*[×x]\s*(\d+(?:\.\d+)?)\s*H\s*[×x]\s*(\d+(?:\.\d+)?)\s*D\b",
    re.IGNORECASE,
)


def targets(text):
    result = {}
    for line in text.replace("*", "").replace("−", "-").splitlines():
        line = line.strip(" #-").lower()
        if line.startswith("body"):
            dims = DIMENSIONS.search(line)
            if dims:
                result["body_studs"] = list(map(float, dims.groups()))
            continue
        if line.startswith(("left", "right")):
            root, sep, tip = line.partition("tip")
            if not sep or "root" not in root:
                continue
            a = POINT.search(root.split("root", 1)[1])
            b = POINT.search(tip)
            if not a or not b:
                continue
            x, y, z = (
                float(end) - float(start)
                for start, end in zip(a.groups(), b.groups(), strict=True)
            )
            if abs(x) < 1:
                continue
            key = "left_fan" if x < 0 else "right_fan"
        elif line.startswith("facing"):
            axis = re.search(
                r"(?:vector|facing|direction)\s*[:=]?\s*" + POINT.pattern, line
            )
            if not axis:
                continue
            x, y, z = map(float, axis.groups())
            if not 0.5 <= math.hypot(x, y, z) <= 1.5:
                continue
            key = "paired_tips"
        else:
            continue
        result[key] = round(math.degrees(math.atan2(z, math.hypot(x, y))), 1)
    return result


def body_size(path, parts):
    """Recover module labels on flat Engineer exports only. Skip ambiguous MPD files."""
    labels = []
    section = ""
    for line in path.read_text().splitlines():
        if line.startswith("0 FILE "):
            return
        if line.startswith("0 // "):
            section = line[5:].strip().lower()
        if line.startswith("1 "):
            labels.append(section)
    if len(labels) != len(parts):
        return
    body = [
        q
        for q, name in zip(parts, labels, strict=True)
        if set(re.findall("[a-z]+", name))
        & {
            "torso",
            "body",
            "chest",
            "breast",
            "belly",
            "core",
            "ribs",
            "flank",
            "back",
            "hull",
            "shell",
        }
        and not set(re.findall("[a-z]+", name))
        & {"head", "wing", "tail", "base", "neck", "eye"}
    ]
    if len(body) < 5:
        return
    low, high = bounds(body)
    return ((high.max(0) - low.min(0)) / 20).round(2).tolist()


def comparison(plan, angles, body=None):
    expected = targets(plan)
    report = {}
    for key, values in angles.items():
        if key not in expected or not values:
            continue
        actual = round(float(median(values)), 1)
        planned = expected[key]
        report[key] = {
            "planned_deg": planned,
            "median_deg": actual,
            "reversed": abs(planned) >= 5 and abs(actual) >= 5 and actual * planned < 0,
        }
    if body and "body_studs" in expected:
        report["body"] = {"planned_whd": expected["body_studs"], "measured_whd": body}
    return report
