"""Request-specific suggestions for Pip's worked construction recipes."""

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from ..examples.retrieval import JEV_USD_PER_MILLION_INPUT_TOKENS, JevUnavailable, jev_scores

RECIPE_GUIDANCE = ("Before placing parts, check the suggested recipes. If one addresses the construction "
                   "problem, use it to test one complete connection before repeating it.")
PINNED_HANGER = "pinned hanger recipe"
MIN_RELEVANCE = 0.35  # System One relevance score, calibrated on bridge repair and unrelated edits.

_BRIDGE = re.compile(r"\b(?:bridges?|viaducts?|suspension cables?)\b", re.I)
_MEMBER = re.compile(r"\b(?:cabl(?:es?|ing)|hangers?|suspenders?|rods?|wires?|verticals?)\b", re.I)
_FIT = re.compile(r"\b(?:loos\w*|dangl\w*|float\w*|reach\w*|meet\w*|touch\w*|(?:too|fall|stop) short|stick\w*|attach\w*|"
                  r"(?:dis)?connect\w*|fasten\w*|pin(?:s|ned|ning)?|anchor\w*|gap\w*|fit\w*|"
                  r"rebuild\w*|replac\w*|redesign\w*|fix(?:ing)?|repair\w*|different construction)\b", re.I)
_PAINT_CLAUSE = re.compile(r"\b(?:paint|repaint|recolou?r)\b.*?(?=\band\b|\bthen\b|[.;!?]|$)", re.I)
_NEW_BRIDGE = re.compile(r"\b(?:build|create|design|model of)\b.*\bsuspension bridge\b", re.I)


def _hanger_matches(request: str, source: str) -> bool:
    """Use the current request for intent and the LDraw title or module labels for subject."""
    labels = (line for line in source.splitlines() if line.startswith("0 "))
    if not (_BRIDGE.search(request) or any(_BRIDGE.search(line) for line in labels)):
        return False
    if not _MEMBER.search(request) and not re.search(r"\bsuspension bridge\b", request, re.I):
        return False
    if not _FIT.search(_PAINT_CLAUSE.sub("", request)):
        new_bridge = not source and (_NEW_BRIDGE.search(request)
                                     or request.strip(" .!").lower() in {"suspension bridge", "a suspension bridge"})
        if not new_bridge:
            return False
    return True


@dataclass(frozen=True)
class Recipe:
    filename: str
    description: str
    local_match: Callable[[str, str], bool] | None = None


# The descriptions are scored together so a request can use several recipes.
# Only reviewed catalog files can enter a builder prompt.
CATALOG = {
    PINNED_HANGER: Recipe(
        "pinned_hanger.py",
        "Build or repair the vertical supports joining a suspension bridge's sloping main cable "
        "to the roadway. Find real axle lengths and connectors that seat at both ends.",
        _hanger_matches,
    ),
}


@lru_cache(maxsize=None)
def recipe_code(name: str) -> str:
    return (Path(__file__).parent / CATALOG[name].filename).read_text(encoding="utf-8")


def recipe_search(request: str, source: str, api_key: str | None, *,
                  remaining: Decimal = Decimal("Infinity")) -> tuple[list[str], str, int]:
    request = request.strip()
    if not request or not CATALOG:
        return [], "none", 0
    key = os.getenv("TYPESAFE_API_KEY", "") if api_key is None else api_key
    if key:
        # Give the ranker model context without sending the customer's build script or full LDraw.
        lines = source.splitlines()
        labels = dict.fromkeys(line[5:][:100] for line in lines if line.startswith("0 // "))
        title = lines[0][2:122] if lines and lines[0].startswith("0 ") else ""
        query = f"Current request: {request[:2000]}\nExisting model: {title}\nSections: {', '.join(labels)[:600]}"
        questions = {str(i): {"type": "noul", "instructions": [
            "Would using the following construction recipe directly help carry out the current request? "
            "Match the requested work. A shared subject alone is insufficient. A cosmetic edit does not "
            "need a construction recipe.", recipe.description,
        ]} for i, recipe in enumerate(CATALOG.values())}
        # Reserve conservatively using serialized bytes and space for the service's prompt wrapper.
        reserve_tokens = len(query.encode()) + len(json.dumps(questions).encode()) + 1024 * len(questions)
        if remaining >= reserve_tokens * JEV_USD_PER_MILLION_INPUT_TOKENS / 1_000_000:
            try:
                scores, tokens = jev_scores(query, questions, key, timeout=5)
                ranked = sorted(zip(CATALOG, scores), key=lambda pair: pair[1], reverse=True)
                return [name for name, score in ranked if score >= MIN_RELEVANCE], "jev", tokens
            except JevUnavailable:
                pass
    return [name for name, recipe in CATALOG.items()
            if recipe.local_match and recipe.local_match(request, source)], "local", 0
