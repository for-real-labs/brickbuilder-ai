"""Request-specific suggestions for Pip's worked construction recipes."""

import ast
import json
import os
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from ._targets import ConnectionTarget, measured_target
from ..examples.retrieval import JEV_USD_PER_MILLION_INPUT_TOKENS, JevUnavailable, jev_scores

RECIPE_GUIDANCE = ("Before placing parts, check the suggested recipes. If one addresses the construction "
                   "problem, use it to test one complete connection before repeating it.")
PINNED_HANGER = "pinned hanger recipe"
DIORAMA_ATTACHMENTS = "attached diorama details recipe"
DIORAMA_FIGURES = "sculpted diorama figures recipe"
_DIORAMA = re.compile(r"\b(?:dioramas?|sculptures?|figures?|figurines?|characters?|hair|pauldrons?|feathers?)\b", re.I)
_DIORAMA_SEATING = re.compile(r"\b(?:float\w*|unattached|disconnect\w*|loose|seat\w*|attach\w*)\b", re.I)
_DIORAMA_DESIGN = re.compile(r"\b(?:build|create|design|detailed|more detail|add detail|refin\w*|simplif\w*|likeness|reference)\b|"
                             r"упрощ[а-яё]*|детал[а-яё]*", re.I)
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
    description: str
    code: str
    target: ConnectionTarget | None = None
    interface: str = ""


def discover_recipes(directory: Path) -> dict[str, Recipe]:
    """Read public recipe scripts as text. The module docstring describes when each one applies."""
    catalog = {}
    for path in sorted(directory.glob("*.py")):
        if path.name.startswith(("_", ".")) or not path.is_file():
            continue
        code = path.read_text(encoding="utf-8")
        tree = ast.parse(code, filename=str(path))
        description = ast.get_docstring(tree)
        if not description or not description.strip():
            raise ValueError(f"{path.name} needs a module docstring describing when to use this recipe")
        name = " ".join(path.stem.lower().replace("_", " ").split()) + " recipe"
        if name in catalog:
            raise ValueError(f"{path.name} has a duplicate recipe name: {name}")
        target = ConnectionTarget.load(path.with_suffix(".target.json"))
        # A definitions-only recipe can be embedded in a saved script without placing any parts.
        functions = tree.body[1:]
        interface = ""
        if functions and all(isinstance(node, ast.FunctionDef) and ast.get_docstring(node) for node in functions):
            interface = "\n".join(f"{node.name}({ast.unparse(node.args)}): {ast.get_docstring(node)}"
                                  for node in functions)
        catalog[name] = Recipe(" ".join(description.split()), code, target, interface)
    return catalog


CATALOG = discover_recipes(Path(__file__).parent)


def recipe_code(name: str) -> str:
    return CATALOG[name].code


def script_with_recipes(script: str, names: list[str], *, fold: bool = False) -> str:
    """Expand a leading recipe directive before saving, or abbreviate that exact source for the model."""
    for name in names:
        recipe = CATALOG.get(name)
        if recipe and recipe.interface:
            directive = f"# include: {name}\n"
            embedded = recipe.code.rstrip() + "\n\n"
            source, replacement = (embedded, directive) if fold else (directive, embedded)
            if script.startswith(source):
                return replacement + script[len(source):]
    return script


def edit_target(names, request, source, checker):
    rules = [rule for name in names if (rule := CATALOG[name].target) and rule.matches_request(request)]
    return measured_target(rules, source, checker) if rules and source else None


def recipe_search(request: str, source: str, api_key: str | None, *,
                  remaining: Decimal = Decimal("Infinity"), model_name: str = "") -> tuple[list[str], str, int]:
    request = request.strip()
    if not request or not CATALOG:
        return [], "none", 0
    model_name = " ".join(model_name.split())[:120]
    lines = source.splitlines()
    labels = dict.fromkeys(line[5:].strip() for line in lines if line.startswith("0 // "))
    # Explicit catalogue aliases and matching section names also work when the ranker misses a recipe.
    declared = [name for name, recipe in CATALOG.items() if recipe.target
                and recipe.target.matches_request(request) and recipe.target.sections(labels)]
    if (not source and "waterline bow recipe" in CATALOG
            and re.search(r"\b(?:icebreakers?|waterline (?:display )?models?)\b", request, re.I)):
        declared.append("waterline bow recipe")
    intent = _PAINT_CLAUSE.sub("", request)
    if _DIORAMA.search(" ".join((request, model_name, *labels))):
        if _DIORAMA_SEATING.search(intent) and DIORAMA_ATTACHMENTS in CATALOG:
            declared.append(DIORAMA_ATTACHMENTS)
        if _DIORAMA_DESIGN.search(intent) and DIORAMA_FIGURES in CATALOG:
            declared.append(DIORAMA_FIGURES)
    key = os.getenv("TYPESAFE_API_KEY", "") if api_key is None else api_key
    if key:
        # Give the ranker model context without sending the customer's build script or full LDraw.
        title = lines[0][2:122] if lines and lines[0].startswith("0 ") else ""
        model_title = " / ".join(dict.fromkeys(t for t in (model_name, title) if t))
        query = f"Current request: {request[:2000]}\nExisting model: {model_title}\nSections: {', '.join(label[:100] for label in labels)[:600]}"
        questions = {str(i): {"type": "noul", "instructions": [
            "Is this construction recipe a useful option for the component the user is asking to change or build, "
            "on this kind of model? For validation, use the actual checker findings in the request. "
            "Both the kind of model and the requested component must fit. Improving its "
            "shape or construction can match even if the user has not specified how. For a different component "
            "or a color-only edit, answer no.", recipe.description,
        ]} for i, recipe in enumerate(CATALOG.values())}
        # Reserve conservatively using serialized bytes and space for the service's prompt wrapper.
        reserve_tokens = len(query.encode()) + len(json.dumps(questions).encode()) + 1024 * len(questions)
        if remaining >= reserve_tokens * JEV_USD_PER_MILLION_INPUT_TOKENS / 1_000_000:
            try:
                scores, tokens = jev_scores(query, questions, key, timeout=5)
                ranked = sorted(zip(CATALOG, scores), key=lambda pair: pair[1], reverse=True)
                matches = [name for name, score in ranked if score >= MIN_RELEVANCE or name in declared]
                return matches, "jev", tokens
            except JevUnavailable:
                pass
    # The bridge matcher recognizes indirect requests; other recipes can always be requested by name.
    words = " ".join(re.findall(r"\w+", request.lower()))
    matches = [name for name in CATALOG if f" {name} " in f" {words} "]
    subject = f"0 {model_name}\n{source}" if model_name else source
    if PINNED_HANGER in CATALOG and PINNED_HANGER not in matches and _hanger_matches(request, subject):
        matches.append(PINNED_HANGER)
    matches.extend(name for name in declared if name not in matches)
    return matches, "local", 0
