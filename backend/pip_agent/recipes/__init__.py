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
CABLE_SPLICE = "cable splice recipe"
PINNED_PYLON = "pinned pylon recipe"
PINNED_HANGER = "pinned hanger recipe"
DIORAMA_ATTACHMENTS = "attached diorama details recipe"
DIORAMA_FIGURES = "sculpted diorama figures recipe"
_DIORAMA = re.compile(r"\b(?:dioramas?|sculptures?|figures?|figurines?|characters?|hair|pauldrons?|feathers?)\b", re.I)
_DIORAMA_SEATING = re.compile(r"\b(?:float\w*|unattached|disconnect\w*|loose|seat\w*|attach\w*)\b", re.I)
_DIORAMA_DESIGN = re.compile(r"\b(?:build|create|design|detailed|more detail|add detail|refin\w*|simplif\w*|likeness|reference)\b|"
                             r"упрощ[а-яё]*|детал[а-яё]*", re.I)
MAX_SUGGESTED = 3  # semantic suggestions, in addition to required named or measured matches
MIN_RELEVANCE = 0.35  # System One relevance score, calibrated on bridge repair and unrelated edits.

_BRIDGE = re.compile(r"\b(?:bridges?|viaducts?|suspension cables?)\b", re.I)
_CABLE = re.compile(r"\bcabl(?:es?|ing)\b", re.I)
_CABLE_ALIGNMENT = re.compile(r"\b(?:straight\w*|continuit\w*|continuous|collinear|overlap\w*)\b", re.I)
_MEMBER = re.compile(r"\b(?:cabl(?:es?|ing)|hangers?|suspenders?|rods?|wires?|verticals?)\b", re.I)
_FIT = re.compile(r"\b(?:loos\w*|dangl\w*|float\w*|reach\w*|meet\w*|touch\w*|(?:too|fall|stop) short|stick\w*|attach\w*|"
                  r"(?:dis)?connect\w*|fasten\w*|pin(?:s|ned|ning)?|anchor\w*|gap\w*|fit\w*|"
                  r"rebuild\w*|replac\w*|redesign\w*|fix(?:ing)?|repair\w*|different construction)\b", re.I)
_PAINT_CLAUSE = re.compile(r"\b(?:paint|repaint|recolou?r)\b.*?(?=\band\b|\bthen\b|[.;!?]|$)", re.I)
_NEW_BRIDGE = re.compile(r"\b(?:build|create|design|model of)\b.*\bsuspension bridge\b", re.I)


def _pylon_request(request: str) -> bool:
    return bool(re.search(r"\b(?:pylon|eckpylon)\b", request, re.I)
                and re.search(r"\b(?:mast|pier|facade)\b", request, re.I)
                and re.search(r"\b(?:stays?|braces?|pins?|hinges?)\b", request, re.I))


def pylon_rebuild(request: str, source: str) -> str | None:
    """Offer a complete replacement only for an explicitly requested standalone truss rebuild."""
    words = _subject_words(request)
    if (not _pylon_request(request) or "rebuild" not in words.split()
            or not re.search(r"\b(?:single|from scratch)\b", words)
            or not re.search(r"\b5\b.*\b12\b.*\b13\b", words)
            or not re.search(r"\b6\b.*\b8\b.*\b10\b", words)):
        return None
    sections = " ".join(line[5:] for line in source.splitlines() if line.startswith("0 // ")).lower()
    if "mast" not in sections or "stay" not in sections or "outrigger" not in sections:
        return None
    return f"# include: {PINNED_PYLON}\n{CATALOG[PINNED_PYLON].starter}"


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
    include: str = ""
    subjects: tuple[str, ...] = ()
    starter: str = ""
    starter_cues: tuple[str, ...] = ()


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
        include = re.match(r"^# include: ([^\n]+)\n", code)
        subjects = re.search(r"^# subjects: (.+)$", code, re.M)
        starter = re.search(r"^# start: (.+)$", code, re.M)
        cues = re.search(r"^# starter cues: (.+)$", code, re.M)
        catalog[name] = Recipe(" ".join(description.split()), code, target, interface,
                               include.group(1) if include else "",
                               tuple(word.strip() for word in subjects.group(1).split(",")) if subjects else (),
                               starter.group(1) if starter else "",
                               tuple(word.strip() for word in cues.group(1).split(",")) if cues else ())
    for name, recipe in catalog.items():
        if recipe.include and (recipe.include not in catalog or not catalog[recipe.include].interface
                               or catalog[recipe.include].include):
            raise ValueError(f"{name} needs a definitions-only recipe named {recipe.include}")
    return catalog


