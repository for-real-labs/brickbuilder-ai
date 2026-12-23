"""Opus chooses the mounting order. A section advances only after a checked, rendered addition."""

from . import recipes
from .tools import ToolError, _schema, _text, apply_edits

PLAN = {
    "name": "plan_sections",
    "description": "Choose the overall proportions and mounting order. Each section names one assembly, "
                   "its attachment to the previous work and the mounts it leaves exposed. Pair mirrored work.",
    "input_schema": _schema({
        "design": {"type": "string", "maxLength": 2400},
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

    def start(self, args):
        if self.plan or self.session.script:
            raise ToolError("Use the existing plan or model.")
        design = _text(args, "design", limit=2400)
        stages = args.get("sections")
        if not isinstance(stages, list) or not 2 <= len(stages) <= 6 or not all(
                isinstance(s, str) and s.strip() and len(s) <= 600 for s in stages):
            raise ToolError("Choose two to six short, ordered sections.")
        stages = [s.strip() for s in stages]
        if len(set(stages)) != len(stages):
            raise ToolError("Give each section a distinct role.")
        self.session.meta["section_plan"] = {"design": design, "sections": stages, "accepted": []}

    def tools(self, tools):
        if self.pending:
            skip = {"plan_sections", "build", "finish"}
            if self.session.meta["revision"] == self.checkpoint["revision"]:
                skip.add("patch")
        elif self.plan:
            skip = {"plan_sections", "assemble", "build"}
        elif self.session.script:
            skip = {"plan_sections", "assemble"}
        else:
            skip = {"assemble", "finish", "patch"}
            tools = [dict(t, description="Only for simple single assemblies or a complete blueprint. "
                          "Use plan_sections for detailed models. " + t["description"])
                     if t["name"] == "build" else t for t in tools]
        return [t for t in tools if t["name"] not in skip]

    def instructions(self):
        if not self.plan:
            return []
        done = len(self.plan["accepted"])
        stages = self.plan["sections"]
        if not self.pending:
            return ["All planned sections passed. Inspect the whole model and refine it before delivery."]
        lines = ["Whole design: " + self.plan["design"], "Mounting order:"]
        for i, item in enumerate(stages):
            status = "passed" if i < done else "active" if i == done else "later"
            lines.append(f"{i+1}. [{status}] {item}")
        lines.append("Focus only on the active section. Use assemble to add its code to the last passing "
                     "revision or replace this attempt. Use patch only on the active addition. Keep earlier "
                     "code intact. A new revision must add pieces, pass checks and render to advance.")
        if done:
            lines.append("Last checked handoff: " + self.checkpoint["notes"])
        return lines

    def candidate(self, action, args):
        """Reinstall on the last accepted script, never on top of a rejected attempt."""
        revision = self.checkpoint["revision"]
        host = self.session.path(f"scripts/{revision:03d}.py").read_text(encoding="utf-8") if revision else ""
        names = self.session.meta.get("active_recipes", [])
        if action == "assemble":
            addition = _text(args, "code")
        else:
            if self.session.meta["revision"] == revision:
                raise ToolError("Use assemble to start the active section.")
            addition = self.session.script.removeprefix(host)
            addition = apply_edits(recipes.script_with_recipes(addition, names, fold=True), args.get("edits"))
        return host + ("\n" if host else "") + recipes.script_with_recipes(addition.lstrip("\n"), names)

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
