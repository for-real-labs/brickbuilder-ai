"""Local design tools. Operator-supplied references stay separate from deliverables."""

import base64
import json
import re
import shlex
import subprocess
from collections import Counter
from dataclasses import dataclass
from inspect import signature
from io import BytesIO
from pathlib import Path

from pip_agent.seats import FRAMES

from .construction import Construction
from .geometry import expand, inspect_model, sections
from .references import matches
from .render import render
from .workspace import Workspace


def tool(method):
    schema = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
    for name, parameter in signature(method).parameters.items():
        if name == "self":
            continue
        field = {"type": {str: "string", int: "integer", float: "number", bool: "boolean"}[parameter.annotation]}
        if parameter.default is parameter.empty:
            schema["required"].append(name)
        else:
            field["default"] = parameter.default
        schema["properties"][name] = field
    method.schema = {"name": method.__name__, "description": method.__doc__, "input_schema": schema}
    return method


def encode_image(image):
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=90)
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.b64encode(buffer.getvalue()).decode(),
        },
    }


@dataclass(frozen=True)
class Review:
    text: str
    report: dict
    instructions: tuple[str, str] | None


class Studio:
    def __init__(self, lib, references, descriptions, shelf=None, *, validate_parts=None):
        self.validate_parts = validate_parts
        self.shelf = shelf
        self.lib = lib
        self.descriptions = descriptions
        self.ws = Workspace(
            {
                **references,
                "refs/inserts.json": json.dumps(FRAMES),
                "refs/parts.json": json.dumps(lib.titles),
                "refs/colors.json": json.dumps({k: v[0] for k, v in lib.colors.items()}),
            }
        )
        self.ws.write("kit.py", Path(__file__).with_name("kit.py").read_text())
        self.views = {}
        self.view_number = 0
        self.published = None
        self.instructions = None
        self.construction = Construction(lib.root)
        self._checked = None
        self.actions = {
            f.schema["name"]: getattr(self, f.__name__) for f in vars(Studio).values() if hasattr(f, "schema")
        }

    def execute(self, call):
        try:
            result = self.actions[call.name](**call.input)
            if isinstance(result, list):
                content = result
            else:
                content = [{"type": "text", "text": str(result)[:5000] or "(empty)"}]
            error = False
        except (ValueError, LookupError, TypeError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            content = [{"type": "text", "text": f"{type(exc).__name__}: {exc}"[:2500]}]
            error = True
        return {"type": "tool_result", "tool_use_id": call.id, "content": content, "is_error": error}

    @tool
    def building_memory(self):
        """Look up LDraw construction conventions and anchoring techniques."""
        return (
            "20 LDU per stud, plate 8, brick 24. Top surface center is the usual origin, "
            "stud protrusion 4 up (-Y). For a face pointing toward -Z use rx(90). "
            "5 plates span two studs sideways. Stagger seams. Anchor tilted modules around "
            "a pivot with clips, bars, hinges or ball joints. Check rear support and balance."
        )

    @tool
    def find_refs(self, query: str = ""):
        """Search available sets by keywords. Use extract_ref on a returned path to load it into Python."""
        available = dict(self.descriptions)
        if self.shelf:
            available.update(self.shelf.descriptions)
        return dict(matches(query, available, 25))

    def load_reference(self, path):
        if self.shelf and path in self.shelf.paths and path not in self.ws.references:
            if len(self.ws.references) >= 35:
                raise ValueError("Reference workspace full")
            text = self.shelf.load(path)
            if sum(len(v.encode()) for v in self.ws.references.values()) + len(text.encode()) > 16_000_000:
                raise ValueError("Reference workspace full")
            self.ws.references[path] = text
        return self.ws.read(path)

    @tool
    def extract_ref(self, path: str, section: str = ""):
        """Load a complete reference into the workspace and inspect parts, sections and spans in LDU."""
        groups = sections(self.load_reference(path))
        parts = expand(groups, section or None)
        return {
            "count": len(parts),
            "sections": list(groups)[:40],
            "common": Counter(p.name for p in parts).most_common(25),
            "ranges": [(float(min(axis)), float(max(axis))) for axis in zip(*(p.xyz for p in parts))],
        }

    @tool
    def find_blueprint(self, query: str):
        """Search for named assemblies inside reference MPDs."""
        blueprints = dict(self.shelf.assemblies) if self.shelf else {}
        for path, description in self.descriptions.items():
            for name, lines in sections(self.ws.read(path)).items():
                blueprints[f"{path}#{name}"] = f"{len(lines)} entries. {description}"
        return dict(matches(query, blueprints, 20))

    @tool
    def use_blueprint(self, blueprint: str, path: str):
        """Copy a path#section blueprint as flat editable LDraw to path."""
        source, name = blueprint.split("#", 1)
        parts = expand(sections(self.load_reference(source)), name.lower())
        lines = [
            f"1 {p.color} " + " ".join(map(str, (*p.xyz, *p.rotation.flat))) + " " + p.name for p in parts
        ]
        return self.ws.write(path, "\n".join(lines))

    @tool
    def find_parts(self, ids: str, mounts: bool = False):
        """Part IDs separated by spaces. mounts=true adds stud positions/directions and connector axes in local LDU."""
        out = {}
        for id_ in re.split(r"[ ,\n]+", ids.lower().strip())[:45]:
            name = id_.removesuffix(".dat") + ".dat"
            out[id_] = (
                [self.lib.titles[name], self.lib.bounds(name).round(2).tolist()]
                if name in self.lib.titles
                else "unknown"
            )
            if mounts and name in self.lib.titles:
                bench = self.construction.bench
                part = name.removesuffix(".dat")
                shape = bench.shapes.get(part)
                out[id_].append({
                    "body": [shape.lo, shape.hi],
                    "stud_xyz_direction": shape.studs[:16],
                    "stud_count": len(shape.studs),
                    "ports": bench.connectors.seat_description(part),
                    "insert_offsets": FRAMES.get(part, {}),
                })
        return out

    @tool
    def search_parts_semantic(self, query: str, limit: int = 12):
        """Find parts by descriptive terms. Ranked word matches in the full LDraw catalog."""
        words = re.findall(r"[a-z0-9]+", query.lower())
        synonyms = {
            "cog": "gear",
            "cogs": "gear",
            "smooth": "tile",
            "bevel": "slope",
            "teeth": "tooth",
            "curved": "curve",
            "disc": "round",
            "grille": "grill",
            "feather": "wing",
            "claw": "tooth",
            "talon": "claw",
            "pivot": "hinge",
        }
        words.extend(synonyms[w] for w in words.copy() if w in synonyms)
        return dict(matches(" ".join(words), self.lib.titles, limit))

    @tool
    def list_files(self):
        """List current files and sizes."""
        return {k: len(v) for k, v in (self.ws.references | self.ws.files).items()}

    @tool
    def read_file(self, path: str, start: int = 1, lines: int = 60):
        """Read a range of text lines starting at 1."""
        return "\n".join(self.ws.read(path).splitlines()[start - 1 : start - 1 + lines])

    @tool
    def write_file(self, path: str, text: str):
        """Write a complete file in the workspace."""
        return self.ws.write(path, text)

    @tool
    def edit_file(self, path: str, old: str, new: str):
        """Replace one unique exact substring."""
        text = self.ws.read(path)
        if not old or text.count(old) != 1:
            raise ValueError("Expected one match")
        return self.ws.write(path, text.replace(old, new, 1))

    @tool
    def run_python(self, code: str = "", path: str = ""):
        """Execute Python code or a .py path. Standard library only. Files persist, variables don't."""
        if path:
            code = self.ws.read(path)
        return self.ws.run(code)

    @tool
    def run_shell(self, command: str):
        """Workspace-only commands: ls, cat FILE, wc FILE, grep TEXT FILE, head/tail FILE, python FILE."""
        cmd, *args = shlex.split(command)
        if cmd == "ls":
            return self.list_files()
        if cmd in ("python", "python3"):
            return self.run_python(path=args[0])
        text = self.ws.read(args[-1])
        lines = text.splitlines()
        if cmd == "grep":
            return "\n".join(line for line in lines if args[0] in line)
        return {
            "wc": (len(lines), len(text)),
            "cat": text,
            "head": "\n".join(lines[:10]),
            "tail": "\n".join(lines[-10:]),
        }[cmd]

    def preview(self, parts, yaw, pitch, showcase=False):
        known = [p for p in parts if p.name in self.lib.titles]
        image = render(self.lib, known, yaw, pitch, 1000 if showcase else 840, showcase)
        self.view_number += 1
        if len(self.views) >= 16:
            self.views.pop(next(iter(self.views)))
        key = f"view-{self.view_number}.jpg"
        self.views[key] = image
        return [
            {"type": "text", "text": f"{key} | {len(known)} shown, {len(parts) - len(known)} missing"},
            encode_image(image),
        ]

    @tool
    def render_model(self, path: str = "model.mpd", yaw: float = 0, pitch: float = 9, section: str = ""):
        """See an MPD or one section immediately. Degrees. Front from -Z, yaw 90 from +X."""
        return self.preview(expand(sections(self.load_reference(path)), section or None), yaw, pitch)

    @tool
    def view_image(self, path: str):
        """Retrieve a prior view-N.jpg."""
        return [encode_image(self.views[path])]

    @tool
    def test_assemblies(self, names: str, path: str = "model.mpd"):
        """Test comma-separated MPD sections as independent joint or module trials. Max 24 trials, 500 parts total."""
        groups = sections(self.ws.read(path))
        requested = [name.strip().lower() for name in names.split(",")]
        if len(requested) > 24 or any(name not in groups for name in requested):
            raise ValueError("Specify up to 24 existing sections.")
        results = {}
        count = 0
        for name in requested:
            parts = expand(groups, name)
            count += len(parts)
            if count > 500:
                raise ValueError("Keep the combined trials within 500 parts.")
            if any(part.name not in self.lib.titles for part in parts):
                results[name] = "Unknown part. Check IDs with find_parts."
                continue
            # Resolve inherited colors for isolated geometry trials only.
            for part in parts:
                if part.color == 16:
                    part.color = 4
            try:
                _, _, steps = self.construction.plan(parts)
                results[name] = {"steps": steps}
            except ValueError as exc:
                results[name] = str(exc)[:160]
        return results

    @tool
    def check_model(self, path: str = "model.mpd"):
        """Check physical connections and building order. Fix constraint_error before publishing."""
        return self._review(self.ws.read(path)).report

    def _review(self, text):
        if self._checked and self._checked.text == text:
            return self._checked
        self._checked = None
        self.ws.references.pop("refs/construction.json", None)
        parts = expand(sections(text))
        report = inspect_model(self.lib, parts)
        instructions = None
        diagnostics = {}
        if not report["unknown"] and not report["non_rigid"]:
            try:
                if self.validate_parts:
                    self.validate_parts(parts)
                if report["duplicate_placements"]:
                    raise ValueError("Remove duplicate placements: " + ", ".join(report["duplicate_examples"]))
                script, ldraw, steps = self.construction.plan(parts, diagnostics=diagnostics)
                instructions = script, ldraw
                report = {"verified_steps": steps, **report}
            except ValueError as exc:
                message = str(exc)
                if diagnostics:
                    data = json.dumps(diagnostics, separators=(",", ":"))
                    if len(data) <= 3_000_000:
                        self.ws.references["refs/construction.json"] = data
                        message = "See refs/construction.json for indexed repairs. " + message
                report = {"constraint_error": message[:2000], **report}
        self._checked = Review(text, report, instructions)
        return self._checked

    @tool
    def render_showcase(self, path: str = "model.mpd", yaw: float = 18, pitch: float = 11):
        """Render a shaded presentation view."""
        return self.preview(expand(sections(self.ws.read(path))), yaw, pitch, True)

    @tool
    def render_steps(self, count: int, path: str = "model.mpd"):
        """Preview the first count pieces in verified order, or file order for an unchecked draft."""
        text = self.ws.read(path)
        if self._checked and self._checked.text == text and self._checked.instructions:
            text = self._checked.instructions[1]
        return self.preview(expand(sections(text))[:count], 25, 18)

    @tool
    def publish_model(self, path: str = "model.mpd", notes: str = ""):
        """Finalize a complete local MPD and end the session. State any limitations in notes."""
        text = self.ws.read(path)
        review = self._review(text)
        report = review.report
        if report.get("constraint_error"):
            raise ValueError(report["constraint_error"])
        if review.instructions is None:
            raise ValueError(str(report))
        self.instructions = review.instructions
        self.published = (text, notes)
        return report
