"""The tools the agent works with: find parts, write the build script, look, publish."""

from __future__ import annotations

import csv
import io
import json
import shutil
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .catalog import PartFinder
from .checks import ModelChecker, Report
from .connectors import ConnectorLibrary
from .detail_seating import draft_script
from .detail_support import support_hints
from .draft_repair import DraftRepair
from .edit_review import placement_counts, placements
from .gravity import check_publication
from .kit import Build, Placement, to_ldraw
from .instruction_replay import InstructionError, replay
from .ldraw import LDrawError, LDrawLibrary, normalize_part_id
from .palette import Palette
from .render import VIEW_AZIMUTH, Renderer, RenderError, contact_sheet, render_published_model
from .repair import BuildRepairer
from .runner import ScriptRunner
from .session import MODEL_FILE, Session
from .shape import PLATE, STUD, PartShape, ShapeLibrary

MAX_VIEWS = 4
PUBLISH_VIEWS = ("front-right", "front-left", "back-left", "back-right")
REJECTED_DIR = "rejected"
REJECTED_README = ("Unverified draft. See verification.json for the failed checks. Connections and building "
                   "instructions are not verified. Review and repair the model before building it or ordering "
                   "parts.\n")


class ToolError(ValueError):
    """A mistake in a tool call; the message tells the agent how to correct it."""


@dataclass
class ToolOutput:
    text: str
    images: list[Path] = field(default_factory=list)
    is_error: bool = False
    finished: bool = False


def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


TOOL_DEFINITIONS = [
    {
        "name": "search_parts",
        "description": "Search the parts you may use by description, e.g. 'slope 33 3 x 2', 'window 1 x 4 x 3', "
                       "'fence', 'plate round 2 x 2'. Results are real part ids with the number of available "
                       "colors. Pass color to list only parts available in that color.",
        "input_schema": _schema({
            "query": {"type": "string"},
            "color": {"type": "string", "description": "LDraw color name or code (optional)"},
            "limit": {"type": "integer", "description": "1-40, default 12"},
        }, ["query"]),
    },
    {
        "name": "inspect_part",
        "description": "Measured facts about one part: footprint and height, a height map showing its shape and "
                       "which way it faces, where its studs are, and the colors it comes in. Use before placing "
                       "any part whose shape or orientation you are not sure of.",
        "input_schema": _schema({"part": {"type": "string"}}, ["part"]),
    },
    {
        "name": "view_parts",
        "description": "Render up to 12 parts side by side so you can compare what they look like.",
        "input_schema": _schema({"parts": {"type": "array", "items": {"type": "string"}}}, ["parts"]),
    },
    {
        "name": "write_script",
        "description": "Replace the whole build script, run it, and get the build report (part count, size, "
                       "overlaps, unattached parts, unavailable parts). The script is the source of the model.",
        "input_schema": _schema({"code": {"type": "string"}}, ["code"]),
    },
    {
        "name": "edit_script",
        "description": "Replace one exact piece of text in the build script, then rebuild and report. Prefer this "
                       "over rewriting the script for a local change. 'old' must match exactly once unless "
                       "replace_all is true.",
        "input_schema": _schema({
            "old": {"type": "string"}, "new": {"type": "string"}, "replace_all": {"type": "boolean"},
        }, ["old", "new"]),
    },
    {
        "name": "read_script",
        "description": "Show the current build script with line numbers.",
        "input_schema": _schema({}, []),
    },
    {
        "name": "render",
        "description": "Render the current build and look at it. Views: " + ", ".join(VIEW_AZIMUTH) + ". Up to 4 "
                       "per call. 'focus' zooms on a region given in grid units. 'elevation' is the camera "
                       "height angle in degrees (default 24).",
        "input_schema": _schema({
            "views": {"type": "array", "items": {"type": "string"}},
            "focus": {"type": "object", "properties": {
                "x0": {"type": "number"}, "x1": {"type": "number"}, "z0": {"type": "number"},
                "z1": {"type": "number"}, "y0": {"type": "number"}, "y1": {"type": "number"}},
                "required": ["x0", "x1", "z0", "z1", "y0", "y1"], "additionalProperties": False},
            "elevation": {"type": "number"},
        }, []),
    },
    {
        "name": "finish",
        "description": "Publish the current build as the finished model. Only works when the build report has no "
                       "errors and you have rendered this exact revision. 'summary' is shown to the customer: "
                       "say what was built and name any honest limitations.",
        "input_schema": _schema({"title": {"type": "string"}, "summary": {"type": "string"}}, ["title", "summary"]),
    },
]


