"""A cheaper way to run a build: a few short, stateless rounds.

The thorough method (``agent.BuildAgent``) keeps one growing conversation. That carries the model's
reasoning forward, and it is also what makes a build costly: the model pays to re-read and re-store
everything it has thought and seen, and it spends whole turns on single lookups, edits and renders.

Here every round is a small, fresh request that holds only what is needed to act: the brief, the
current script, its build report and pictures of it. The model answers with one action. Every script
change is checked and rendered straight away, so the next round opens on the result. What the model
wants to remember goes in a short note it writes to itself.
"""

from __future__ import annotations

import json
import shutil
import time
from collections import Counter
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path

from .agent import Event, RunResult, close_run
from .edit_review import EditDelta, placements
from .pip_routing import REQUEST_REDESIGN, SOL, PipRouting
from .prompts import PIP_PATCH_SYSTEM, PIP_VISUAL_REVIEW, VEHICLE_SILHOUETTE_REVIEW
from .provider import Budget, BudgetExhausted, ModelClient, ProviderError, estimate_tokens
from .premium_sections import SectionPlan
from .reference_geometry import planning_blocks
from .recovery import PipRecovery
from .ldraw import LDrawError
from .render import RenderError, VIEW_AZIMUTH
from . import recipes, research
from .session import MODEL_FILE, Session
from .tools import ToolError, Toolbox, apply_edits

DEFAULT_VIEWS = ("front-left", "front-right", "back-left")
MAX_NOTE = 1500
MAX_FACTS = 9000
_NOTES = {"type": "string", "description": "What you want to remember next round: decisions and why, what to "
                                           "check or fix next. Under 150 words. It replaces your previous note."}
_VIEWS = {"type": "array", "items": {"type": "string"},
          "description": "Up to 3 views to see next round (default front-left, front-right, back-left). Choose "
                         "from: " + ", ".join(VIEW_AZIMUTH)}


def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


LEAN_TOOLS = [
    {
        "name": "build",
        "description": "Write the whole build script, replacing any existing one. It is run, checked and "
                       "rendered; the next round shows you the report and the pictures.",
        "input_schema": _schema({"code": {"type": "string"}, "notes": _NOTES, "views": _VIEWS}, ["code", "notes"]),
    },
    {
        "name": "patch",
        "description": "Change the current script with exact text replacements, applied in order, then run, "
                       "check and render it. Put every fix you can see into one patch. Each 'old' must match "
                       "exactly once unless replace_all is true. If any edit fails, nothing is changed.",
        "input_schema": _schema({
            "edits": {"type": "array", "items": _schema({
                "old": {"type": "string"}, "new": {"type": "string"}, "replace_all": {"type": "boolean"},
            }, ["old", "new"])},
            "notes": _NOTES, "views": _VIEWS,
        }, ["edits", "notes"]),
    },
    {
        "name": "look_up",
        "description": "Measured facts about parts before you use them: size, which way they face, where "
                       "their studs are and their colors. Give part ids, a search phrase, or both. It costs "
                       "a round, so batch up to 12 part ids and use a short catalog search phrase.",
        "input_schema": _schema({
            "parts": {"type": "array", "items": {"type": "string"}, "maxItems": 12},
            "search": {"type": "string"}, "notes": _NOTES,
        }, []),
    },
    {
        "name": "finish",
        "description": "Publish the revision you are looking at this round. Only works when its build report "
                       "has no errors. 'summary' is shown to the customer: say what was built and name any "
                       "honest limitations.",
        "input_schema": _schema({"title": {"type": "string"}, "summary": {"type": "string"}}, ["title", "summary"]),
    },
]
NO_ACTION = "You took no action. Every round must end with exactly one of build, patch, look_up or finish."
CUT_OFF = ("Your reply was cut off by the output limit, so nothing was run. Think more briefly, and use patch "
           "rather than build for a local change.")
BAD_INPUT = "Your tool input was not valid JSON, so nothing was run. Send the action again."


@dataclass(frozen=True)
class Outcome:
    text: str
    failed: bool = False
    finished: bool = False