CATALOG = discover_recipes(Path(__file__).parent)
PREMIUM_ONLY = {"suspension span recipe", "hinged plane recipe", "swept wings recipe", "light aircraft recipe"}


def _subject_words(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def matched_starter(names: list[str], query: str) -> str | None:
    """Prebuild a named default only when the brief also identifies its particular variant."""
    words = " " + _subject_words(query) + " "
    matches = [name for name in names if (recipe := CATALOG[name]).subjects and recipe.starter
               and recipe.starter_cues and all(f" {_subject_words(cue)} " in words for cue in recipe.starter_cues)]
    if len(matches) == 1:
        name = matches[0]
        return f"# include: {name}\n{CATALOG[name].starter}"
    return None


def _with_includes(names: list[str]) -> list[str]:
    """Offer the callable interface used by a selected worked example."""
    includes = [CATALOG[name].include for name in names if CATALOG[name].include]
    return list(dict.fromkeys([*names, *includes]))


def recipe_code(name: str) -> str:
    return CATALOG[name].code


def _recipe_blocks(names) -> dict[str, str]:
    blocks = {}
    for name in names:
        recipe = CATALOG.get(name)
        if not recipe or not recipe.interface:
            continue
        source = recipe.code
        if recipe.include:
            # Function bodies resolve their callees when invoked. Put the named interface
            # first so its frozen source is distinguishable from the standalone dependency.
            source = source.split("\n", 1)[1].rstrip() + "\n\n" + CATALOG[recipe.include].code
        blocks[name] = source.rstrip() + "\n\n"
    return blocks


def _recipe_prefix(script: str, prefixes: dict[str, str]) -> tuple[list[str], str]:
    picked = []
    rest = script
    while rest:
        for name, prefix in prefixes.items():
            if rest.startswith(prefix):
                picked.append(name)
                rest = rest[len(prefix):]
                break
        else:
            break
    return picked, rest


def included_recipes(script: str) -> list[str]:
    """Identify frozen recipe code and its bundled dependencies in a saved build script."""
    picked, _ = _recipe_prefix(script, _recipe_blocks(CATALOG))
    dependencies = (CATALOG[name].include for name in picked)
    return list(dict.fromkeys([*picked, *(name for name in dependencies if name)]))


def script_with_recipes(script: str, names: list[str], *, fold: bool = False) -> str:
    """Expand a leading recipe directive before saving, or abbreviate that exact source for the model."""
    blocks = _recipe_blocks(names)
    prefixes = blocks if fold else {name: f"# include: {name}\n" for name in blocks}
    picked, rest = _recipe_prefix(script, prefixes)
    if not picked:
        return script
    contained = {CATALOG[name].include for name in picked}
    return "".join(f"# include: {name}\n" if fold else blocks[name]
                   for name in dict.fromkeys(picked) if name not in contained) + rest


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
    # A named blueprint is for a new model of that particular subject. Component recipes
    # remain eligible across subjects and can be retrieved by semantic similarity.
    words = " " + _subject_words(request) + " "
    candidates = {name: recipe for name, recipe in CATALOG.items() if name not in PREMIUM_ONLY
                  if not recipe.subjects or
                  (not source and any(f" {_subject_words(alias)} " in words for alias in recipe.subjects))}
    declared.extend(name for name, recipe in candidates.items() if recipe.subjects)
    if (not source and "open cockpit recipe" in candidates
            and re.search(r"\b(?:supercars?|roadsters?|sports cars?|convertibles?)\b", request, re.I)
            and re.search(r"\b(?:drivers?|driving|cockpit)\b", request, re.I)):
        declared.append("open cockpit recipe")
    intent = _PAINT_CLAUSE.sub("", request)
    if (re.search(r"\bskulls?\b", intent, re.I)
            and re.search(r"\b(?:add|mount|install|attach|place|put|fit|piece|ornament)\b", intent, re.I)
            and "molded skull recipe" in candidates):
        declared.append("molded skull recipe")
    if PINNED_PYLON in candidates and _pylon_request(intent):
        declared.append(PINNED_PYLON)
    if _DIORAMA.search(" ".join((request, model_name, *labels))):
        if _DIORAMA_SEATING.search(intent) and DIORAMA_ATTACHMENTS in CATALOG:
            declared.append(DIORAMA_ATTACHMENTS)
        if _DIORAMA_DESIGN.search(intent) and DIORAMA_FIGURES in CATALOG:
            declared.append(DIORAMA_FIGURES)
    if (_BRIDGE.search(" ".join((request, model_name, *labels))) and _CABLE.search(intent)
            and _CABLE_ALIGNMENT.search(intent)):
        declared.extend(name for name in (CABLE_SPLICE, PINNED_HANGER) if name in CATALOG and name not in declared)
    key = os.getenv("TYPESAFE_API_KEY", "") if api_key is None else api_key
    if key and candidates:
        # Give the ranker model context without sending the customer's build script or full LDraw.
        title = lines[0][2:122] if lines and lines[0].startswith("0 ") else ""
        model_title = " / ".join(dict.fromkeys(t for t in (model_name, title) if t))
        query = f"Current request: {request[:2000]}\nExisting model: {model_title}\nSections: {', '.join(label[:100] for label in labels)[:600]}"
        if source:
            relevance = ("Is this construction recipe a useful option for the component the user is asking to change or build, "
                         "on this kind of model? For validation, use the actual checker findings in the request. "
                         "Both the kind of model and the requested component must fit. Improving its "
                         "shape or construction can match even if the user has not specified how. For a different component "
                         "or a color-only edit, answer no.")
        else:
            relevance = ("Would a designer use this technique for a visible part of the requested model? "
                         "For a whole model, infer the usual equipment from the subject, even if the user "
                         "names no components. Respect the requested scale and simplicity. For a narrow change "
                         "such as repainting, match only that change.")
        questions = {str(i): {"type": "noul", "instructions": [relevance, recipe.description]}
                     for i, recipe in enumerate(candidates.values())}
        # Reserve conservatively using serialized bytes and space for the service's prompt wrapper.
        reserve_tokens = len(query.encode()) + len(json.dumps(questions).encode()) + 1024 * len(questions)
        if remaining >= reserve_tokens * JEV_USD_PER_MILLION_INPUT_TOKENS / 1_000_000:
            try:
                scores, tokens = jev_scores(query, questions, key, timeout=5)
                ranked = sorted(zip(candidates, scores), key=lambda pair: pair[1], reverse=True)
                suggested = [name for name, score in ranked if score >= MIN_RELEVANCE and name not in declared]
                return _with_includes([*declared, *suggested[:MAX_SUGGESTED]]), "jev", tokens
            except JevUnavailable:
                pass
    # The bridge matcher recognizes indirect requests; other recipes can always be requested by name.
    matches = [name for name in candidates if f" {name} " in words]
    subject = f"0 {model_name}\n{source}" if model_name else source
    if PINNED_HANGER in CATALOG and PINNED_HANGER not in matches and _hanger_matches(request, subject):
        matches.append(PINNED_HANGER)
    matches.extend(name for name in declared if name not in matches)
    return _with_includes(matches), "local", 0