MAX_INSPECTED = 12
MAX_EDITS = 40
_V2_TOOLS = {
    "inspect_part": {
        "name": "inspect_part",
        "description": f"Measured facts about up to {MAX_INSPECTED} parts in one call: footprint and height, a "
                       "height map showing each shape and which way it faces, where its studs are, and the "
                       "colors it comes in. The catalog already gives the size and facing of the parts it "
                       "lists, so use this for other parts, or when you need a height map or stud positions.",
        "input_schema": _schema({"parts": {"type": "array", "items": {"type": "string"}}}, ["parts"]),
    },
    "edit_script": {
        "name": "edit_script",
        "description": "Change the build script with exact text replacements, applied in order, then rebuild "
                       "once and report. Put every fix you can see into one call. Each 'old' must match exactly "
                       "once unless replace_all is true. If any edit fails, nothing is changed.",
        "input_schema": _schema({"edits": {"type": "array", "items": _schema({
            "old": {"type": "string"}, "new": {"type": "string"}, "replace_all": {"type": "boolean"},
        }, ["old", "new"])}}, ["edits"]),
    },
}
# The second version of the thorough method's tools: the same names, but a look-up or an edit
# takes a list, so one turn does what took several. ``TOOL_DEFINITIONS`` stays as the first version.
THOROUGH_V2_TOOLS = [_V2_TOOLS.get(tool["name"], tool) for tool in TOOL_DEFINITIONS]


def apply_edits(script: str, edits) -> str:
    """Apply exact text replacements in order. All of them apply, or the script is left as it was."""
    if not isinstance(edits, list) or not 1 <= len(edits) <= MAX_EDITS:
        raise ToolError(f"'edits' must list 1 to {MAX_EDITS} replacements")
    for number, edit in enumerate(edits, 1):
        old, new = (edit.get("old"), edit.get("new")) if isinstance(edit, dict) else (None, None)
        if not isinstance(old, str) or not old or not isinstance(new, str):
            raise ToolError(f"Edit {number} needs 'old' and 'new' strings. Nothing was changed.")
        count = script.count(old)
        if count == 0:
            raise ToolError(f"Edit {number}: 'old' was not found in the script as it stands after the "
                            "edits before it. Nothing was changed.")
        if count > 1 and edit.get("replace_all") is not True:
            raise ToolError(f"Edit {number}: 'old' matches {count} places; add surrounding text to make "
                            "it unique or set replace_all. Nothing was changed.")
        script = script.replace(old, new)
    return script


def _text(arguments: dict, key: str, *, limit: int = 400_000, required: bool = True) -> str:
    value = arguments.get(key)
    if value is None and not required:
        return ""
    if not isinstance(value, str) or (required and not value.strip()):
        raise ToolError(f"'{key}' must be a non-empty string")
    if len(value) > limit:
        raise ToolError(f"'{key}' is too long")
    return value