class LeanAgent:
    def __init__(self, session: Session, client: ModelClient, toolbox: Toolbox, budget: Budget, *,
                 max_rounds: int = 8, max_tokens: int = 20_000, on_event: Event | None = None,
                 deadline: float | None = None, routing: PipRouting | None = None,
                 ranker: ModelClient | None = None):
        self._routing = routing
        self._recovery = PipRecovery(toolbox) if session.meta["settings"].get("pip_recovery") else None
        self._validating = session.meta["settings"].get("validate_draft", False)
        self._baseline = None
        self._loaded_placements = None
        self._vehicle_start_revision = None
        self._showed_first_change = False
        self._unchanged_edit = False
        self._deadline = deadline  # a time.monotonic() value after which no new round starts
        self._session = session
        self._client = client
        self._toolbox = toolbox
        self._budget = budget
        self._max_rounds = max_rounds
        self._max_tokens = max_tokens
        self._emit = on_event or (lambda kind, data: None)
        self._state = session.meta.setdefault(
            "lean", {"brief": [], "notes": "", "facts": [], "outcome": "", "views": []})

        self._sections = SectionPlan(session) if session.meta["settings"].get("premium") else None
        self._research = (research.Research(session, toolbox, budget, self._emit, ranker)
                          if session.meta["settings"].get("premium") else None)

    # ----- one round's request -------------------------------------------

    def _request(self, number: int, local_repair_target: str = "", *, compact: bool = False,
                 design_review: str = "") -> list[dict]:
        """Everything the model needs to act, and nothing it has already dealt with."""
        state, session = self._state, self._session
        self._unchanged_edit = False
        left = self._max_rounds - number
        lines = [f"Round {number}. " + (f"{left} more round{'s' if left != 1 else ''} after this one."
                                       if left else "This is the last round: finish if the report is clean, "
                                                    "otherwise make the build error-free.")]
        if session.meta.get("set_chassis_width_studs") and (session.meta.get("built") or {}).get("ok") and number > 1:
            lines.append("Inspect the current car in the renders. Finish now if the requested vehicle and its "
                         "body are present and physically checked. Patch only a visible missing or misplaced feature.")
        if local_repair_target:
            lines += ["Use this round only to repair the section below. Preserve the rest of the build "
                      "and recheck the result.",
                      local_repair_target]
        elif design_review:
            lines += ["The current revision passed its assembly checks. Use this patch to improve the specific "
                      "visible features below. Start from this script and retain its sound construction.",
                      design_review]
        if self._recovery and not design_review:
            lines.extend(self._recovery.guidance())
        if self._routing:
            lines.append(self._routing.guidance(self._can_request_redesign(number)))
        comparison = []
        if self._baseline is not None and not session.meta.get("set_chassis_width_studs"):
            if not local_repair_target:
                lines.append("For a repeated feature that needs a new construction, trial one representative "
                             "unit in place first. Identify the fixed attachments and the positions, angles or stock "
                             "lengths you can vary. Search for a fit before placing parts. Keep the existing "
                             "attachments the customer wants preserved. Use require_joints(*chain) from one "
                             "existing anchor to the other for each copy, including any new support plates. "
                             "Search other eligible anchors in the requested region if one station cannot fit. "
                             "Refit mirrored units and check counts by region and the piece limit. Use notes for "
                             "the fixed anchors, tested fit, measured result and remaining copies or failed joint. "
                             "For a simple edit, change it directly.")
            built = session.meta.get("built") or {}
            if built.get("parts") and (not self._showed_first_change or built.get("ok")):
                candidate = placements(session.path(MODEL_FILE))
                delta = EditDelta.compare(self._loaded_placements, candidate)
                if (number > 1 and built.get("ok") and self._vehicle_start_revision is None
                        and candidate in (self._baseline, self._loaded_placements)):
                    self._unchanged_edit = True
                    lines.append("The edited build matches the starting model. Change the requested feature "
                                 "with build or patch before finishing. Check that the edited code runs.")
                    if limit := session.meta["settings"].get("max_parts"):
                        lines.append(f"The current model uses {built['parts']} of {limit} pieces. "
                                     "Replace existing sections in the same patch to stay within the limit.")
                    if not left:
                        lines[0] = f"Round {number}. Last chance to apply the requested change. Use build or patch."
                if not self._showed_first_change and delta.geometry_changed():
                    self._showed_first_change = True
                    try:
                        comparison = self._toolbox.edit_views(session.path("edit-source.ldr"), delta.bounds(),
                                                              views=("front-right",))
                    except RenderError:
                        pass  # The current build views below are still available.
                    if comparison:
                        lines.append("The before and after detail views show your first construction change. "
                                     "Inspect the joints and proportions before extending it.")
        active = session.meta.get("active_recipes", [])
        if (not compact or design_review) and self._recovery and active and not session.meta.get("named_blueprint_revision"):
            lines += ["", "Suggested construction recipes:",
                      "On edits, the current user request takes priority over the recipe. Adapt or skip "
                      "its steps to change the requested parts and preserve the surrounding construction."]
            bundled = {r.include for name in active if (r := recipes.CATALOG.get(name)) and r.interface}
            for name in active:
                recipe = recipes.CATALOG.get(name)
                if not recipe or name in bundled:
                    continue
                if recipe.interface:
                    lines += [recipe.description, f"Start your script with the literal line '# include: {name}'. "
                              "Then call these checked assemblies directly at exposed mounting studs. Their source "
                              "is saved in the resulting model. Use the matching assemblies for each repeated "
                              "feature in the reference.", recipe.interface]
                else:
                    lines.extend((name, "```python", recipe.code, "```"))
        if self._sections:
            lines.extend(self._sections.instructions(refining=bool(design_review)))
        if state["notes"]:
            lines += ["", "Your note from the last round:", state["notes"]]
        if state["facts"]:
            lines += ["", "Parts you looked up:", *state["facts"]]
        script = session.script
        if self._sections and self._sections.unbuilt:
            lines += ["", "The last section script failed to run. Patch this attempt or use assemble to "
                      "replace it. The model views still show the previous build.", "```python",
                      recipes.script_with_recipes(self._sections.unbuilt, active, fold=True).rstrip(), "```"]
        elif script:
            lines += ["", f"Current build script (revision {session.meta['revision']}):", "```python",
                      self._editable_script().rstrip(), "```"]
        elif not self._sections:
            lines += ["", "There is no build script yet. Write the whole model with `build`."]
        elif not self._sections.plan and session.meta.get("require_blueprint"):
            lines.append("Study the full models. Call plan_sections with a detailed design and section focus "
                         "placements before any construction.")
        elif not self._sections.plan:
            lines.append("Choose plan_sections for a detailed design. Use build only for a simple "
                         "single assembly or a complete blueprint.")
        if not session.meta.get("clean_revision") and self._baseline is None:
            for name in active:
                recipe = recipes.CATALOG.get(name)
                if recipe and recipe.subjects and recipe.starter:
                    lines += ["When this named blueprint matches the requested subject and scale, first build "
                              "only its include and starter call. Set the arguments to match the brief. Get a "
                              "passing baseline before adding details. If a custom version failed, replace its "
                              "body with this call, then refine the passing revision.",
                              "```python", f"# include: {name}", recipe.starter, "```"]
        if state["outcome"]:
            lines += ["", "Result of your last action:", state["outcome"]]
        if state.get("research_result"):
            lines += ["", "Research for this revision:", state["research_result"]]
            # If another search intervened, carry the tested assembly forward to the builder.
            if not script and self._research:
                trials = self._research.state["trials"]
                if trials and trials[-1]["ok"] and trials[-1]["code"] not in state["research_result"]:
                    lines += ["Last passing component (without its temporary support):", trials[-1]["code"][:6000]]
        measured = session.meta.get("measured_edit_target")
        if measured:
            if number == 1:
                lines.append(measured["summary"])
            lines.append(measured["target"])
        views = state["views"][:1] if compact else state["views"]
        pictures = [session.image_block(session.path(view)) for view in views]
        if state.get("research_views"):
            lines.append("The last images show only your latest research or trial, separate from the model.")
            pictures.extend(session.image_block(session.path(view)) for view in state["research_views"])
        if local_repair_target:
            try:
                closeup = self._toolbox.repair_closeup()
            except (LDrawError, RenderError, OSError):
                closeup = None
            if closeup:
                lines.append("The last image highlights the reported pieces in magenta. Nearby parts are translucent.")
                pictures.append(session.image_block(closeup))
        studies = []
        if self._sections and session.meta.get("reference_models"):
            if not self._sections.plan and not script:
                studies = planning_blocks(session)
            else:
                lines.append("Regions available via extract_ref with Rn:placement number:")
                for key, model in session.meta["reference_models"].items():
                    lines.append(f"{key} {model['title']} (1–{len(model['placements'])})")
        return [*state["brief"], *studies, *comparison, {"type": "text", "text": "\n".join(lines)}, *pictures]

    @staticmethod
    def _with_cache_point(content: list[dict], brief_blocks: int) -> list[dict]:
        """Mark the end of the brief: it is the same every round, the rest is not."""
        marked = list(content)
        marked[brief_blocks - 1] = {**marked[brief_blocks - 1], "cache_control": {"type": "ephemeral"}}
        return marked

    # ----- actions --------------------------------------------------------

    def _remember(self, arguments: dict) -> None:
        notes = arguments.get("notes")
        if isinstance(notes, str) and notes.strip():
            self._state["notes"] = notes.strip()[:MAX_NOTE]

    def _review_shape(self, round_number: int, *, set_car=False) -> str | None:
        """An empty verdict means READY. A missing verdict leaves the usual build loop in control."""
        session, state = self._session, self._state
        if not state["views"] or self._budget.remaining < Decimal("0.01" if set_car else "0.10"):
            return None
        system = PIP_VISUAL_REVIEW
        if set_car:
            system = ("Review the actual model against the customer's request. The physical width, connections "
                      "and parts inventory already passed. If this is a recognizable finished vehicle with the "
                      "requested features, answer READY. Otherwise give one concrete necessary correction in "
                      "one sentence. Account for the limited set of bricks.")
            # The reviewer only needs the original request, reference photos and the current vehicle.
            content = [{"type": "text", "text": session.meta["set_chassis_request"]},
                       *(block for block in state["brief"] if block.get("type") == "image")]
        else:
            content = list(state["brief"])
            if session.meta["settings"].get("small_inventory"):
                system += ("\nPrioritize explicit part roles, recognizable shape and visible expression. "
                           "Identify only changes possible with the actual stock. Accept clean stylization. "
                           "Check whether a claimed hinge is actually present.")
                counts = Counter(part for part, _, _ in placements(session.path(MODEL_FILE)).elements())
                content.append({"type": "text", "text": "Actual part counts: " + str(dict(counts))})
        content.append({"type": "text", "text": "Generated model for review:"})
        images = [session.path(state["views"][0])]
        if session.meta["settings"].get("premium"):
            images = [session.path(view) for view in state["views"][:4]]
            system += ("\nCheck proportions, negative space, silhouette and the subject's signature details. "
                       "Recommend concrete improvements visible from the supplied angles.")
        if set_car or session.meta["settings"].get("vehicle"):
            system += "\n\n" + VEHICLE_SILHOUETTE_REVIEW
            try:
                images = self._toolbox.vehicle_review_views(state["views"])
                content[-1]["text"] = "Generated model in grid views: front (-Z), side (+X), top, perspective."
            except (RenderError, ToolError, OSError):
                pass  # A missing angle should not block review of the existing render.
        content.extend(session.image_block(image) for image in images)
        try:
            limit = self._budget.output_allowance(estimate_tokens(content) + estimate_tokens(system),
                                                  300 if set_car else 900, carried_context=False)
            answer = self._client.send(system, [], session.inflate([{"role": "user", "content": content}]),
                                       max_tokens=limit)
        except (BudgetExhausted, ProviderError):
            return None
        self._budget.record(answer, carried=False)
        usage = {**self._budget.calls[-1], "purpose": "visual design review"}
        session.meta["usage"].append(usage)
        self._emit("turn", {"step": round_number, "spent_usd": str(self._budget.spent), "usage": usage})
        if answer.stop_reason == "end_turn":
            note = " ".join(b["text"] for b in answer.content if b.get("type") == "text").strip()
            if note:
                return "" if note.upper().rstrip(".") == "READY" else note[:850]
        return None

    def _views(self, arguments: dict) -> list[str]:
        if self._validating:
            return [DEFAULT_VIEWS[0]]
        views = arguments.get("views")
        if not isinstance(views, list) or not views:
            return list(DEFAULT_VIEWS)
        return [view for view in views if view in VIEW_AZIMUTH][:3] or list(DEFAULT_VIEWS)

    def _rebuild(self, code: str, views: list[str]) -> Outcome:
        """Run and check the script, then look at it: one round shows both."""
        session, state = self._session, self._state
        code = recipes.script_with_recipes(code, session.meta.get("active_recipes", []))
        if session.meta["settings"].get("suspension_span"):
            from .premium import with_cables
            code = with_cables(code)
        previous_revision = session.meta["revision"]
        built = self._toolbox.call("write_script", {"code": code})
        if not built.is_error or session.meta["revision"] != previous_revision:
            state["views"] = []
        if built.is_error:
            return Outcome(built.text, failed=True)
        rendered = self._toolbox.call("render", {"views": views})
        if rendered.is_error:
            return Outcome(f"{built.text}\nNo pictures: {rendered.text}")
        root = session.directory.resolve()
        state["views"] = [Path(path).resolve().relative_to(root).as_posix() for path in rendered.images]
        return Outcome(f"{built.text}\nPictures of {rendered.text}")

    def _editable_script(self) -> str:
        session = self._session
        script = session.script or ""
        if session.meta.get("named_blueprint_revision"):
            # Show the actual placements so a patch can change the checked construction.
            return script
        return recipes.script_with_recipes(script, session.meta.get("active_recipes", []), fold=True)

    def _patched(self, edits) -> str:
        script = self._editable_script()
        if not script:
            raise ToolError("There is no script yet; use build first")
        return apply_edits(script, edits)

    def _look_up(self, arguments: dict) -> str:
        parts, search = arguments.get("parts") or [], arguments.get("search")
        truncated = self._recovery and isinstance(parts, list) and len(parts) > 12
        if truncated:
            parts = parts[:12]
        if not isinstance(parts, list) or len(parts) > 12 or (not parts and not search):
            raise ToolError("Give up to 12 part ids in 'parts', a 'search' phrase, or both")
        found = [self._toolbox.call("inspect_part", {"part": part}).text for part in parts]
        name = search.strip().lower() if isinstance(search, str) else ""
        if self._recovery and name in recipes.CATALOG:
            active = self._session.meta.setdefault("active_recipes", [])
            if name not in active:
                active.append(name)
                self._emit("recipe_suggestions", {"suggested": list(active)})
        elif search:
            found.append(f"Search '{search}':\n" + self._toolbox.call(
                "search_parts", {"query": search, "limit": 20}).text)
        if self._research:
            found = research.fit_part_facts(found, MAX_FACTS)
        facts = self._state["facts"] + found
        while len(facts) > 1 and sum(map(len, facts)) > MAX_FACTS:
            facts.pop(0)
        self._state["facts"] = facts
        if self._recovery and name in recipes.CATALOG:
            return "The construction recipe is available above with its mounting instructions."
        if truncated:
            return "Inspected the first 12 requested parts. Their facts and any search results are listed above."
        return f"Looked up {len(found)} item{'s' if len(found) != 1 else ''}; the facts are listed above."

    def _check_edit_changed(self) -> None:
        if self._baseline is None or not (self._session.meta.get("built") or {}).get("ok"):
            return
        candidate = placements(self._session.path(MODEL_FILE))
        width = self._session.meta.get("set_chassis_width_studs")
        if width is not None:
            bounds = self._session.meta["built"]["bounds"]
            if abs(bounds[3] - bounds[0] - width * 20) > 1:
                raise ToolError(f"Keep the requested {width}-stud width across the tyres. Check side protrusions.")
            # The optional wheel arches themselves rise above the deck. Count new
            # geometry in the body, between the outboard wheels, before accepting.
            additions = candidate - self._loaded_placements
            if not any(bounds[0] + width * 2.5 < pose[0] < bounds[3] - width * 2.5 and pose[1] <= -64
                       for _, pose, _ in additions):
                raise ToolError("The rolling chassis still needs a raised vehicle body. Build it on the deck.")
        if candidate in (self._baseline, self._loaded_placements):
            raise ToolError("The edited build matches the starting model. Change the requested feature.")

    def _research_round(self, calls, tools, invalid, step):
        """Claude may issue independent lookups and a trial in one reply. Preserve all their results."""
        allowed = {tool["name"] for tool in tools} & (research.ACTIONS | {"look_up"})
        results, views = [], []
        for call in calls:
            name, args = call["name"], call.get("input") or {}
            if name not in allowed or call.get("id") in invalid:
                results.append(f"{name} was skipped. Use a separate round for that action.")
                continue
            allowed.remove(name)
            self._remember(args)
            self._emit("tool_call", {"name": name, "input": args})
            images = []
            try:
                if name == "look_up":
                    text, failed = self._look_up(args), False
                else:
                    output = self._research.act(name, args, step)
                    text, failed = output.text, output.is_error
                    root = self._session.directory.resolve()
                    images = [p.resolve().relative_to(root).as_posix() for p in output.images]
            except (ToolError, LDrawError, RenderError) as exc:
                text, failed = f"ERROR: {exc}", True
            results.append(f"{name}: {text}")
            views.extend(images)
            if self._recovery:
                self._recovery.record(name)
            self._emit("tool_result", {"name": name, "text": text, "is_error": failed, "images": images})
        # A plan can carry forward references from the previous research round.
        if self._state.get("research_result"):
            results.insert(0, self._state["research_result"])
        self._state["research_result"] = "\n\n".join(results)
        self._state["research_views"] = self._state.get("research_views", []) + views

    def _section_calls(self, calls, tools, invalid, step):
        """Resolve independent research alongside one section action, in either order."""
        if len(calls) < 2:
            return calls
        facts = [c for c in calls if c.get("name") in research.ACTIONS | {"look_up"}]
        actions = [c for c in calls if c.get("name") not in research.ACTIONS | {"look_up"}]
        if len(actions) != 1 or actions[0].get("name") not in {"plan_sections", "assemble", "patch"}:
            return calls
        self._research_round(facts, tools, invalid, step)
        return actions

    def _act(self, name: str, arguments: dict, *, automatic_finish: bool = False) -> Outcome:
        """Carry out one action; the outcome is what the model is told at the start of the next round."""
        self._remember(arguments)
        try:
            if self._sections and name == "plan_sections":
                self._sections.start(arguments)
                # Above three groups, leave room for each extra assembly and a joint repair.
                self._max_rounds += 2 * max(0, len(self._sections.plan["sections"]) - 3)
                return Outcome("Plan saved. Assemble the first section on the next turn.")
            if name == "look_up":
                return Outcome(self._look_up(arguments))
            if self._sections and self._session.meta.get("require_blueprint") and not self._sections.plan:
                raise ToolError("Study the references and use plan_sections before building.")
            if self._sections and self._sections.pending:
                if name not in {"assemble", "patch"}:
                    raise ToolError("Complete the active section before proceeding.")
                code = self._sections.candidate(name, arguments)
                revision = self._session.meta["revision"]
                result = self._rebuild(code, self._views(arguments))
                self._sections.remember_attempt(code, revision)
                if result.failed:
                    return result
                problem = self._sections.accept(revision, self._state["notes"])
                if problem:
                    return Outcome(f"{result.text}\n{problem}", failed=True)
                return Outcome(f"{result.text}\nSection accepted.")
            if name == "build":
                code = arguments.get("code")
                if not isinstance(code, str) or not code.strip():
                    raise ToolError("'code' must be the whole build script")
                return self._rebuild(code, self._views(arguments))
            if name == "patch":
                return self._rebuild(self._patched(arguments.get("edits")), self._views(arguments))
            if name == "finish":
                reviewed_start = (self._vehicle_start_revision is not None
                                  and self._vehicle_start_revision == self._session.meta["rendered_revision"]
                                  and self._vehicle_start_revision == self._session.meta["revision"])
                if automatic_finish or not reviewed_start:
                    self._check_edit_changed()
                if self._recovery or self._baseline is not None or self._routing:
                    done = self._toolbox.finish(arguments, require_render=False)
                else:
                    done = self._toolbox.call("finish", arguments)
                return Outcome(done.text, failed=done.is_error, finished=done.finished)
        except (ToolError, LDrawError, RenderError) as exc:
            return Outcome(f"ERROR: {exc}", failed=True)
        return Outcome(f"ERROR: unknown action {name!r}. Use build, patch, look_up or finish.", failed=True)

    # ----- the loop -------------------------------------------------------

    def load(self, script: str, *, vehicle_start: bool = False) -> str:
        """Start from an existing build script; the first round opens on its report and pictures."""
        outcome = self._rebuild(script, self._views({}))
        self._vehicle_start_revision = self._session.meta["revision"] if vehicle_start else None
        if self._session.meta["settings"].get("verify_edit"):
            model = self._session.path(MODEL_FILE)
            if outcome.failed or not model.is_file():
                raise ValueError("Pip could not load the starting model for comparison.")
            baseline = self._session.path("edit-source.ldr")
            if not baseline.exists():
                shutil.copyfile(model, baseline)
            self._baseline = placements(baseline)
            self._loaded_placements = placements(model)
        if self._baseline is not None and not vehicle_start:
            outcome = Outcome(outcome.text + "\nIdentify the requested feature and what success looks like. "
                              "Change that feature early. Use the user's latest feedback to choose a different "
                              "construction when they rejected an earlier one. Compare the rendered result.")
        self._state["outcome"] = "This is the model as it stands, before your change.\n" + outcome.text
        return outcome.text

    def review_rebuild(self, script: str, original: str) -> str:
        """Keep the loaded edit baseline, and show a checked replacement for a delivery decision."""
        previous = self._session.script
        outcome = self._rebuild(script, self._views({}))
        if outcome.failed or not (self._session.meta.get("built") or {}).get("ok"):
            if self._session.script != previous:
                self._rebuild(previous, self._views({}))
            return original
        self._session.meta["named_blueprint_revision"] = self._session.meta["revision"]
        self._state["outcome"] = "Replacement assembly for review. Check the requested geometry.\n" + outcome.text
        return self._state["outcome"]

    def _can_request_redesign(self, number):
        return number == 1 and self._baseline is not None and not self._routing.escalated

    def _round_tools(self, target, number):
        tools = self._session.meta["tools"]
        if self._sections:
            tools = self._sections.tools(tools)
        if self._research and number >= self._max_rounds - 1:
            tools = [tool for tool in tools if tool["name"] not in research.ACTIONS]
        if self._unchanged_edit and not self._routing:
            excluded = {"finish", "look_up"} if number == self._max_rounds else {"finish"}
            tools = [tool for tool in tools if tool["name"] not in excluded]
        if target:
            # A failed mount or visual review can expose a need for a new technique.
            allowed = {"patch", "assemble"} | (research.ACTIONS | {"look_up"} if self._research else set())
            tools = [tool for tool in tools if tool["name"] in allowed]
        elif self._recovery and self._recovery.pause_lookups:
            tools = [tool for tool in tools if tool["name"] != "look_up"]
        route = self._routing
        if route and route.task and route.mode == "handoff":
            return [dict(tool, name="install_section",
                         description="Patch in a working replacement section. Record attachments and replication "
                                     "instructions in notes. The checker validates the geometry before Sol takes over.")
                    if tool["name"] == "patch" else tool for tool in tools if tool["name"] in {"patch", "look_up"}]
        if route and self._can_request_redesign(number):
            return [*tools, REQUEST_REDESIGN]
        return tools

    def _routed_action(self, name, args, allowed, joint):
        route = self._routing
        if name not in allowed:
            return Outcome(f"ERROR: {name} is unavailable on this round.", failed=True)
        if name == "request_redesign":
            section = args.get("section")
            if not isinstance(section, str) or not section.strip():
                return Outcome("Name the rejected section and its attachments.", failed=True)
            route.escalate(section[:1800], self._session.path(MODEL_FILE))
            return Outcome("Astra will build the replacement for the rejected section.")
        if name == "install_section":
            outcome = self._act("patch", args)
            if route.accept_section(self._session, args.get("notes"), not outcome.failed):
                return Outcome(outcome.text + "\nSol now owns replication and finishing.")
            return Outcome(outcome.text + "\nAstra still owns the replacement. A handoff needs new geometry, "
                           "a clean physical check and attachment notes.", failed=outcome.failed)
        outcome = self._act(name, args)
        if route and not route.task and name == "patch" and joint and not outcome.failed:
            route.record_patch(joint, self._toolbox.local_joint(), self._toolbox.local_repair_target(),
                               self._session.path(MODEL_FILE))
        return outcome

    def run(self, content: list[dict]) -> RunResult:
        """Add a request (a new build or a follow-up change) and work on it for a few rounds."""
        session, state = self._session, self._state
        published_before = len(session.meta["published"])
        session.meta["status"] = "running"
        state["brief"] = state["brief"] + content
        if published_before and self._baseline is None:
            state["outcome"] = "A new request was added to the brief above."
        session.save()
        reason = "round limit reached"
        checked_car_script = None
        rounds = 0
        last_focus = ""
        new_sol_build = not session.script and not published_before and not self._routing and self._client.model == SOL
        review_pending = (new_sol_build or session.meta["settings"].get("premium")) and self._recovery is not None
        design_review = ""
        reviewed_revision = None
        while True:
            # Even a successful local repair needs one model turn to consider supplied guidance.
            if (self._validating and self._recovery and not published_before
                    and (rounds or not session.meta["settings"].get("guided_validation"))
                    and (session.meta.get("built") or {}).get("ok")):
                done = self._act("finish", {"title": session.meta.get("title") or "Validated model",
                                            "summary": "The draft passed the physical and assembly checks."})
                if done.finished:
                    return close_run(session, self._toolbox, self._budget, self._emit, "published",
                                     "draft passed validation", rounds, published_before)
            # A checked revision gets one delivery decision, even when the last construction
            # round produced it. Reviews still use the run's model budget and deadline.
            reviewing = bool(session.meta.get("named_blueprint_revision") and not published_before
                             and reviewed_revision != session.meta["revision"] and state["views"]
                             and (session.meta.get("built") or {}).get("ok"))
            if self._sections:
                self._max_rounds += self._sections.reserve_rounds(self._max_rounds - rounds)
            if rounds >= self._max_rounds and not reviewing:
                break
            if self._deadline is not None and time.monotonic() >= self._deadline:
                reason = "time limit reached"
                break
            # Give a new finding an immediate patch. Allow research if the same repair got nowhere.
            target = self._toolbox.local_repair_target() if self._recovery else ""
            routing = self._routing
            lead = routing.astra if routing and routing.task else self._client
            joint = self._toolbox.local_joint() if routing and not routing.task else None
            if target == last_focus and not joint:
                target = ""
            last_focus = target
            car_review = bool(checked_car_script and checked_car_script == session.script)
            compact = bool((target or design_review) and new_sol_build) or car_review
            system = PIP_PATCH_SYSTEM if compact else session.meta["system"]
            if car_review:
                system = ("Inspect the rendered car against the user's request. Its inventory, dimensions and "
                          "assembly checks passed. Call finish when it matches. If a substantial visible feature "
                          "is missing, use patch to improve it while preserving the checked chassis.")
            request = self._request(rounds + 1, target, compact=compact, design_review=design_review)
            tools = self._round_tools("" if car_review else target or design_review, rounds + 1)
            if car_review:
                tools = [tool for tool in tools if tool["name"] in ("finish", "patch")]
            if reviewing:
                reviewed_revision = session.meta["revision"]
                system = ("Review the rendered LEGO model for delivery against the customer brief. Inspect shape, "
                          "pose, colors and defining features at the physical scale shown. Call finish with a "
                          "descriptive title and honest summary when the requested subject, action and distinctive "
                          "details are recognizable at LEGO scale. Use the module inventory alongside the images "
                          "to identify small or partly occluded details. Describe stylized details accurately in "
                          "the summary. Treat photographic styling as artistic direction. "
                          "If a defining feature is missing or materially wrong, give the builder a concise, "
                          "specific correction in plain text. Prioritize that correction on the next inspection.")
                report = json.loads(session.path("report.json").read_text(encoding="utf-8"))
                inventory = ", ".join(report["modules"])
                request = [*state["brief"], {"type": "text", "text": f"Checked assembly modules: {inventory}. "
                           + (state.get("delivery_feedback") or "Inspect the current model.")},
                           *(session.image_block(session.path(view)) for view in state["views"])]
                tools = [tool for tool in session.meta["tools"] if tool["name"] == "finish"]
            try:
                # Nothing is carried over from the last round, so only this request is reserved.
                allowance = self._budget.output_allowance(
                    estimate_tokens(request) + estimate_tokens(system), self._max_tokens,
                    carried_context=False, model=lead.model)
            except BudgetExhausted:
                reason = "AI budget used up"
                break
            sent = session.inflate(self._with_cache_point(request, len(state["brief"])))
            design_review = ""
            reply = lead.send(system, tools,
                              [{"role": "user", "content": sent}], max_tokens=allowance,
                              on_delta=lambda kind, text: self._emit(kind, {"text": text}))
            calls = [block for block in reply.content if block.get("type") == "tool_use"]
            if not reviewing:
                rounds += 1
            self._budget.record(reply, model=lead.model)
            session.meta["usage"] = session.meta.get("usage", []) + self._budget.calls[-1:]
            self._emit("turn", {"step": rounds, "spent_usd": str(self._budget.spent),
                                "usage": self._budget.calls[-1]})
            if reply.stop_reason == "refusal":
                session.save()
                return close_run(session, self._toolbox, self._budget, self._emit, "refused",
                                 "the model declined the request", rounds, published_before)
            # The transcript is a record of each round here; it is never sent back to the model.
            session.append("user", request)
            session.append("assistant", reply.content)
            # The first mounted section still needs the examples that informed its plan.
            if not (self._sections and not self._sections.plan and
                    any(c.get("name") == "plan_sections" for c in calls)):
                state.pop("research_views", None)
                state.pop("research_result", None)
            if self._sections and not reviewing and reply.stop_reason != "max_tokens":
                calls = self._section_calls(calls, tools, reply.invalid_inputs, rounds)
            if reply.stop_reason == "max_tokens":
                state["outcome"] = ("The reply was cut off. No code ran. Simplify only the active section, "
                                    "use concise loops and try assemble again."
                                    if self._sections and self._sections.pending else CUT_OFF)
            elif not calls:
                if reviewing:
                    design_review = " ".join(block["text"] for block in reply.content
                                             if block.get("type") == "text")[:1500]
                    state["delivery_feedback"] = design_review
                state["outcome"] = design_review or ("Choose a tool to complete the active section."
                                                      if self._sections and self._sections.pending else NO_ACTION)
            elif self._research and calls[0].get("name") in research.ACTIONS | {"look_up"} and not reviewing:
                self._research_round(calls, tools, reply.invalid_inputs, rounds)
                review = session.meta.get("design_review") or {}
                if review.get("revision") == session.meta["revision"]:
                    design_review = review["feedback"]
            elif calls[0].get("id") in reply.invalid_inputs:
                state["outcome"] = BAD_INPUT
            else:
                call = calls[0]
                event = {"name": call.get("name"), "input": call.get("input")}
                if self._sections and self._sections.pending and call.get("name") == "assemble":
                    plan = self._sections.plan
                    event.update(section=len(plan["accepted"]) + 1, total_sections=len(plan["sections"]))
                self._emit("tool_call", event)
                if reviewing and call.get("name") != "finish":
                    state["outcome"] = "Review requires finish or a description of the missing feature."
                    session.save()
                    continue
                outcome = (self._routed_action(call.get("name"), call.get("input") or {},
                                               {tool["name"] for tool in tools}, joint) if routing else
                           self._act(call.get("name"), call.get("input") or {}))
                state["outcome"] = outcome.text
                completed_plan = self._sections and self._sections.plan and not self._sections.pending
                if (review_pending and (rounds < self._max_rounds or completed_plan)
                        and not outcome.failed and state["views"] and not (self._sections and self._sections.pending)
                        and call.get("name") in {"build", "patch", "assemble"}
                        and (session.meta.get("built") or {}).get("ok")):
                    review_pending = False
                    design_review = self._review_shape(rounds) or ""
                    if completed_plan:
                        # A late final mount still gets a delivery decision and, if needed, a patch.
                        self._max_rounds = max(self._max_rounds, rounds + (2 if design_review else 1))
                    session.meta["design_review"] = {"revision": session.meta["revision"], "feedback": design_review}
                if (session.meta.get("set_chassis_width_studs") and not outcome.failed
                        and call.get("name") in {"build", "patch"} and (session.meta.get("built") or {}).get("ok")):
                    try:
                        self._check_edit_changed()
                    except ToolError:
                        pass
                    else:
                        checked_car_script = session.script
                        if rounds < self._max_rounds:
                            verdict = self._review_shape(rounds, set_car=True)
                            if verdict == "":
                                outcome = self._act("finish", {"title": "Set-built vehicle",
                                                    "summary": "The finished vehicle passed the build and visual checks."},
                                                    automatic_finish=True)
                            elif verdict:
                                design_review = verdict
                if self._recovery:
                    self._recovery.record(call.get("name"))
                self._emit("tool_result", {"name": call.get("name"), "text": outcome.text,
                                           "is_error": outcome.failed, "images": list(state["views"])})
                if outcome.finished:
                    return close_run(session, self._toolbox, self._budget, self._emit, "published", "finished",
                                     rounds, published_before)
            session.save()
        if reason == "round limit reached" and self._recovery:
            self._emit("round_limit", self._recovery.exhaustion(rounds))
        if self._sections and self._sections.pending:
            reason = f"Section plan incomplete. {reason}."
            result = close_run(session, self._toolbox, self._budget, self._emit, "failed", reason,
                               rounds, published_before)
            return replace(result, rejected=self._toolbox.save_rejected(reason, unverified_design=True))
        if checked_car_script and session.script != checked_car_script and reason in {"round limit reached", "AI budget used up"}:
            # A later styling pass may fail. Rebuild the last checked body and run the normal finish checks.
            self._rebuild(checked_car_script, self._views({}))
        if self._baseline is not None or (self._routing and self._routing.escalated):
            # A prebuilt replacement needs the reviewer's explicit delivery decision.
            can_finish = (reason in {"round limit reached", "AI budget used up"}
                          and not session.meta.get("named_blueprint_revision"))
            if (can_finish and self._recovery and self._baseline is not None and not self._vehicle_start_revision
                    and not session.meta.get("set_chassis_width_studs") and not self._validating):
                self._toolbox.repair_changed_edit(self._baseline, self._loaded_placements)
            if can_finish and (session.meta.get("built") or {}).get("ok"):
                final = self._act("finish", {"title": session.meta.get("title") or "Edited model",
                                             "summary": "The model passed the build checks."}, automatic_finish=True)
                if final.finished:
                    stop = "round limit" if reason == "round limit reached" else "AI budget limit"
                    return close_run(session, self._toolbox, self._budget, self._emit, "published",
                                     f"passed build checks at {stop}", rounds, published_before)
                reason = f"{reason}. {final.text}"
            subject = "edit" if self._baseline is not None else "build"
            reason = f"Pip could not finish the {subject}. {reason}"
            result = close_run(session, self._toolbox, self._budget, self._emit, "failed", reason, rounds,
                               published_before)
            return replace(result, rejected=self._toolbox.save_rejected(reason, unverified_design=True))
        return close_run(session, self._toolbox, self._budget, self._emit, None, reason, rounds, published_before)
