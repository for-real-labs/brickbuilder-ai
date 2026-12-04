"""Request-specific suggestions for Pip's worked construction recipes."""

import re

RECIPE_GUIDANCE = ("Before placing parts, check the suggested recipes. If one addresses the construction "
                   "problem, use it to test one complete connection before repeating it.")
PINNED_HANGER = "pinned hanger recipe"

_BRIDGE = re.compile(r"\b(?:bridges?|viaducts?|suspension cables?)\b", re.I)
_MEMBER = re.compile(r"\b(?:cabl(?:es?|ing)|hangers?|suspenders?|rods?|wires?|verticals?)\b", re.I)
_FIT = re.compile(r"\b(?:loos\w*|dangl\w*|float\w*|reach\w*|meet\w*|touch\w*|(?:too|fall|stop) short|stick\w*|attach\w*|"
                  r"(?:dis)?connect\w*|fasten\w*|pin(?:s|ned|ning)?|anchor\w*|gap\w*|fit\w*|"
                  r"rebuild\w*|replac\w*|redesign\w*|fix(?:ing)?|repair\w*|different construction)\b", re.I)
_PAINT_CLAUSE = re.compile(r"\b(?:paint|repaint|recolou?r)\b.*?(?=\band\b|\bthen\b|[.;!?]|$)", re.I)
_NEW_BRIDGE = re.compile(r"\b(?:build|create|design|model of)\b.*\bsuspension bridge\b", re.I)


def suggested_recipe(request: str, source: str = "") -> str:
    """Use the current request for intent and the LDraw title or module labels for subject."""
    labels = (line for line in source.splitlines() if line.startswith("0 "))
    if not (_BRIDGE.search(request) or any(_BRIDGE.search(line) for line in labels)):
        return ""
    if not _MEMBER.search(request) and not re.search(r"\bsuspension bridge\b", request, re.I):
        return ""
    if not _FIT.search(_PAINT_CLAUSE.sub("", request)):
        new_bridge = not source and (_NEW_BRIDGE.search(request)
                                     or request.strip(" .!").lower() in {"suspension bridge", "a suspension bridge"})
        if not new_bridge:
            return ""
    return ("Suggested recipe — fit a rigid hanger between a main cable and a deck stud. "
            f"Retrieve with look_up(search='{PINNED_HANGER}').")
