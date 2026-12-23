"""Compact visual construction references for Premium's existing builder turn."""
import ast
from collections import Counter
from pathlib import Path

from .edit_review import EditDelta, placements
from .kit import Kit, to_ldraw
from .render import RenderError
from .software_render import SoftwareRenderer


def inspect_model(session, library, model: Path, label: str, index: int):
    rows = placements(model)
    if not rows:
        raise ValueError("Empty construction reference")
    bounds = EditDelta(Counter(), rows).bounds()
    renderer = SoftwareRenderer(library, size=(640, 480), large_models=True)
    views = renderer.render(model, session.path("references"), ["front-right", "back-left"],
                            bounds, prefix=f"study-{index}")
    popular = Counter()
    for (part, _, _), count in rows.items():
        popular[part.removesuffix(".dat")] += count
    shapes = ", ".join(f"{part} ×{count}" for part, count in popular.most_common(12))
    # Sample a neighborhood at the outer contour, preserving actual joint rotations.
    anchor = max(rows, key=lambda row: row[1][0])[1][:3]
    near = sorted(rows, key=lambda row: sum((a-b)**2 for a, b in zip(row[1], anchor)))
    sample = []
    for part, transform, _ in near[:12]:
        delta = [a-b for a, b in zip(transform, anchor)]
        sample.append(part + " " + " ".join(f"{v:.3g}" for v in [*delta, *transform[3:]]))
    text = (f"Construction study only: {label}, {rows.total()} placements. Common shapes: {shapes}. "
            "Opposite views and a local cluster at the right edge (part, relative LDraw xyz, rotation). "
            "Adapt useful techniques to the brief.\n" + "\n".join(sample))
    return [{"type": "text", "text": text}, *(session.image_block(view.path) for view in views)]


def example_geometry(bench, script):
    """Read literal archive placements as data. Reject other Python without running it."""
    kit = Kit(bench.library, bench.shapes, bench.palette, bench.finder)
    actions = {"place": kit.place, "place_ldu": kit.place_ldu}
    for statement in ast.parse(script).body:
        if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
            raise ValueError("Expected a placement")
        call = statement.value
        if not isinstance(call.func, ast.Name) or call.func.id not in actions:
            raise ValueError("Unsupported reference command")
        args = [ast.literal_eval(node) for node in call.args]
        kwargs = {item.arg: ast.literal_eval(item.value) for item in call.keywords}
        actions[call.func.id](*args, **kwargs)
    return to_ldraw(kit.build)


def studies(session, bench, examples):
    """Show complementary angles from up to three examples without extending the paid loop."""
    blocks = []
    for index, example in enumerate(examples[:3]):
        entry = example.entry
        try:
            model = session.unique_file("references", "example", ".ldr")
            model.write_text(example_geometry(bench, example.script), encoding="utf-8")
            blocks.extend(inspect_model(session, bench.library, model, f"[{entry.id}] {entry.title[:160]}", index))
        except (OSError, SyntaxError, TypeError, ValueError, RenderError):
            # An older example can reference shapes absent from this installation.
            blocks.append({"type": "text", "text": f"[{entry.id}] {entry.title[:160]}\n{example.script[:1200]}"})
    return blocks
