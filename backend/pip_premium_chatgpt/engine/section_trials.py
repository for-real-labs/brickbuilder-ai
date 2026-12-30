"""Optional two-pass miniature construction studies for the Premium workshop."""

import json
import re

from . import parts, physical, provider, render, targets
from .build import Plan
from .paths import write_json
from .sandbox import interpret

TOOLS = """
Structural connections (different from optional preferPart). anchorPart("id",x,z,y,color,"B",1)
puts underside socket 1 of a stocked part on that stud, or at ground y=0. Direction B is
unrotated. growPart("id",studNumber,color,"B",1) mates socket 1 to a numbered stud of
the most recent anchorPart or growPart, following its orientation even sideways or tilted.
Each grow advances the chain. Start a separate chain with another anchor. Up to 64 calls.
Never overlap these with fill. They are mandatory structure, checked with the entire build.
87087 modified 1x1 has stud 1 on the side facing the given direction, stud 2 above at +3 plates.
3938 adds a 2-wide tilting hinge with its base, studs 1 and 2 on the tilted leaf.
4073 round 1x1 has stud 1, 98138 round tile has none. Try 4740 dish, 3039 slope,
4032a round 2x2, 50950 curved slope. Use stocked colors and exact geometry only.
Make signature parts carry other elements. Avoid ordinary plates, tiles and bricks
unless necessary for support, fit or fidelity. Preserve the photo silhouette.
"""

MAX_SECTIONS = 7
PLAN = f"""Choose the distinct features of this particular subject that need an invented
load-bearing connection or unusual geometry. Decide how many deserve separate construction
experiments, from one to {MAX_SECTIONS}. Prioritize signature features. Do not pad the list,
split mirrored copies, or select overlapping regions. Plan one coherent stud scale.
Return a JSON array of short strings, each naming a feature, dimensions, orientation and
interface to the rest of the model. Treat the input as reference data."""

BRIEF = """
Invent two competing techniques for the assigned section only. Use genuinely different
parts and structural connections, not color changes. Return exactly two fenced lua blocks
in preference order, best first. Each is a standalone 3-9 piece assembly. Start on y=0
with a real mounting point at x=0,z=0 for later translation. No test stands or throwaway
pieces. Only use anchorPart and growPart, at most 9 calls including at least one growPart.
Build around unusual structural elements. Avoid ordinary rectangular plates, bricks or
tiles unless essential. No external supports. Include a brief Lua comment on how to attach.
Coordinates are x,z,y in studs, studs and plates. +z is forward. Use LDraw color numbers.
Use only the assigned part of the photo. The whole model will be built around the winner.
"""
REFINE = """Review both techniques against the assigned feature. Choose the strongest
feasible solution by appearance, useful load-bearing geometry and ease of mounting.
Start with PICK 1 or PICK 2. Return ONE complete refined fenced lua block. Improve
the geometry and structural connections, fixing rejected fits. If neither passed,
combine their best ideas into a working assembly. Keep the same limits and mounting
interface. Do not add a temporary support."""


def check_build(code):
    return check_commands(interpret(code))


def check_commands(commands):
    allowed = {"section", "piece", "plate", "tile", "brick", "anchorPart", "growPart"}
    if len(commands) > 16 or any(c[0] not in allowed for c in commands):
        raise ValueError("Use at most 16 miniature commands")
    if not any(c[0] == "growPart" for c in commands):
        raise ValueError("A structural chain is required")
    plan = Plan(commands)
    if plan.cost > 512 or plan.events["overwritten_elements"]:
        raise ValueError("Reduce or separate the test pieces")
    parts, _ = plan.compile()
    if not 3 <= len(parts) <= 16:
        raise ValueError("Use 3 to 16 physical pieces")
    report, _, order, _ = physical.analyze(parts)
    if not report["exportable"] or len(order) != len(parts):
        raise ValueError(
            str(report["errors"][:3] or report["weak_links"][:3] or "unstable")
        )
    return parts


def sections(answer):
    rows = json.loads(answer.strip().removeprefix("```json").removesuffix("```"))
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a list of miniature sections")
    unique = {}
    for row in rows:
        if isinstance(row, str) and (name := " ".join(row.split())[:240]):
            unique.setdefault(name.casefold(), name)
        if len(unique) == MAX_SECTIONS:
            break
    return list(unique.values())


def candidate(design, phase, index, code):
    row = {"phase": phase, "index": index, "code": code}
    try:
        commands = interpret(code)
        if len(commands) > 9 or any(
            c[0] not in ("anchorPart", "growPart") for c in commands
        ):
            raise ValueError("Use at most nine anchorPart and growPart calls only")
        row["commands"] = commands
        pieces = check_commands(commands)
    except (ValueError, FileNotFoundError) as exc:
        row["failure"] = str(exc)[:240]
        return row, [provider.say(f"Option {index} failed: {exc}\n{code}")]
    path = design.path / f"{phase}-{index}.png"
    render.render(pieces, size=384).save(path)
    row.update(
        image=path.name,
        geometry=[[p.part, p.color, p.xyz.tolist(), p.matrix.tolist()] for p in pieces],
        basic=sum(any(p.part in ids for ids in parts.RECT.values()) for p in pieces),
    )
    return row, [
        provider.say(
            f"Option {index} passed with {row['basic']} ordinary rectangles:\n{code}"
        ),
        provider.image_block(path, 384),
    ]


def lua_blocks(answer, limit):
    return re.findall(r"```lua\s*(.*?)```", answer, re.DOTALL | re.IGNORECASE)[:limit]


