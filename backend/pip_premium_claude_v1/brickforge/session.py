"""One generation session: the tools the model can call, the drafts it has produced, and the final export."""
from __future__ import annotations

import base64
import json
import os
import time

import numpy as np

from . import STUD, PLATE
from . import catalog
from .ldraw import library, colour_name
from .model import Model, part_world_aabb
from .sandbox import keep_measurements, run_script
from .validate import analyze, format_report, part_connectors, KINDS

VIEW_NAMES = ["front-left", "front-right", "back-left", "back-right", "front", "back", "left", "right", "top"]
DEFAULT_VIEWS = ["front-left", "right", "back-right", "top"]


def _tool(name, description, props, required):
    return {"name": name, "description": description, "eager_input_streaming": True,
            "input_schema": {"type": "object", "properties": props, "required": required}}


TOOLS = {
    "find_parts": _tool(
        "find_parts",
        "Search the catalogue of real LEGO elements by keywords, e.g. 'curved slope 2x2', 'bracket', 'eye', 'clip', "
        "'wing 3x8', 'wheel'. Returns id, name, cell size, facing and connector notes, most common parts first. "
        "Give color to list only parts actually produced in that colour.",
        {"query": {"type": "string"}, "color": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    "measure_part": _tool(
        "measure_part",
        "Exact data for one part id: size, where its studs and other connectors are (cell coordinates at rot=0) and "
        "which way they point, and the colours it is made in.",
        {"part": {"type": "string"}}, ["part"]),
    "find_references": _tool(
        "find_references",
        "Search the construction reference library (assemblies taken from official LEGO sets and documented building "
        "techniques) by subject or technique, e.g. 'bird wing', 'eye', 'car wheel arch', 'tree', 'ball joint leg'.",
        {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    "inspect_assembly": _tool(
        "inspect_assembly",
        "Show one reference assembly from find_references in detail.",
        {"id": {"type": "string"}}, ["id"]),
    "build": _tool(
        "build",
        "Run a complete construction script. Returns script errors, the physical check (collisions, unattached "
        "parts, stability) and, in visual mode, rendered views of the result. The script becomes the current draft.",
        {"code": {"type": "string", "description": "The full construction script (Python)."}}, ["code"]),
    "repair": _tool(
        "repair",
        "Edit the current draft's script by exact text replacement, then rebuild and re-check it. Each `old` must "
        "occur exactly once in the current script (include enough surrounding text to be unique); `new` replaces it "
        "(empty string deletes). Use this for fixes and refinements instead of resubmitting the whole script.",
        {"edits": {"type": "array", "items": {"type": "object", "properties": {
            "old": {"type": "string"}, "new": {"type": "string"}}, "required": ["old", "new"]}}}, ["edits"]),
    "render": _tool(
        "render",
        "Render the current draft from chosen angles: any of front-left, front-right, back-left, back-right, front, "
        "back, left, right, top. Use it for angles the build result did not show.",
        {"views": {"type": "array", "items": {"type": "string"}}}, ["views"]),
    "compare": _tool(
        "compare",
        "Get an independent critique of the current draft: a second reviewer looks at the renders next to the request "
        "(and reference photos) and lists the most important visual defects to fix.",
        {}, []),
    "export": _tool(
        "export",
        "Finish: export the current buildable draft (LDraw model, parts list, images, building instructions). "
        "Call this once, when you are done.",
        {"title": {"type": "string", "description": "Short display name for the model."}}, []),
}


class Session:
    def __init__(self, run_dir: str, prompt: str, photos: list[str] | None = None, cfg: dict | None = None,
                 renderer=None, critic=None):
        self.run_dir = run_dir
        os.makedirs(run_dir, exist_ok=True)
        self.prompt = prompt
        self.photos = photos or []
        self.cfg = cfg or {}
        self.renderer = renderer
        self.critic = critic              # callable(session) -> text
        self.script: str | None = None
        self.drafts: list[dict] = []
        self.exported = False
        self.title = None
        self.events: list[dict] = []
        self.builds = 0
        self.refs_used: list[str] = []
        self.exemplars: list[dict] = []
        self.brief: str | None = None
        self.reviews = 0
        self.review_mode = False           # after the first refused export every buildable draft is reviewed at once
        self.can_spend = lambda: True      # False once the generation budget is nearly used (set by the agent)
        self.can_review = lambda: True

    # ------------------------------------------------------------ tool plumbing
    def tool_names(self) -> list[str]:
        names = ["find_parts", "measure_part"]
        if self.cfg.get("refs"):
            names += ["find_references", "inspect_assembly"]
        names += ["build", "repair"]
        if self.cfg.get("renders"):
            names.append("render")
        if self.cfg.get("critic"):
            names.append("compare")
        names.append("export")
        return names

    def tool_defs(self) -> list[dict]:
        return [TOOLS[n] for n in self.tool_names()]

    def handle(self, name: str, inp) -> tuple[list[dict], bool]:
        t = time.time()
        try:
            if name not in self.tool_names():
                return [_text(f"unknown tool '{name}'")], True
            if not isinstance(inp, dict):
                return [_text("tool input must be a JSON object")], True
            schema = TOOLS[name]["input_schema"]
            for req in schema["required"]:
                if req not in inp:
                    return [_text(f"missing required field '{req}' (the tool input may have been cut off - "
                                  f"send it again)")], True
            out, err = getattr(self, "t_" + name)(inp)
        except Exception as e:  # noqa - never let a tool crash the run
            out, err = [_text(f"tool error: {type(e).__name__}: {str(e)[:300]}")], True
        self.events.append({"tool": name, "error": bool(err), "seconds": round(time.time() - t, 2)})
        return out, err

    # ------------------------------------------------------------ catalogue tools
    def t_find_parts(self, inp):
        res = catalog.search(str(inp["query"]), limit=max(1, min(int(inp.get("limit") or 12), 30)),
                             colour=inp.get("color") or None)
        if not res:
            return [_text("no parts match; try fewer or different keywords (LDraw names: 'Slope Brick Curved', "
                          "'Wing' for wedge plates, 'Bracket', 'Plate 1 x 2 with Clip').")], False
        lines = [r["line"] for r in res]
        if res and res[0].get("partial"):
            lines.insert(0, "(no part has all of those words - closest matches:)")
        elif any(r.get("partial") for r in res):
            k = next(i for i, r in enumerate(res) if r.get("partial"))
            lines.insert(k, "(looser matches:)")
        return [_text("\n".join(lines))], False

    def t_measure_part(self, inp):
        pid = str(inp["part"]).strip()
        try:
            info = catalog.part_info(pid)
        except KeyError:
            near = catalog.search(pid, 5)
            return [_text(f"unknown part '{pid}'." + (" Did you mean: " + "; ".join(r["id"] for r in near)
                                                      if near else ""))], True
        lines = [catalog.describe_part(info["id"], colours_too=True)]
        pc = part_connectors(info["file"])
        f0, by = info["f0"], info["bottom_y"]
        rows = {}
        for k in range(len(pc["kind"])):
            p, a = pc["pos"][k], pc["axis"][k]
            key = (KINDS[pc["kind"][k]], "(" + ", ".join(_g(v) for v in (a[0], a[2], -a[1])) + ")")
            rows.setdefault(key, []).append("(%s, %s, %s)" % (_g((p[0] - f0[0]) / STUD), _g((p[2] - f0[1]) / STUD),
                                                              _g((by - p[1]) / PLATE)))
        if rows:
            lines.append("Connectors at rot=0 as kind -> direction (x, y, z): positions (x, y in studs from the cell "
                         "corner, z in plates above the underside):")
            for (kind, d), pts in rows.items():
                lines.append(f"  {kind} -> {d}: " + " ".join(pts[:16]) + (" ..." if len(pts) > 16 else ""))
        else:
            lines.append("No connector data for this part; it will be judged by contact only.")
        partner = catalog.mirror_partner(info["id"])
        if partner:
            lines.append(f"Mirror-image partner: {partner}")
        return [_text("\n".join(lines))], False

    # ------------------------------------------------------------ reference library tools
    def _excluded(self, ref: dict) -> bool:
        excl = {str(x).split("-")[0] for x in (self.cfg.get("exclude_sets") or ())}
        return str(ref.get("set", "")).split("-")[0] in excl

    def t_find_references(self, inp):
        from . import reflib
        limit = max(1, min(int(inp.get("limit") or 8), 15))
        res = [r for r in reflib.search(str(inp["query"]), limit=limit + 6) if not self._excluded(r)][:limit]
        if not res:
            return [_text("no reference assemblies match; try a broader subject or technique word.")], False
        return [_text("\n".join(reflib.summary_line(r) for r in res))], False

    def t_inspect_assembly(self, inp):
        from . import reflib
        rid = str(inp["id"]).strip()
        ref = reflib.get(rid)
        if ref is None or self._excluded(ref):
            return [_text(f"no reference with id '{rid}'; use an id returned by find_references")], True
        self.refs_used.append(rid)
        out = [_text(reflib.detail_text(ref, measured=(self.cfg.get("refs") == "measured")))]
        img = reflib.preview_bytes(ref, self.renderer)
        if img:
            out.append(_image(img))
        return out, False

    # ------------------------------------------------------------ build / repair
    def t_build(self, inp):
        code = str(inp["code"])
        if len(code.strip()) < 10:
            return [_text("the script is empty")], True
        return self._run(code)

    def t_repair(self, inp):
        if self.script is None:
            return [_text("there is no current script yet; use build first")], True
        edits = inp["edits"]
        if not isinstance(edits, list) or not edits:
            return [_text("edits must be a non-empty list of {old, new}")], True
        code = self.script
        problems = []
        for k, e in enumerate(edits):
            if not isinstance(e, dict) or "old" not in e or "new" not in e:
                problems.append(f"edit {k + 1}: needs 'old' and 'new'")
                continue
            old, new = str(e["old"]), str(e["new"])
            n = code.count(old) if old else 0
            if n == 1:
                code = code.replace(old, new)
            elif n == 0:
                head = old.strip().split("\n")[0][:60]
                problems.append(f"edit {k + 1}: 'old' text not found in the current script (starts with: {head!r})")
            else:
                problems.append(f"edit {k + 1}: 'old' text occurs {n} times; include more surrounding text")
        if problems:
            return [_text("No edit was applied:\n" + "\n".join(problems) +
                          "\nThe current script is unchanged. Edits must match it character for character.")], True
        return self._run(code)

    def _run(self, code: str):
        self.builds += 1
        n = len(self.drafts) + 1
        ddir = os.path.join(self.run_dir, f"draft_{n:02d}")
        t0 = time.time()
        model, info = run_script(code, ddir, timeout=float(self.cfg.get("script_timeout", 120)))
        self.script = code
        draft = {"n": n, "dir": ddir, "script": code, "error": info["error"], "printed": info["printed"],
                 "model": None, "report": None, "buildable": False, "parts": 0, "sheet": None}
        self.drafts.append(draft)
        lines = [f"Draft {n}."]
        if info["printed"]:
            lines.append("Printed:\n" + "\n".join("  " + s for s in info["printed"][:40]))
        err = info["error"]
        if err:
            lines.append(f"SCRIPT ERROR at {err['where']}\n  {err['message']}")
            if model is not None and len(model):
                lines.append(f"({len(model)} parts were placed before the error; fix the error and rebuild.)")
            else:
                return [_text("\n".join(lines))], True
        if model is None or len(model) == 0:
            lines.append("The script placed no parts.")
            return [_text("\n".join(lines))], True
        rep = analyze(model)
        keep_measurements()
        draft.update(model=model, report=_slim(rep), buildable=bool(rep["buildable"]) and not err, parts=len(model))
        open(os.path.join(ddir, "model.ldr"), "w").write(model.to_ldraw(steps=False))
        lines.append(format_report(model, rep))
        budget = self.cfg.get("part_budget")
        if budget:
            over = len(model) - int(budget)
            lines.append(f"Part count: {len(model)} of a {budget}-part budget" + (
                f" - OVER by {over}. Cut parts: merge runs of small parts into larger ones, drop hidden filler and "
                f"detail too small to read, or reduce the scale." if over > 0 else " - within budget."))
        unreal = _unreal_colours(model)
        if unreal:
            lines.append("Not produced in that colour (works digitally, but prefer real combinations): " +
                         "; ".join(unreal[:8]) + (" ..." if len(unreal) > 8 else ""))
        for note in info.get("notes", [])[:5]:
            lines.append("Note: " + note)
        out = [_text("\n".join(lines))]
        if self.cfg.get("renders") and self.renderer is not None:
            try:
                sheet = self.render_sheet(model, self.cfg.get("views") or DEFAULT_VIEWS,
                                          int(self.cfg.get("view_px", 448)))
                path = os.path.join(ddir, "views.jpg")
                sheet.save(path, quality=86)
                draft["sheet"] = path
                out.append(_image(open(path, "rb").read()))
            except Exception as e:  # noqa
                out.append(_text(f"(rendering failed: {str(e)[:200]})"))
        gate = self.cfg.get("gate")
        if (gate and self.review_mode and draft["buildable"] and self.critic is not None
                and self.reviews < int(gate.get("max_reviews", 6)) and self.can_review() and self.can_spend()):
            try:
                self.critic(self, draft)
                self.reviews += 1
                rv, bar = draft["review"], float(gate.get("min_score", 7))
                draft["review_shown"] = True
                if rv.get("overall") is not None:
                    out.append(_text(
                        f"RELEASE REVIEW of draft {n}: {rv['overall']:g}/10 (bar {bar:g}).\n{rv['text']}\n" +
                        ("At or above the bar - call export." if rv["overall"] >= bar else
                         ("Below the bar. Take the first shape defect and correct the drawing for that region "
                          "(move the points of that outline, add or reshape a solid, change an angle); when the "
                          "shape defects are gone, the details."
                          if self.cfg.get("shell") else
                          "Still below the bar. Take the first defect that is a shape problem and rebuild that whole "
                          "section with different parts; touch-ups will not move the score."))))
            except Exception:  # noqa - a failed review never blocks the build result
                pass
        draft["seconds"] = round(time.time() - t0, 2)
        return out, bool(err)

    # ------------------------------------------------------------ pictures
    def render_sheet(self, model: Model, views, px: int):
        from .render import contact_sheet
        ims = self.renderer.views(model.to_ldraw(steps=False), views=views, size=px)
        return contact_sheet(ims, list(views), cols=2 if len(views) > 1 else 1)

    def current(self) -> dict | None:
        for d in reversed(self.drafts):
            if d["model"] is not None:
                return d
        return None

    def t_render(self, inp):
        d = self.current()
        if d is None:
            return [_text("nothing to render yet; build first")], True
        views = [v for v in (inp.get("views") or []) if v in VIEW_NAMES][:6]
        if not views:
            return [_text(f"views must be chosen from {VIEW_NAMES}")], True
        sheet = self.render_sheet(d["model"], views, 512 if len(views) <= 2 else 448)
        path = os.path.join(d["dir"], f"extra_{int(time.time() * 1000) % 100000}.jpg")
        sheet.save(path, quality=86)
        return [_text("Views of draft %d: %s" % (d["n"], ", ".join(views))), _image(open(path, "rb").read())], False

    def t_compare(self, inp):
        d = self.current()
        if d is None:
            return [_text("nothing to compare yet; build first")], True
        if self.critic is None:
            return [_text("no reviewer is available in this mode")], True
        if d.get("review"):
            return [_text(f"Draft {d['n']} was already reviewed:\nReviewer: {d['review']['text']}")], False
        self.reviews += 1
        return [_text(self.critic(self, d))], False

    def t_export(self, inp):
        d = self.best()
        if d is None:
            return [_text("there is no draft to export; build first")], True
        if not d["buildable"]:
            cur = self.current()
            return [_text("the current draft is not buildable yet (see its physical check). Fix it with repair, or "
                          "call export again to accept an automatically pruned version.")
                    ], (not self._force_ok())
        budget = self.cfg.get("part_budget")
        if budget and d["parts"] > int(budget) * 1.05 and not getattr(self, "_budget_nudged", False):
            self._budget_nudged = True
            return [_text(f"Draft {d['n']} has {d['parts']} parts against a budget of {budget}. If you have a "
                          f"build/repair call left, cut parts first (see the build result); otherwise call export "
                          f"again to accept it as it is.")], False
        refused = self._gate()
        if refused:
            return [_text(refused)], False
        d = self.best()
        self.exported = True
        self.title = (inp.get("title") or "").strip()[:80] or None
        return [_text(f"Exported draft {d['n']} ({d['parts']} parts). Done - no further tool calls are needed.")], False

    def _gate(self) -> str | None:
        """Release review before export. Returns the refusal text, or None when the export may go ahead."""
        gate = self.cfg.get("gate")
        if not gate or self.critic is None:
            return None
        d = self.current()
        if d is None or not d["buildable"]:
            return None
        if d.get("review") is None:
            if not self.can_review():
                return None
            try:
                self.critic(self, d)
                self.reviews += 1
            except Exception:
                return None
        rv = d.get("review") or {}
        score, bar = rv.get("overall"), float(gate.get("min_score", 7))
        if score is None or score >= bar:
            return None
        if not self.can_spend() or self.reviews >= int(gate.get("max_reviews", 6)):
            return None
        refusals = d.get("gate_refused", 0) + 1
        d["gate_refused"] = refusals
        if refusals > 2:
            return None                                # the builder insists three times on the same draft
        self.review_mode = True
        left = int(gate.get("max_reviews", 6)) - self.reviews
        if self.cfg.get("shell"):
            head = (f"NOT EXPORTED: draft {d['n']} is below the bar ({score:g}/10, bar {bar:g}) and budget remains."
                    if (d.get("review_shown") or refusals > 1) else
                    f"NOT EXPORTED. The release review scored draft {d['n']} {score:g}/10; the bar is {bar:g} "
                    f"(the level of official sets).\n{rv.get('text', '')}\n")
            return (head + " Take the first shape defect of the review and correct the drawing for that region: move "
                    "the points of that outline to where the real subject's line runs, add or reshape a solid, "
                    "change an angle - then build and look at the views. Small touch-ups to details will not move "
                    "the score while the shape is wrong. Every new buildable draft is reviewed automatically; call "
                    f"export once it reaches the bar or the budget note says the rounds are used up. Up to "
                    f"{max(left, 0)} more review round(s).")
        if d.get("review_shown") or refusals > 1:
            return (f"NOT EXPORTED: draft {d['n']} is still below the bar ({score:g}/10, bar {bar:g}) and budget "
                    f"remains. Take defect 1 of its review and rebuild that whole section: delete its lines and "
                    f"write new ones with different parts (curved slopes, sideways panels, purpose-made elements as "
                    f"in the worked examples) - touch-ups will not move the score. Every new buildable draft is "
                    f"reviewed automatically.")
        return (f"NOT EXPORTED. The release review scored draft {d['n']} {score:g}/10; the bar is {bar:g} "
                f"(the level of official sets).\n"
                f"{rv.get('text', '')}\n\nWork through the defects in order. Where a section has the wrong shape, "
                f"rebuild that whole section: delete its lines and write new ones with different parts (curved "
                f"slopes, sideways panels, purpose-made elements as in the worked examples) - touch-ups will not "
                f"move the score. Every new buildable draft is now reviewed automatically and the score comes back "
                f"with the build result; call export once it reaches the bar. Up to {max(left, 0)} more review "
                f"round(s).")

    def _force_ok(self):
        # a second export call on an unbuildable draft is accepted (the harness prunes it deterministically)
        self._export_tries = getattr(self, "_export_tries", 0) + 1
        if self._export_tries >= 2:
            self.exported = True
            return True
        return False

    def best(self) -> dict | None:
        """The draft to export: the latest buildable one - or, when the latest was reviewed and an earlier buildable
        draft scored higher, that one. Falls back to the latest draft that produced a model."""
        good = [d for d in self.drafts if d["buildable"]]
        if not good:
            return self.current()
        last = good[-1]
        if last.get("review") and last["review"].get("overall") is not None:
            scored = [d for d in good if d.get("review") and d["review"].get("overall") is not None]
            return max(scored, key=lambda d: (d["review"]["overall"], d["n"]))
        return last


# ------------------------------------------------------------------ helpers
def _text(s: str) -> dict:
    return {"type": "text", "text": s}


def _image(data: bytes, media="image/jpeg") -> dict:
    return {"type": "image", "source": {"type": "base64", "media_type": media,
                                        "data": base64.standard_b64encode(data).decode("ascii")}}


def _g(v) -> str:
    v = round(float(v), 2)
    return str(int(v)) if abs(v - round(v)) < 1e-9 else f"{v:g}"


def _slim(rep: dict) -> dict:
    return {"parts": rep["parts"], "buildable": bool(rep["buildable"]), "collisions": len(rep["collisions"]),
            "floating": len(rep["floating"]), "components": len(rep["components"]),
            "stable": bool(rep["stability"]["stable"]), "margin_studs": rep["stability"]["margin_studs"],
            "weak": len(rep["weak"]), "unverified": len(rep["unverified"]), "connections": rep.get("connections", 0),
            "size_studs": rep.get("size_studs"), "height_plates": rep.get("height_plates"),
            "unique_parts": rep.get("unique_parts")}


def _unreal_colours(model: Model) -> list[str]:
    lib = library()
    seen = {}
    for p in model.placements:
        pid = lib.part_id(p.part)
        key = (pid, p.color)
        if key in seen:
            continue
        ok = catalog.colour_available(pid, p.color)
        seen[key] = ok
    out = []
    for (pid, code), ok in seen.items():
        if ok is False:
            av = catalog.available_colours(pid, 4)
            out.append(f"{pid} in {colour_name(code)}" + (f" (made in {', '.join(av)})" if av else ""))
    return out


def force_buildable(model: Model, max_rounds: int = 8):
    """Deterministic last resort: drop colliding and unattached parts until the model passes the physical check.
    Returns (model, report, removed count)."""
    removed = 0
    cur = model
    rep = analyze(cur)
    for _ in range(max_rounds):
        if rep["buildable"]:
            break
        drop = set()
        for c in rep["collisions"]:
            drop.add(max(c["a"], c["b"]))
        if not drop:
            drop.update(rep["floating"])
        if not drop:
            break
        keep = [p for i, p in enumerate(cur.placements) if i not in drop]
        removed += len(cur.placements) - len(keep)
        cur = Model(name=cur.name, placements=keep, meta=dict(cur.meta))
        if not keep:
            break
        rep = analyze(cur)
    return cur, rep, removed
