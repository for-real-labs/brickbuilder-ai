"""Opus chooses the mounting order. A section advances only after a checked, rendered addition."""

from . import recipes
from .reference_geometry import anchor, neighborhood
from .tools import ToolError, _schema, _text, apply_edits

PLAN = {
    "name": "plan_sections",
    "description": "Choose the overall proportions and mounting order. Each section names one assembly, "
                   "its attachment to the previous work and the mounts it leaves exposed. Pair mirrored work.",
    "input_schema": _schema({
        "design": {"type": "string", "maxLength": 6000},
        "focus": {"type": "array", "maxItems": 6, "items": {"type": "string"},
                  "description": "For loaded models, give one Rn:placement per section in order, "
                                 "e.g. R1:54 for a nearby joint. Use an empty string for original work."},
        "sections": {"type": "array", "items": {"type": "string", "maxLength": 600},
                     "minItems": 2, "maxItems": 6},
    }, ["design", "sections"]),
}
ASSEMBLE = {
    "name": "assemble",
    "description": "Supply Python for just the active section. Start it with module(name). It runs after "
                   "the checked host, replacing any failed attempt. Include exposed mounts in notes.",
    "input_schema": _schema({
        "code": {"type": "string"}, "notes": {"type": "string"},
        "views": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
    }, ["code", "notes"]),
}


def _boundary(number):
    return f"\n# Pip section {number}\n"


