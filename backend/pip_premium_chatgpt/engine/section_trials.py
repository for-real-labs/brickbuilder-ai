"""Optional two-pass miniature construction studies for the Premium workshop."""

import json
import re

from . import physical, provider, render, targets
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

BRIEF = """
Design THREE independent miniature construction tests for three distinct characteristic
sections in the photo. Invent a different structural technique for each. Each must stand
alone on the table. You may add a small temporary test footing. Include at least one
anchorPart and growPart pair per test. Use 3-12 pieces. Return exactly three separate
fenced lua blocks, each beginning with section("feature name") then executable calls.
Use only section, piece, plate, tile, brick, anchorPart and growPart. No prose.
"""


def check_build(code):
    commands = interpret(code)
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


def study(design):
    # Share the core coordinates, palette and piece definitions. Exclude the
    # full-model output instruction and the advanced assembly commands.
    commands = design.sys.partition("\n")[2].partition("\nface(")[0]
    system = BRIEF + commands + TOOLS
    inputs = targets.original(design) + [provider.say(json.dumps(design.target))]
    feedback, accepted, records = [], [], []
    for phase in ("miniatures", "miniatures-refined"):
        try:
            answer, _ = design.call(
                phase,
                inputs + feedback,
                maximum=10000,
                model="sonnet",
                system=system,
                effort="low",
                limit=design.o.cap * 0.55,
            )
        except (provider.BudgetError, provider.ProviderError, ValueError) as exc:
            records.append({"phase": phase, "error": type(exc).__name__})
            break
        for index, code in enumerate(
            re.findall(r"```lua\s*(.*?)```", answer, re.DOTALL)[:3]
        ):
            record = {"phase": phase, "code": code}
            records.append(record)
            try:
                pieces = check_build(code)
            except (ValueError, FileNotFoundError) as exc:
                record["failure"] = str(exc)[:240]
                feedback.append(provider.say(code + "\nRejected: " + record["failure"]))
                continue
            record["parts"] = [p.part for p in pieces]
            path = design.path / f"{phase}-{index}.png"
            render.render(pieces, size=384).save(path)
            blocks = [
                provider.say(phase + " passed digital assembly:\n" + code),
                provider.image_block(path, 384),
            ]
            feedback.extend(blocks)
            accepted.extend(blocks)
        feedback.append(
            provider.say(
                "Refine each section individually. Fix rejected tests. Make each much more creative "
                "using more complex parts, geometry, mounting configurations and connections. "
                "No basic parts unless essential. Return three complete miniature tests again."
            )
        )
    write_json(design.path / "miniatures.json", records)
    if not accepted:
        return []
    return [
        provider.say(
            "Use the best passing techniques below as actual structure. "
            "Adapt their coordinates and remove temporary test stands. "
            "Only the isolated tests passed. Recheck the complete assembly."
        )
    ] + accepted