class Toolbox:
    def __init__(self, session: Session, library: LDrawLibrary, shapes: ShapeLibrary, palette: Palette,
                 finder: PartFinder, checker: ModelChecker, runner: ScriptRunner, renderer: Renderer,
                 repairer: BuildRepairer | None = None, *, connectors: ConnectorLibrary | None = None):
        self._repairer = repairer  # None leaves every build exactly as its script made it
        self._connectors = connectors
        self._session = session
        self._library = library
        self._shapes = shapes
        self._palette = palette
        self._finder = finder
        self._checker = checker
        self._runner = runner
        self._renderer = renderer
        self._build: Build | None = None
        self._report: Report | None = None
        self._source_guide = None

    def call(self, name: str, arguments: dict) -> ToolOutput:
        handler = getattr(self, f"_tool_{name}", None) if isinstance(name, str) and name.isidentifier() else None
        if handler is None:
            return ToolOutput(f"Unknown tool {name!r}.", is_error=True)
        if not isinstance(arguments, dict):
            return ToolOutput("Tool input must be a JSON object.", is_error=True)
        try:
            return handler(arguments)
        except (ToolError, LDrawError, RenderError) as exc:
            return ToolOutput(str(exc), is_error=True)

    # ----- parts ---------------------------------------------------------

    def _color_names(self) -> dict[int, str]:
        return {color.code: color.name for color in self._library.colors().values()}

    def _color(self, value) -> int:
        names = self._library.colors()
        text = str(value).strip()
        if text.lstrip("-").isdigit():
            code = int(text)
        else:
            key = "".join(ch for ch in text.lower().replace("gray", "grey") if ch.isalnum())
            code = next((c.code for c in names.values()
                         if "".join(ch for ch in c.name.lower().replace("gray", "grey") if ch.isalnum()) == key), None)
        if code is None or code not in names:
            raise ToolError(f"Unknown color {value!r}; use an LDraw color name or code from the color list")
        return code

    def _tool_search_parts(self, arguments: dict) -> ToolOutput:
        query = _text(arguments, "query", limit=200)
        limit = arguments.get("limit", 12)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 40:
            raise ToolError("'limit' must be an integer from 1 to 40")
        color = self._color(arguments["color"]) if arguments.get("color") not in (None, "") else None
        found = self._finder.search(query, limit, color)
        if not found:
            return ToolOutput("No available parts match. Try fewer or more general words.")
        lines = [f"{entry.part_id}: {entry.title}"
                 + (f" [{entry.description}]" if entry.label and entry.description and entry.description != entry.label else "")
                 + f" ({entry.colors} colors)" for entry in found]
        return ToolOutput("\n".join(lines))

    @staticmethod
    def _height_map(shape: PartShape, values, baseline: float, title: str) -> list[str]:
        cells = [(shape.hi[1] - v) / PLATE if v is not None else None for column in values for v in column]
        present = [c for c in cells if c is not None]
        if not present or max(present) - min(present) < 0.05:
            level = present[0] if present else 0
            return [] if abs(level - baseline) < 0.05 and not title.startswith("top") else [
                f"{title}: flat at {level:g} plates"]
        columns, rows = len(values), len(values[0])
        if columns * rows > 480:
            return [f"{title}: varies between {min(present):g} and {max(present):g} plates (part too large to map)"]
        lines = [f"{title} (plates above the part's base; half-stud cells; first row is the BACK (+z), "
                 f"last row is the FRONT (-z); left column is -x):"]
        for k in reversed(range(rows)):
            row = [values[i][k] for i in range(columns)]
            lines.append("  " + " ".join("   ." if v is None else f"{(shape.hi[1] - v) / PLATE:4.1f}" for v in row))
        return lines

    def _tool_inspect_part(self, arguments: dict) -> ToolOutput:
        if "parts" not in arguments:
            return ToolOutput(self._inspect(_text(arguments, "part", limit=80)))
        parts = arguments["parts"]
        if not isinstance(parts, list) or not 1 <= len(parts) <= MAX_INSPECTED or not all(
                isinstance(part, str) and part.strip() for part in parts):
            raise ToolError(f"'parts' must be a list of 1 to {MAX_INSPECTED} part ids")
        found = []
        for part in parts:
            try:
                found.append(self._inspect(part[:80]))
            except LDrawError as exc:  # one unknown id should not cost the answers for the rest
                found.append(f"{part[:80]}: {exc}")
        return ToolOutput("\n\n".join(found))

    def _inspect(self, part: str) -> str:
        part_id = normalize_part_id(part)
        shape = self._shapes.get(part_id)
        entry = self._finder.entry(part_id)
        names = self._color_names()
        title = (entry.title if entry else "") or self._library.description(part_id)
        lines = [f"{part_id}: {title}",
                 f"At rot=0 the footprint is {shape.width:g} studs along x by {shape.depth:g} studs along z; "
                 f"the body is {shape.height:g} plates tall."]
        premium = self._session.meta["settings"].get("premium")
        if premium and (hint := self._library.assembly_help(part_id)):
            lines.append(f"LDraw mounting notes: {hint}")
        if shape.directional:
            side = {0: "front (-z)", 90: "left (-x)", 180: "back (+z)", 270: "right (+x)"}[shape.front_yaw]
            lines.append(f"Its low or open side points to the {side} at rot=0. facing='front'|'back'|'left'|'right' "
                         "aims that side for you.")
        lines += self._height_map(shape, shape.top, shape.height, "top surface")
        lines += self._height_map(shape, shape.bottom, 0.0, "underside (0 = rests on the layer below)")
        studs = shape.up_studs()
        if studs:
            shown = ", ".join(f"({x:g},{z:g})" for x, z, _ in studs[:24])
            heights = sorted({h for _, _, h in studs})
            lines.append(f"{len(studs)} studs on top at (x,z) from the min corner: {shown}"
                         f"{' ...' if len(studs) > 24 else ''}; stud base height {', '.join(f'{h:g}' for h in heights)} plates.")
        else:
            lines.append("No studs on top." if self._connectors else "No studs on top: nothing can attach above it.")
        if self._connectors and (seats := self._connectors.seat_description(part_id)):
            lines.append(seats)
        if shape.side_studs():
            lines.append(f"{shape.side_studs()} studs point sideways or down (for sideways building).")
        colors = self._palette.colors_for(part_id)
        if colors and premium and self._session.meta["settings"].get("open_palette"):
            lines.append("Available in all defined LDraw colors except 16 and 24.")
        elif colors:
            lines.append(f"Available in {len(colors)} colors: "
                         + ", ".join(f"{names.get(c, c)} ({c})"
                                     + (f" × {limit}" if (limit := self._palette.quantity_limit(part_id, c)) is not None else "")
                                     for c in colors))
        else:
            lines.append("NOT AVAILABLE in the parts catalog: do not use it.")
        return "\n".join(lines)

    def _tool_view_parts(self, arguments: dict) -> ToolOutput:
        parts = arguments.get("parts")
        if not isinstance(parts, list) or not 1 <= len(parts) <= 12 or not all(isinstance(p, str) for p in parts):
            raise ToolError("'parts' must be a list of 1 to 12 part ids")
        scratch = self._session.path("parts")
        scratch.mkdir(exist_ok=True)
        tiles, captions = [], []
        for part in parts:
            part_id = normalize_part_id(part)
            shape = self._shapes.get(part_id)
            colors = self._palette.colors_for(part_id)
            color = 71 if 71 in colors or not colors else colors[0]
            model = scratch / f"{part_id}.ldr"
            model.write_text(to_ldraw(Build([Placement(part_id, color, (0.0, 0.0, 0.0), (1, 0, 0, 0, 1, 0, 0, 0, 1))]),
                                      part_id), encoding="utf-8")
            view = self._renderer.render(model, scratch, ["front-right"], (*shape.lo, *shape.hi),
                                         prefix=part_id, elevation=32)[0]
            entry = self._finder.entry(part_id)
            tiles.append((f"{part_id} {(entry.title if entry else '')}", view.path))
            captions.append(part_id)
        sheet = contact_sheet(tiles, self._session.unique_file("renders", "parts", ".png"))
        return ToolOutput("Parts shown left to right, top to bottom (viewed from the front-right, at rot=0): "
                          + ", ".join(captions), images=[sheet])

    # ----- script --------------------------------------------------------

    def _checked(self, build: Build) -> tuple[Build, Report]:
        """The build as it will be published, and its report: repaired first when this session asks for it."""
        notes = []
        if self._repairer is not None:
            build, repairs = self._repairer.repair(build)
            notes = repairs.notes(self._color_names())
        if self._session.meta["settings"].get("pip_recovery"):
            source = self._session.path("source-instructions.mpd")
            if self._source_guide is None and source.is_file():
                from src.utils.pip_source_model import read_source_build
                self._source_guide = read_source_build(source.read_text(encoding="utf-8"), None).guide
            if self._source_guide is not None:
                build.guide = self._source_guide
        report = self._checker.check(build)
        report.notes[:0] = notes
        return build, report

    def check_source_edit(self, build: Build, code: str, *, chassis_clearance: bool = False) -> Report:
        """Measure the Sol edit as drawn, including every retained source part."""
        session = self._session
        revision = session.write_script(code)
        self._build = build
        self._report = self._checker.check(build)
        if chassis_clearance:
            self._checker.check_chassis_clearance(build, self._report)
        session.path("report.json").write_text(json.dumps(self._report.to_dict(), indent=1), encoding="utf-8")
        session.meta["built"] = {"revision": revision, "ok": self._report.ok, "parts": self._report.parts,
                                 "bounds": list(self._report.bounds), "error": None}
        session.save()
        return self._report

    def _rebuild(self, code: str) -> ToolOutput:
        session = self._session
        retain_build = (session.meta["settings"].get("pip_recovery")
                        and (session.meta.get("built") or {}).get("parts", 0) > 0)
        outcome = self._runner.run(code)
        printed = f"\nScript output:\n{outcome.output.strip()[:3000]}" if outcome.output.strip() else ""
        retry = "The previous model is still current. Retry against the current script."
        if outcome.build is None:
            where = ""
            if outcome.line:
                source = code.splitlines()
                if 0 < outcome.line <= len(source):
                    where = f" (line {outcome.line}: {source[outcome.line - 1].strip()[:160]})"
            details = f"SCRIPT FAILED{where}: {outcome.error}{printed}"
            if retain_build:
                return ToolOutput(f"{details}\n{retry}", is_error=True)
            revision = session.write_script(code)
            self._build = self._report = None
            session.meta["built"] = {"revision": revision, "ok": False, "error": outcome.error}
            session.save()
            return ToolOutput(f"{details}\nNothing was built. Fix the script.", is_error=True)
        build, report = self._checked(outcome.build)
        if retain_build and not build.placements:
            return ToolOutput(f"The proposed script produced no pieces.{printed}\n{retry}", is_error=True)
        revision = session.write_script(code)
        self._save_build(revision, build, report)
        return ToolOutput(f"Revision {revision}. " + report.to_text(self._color_names()) + printed)

    def _save_build(self, revision, build, report):
        session = self._session
        self._build, self._report = build, report
        session.path(MODEL_FILE).write_text(to_ldraw(build, session.meta.get("title") or "BrickBuilder model",
                                                     report.plan), encoding="utf-8")
        session.path("report.json").write_text(json.dumps(report.to_dict(), indent=1), encoding="utf-8")
        session.meta["built"] = {"revision": revision, "ok": report.ok, "parts": report.parts,
                                 "bounds": list(report.bounds), "error": None}
        if build.placements and (session.meta["settings"].get("pip_recovery")
                                 or session.meta["settings"].get("verify_edit")):
            session.meta["last_viewable_revision"] = revision
        if report.ok:
            session.meta["clean_revision"] = revision
        session.save()

    def _tool_write_script(self, arguments: dict) -> ToolOutput:
        return self._rebuild(_text(arguments, "code"))

    def _tool_edit_script(self, arguments: dict) -> ToolOutput:
        if "edits" in arguments:
            if not self._session.script:
                raise ToolError("There is no script yet; use write_script first")
            return self._rebuild(apply_edits(self._session.script, arguments["edits"]))
        old = _text(arguments, "old")
        new = arguments.get("new")
        if not isinstance(new, str):
            raise ToolError("'new' must be a string")
        script = self._session.script
        if not script:
            raise ToolError("There is no script yet; use write_script first")
        count = script.count(old)
        if count == 0:
            raise ToolError("'old' was not found in the script. Use read_script to see the exact text.")
        if count > 1 and arguments.get("replace_all") is not True:
            raise ToolError(f"'old' matches {count} places; add surrounding lines to make it unique "
                            "or set replace_all")
        return self._rebuild(script.replace(old, new))

    def _tool_read_script(self, arguments: dict) -> ToolOutput:
        script = self._session.script
        if not script:
            return ToolOutput("There is no script yet.")
        return ToolOutput("\n".join(f"{number:4d}  {line}" for number, line in enumerate(script.splitlines(), 1)))

    # ----- looking -------------------------------------------------------

    def _current_build(self) -> dict:
        built = self._session.meta.get("built") or {}
        if not built or built.get("error") or not self._session.path(MODEL_FILE).is_file():
            raise ToolError("There is no build to look at yet; write a script that runs first")
        return built

    def vehicle_review_views(self, views: list[str]) -> list[Path]:
        """Reuse the current perspective and keep each silhouette at review resolution."""
        session = self._session
        built = self._current_build()
        model = session.path(MODEL_FILE)
        perspective = next((session.path(v) for v in views
                            if v.endswith(("-front-right.png", "-front-left.png"))), None)
        prefix = session.unique_file("renders", f"vehicle-review-r{built['revision']}", "").name
        folder = session.path("renders")
        angles = self._renderer.render(model, folder, ["front", "right", "top"],
                                       built["bounds"], prefix=prefix, elevation=0)
        if perspective is None:
            perspective = self._renderer.render(model, folder, ["front-right"], built["bounds"], prefix=prefix)[0].path
        return [*(view.path for view in angles), perspective]

    def repair_closeup(self) -> Path | None:
        from .software_render import render_repair

        issue = self._local_issue()
        if issue is None or not issue.placements:
            return None
        target = self._session.unique_file("renders", "repair", ".png")
        return render_repair(self._library, self._shapes, self._build.placements, issue.placements[:3], target)

    def test_component(self, fixture: str, code: str) -> ToolOutput:
        """Run a disposable assembly in the same sandbox. Leave the working revision untouched."""
        # Establish the boundary by placement count. Fixtures and recipes can both
        # change module names, and two touching supports alone prove nothing.
        support = self._runner.run(fixture)
        if support.build is None or not support.build.placements:
            return ToolOutput(f"Invalid fixture: {support.error or 'place at least one part'}", is_error=True)
        boundary = len(support.build.placements)
        trial = self._runner.run(f'{fixture}\nmodule("Component")\n{code}')
        if trial.build is None:
            return ToolOutput(f"Component script failed: {trial.error}", is_error=True)
        parts = trial.build.placements
        if len(parts) <= boundary or parts[:boundary] != support.build.placements:
            return ToolOutput("Place a component on the unchanged fixture.", is_error=True)
        report = self._checker.check(trial.build)
        mounts = []
        for a, b, kind in report.section_contacts:
            left, right = parts[a], parts[b]
            if (a < boundary) != (b < boundary):
                mounts.append(f"{kind} between {left.part} at {left.position} and {right.part} at {right.position}")
        passed = bool(mounts) and report.ok
        summary = ("PASS" if passed else "FAIL") + f" — {len(mounts)} measured support contacts (LDU)."
        if not mounts:
            summary += " Seat the component on the temporary support. Use plain placements for the fixture."
        text = "\n".join([summary, *mounts[:6], report.to_text(self._color_names())[:4500]])
        model = self._session.unique_file("trials", "component", ".ldr")
        model.write_text(to_ldraw(trial.build, "Component trial"), encoding="utf-8")
        try:
            views = self._renderer.render(model, model.parent, ["front", "front-right"], report.bounds, prefix=model.stem)
        except RenderError as exc:
            return ToolOutput(f"{text}\nNo trial pictures: {exc}", is_error=not passed)
        return ToolOutput(text, images=[v.path for v in views], is_error=not passed)

    def _tool_render(self, arguments: dict) -> ToolOutput:
        built = self._current_build()
        views = arguments.get("views") or ["front-right", "front-left", "back-left"]
        if not isinstance(views, list) or not 1 <= len(views) <= MAX_VIEWS or any(v not in VIEW_AZIMUTH for v in views):
            raise ToolError(f"'views' must list 1 to {MAX_VIEWS} of: {', '.join(VIEW_AZIMUTH)}")
        elevation = arguments.get("elevation")
        if elevation is not None and (isinstance(elevation, bool) or not isinstance(elevation, (int, float))
                                      or not -10 <= elevation <= 88):
            raise ToolError("'elevation' must be between -10 and 88 degrees")
        bounds = built["bounds"]
        focus = arguments.get("focus")
        note = ""
        if focus is not None:
            keys = ("x0", "x1", "z0", "z1", "y0", "y1")
            if not isinstance(focus, dict) or any(isinstance(focus.get(k), bool)
                                                 or not isinstance(focus.get(k), (int, float)) for k in keys):
                raise ToolError("'focus' needs numeric x0, x1, z0, z1, y0, y1 in grid units")
            if focus["x1"] <= focus["x0"] or focus["z1"] <= focus["z0"] or focus["y1"] <= focus["y0"]:
                raise ToolError("'focus' must have x1 > x0, z1 > z0 and y1 > y0")
            bounds = [focus["x0"] * STUD, -focus["y1"] * PLATE, focus["z0"] * STUD,
                      focus["x1"] * STUD, -focus["y0"] * PLATE, focus["z1"] * STUD]
            note = " (zoomed on the focus region)"
        stem = self._session.unique_file("renders", f"r{built['revision']}", "").name
        rendered = self._renderer.render(self._session.path(MODEL_FILE), self._session.path("renders"),
                                         views, bounds, prefix=stem, elevation=elevation)
        if focus is None:
            self._session.meta["rendered_revision"] = built["revision"]
            self._session.save()
        state = "" if built.get("ok") else " The build report still has errors."
        return ToolOutput(f"Revision {built['revision']}{note}, in order: " + ", ".join(v.name for v in rendered)
                          + "." + state, images=[v.path for v in rendered])

    def repair_progress(self) -> tuple[str, int, str]:
        """Identify the leading unresolved problem and the section involved."""
        if self._report is None or self._build is None:
            return "script", 1, ""
        if not self._report.errors:
            return "", 0, ""
        issue = self._report.errors[0]
        parts = self._build.placements
        # Use the same section as the focused patch, and count the measurements behind
        # the bounded list of findings shown in the report.
        if issue.kind == "floating" and issue.placements and self._report.floating_groups:
            return issue.kind, len(self._report.floating_groups), parts[issue.placements[0]].module
        if issue.kind == "overlap" and issue.placements and self._report.overlap_pairs:
            return issue.kind, len(self._report.overlap_pairs), parts[issue.placements[0]].module
        modules = Counter(parts[i].module for error in self._report.errors if error.kind == issue.kind
                          for i in error.placements)
        section = modules.most_common(1)[0][0] if modules else ""
        return issue.kind, len(self._report.errors), section

    def stock_repair_issue(self) -> str:
        """Keep the specific stock problem visible even after a lookup replaces the last action's report."""
        if self._report and self._report.errors and self._report.errors[0].kind == "palette":
            return self._report.errors[0].message
        return ""

    def _local_issue(self):
        if self._report and self._build:
            groups = [{"floating", "separate", "sequence"}]
            settings = self._session.meta["settings"]
            if settings.get("pip_routing"):
                groups.append({"fit", "joint", "technic"})
            elif settings.get("pip_recovery") and self._report.errors:
                # Resolve unavailable parts before spending a round repairing the geometry around them.
                leading = self._report.errors[0]
                if leading.kind == "palette":
                    return None
                if leading.kind == "overlap" and leading.placements:
                    return leading
            for kinds in groups:
                issue = next((item for item in self._report.errors if item.kind in kinds and item.placements), None)
                if issue:
                    return issue
        return None

    def local_joint(self):
        issue = self._local_issue()
        if issue:
            part = self._build.placements[issue.placements[0]]
            return issue.kind, part.module, part.position
        return None

    def local_repair_target(self) -> str:
        if self._report is None or self._build is None:
            return ""
        # The checker lists connected floating groups largest first, even when other errors lead.
        issue = self._local_issue()
        if issue is None:
            return ""
        parts = self._build.placements
        locations = [f"#{i} {parts[i].part} in {parts[i].module} at {parts[i].position}"
                     for i in issue.placements[:3]]
        instruction = ("Work on the reported unplaced pieces and their immediate mounting points. "
                       "Check insertion direction and whether a subassembly can be attached before closing it in."
                       if issue.kind == "sequence" else
                       "Reconnect the flagged section to the supported model. Patch the loose group or its mating support.")
        if issue.kind in {"joint", "fit", "technic"}:
            instruction = "Seat the reported joint. Check the mating parts, positions and connector axes."
        if issue.kind == "overlap":
            instruction = ("Clear the collision between these two pieces. Check which face supports each piece "
                           "and where its studs or sockets actually sit. If the same placement rule caused "
                           "other collisions in the report, fix that rule for all affected copies in this patch.")
        lines = [instruction, issue.message, "Part origins in LDU: " + "; ".join(locations)]
        if issue.kind == "sequence" and self._report.unplaced:
            pending = self._report.unplaced
            lines.append(f"{len(pending)} pieces remain unplaced. Start at the lowest unsupported course. "
                         "Check for smooth tiles underneath it. Use a matching studded plate or bridge to a "
                         "supported wall before closing a floor. Preserve requested openings.")
            section = parts[issue.placements[0]].module
            if hints := support_hints(parts, [(i,) for i in pending], section, self._shapes):
                lines.append(hints)
        if issue.kind == "floating" and not self._session.meta["settings"].get("pip_routing"):
            section = parts[issue.placements[0]].module
            if hints := support_hints(parts, self._report.floating_groups, section, self._shapes):
                lines.append(hints)
            groups = [(group, [i for i in group if parts[i].module == section])
                      for group in self._report.floating_groups]
            related = [(len(group), members[0]) for group, members in groups if members]
            if len(related) > 1:
                examples = "; ".join(f"#{i} {parts[i].part} at {parts[i].position} ({count} parts in group)"
                                     for count, i in related[:6])
                lines.extend((
                    f"{section} has {len(related)} unattached groups. Representative origins in LDU: {examples}.",
                    "Repair the common support in one patch. For a segmented floor, bridge the seams with "
                    "staggered plates and seat the floor on grounded walls or columns with exposed studs. "
                    "For repeated details, fix the shared mounting rule for every loose copy in the section.",
                ))
        if issue.kind == "overlap":
            sections = {parts[i].module for i in issue.placements}
            related = [other.message for other in self._report.errors if other is not issue and other.kind == "overlap"
                       and other.placements and {parts[i].module for i in other.placements} <= sections]
            if related:
                lines.append("Other collisions in the same section: " + " | ".join(related[:3]))
            sequence = next((other.message for other in self._report.errors if other.kind == "sequence"
                             and any(parts[i].module in sections for i in other.placements)), None)
            if sequence:
                lines.append("Assembly order also fails in this section. Keep the mounting faces accessible "
                             "as you clear the collisions. " + sequence)
        if self._connectors:
            for i in issue.placements[:3]:
                seats = self._connectors.seat_description(parts[i].part, placement=parts[i])
                if seats:
                    lines.append(f"#{i} {seats}")
        return "\n".join(lines)

    def section_anchors(self, section: str) -> str:
        if not section or self._report is None or self._build is None:
            return ""
        parts = self._build.placements
        anchors = []
        floating = {i for group in self._report.floating_groups for i in group}
        for a, b, kind in self._report.section_contacts:
            if a in floating or b in floating:
                continue
            left, right = parts[a], parts[b]
            if section in (left.module, right.module):
                anchors.append(f"{kind}: {left.part} in {left.module} at {left.position} to "
                               f"{right.part} in {right.module} at {right.position}")
            if len(anchors) == 6:
                break
        return "Measured attachment examples (part origins in LDU): " + "; ".join(anchors) if anchors else ""

    def edit_views(self, baseline: Path, bounds: tuple, views: tuple[str, ...] = ("front-right", "front-left")) -> list[dict]:
        pictures = []
        for label, model in (("Before", baseline), ("After", self._session.path(MODEL_FILE))):
            stem = self._session.unique_file("renders", "comparison", "").name
            rendered = self._renderer.render(model, self._session.path("renders"), views, bounds, prefix=stem)
            pictures.append({"type": "text", "text": label})
            pictures.extend(self._session.image_block(view.path) for view in rendered)
        return pictures

    # ----- publishing ----------------------------------------------------

    def _restore(self) -> None:
        """After a restart the build lives on disk only; rebuild it from the saved script."""
        if self._build is None and self._session.script:
            outcome = self._runner.run(self._session.script)
            if outcome.build is not None:
                self._build, self._report = self._checked(outcome.build)

    def _tool_finish(self, arguments: dict) -> ToolOutput:
        return self.finish(arguments, require_render=True)

    def finish(self, arguments: dict, *, require_render: bool) -> ToolOutput:
        title = " ".join(_text(arguments, "title", limit=120).split())
        summary = _text(arguments, "summary", limit=4000).strip()
        built = self._current_build()
        self._restore()
        if self._build is None or self._report is None or not self._report.ok:
            raise ToolError("The build report still has errors. Fix every error, rebuild, then finish.")
        if require_render and self._session.meta.get("rendered_revision") != built["revision"]:
            raise ToolError(f"Revision {built['revision']} has not been rendered. Render it, review the "
                            "pictures, then finish.")
        return self.publish(title, summary)

    def _repair_unfinished_build(self, reason):
        settings = self._session.meta["settings"]
        if (reason not in {"round limit reached", "AI budget used up", "time limit reached"}
                or not settings.get("pip_recovery")
                or settings.get("verify_edit") or settings.get("validate_draft") or self._build is None
                or self._report is None or self._session.meta.get("clean_revision")):
            return
        self._repair_current_build()

    def repair_changed_edit(self, baseline: Counter, loaded: Counter) -> None:
        """Only repair an actual edit, keeping every source placement it retained."""
        if self._build is None or self._report is None or self._report.ok:
            return
        current = placements(self._session.path(MODEL_FILE))
        if current in (baseline, loaded):
            return
        self._repair_current_build(retained=current & (baseline | loaded))

    def _repair_current_build(self, retained: Counter | None = None) -> None:
        locked = frozenset()
        if retained:
            locked = frozenset(i for i, p in enumerate(self._build.placements)
                               if (p.part.lower() + ".dat", tuple(round(v, 4) for v in (*p.position, *p.matrix)),
                                   p.color) in retained)
        repair = DraftRepair(self._checker, self._shapes, self._finder, self._palette, locked)
        result = repair.repair(self._build, self._report)
        if not result or not result[1].ok:
            return
        # Rebuild the saved script before replacing the last viewable revision.
        script = draft_script(result[0])
        replayed = self._runner.run(script).build
        if replayed is not None:
            build, report = self._checked(replayed)
            if report.ok:
                if retained is not None and not retained <= placement_counts(to_ldraw(build)):
                    return
                self._save_build(self._session.write_script(script), build, report)

    def publish_draft(self, reason: str) -> bool:
        """Save the most recent error-free revision when a run stops before finish."""
        session = self._session
        self._restore()
        if self._report and not self._report.ok:
            self._repair_unfinished_build(reason)
        script, revision = session.script, session.meta["revision"]
        if self._report is None or not self._report.ok:
            revision = session.meta.get("clean_revision")
            source = session.path(f"scripts/{revision:03d}.py") if revision else None
            if source is None or not source.is_file():
                return False
            script = source.read_text(encoding="utf-8")
            outcome = self._runner.run(script)
            if outcome.build is None:
                return False
            build, report = self._checked(outcome.build)
            if not report.ok:
                return False
            self._build, self._report = build, report
        self.publish(session.meta.get("title") or "Draft model",
                     f"Unreviewed draft: the build stopped early ({reason}).",
                     status="draft", script=script, revision=revision)
        return True

    def save_rejected(self, reason: str, *, unverified_design: bool = False) -> str | None:
        """Archive viewable geometry and the reason physical or requested-edit verification failed."""
        session = self._session
        edit = session.meta["settings"].get("verify_edit")
        last_model = session.meta.get("last_viewable_revision") or session.meta.get("last_edit_model_revision")
        if last_model and last_model != session.meta["revision"]:
            # The final script failed or produced no pieces. Recover the latest viewable draft.
            source = session.path(f"scripts/{last_model:03d}.py").read_text(encoding="utf-8")
            outcome = self._runner.run(source)
            if outcome.build is None:
                return None
            self._build, self._report = self._checked(outcome.build)
            reason += f" Showing the last viewable model from revision {last_model}."
        else:
            self._restore()
        if self._build is None or self._report is None or (self._report.ok and not (edit or unverified_design)):
            return None
        if not self._build.placements:
            return None
        target = session.path(REJECTED_DIR)
        target.mkdir(parents=True, exist_ok=True)
        (target / MODEL_FILE).write_text(to_ldraw(self._build, session.meta.get("title") or "Unverified draft"),
                                         encoding="utf-8")
        (target / "parts.csv").write_text(self._bill_of_materials(), encoding="utf-8")
        (target / "verification.json").write_text(
            json.dumps({**self._report.to_dict(), "passed": False, "stopped": reason}, indent=1), encoding="utf-8")
        (target / "README.txt").write_text(REJECTED_README, encoding="utf-8")
        session.meta["rejected"] = REJECTED_DIR
        session.save()
        return REJECTED_DIR

    def publish(self, title: str, summary: str, *, status: str = "published", script: str | None = None,
                revision: int | None = None) -> ToolOutput:
        session = self._session
        self._restore()
        if self._build is None or self._report is None:
            raise ToolError("There is no build to publish")
        number = len(session.meta["published"]) + 1
        target = session.path(f"published/{number:03d}")
        target.mkdir(parents=True, exist_ok=True)
        model = to_ldraw(self._build, title, self._report.plan)
        report = self._report.to_dict()
        if self._report.vehicle_instruction_pairs is not None:
            try:
                replay(model, self._build.placements, self._report.plan.order, self._report.vehicle_instruction_pairs)
            except InstructionError as exc:
                raise ToolError(str(exc)) from exc
            report["vehicle_instructions_replayed"] = True
            model = model.replace("0 !LDRAW_ORG Unofficial_Model", "0 !LDRAW_ORG Unofficial_Model\r\n"
                                  "0 !BRICKBUILDER VEHICLE_INSTRUCTIONS_REPLAYED", 1)
        if session.meta["settings"].get("pip_recovery"):
            model = check_publication(model, self._build.placements, self._shapes, self._palette, report)
        (target / MODEL_FILE).write_text(model, encoding="utf-8")
        (target / "build.py").write_text(session.script if script is None else script, encoding="utf-8")
        (target / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        (target / "bom.csv").write_text(self._bill_of_materials(), encoding="utf-8")
        warning = ""
        try:
            views = render_published_model(self._renderer, target / MODEL_FILE, PUBLISH_VIEWS, self._report.bounds)
            shutil.copyfile(views[0].path, target / "preview.png")
        except RenderError as exc:
            warning = f" Preview rendering failed: {exc}"
        session.meta["title"] = title
        session.meta["status"] = status
        session.meta["published"].append({
            "number": number, "revision": revision or session.meta["revision"], "title": title, "summary": summary,
            "parts": self._report.parts, "status": status, "path": f"published/{number:03d}",
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })
        session.save()
        return ToolOutput(f"Published '{title}' ({self._report.parts} parts) as {status}.{warning}", finished=True)

    def _bill_of_materials(self) -> str:
        names = self._color_names()
        output = io.StringIO()
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["part_id", "color_id", "color", "quantity", "description"])
        for (part, color), quantity in sorted(Counter((p.part, p.color) for p in self._build.placements).items()):
            entry = self._finder.entry(part)
            writer.writerow([part, color, names.get(color, ""), quantity,
                             (entry.title if entry else "") or self._library.description(part)])
        return output.getvalue()

    @property
    def report(self) -> Report | None:
        return self._report