class SectionPlan:
    def __init__(self, session):
        self.session = session

    @property
    def plan(self):
        return self.session.meta.get("section_plan")

    @property
    def pending(self):
        return bool(self.plan and len(self.plan["accepted"]) < len(self.plan["sections"]))

    @property
    def checkpoint(self):
        accepted = self.plan["accepted"]
        return accepted[-1] if accepted else {"revision": 0, "parts": 0}

    @property
    def unbuilt(self):
        """An editable attempt is never the checked model or the base for a new assembly."""
        return (self.plan or {}).get("unbuilt")

    def remember_attempt(self, code, previous_revision):
        # A script error can leave the host unchanged. The next request is stateless,
        # so keep the rejected source separately until an attempt actually builds.
        if self.session.meta["revision"] == previous_revision:
            self.plan["unbuilt"] = code
        else:
            self.plan.pop("unbuilt", None)

    def reserve_rounds(self, left):
        """Once per large plan, leave time for separate mounts after costly early repairs."""
        if not self.pending or self.plan.get("extra_rounds"):
            return 0
        done = len(self.plan["accepted"])
        remaining = len(self.plan["sections"]) - done
        if done < 3 or left >= 2 * remaining:
            return 0
        # One assembly and two possible repairs per remaining group, plus one research turn.
        self.plan["extra_rounds"] = 3 * remaining + 1
        return self.plan["extra_rounds"]

    def start(self, args):
        if self.plan or self.session.script:
            raise ToolError("Use the existing plan or model.")
        design = _text(args, "design", limit=6000)
        stages = args.get("sections")
        if not isinstance(stages, list) or not 2 <= len(stages) <= 6 or not all(
                isinstance(s, str) and s.strip() and len(s) <= 600 for s in stages):
            raise ToolError("Choose two to six short, ordered sections.")
        stages = [s.strip() for s in stages]
        if len(set(stages)) != len(stages):
            raise ToolError("Give each section a distinct role.")
        focus = args.get("focus", [])
        if not isinstance(focus, list) or (focus and len(focus) != len(stages)):
            raise ToolError("Give one focus per section or omit focus.")
        for item in focus:
            if not isinstance(item, str):
                raise ToolError("Use a string for each focus.")
            if item:
                anchor(self.session, item)
        self.session.meta["section_plan"] = {"design": design, "sections": stages, "focus": focus, "accepted": []}

    def tools(self, tools):
        if self.pending:
            skip = {"plan_sections", "build", "finish"}
            if not self.unbuilt and self.session.meta["revision"] == self.checkpoint["revision"]:
                skip.add("patch")
        elif self.plan:
            skip = {"plan_sections", "assemble", "build"}
        elif self.session.script:
            skip = {"plan_sections", "assemble"}
        else:
            skip = {"assemble", "finish", "patch"}
            if self.session.meta.get("require_blueprint"):
                skip.add("build")
            tools = [dict(t, description="Only for simple single assemblies or a complete blueprint. "
                          "Use plan_sections for detailed models. " + t["description"])
                     if t["name"] == "build" else t for t in tools]
        return [t for t in tools if t["name"] not in skip]

    def instructions(self, *, refining=False):
        if not self.plan:
            return []
        done = len(self.plan["accepted"])
        stages = self.plan["sections"]
        lines = ["Whole design: " + self.plan["design"]]
        if not self.pending:
            lines.append("All planned sections passed. Inspect the whole model and refine it before delivery.")
            if refining:
                lines.append("Prioritize the most visible issue. Improve one feature and its mounts at a time. "
                             "Preserve other checked features.")
                for focus in dict.fromkeys(self.plan.get("focus", [])):
                    if focus:
                        lines.append(neighborhood(self.session, focus))
            return lines
        lines.append("Mounting order:")
        for i, item in enumerate(stages):
            status = "passed" if i < done else "active" if i == done else "later"
            lines.append(f"{i+1}. [{status}] {item}")
        lines.append("Build only the active section. Leave later sections for their own turns. "
                     "If earlier work already covers this section, add its missing details or reinforcement "
                     "as a separate assembly. Each remaining section needs its own checked addition. "
                     "Use assemble to add its code to the last passing "
                     "revision or replace this attempt. Patch the active addition and its mounts together. "
                     "A mount-only fix can change the preceding section. Keep unrelated code and section "
                     "markers intact. A new revision must add pieces, pass checks and render to advance.")
        focus = self.plan.get("focus")
        if focus and focus[done]:
            lines.append(neighborhood(self.session, focus[done]))
        if done:
            lines.append("Last checked handoff: " + self.checkpoint["notes"])
        return lines

    def candidate(self, action, args):
        """Reinstall on the last accepted script, never on top of a rejected attempt."""
        revision = self.checkpoint["revision"]
        host = self.session.path(f"scripts/{revision:03d}.py").read_text(encoding="utf-8") if revision else ""
        names = self.session.meta.get("active_recipes", [])
        done = len(self.plan["accepted"])
        if action == "assemble":
            addition = recipes.script_with_recipes(_text(args, "code").lstrip("\n"), names)
            return host + (_boundary(done + 1) if done else "") + addition
        if not self.unbuilt and self.session.meta["revision"] == revision:
            raise ToolError("Use assemble to start the active section.")
        # The new joint may need a different support in its host. Keep both sides of
        # that joint editable across retries, without overwriting the saved host.
        script = recipes.script_with_recipes(self.unbuilt or self.session.script, names, fold=True)
        changed = apply_edits(script, args.get("edits"))
        boundary = _boundary(done + 1)
        if done and changed.count(boundary) != 1:
            raise ToolError("Keep the active section marker. Use assemble to replace this attempt.")
        # A head may mount on the torso even when the last addition was a wing.
        # Allow that combined repair, but reject unrelated changes to older work.
        if done > 1 and changed.partition(boundary)[2] == script.partition(boundary)[2]:
            before, marker, _ = recipes.script_with_recipes(host, names, fold=True).rpartition(_boundary(done))
            if not marker or not changed.startswith(before + marker):
                raise ToolError("Patch the active section with its support, or adjust just the preceding mount.")
        return recipes.script_with_recipes(changed, names)

    def accept(self, previous_revision, notes):
        meta = self.session.meta
        revision = meta["revision"]
        built = meta.get("built") or {}
        if revision == previous_revision or not built.get("ok") or built["revision"] != revision:
            return "Repair the active section or retry it with assemble."
        if meta["rendered_revision"] != revision:
            return "This section needs a successful render. Retry it with assemble."
        if built["parts"] <= self.checkpoint["parts"]:
            return "The active section added no pieces. Retry with assemble."
        self.plan["accepted"].append({"revision": revision, "parts": built["parts"], "notes": notes})
        return ""
