"""Local design tools. Operator-supplied references stay separate from deliverables."""

import base64
import json
import re
import shlex
import subprocess
from collections import Counter
from inspect import signature
from io import BytesIO
from pathlib import Path

from .assembly import Profiles, inspect, row
from .assembly.fit import Bodies, DualResolutionBodies
from .catalog import Catalog, blueprint_score, concepts, tokens
from .display import check_lift
from .geometry import expand, sections
from .references import matches
from .render import render
from .workspace import Workspace


def tool(method):
    schema = {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
    for name, parameter in signature(method).parameters.items():
        if name == "self":
            continue
        field = {"type": {str: "string", int: "integer", float: "number"}[parameter.annotation]}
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


def _seat_groups(parts, profiles, repairs, *, dual):
    """Move whole connected groups on a fresh expansion, never on the source MPD."""
    bodies = (DualResolutionBodies if dual else Bodies)(parts, profiles)
    shifts = {}
    for group, options in repairs["translations"].items():
        for option in options:
            if bodies.seat(repairs["groups"][group], option["shift"]):
                shifts[group] = list(map(float, option["shift"]))
                break
    return shifts


class Studio:
    def __init__(self, lib, references, descriptions, shelf=None, *, validate_parts=None):
        self.validate_parts = validate_parts
        self.shelf = shelf
        self.lib = lib
        self.descriptions = descriptions
        self.ws = Workspace(
            {
                **references,
                "refs/parts.json": json.dumps(lib.titles),
                "refs/colors.json": json.dumps({k: v[0] for k, v in lib.colors.items()}),
            }
        )
        self.ws.write("kit.py", Path(__file__).with_name("kit.py").read_text())
        self.views = {}
        self.whole_sources = []
        self.view_number = 0
        self.profiles = Profiles(lib)
        self.fittings = {}
        self._catalog = None
        self.published = None
        self.instructions = None
        self._last_review = None
        self.require_lift = False
        self.dual_resolution = False
        self.checked = None
        self.actions = {
            f.schema["name"]: getattr(self, f.__name__) for f in vars(Studio).values() if hasattr(f, "schema")
        }
        # Personal libraries and restricted-inventory jobs have no catalog examples to search.
        self.actions.pop("find_set_parts")

    def execute(self, call, *, actions=None):
        try:
            result = (self.actions if actions is None else actions)[call.name](**call.input)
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
            "a pivot with a measured clip and bar. Test a small instance before repeating. "
            "Check rear support and balance."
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
            if sum(not k.startswith("refs/sets/") for k in self.ws.references) >= 35:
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
        parts = list(self.profiles.wheels.resolve(expand(groups, section or None)))
        missing = Counter(p.name for p in parts if p.name not in self.lib.titles)
        return {
            "unknown": dict(missing.most_common(10)),
            "blueprints": [f"{path}#{name}" for name in groups if name != next(iter(groups))][:20],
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
        # A match in a section name is much more informative than the same
        # word in a parent set title shared by hundreds of sections.
        words = tokens(query) | concepts(query)
        ranked = []
        for key, desc in blueprints.items():
            parent, _, name = key.partition("#")
            title = self.shelf.descriptions.get(parent, "") if self.shelf else ""
            score = blueprint_score(words, tokens(name), tokens(desc), tokens(title))
            if score <= 0:
                continue
            ranked.append((-score, len(desc), key))
        return {k: blueprints[k] for _, _, k in sorted(ranked)[:20]}

    @tool
    def use_blueprint(self, blueprint: str, path: str):
        """Use a find_blueprint key as blueprint. Give a writable output path, e.g. study.ldr, for poses."""
        source, _, name = blueprint.partition("#")
        if not name or path.lower().startswith("refs/"):
            raise ValueError("Use blueprint='refs/library/N.mpd#section.ldr' from find_blueprint and "
                             "path='study.ldr'. The source file stays read-only.")
        raw = expand(sections(self.load_reference(source)), name.lower())
        parts = list(self.profiles.wheels.resolve(raw))
        lines = [
            f"1 {p.color} " + " ".join(map(str, (*p.xyz, *p.rotation.flat))) + " " + p.name for p in parts
        ]
        self.ws.write(path, "\n".join(lines))
        from .research import _measure

        stock = json.loads(self.ws.references.get("refs/stock.json", "null"))
        if stock is None:
            stock = {p.name[:-4]: [p.color] for p in parts}
        rows, shapes = _measure(self, parts, {"feature": name, "parts": ""}, stock)
        self.ws.references["refs/blueprint.json"] = json.dumps(rows, separators=(",", ":"))
        self.ws.references["refs/shape_only.json"] = json.dumps(shapes, separators=(",", ":"))
        source_fit = inspect(self.profiles, parts, dual=True)
        self.ws.references.pop("refs/aligned.ldr", None)
        aligned = None
        if source_fit.repairs and source_fit.repairs["translations"]:
            shifts = _seat_groups(parts, self.profiles, source_fit.repairs, dual=True)
            if shifts:
                candidate = "\n".join(row(p) for p in parts)
                check = inspect(self.profiles, expand(sections(candidate)), dual=True)
                if check.instructions:
                    self.ws.references["refs/aligned.ldr"] = candidate
                    aligned = {"path": "refs/aligned.ldr", "shifts": shifts, "fit": check.report}
        return {"path": path, "parts": len(parts), "measured": len(rows),
                "joined_pairs": sum(len(p["joins"]) for p in rows) // 2,
                "unverified": len(shapes), "shape_only": "refs/shape_only.json",
                "offsets_and_joins": "refs/blueprint.json", "source_fit": source_fit.report,
                "realigned_copy": aligned}

    @tool
    def find_parts(self, ids: str):
        """Space or comma separated part IDs. Return exact names and local XYZ bounds in LDU."""
        out = {}
        for id_ in re.split(r"[ ,\n]+", ids.lower().strip())[:45]:
            name = id_.removesuffix(".dat") + ".dat"
            out[id_] = (
                [self.lib.titles[name], self.lib.bounds(name).round(2).tolist()]
                if name in self.lib.titles
                else "unknown"
            )
        return out

    def catalog(self):
        if self._catalog is None:
            self._catalog = Catalog(self.lib)
        return self._catalog

    def load_set_parts(self, primary, related):
        inventories = self.catalog().set_parts.load(self, primary, related)
        if inventories:
            self.actions["find_set_parts"] = self.find_set_parts
        return inventories

    def _study(self, system):
        return json.loads(self.ws.references["refs/studies.json"]).get(str(system), {}) if (
            system and "refs/studies.json" in self.ws.references) else {}

    @tool
    def search_parts_semantic(self, query: str, limit: int = 12, system: int = 0):
        """Search stock by function, shape and footprint. Set counts and colors are examples. Add system for study hits."""
        stock = json.loads(self.ws.references.get("refs/stock.json", "null"))
        study = self._study(system)
        number = study.get("inventory", {}).get("number", "")
        return self.catalog().search(query, limit, stock, study.get("parts", ()), study=number)

    @tool
    def find_set_parts(self, query: str, limit: int = 12, system: int = 0):
        """Study reference parts even out of stock. Add system for its set. Compare source and eligible LDraw colors."""
        stock = json.loads(self.ws.references.get("refs/stock.json", "{}"))
        number = self._study(system).get("inventory", {}).get("number", "")
        matches = self.catalog().search(query, limit, in_sets=True, study=number)
        return {name: {"reference": description, "stock_colors": stock.get(name[:-4], [])}
                for name, description in matches.items()}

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
    def measure_joints(self, ids: str):
        """Measure up to 32 IDs for Model.snap. For verified_pairs use base XYZ + R @ offset and R @ rotation."""
        result = {}
        updated = self.fittings.copy()
        requested = set()
        for token in re.split(r"[,\s]+", ids.strip().lower())[:32]:
            name = token.removesuffix(".dat") + ".dat"
            if name not in self.lib.titles:
                result[token] = "Unknown part"
                continue
            fittings = {}
            for port in self.profiles.get(name).ports:
                fittings.setdefault(port.kind, []).append([*port.point.round(4).tolist(), *port.axis.round(4).tolist()])
            updated[name] = fittings
            requested.add(name)
            result[token] = {kind: rows[:12] for kind, rows in fittings.items()}
        data = json.dumps(updated, separators=(",", ":"))
        if len(data) > 1_000_000:
            raise ValueError("Too many measured joints for this studio.")
        self.fittings = updated
        self.ws.references["refs/joints.json"] = data
        stock = json.loads(self.ws.references.get("refs/stock.json", "null"))
        pairs = self.profiles.wheels.templates(requested, stock)
        return {"verified_pairs": pairs, **result} if pairs else result

    @tool
    def try_sections(self, names: str, path: str = "model.mpd"):
        """Test individual mounts or MPD sections before repeating them. Comma-separated names. Geometry only."""
        groups = sections(self.ws.read(path))
        requested = names.lower().split(",")
        if len(requested) > 20:
            raise ValueError("Try at most 20 sections together.")
        results = {}
        count = 0
        for name in requested:
            name = name.strip()
            parts = expand(groups, name)
            count += len(parts)
            if count > 1200:
                raise ValueError("Keep trials within 1200 pieces. Use check_model for the full build.")
            for part in parts:
                if part.color == 16:
                    part.color = 4  # Stand-in for an unset parent color in this trial only.
            report = inspect(self.profiles, parts).report
            results[name] = report["error"][:200] if "error" in report else report
        return results

    def _review(self, text):
        key = (text, self.dual_resolution, self.require_lift, self.validate_parts)
        if self._last_review and self._last_review[0] == key:
            return self._last_review[1]
        groups = sections(text)
        parts = expand(groups)
        result = inspect(self.profiles, parts, self.validate_parts, dual=self.dual_resolution)
        if self.require_lift and result.instructions:
            try:
                result.report["release_studs"] = check_lift(self.profiles, groups, parts)
            except ValueError as exc:
                result.instructions = ""
                result.report.pop("steps")
                result.report["error"] = str(exc)
        self.ws.references.pop("refs/fit.json", None)
        if result.repairs:
            data = json.dumps(result.repairs, separators=(",", ":"))
            if len(data) <= 3_000_000:
                self.ws.references["refs/fit.json"] = data
                result.report["details"] = "refs/fit.json"
        self._last_review = key, result
        return result

    @tool
    def check_model(self, path: str = "model.mpd"):
        """Test measured joints, solid intersections and insertion paths. Repair errors until steps are returned."""
        review = self._review(self.ws.read(path))
        if path == "model.mpd" and review.instructions:
            self.checked = self.ws.files.copy()
        return review.report

    @tool
    def fit_groups(self, output: str, path: str = "model.mpd"):
        """Try aligning loose groups with studs or pin holes. Write a copy only if fit improves. Inspect the result."""
        if output == path or output in self.ws.files:
            raise ValueError("Choose a new output file.")
        text = self.ws.read(path)
        prior = self._review(text)
        if not prior.repairs or not prior.repairs["translations"]:
            raise ValueError("No nearby matching mounts. Add a bracket or adjust the joint.")
        parts = expand(sections(text))
        changed = _seat_groups(parts, self.profiles, prior.repairs, dual=self.dual_resolution)
        if not changed:
            raise ValueError("All nearby mounts are obstructed. Change the joint or add a bracket.")
        candidate = "\n".join(row(p) for p in parts)
        result = inspect(self.profiles, expand(sections(candidate)), self.validate_parts, dual=self.dual_resolution)
        if (result.report.get("components", len(parts)) >= prior.report["components"]
                or result.report["collisions"] > prior.report["collisions"]):
            raise ValueError("Combined shifts did not improve fit. Try individual offsets from refs/fit.json.")
        self.ws.write(output, candidate)
        return {**result.report, "moved_groups": list(changed)}

    @tool
    def render_showcase(self, path: str = "model.mpd", yaw: float = 18, pitch: float = 11):
        """Render a shaded presentation view."""
        return self.preview(expand(sections(self.ws.read(path))), yaw, pitch, True)

    @tool
    def render_steps(self, count: int, path: str = "model.mpd"):
        """Show the first count pieces in the actual insertion order."""
        review = self._review(self.ws.read(path))
        if not review.instructions:
            raise ValueError(review.report["error"])
        return self.preview(expand(sections(review.instructions))[:count], 25, 18)

    @tool
    def publish_model(self, path: str = "model.mpd", notes: str = ""):
        """Finalize a complete local MPD and end the session. State any limitations in notes."""
        text = self.ws.read(path)
        review = self._review(text)
        if not review.instructions:
            raise ValueError(review.report["error"])
        self.published = (text, notes)
        self.instructions = review.instructions
        return review.report