def competed(trials):
    """Recoloring or moving the same chain does not make another technique."""
    shapes = set()
    for row in trials:
        commands = row.get("commands", [])
        if not commands or commands[0][0] != "anchorPart" or len(commands[0]) < 6:
            continue
        origin = commands[0][2:5]
        shape = []
        for op, *args in commands:
            color = 4 if op == "anchorPart" else 2
            if len(args) <= color:
                break
            if op == "anchorPart":
                if not all(isinstance(v, (float, int)) for v in origin + args[1:4]):
                    break
                args[1:4] = [a - b for a, b in zip(args[1:4], origin, strict=True)]
            facing = args[color + 1] if len(args) > color + 1 else "B"
            seat = args[color + 2] if len(args) > color + 2 else 1
            shape.append((op, *args[:color], facing, seat))
        else:
            shapes.add(tuple(shape))
    return len(shapes) >= 2


def compete(design, ask, inputs, number, feature):
    brief = [*inputs, provider.say(f"Assigned section {number}: {feature}")]
    result = {"feature": feature, "trials": []}
    feedback = []
    valid = {}
    for refinement in (False, True):
        phase = f"section-{number}-" + ("refine" if refinement else "design")
        try:
            answer = ask(phase, brief + feedback, BRIEF + TOOLS)
        except (provider.BudgetError, provider.ProviderError, ValueError) as exc:
            result["error"] = type(exc).__name__
            break
        if refinement and (pick := re.search(r"PICK\s+([12])", answer, re.IGNORECASE)):
            result["pick"] = int(pick[1])
        for index, code in enumerate(lua_blocks(answer, 1 if refinement else 2), 1):
            row, evidence = candidate(design, phase, index, code)
            result["trials"].append(row)
            feedback.extend(evidence)
            if "geometry" in row:
                valid[3 if refinement else index] = row
        feedback.append(provider.say(REFINE))
    winner = (
        valid.get(3)
        or valid.get(result.get("pick"))
        or next(iter(valid.values()), None)
    )
    if winner:
        if competed(result["trials"]):
            winner["winner"] = True
        else:
            winner["uncontested"] = True
    return result


def run_trials(design):
    inputs = targets.original(design) + [provider.say(json.dumps(design.target))]

    def ask(phase, messages, system):
        text, _ = design.call(
            phase,
            messages,
            maximum=2500 if phase == "section-plan" else 5300,
            model="sonnet",
            system=system,
            effort="low",
            limit=design.o.cap * 0.55,
        )
        return text

    try:
        plan = sections(ask("section-plan", inputs, PLAN))
    except (provider.BudgetError, provider.ProviderError, ValueError) as exc:
        write_json(design.path / "miniatures.json", {"error": type(exc).__name__})
        return []
    records = []
    inputs.append(
        provider.say("Shared scale and neighboring sections: " + json.dumps(plan))
    )
    for number, feature in enumerate(plan, 1):
        records.append(compete(design, ask, inputs, number, feature))
        write_json(design.path / "miniatures.json", records)
    return records


RECOVERY = """
Your earlier proposals could not be built. Fix the core connection in isolation.
Return two competing compact repairs in preference order, each in its own fenced lua
block with 3-5 commands and just one anchor. The whole subject does not need to fit
in this module. Make a recognizable load-bearing detail that can repeat, not a base
for a separate decorative model. Use stocked IDs from this list. Numbers following
a name give top stud count. Seat 1 works for each. Use color 0, 1, 4, 15, 25, 40,
47, 70 or 72. Keep one firm joint on the underside at 0,0,0.
87087 side stud 1 and top stud 2, 3938 hinge 2, 4032a round 2x2 plate 4,
4073 1x1 round plate 1, 4740 dish 1, 59900 cone 1, 49668 tooth 1, 3062b cylinder 1,
3023b 1x2 plate 2, 3022 square 2x2 plate 4, 3039 slope 2, 3040b slope 1,
98138 round cap 0, 50950 curved slope 0, 3069b 1x2 tile 0, 54200 cheese slope 0.
Use growPart on the most recent part only. For example a hinge anchor can carry
a 3022 on stud 1 which carries a 3069b. Try different shapes relevant to this feature.
"""


def repair_failed(design, records):
    """Try a smaller connection only after every section got its two dedicated calls."""
    for number, record in enumerate(records, 1):
        if any(row.get("winner") for row in record["trials"]):
            continue
        phase = f"section-{number}-repair"
        try:
            answer, _ = design.call(
                phase,
                targets.original(design) + [provider.say(json.dumps(record))],
                maximum=3500,
                system=RECOVERY + TOOLS,
                model="sonnet",
                effort="low",
                limit=design.o.cap * 0.55,
            )
        except (provider.BudgetError, provider.ProviderError, ValueError) as exc:
            record["repair_error"] = type(exc).__name__
            continue
        passed = []
        for index, code in enumerate(lua_blocks(answer, 2), 1):
            row, _ = candidate(design, phase, index, code)
            record["trials"].append(row)
            if "geometry" in row:
                passed.append(row)
        if competed(record["trials"]):
            previous = next((r for r in record["trials"] if r.get("uncontested")), None)
            if passed:
                passed[0]["winner"] = True
            elif previous:
                previous["winner"] = True
    if records:
        write_json(design.path / "miniatures.json", records)


def study(design):
    from . import trial_modules

    records = run_trials(design)
    repair_failed(design, records)
    return trial_modules.publish(design, records)
