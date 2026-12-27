"""The generation loop: one Anthropic conversation with tools, a per-generation budget, and a cost ledger."""
from __future__ import annotations

import base64
import io
import json
import os
import time
import traceback

from . import ledger
from .keys import load_key, scrub
from .prompts import system_blocks
from .session import Session, _text, _image

STRATEGIES = {
    "A": {"label": "A direct generation, minimal tools", "renders": False, "max_builds": 5, "max_turns": 9},
    "B": {"label": "B reference images and descriptions", "renders": False, "refs": "images", "max_builds": 5,
          "max_turns": 14},
    "C": {"label": "C reference search with measured assembly geometry", "renders": False, "refs": "measured",
          "max_builds": 5, "max_turns": 14},
    "D": {"label": "D independent engineering of sub-assemblies", "renders": False, "subassemblies": True,
          "max_builds": 5, "max_turns": 9},
    "E": {"label": "E complete first draft, then visual refinement", "renders": True, "max_builds": 12,
          "max_turns": 18},
    "F": {"label": "F AI design with deterministic construction algorithms", "renders": False, "sculpt": True,
          "max_builds": 5, "max_turns": 9},
    "G": {"label": "G combined", "renders": True, "refs": "measured", "sculpt": True, "critic": True,
          "max_builds": 12, "max_turns": 20},
}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
EFFORT_BETA = "mid-conversation-output-config-2026-07-01"      # per-message effort (keeps the prompt cache)
MAX_TOKENS = 32000


def _client(api_key: str | None = None):
    import anthropic
    return anthropic.Anthropic(api_key=api_key or load_key(), max_retries=4, timeout=900.0)


def photo_block(path: str, max_px: int = 1024) -> dict:
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((max_px, max_px))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    return _image(buf.getvalue())


class _Halt(BaseException):
    """The host asked the run to end. Not an Exception, so no "keep going" handler on the way out swallows it."""


class Run:
    """Bookkeeping for one generation: spend, calls, transcript."""

    def __init__(self, run_dir, run_id, meta, target, hard, on_event=None):
        self.dir, self.id, self.meta = run_dir, run_id, meta
        self.target, self.hard = target, hard
        self.on_event = on_event            # callable(kind, data) of a host application, or None
        self.stop: Exception | None = None  # what the host raised to end the run (cancelled, out of time)
        self.spent = 0.0
        self.calls: list[dict] = []
        self.t0 = time.time()
        self.transcript = open(os.path.join(run_dir, "transcript.jsonl"), "a")

    def log(self, kind, **data):
        self.transcript.write(scrub(json.dumps({"t": round(time.time() - self.t0, 1), "kind": kind, **data},
                                               default=str)) + "\n")
        self.transcript.flush()
        if self.on_event is not None and self.stop is None and kind in ("call", "tool_use"):
            # The host hears about every paid call and every tool step, and may raise to end the run. The run
            # then ends at the next safe point (check), never in the middle of accounting for a call.
            try:
                self.on_event(kind, data)
            except Exception as e:  # noqa
                self.stop = e

    def check(self):
        if self.stop is not None:
            raise _Halt()

    def charge(self, resp, requested_model, purpose, seconds):
        served = getattr(resp, "model", requested_model) or requested_model
        c = ledger.call_cost(resp.usage, served, requested_model)
        self.spent += c["usd"]
        entry = {"run": self.id, "purpose": purpose, "model": requested_model, "served": served,
                 "stop": resp.stop_reason, "seconds": round(seconds, 1), **c,
                 **{k: self.meta.get(k) for k in ("prompt_id", "strategy", "effort", "trial")}}
        self.calls.append(entry)
        ledger.record(entry)
        self.log("call", **entry)
        return c


def call_model(client, run: Run, *, model, effort, system, messages, tools, cache=True, fallbacks=True,
               purpose="generate", max_tokens=MAX_TOKENS):
    """One streamed Messages API call. Returns the final message."""
    run.check()
    if ledger.total_spent() >= ledger.GLOBAL_CAP:
        raise RuntimeError(f"global API budget reached (${ledger.total_spent():.2f}); not calling the API")
    kw = dict(model=model, max_tokens=max_tokens, system=system, messages=messages,
              output_config={"effort": effort})
    if tools:
        kw["tools"] = tools
    if cache:
        kw["cache_control"] = {"type": "ephemeral"}
    use_fb = fallbacks and not model.startswith("claude-haiku")
    per_message = any(m.get("role") == "system" for m in messages)
    t = time.time()
    last = None
    for attempt in range(3):
        try:
            betas = ([FALLBACK_BETA] if use_fb else []) + ([EFFORT_BETA] if per_message else [])
            if betas:
                extra = {"fallbacks": "default"} if use_fb else {}
                with client.beta.messages.stream(betas=betas, **extra, **kw) as s:
                    resp = s.get_final_message()
            else:
                with client.messages.stream(**kw) as s:
                    resp = s.get_final_message()
            run.charge(resp, model, purpose, time.time() - t)
            return resp
        except Exception as e:  # noqa
            last = e
            msg = scrub(str(e))[:400]
            run.log("api_error", attempt=attempt, error=msg, error_type=type(e).__name__)
            status = getattr(e, "status_code", None)
            if use_fb and status == 400 and ("fallback" in msg.lower() or "beta" in msg.lower()):
                use_fb = False
                continue
            if status in (400, 401, 403, 404, 413, 422):
                raise
            time.sleep(4 * (attempt + 1))
    raise last


def _round_cost(run: Run) -> float:
    """Typical cost of one more build/repair round, from the latest generate calls (plus a review)."""
    gen = [c["usd"] for c in run.calls if c["purpose"] == "generate"]
    recent = gen[-3:] if len(gen) > 3 else gen[-1:]
    per = sum(recent) / max(len(recent), 1) if recent else 0.1
    crit = [c["usd"] for c in run.calls if c["purpose"] == "critic"]
    return max(0.01, per + (crit[-1] if crit else 0.0))


def _spend_to(run: Run, cfg: dict) -> float:
    """The amount the run works up to before it is told to export (the hard limit is above it)."""
    return float(cfg.get("spend_to") or run.target)


def _budget_note(run: Run, session: Session, cfg: dict) -> str | None:
    limit = _spend_to(run, cfg)
    frac = run.spent / limit
    left_builds = cfg.get("max_builds", 12) - session.builds
    rounds = int(max(0.0, limit - run.spent) / _round_cost(run))
    rounds = min(rounds, max(left_builds, 0))
    if frac >= 1.0 or left_builds <= 0:
        return ("BUDGET: used up. Call export now. If the current draft is not buildable, make at most one small "
                "repair first.")
    if rounds <= 1:
        return (f"BUDGET: {int(frac * 100)}% used, about one build/repair round left. Make your most valuable "
                f"remaining fix, then export.")
    if frac >= 0.45:
        return (f"BUDGET: {int(frac * 100)}% used; about {rounds} more build/repair rounds fit. Keep improving - "
                f"biggest visible flaws first.")
    return None


REVIEW_BRIEF = """You are a demanding LEGO art director deciding whether a model may be released. Judge it against \
the standard of official LEGO sets at this size{bar}.
Scale: 10 = as good as an official set of this subject; 8 = would pass as an official set, small flaws only; \
6 = recognisable but clearly a rough home-made approximation; 4 = crude or boxy; 2 = not recognisable. Be strict: \
most drafts are 4 to 6. Look for: wrong silhouette or proportions; boxy stacked-plate shaping where real sets use \
purpose-made or curved elements; a stance that is too high or wheels that are wrong; missing defining features; \
exposed studs, gaps, steps and patchwork on surfaces that should be smooth; colours and details that do not match.

Reply in exactly this format, nothing else:
SCORES recognisability=N proportions=N shaping=N part_choice=N detail=N colour=N finish=N
OVERALL N
DEFECTS
1. <where> - <what is wrong> - <the concrete fix: which shape, part or colour change>
(3 to 6 defects, most serious first, at most 170 words in total, no praise)"""

SCORE_KEYS = ("recognisability", "proportions", "shaping", "part_choice", "detail", "colour", "finish")


def parse_review(text: str) -> dict:
    import re
    scores = {}
    for k in SCORE_KEYS:
        m = re.search(k.replace("_", "[_ ]") + r"\s*[=:]\s*(\d+(?:\.\d+)?)", text, flags=re.I)
        if m:
            scores[k] = float(m.group(1))
    m = re.search(r"OVERALL\s*[=:]?\s*(\d+(?:\.\d+)?)", text, flags=re.I)
    overall = float(m.group(1)) if m else (sum(scores.values()) / len(scores) if scores else None)
    return {"overall": overall, "scores": scores}


BRIEF_PROMPT = """A LEGO designer is about to build this model:

{prompt}
{size}
You are the art director who will review the finished model against the standard of official LEGO sets. Write the \
brief the designer needs before starting - at most 230 words, concrete and specific to this exact subject (its \
model, year, variant, pose), no general LEGO advice:
SILHOUETTE: the side outline and the front outline in words, with proportions as numbers (length : width : height; \
where the highest point sits along the length; where the main lines rise, fall and how steeply).
DEFINING FEATURES: the 5 to 7 features that make this subject unmistakable, most important first - each with where \
it sits and how big it is relative to the whole.
COLOURS AND TRIM: main colour, trim, glass, lights, markings.
MISTAKES TO AVOID: the 3 or 4 errors that most often make models of this subject look wrong or generic."""


BRIEF_DIMS = """
Add one more section, up to 150 further words, numbers only where you are confident:
DIMENSIONS (the real subject, millimetres): overall length, width, height; for a vehicle wheelbase, front and rear \
overhang, tyre diameter and ground clearance; then the side profile as 10 to 14 points (distance from the front, \
height above the ground) running from the front bumper over bonnet, windscreen, roof and tail to the rear bumper; and \
the widths at sill, waist and roof."""


def make_brief(client, run: Run, prompt: str, size_hint: str | None, photos=None, model="claude-sonnet-5-6",
               effort="medium", dims: bool = False) -> str:
    """Subject brief written before the build: what must be right for the model to read as the subject."""
    content = [_text(BRIEF_PROMPT.format(prompt=prompt, size=(size_hint + "\n") if size_hint else "") +
                     (BRIEF_DIMS if dims else ""))]
    for k, p in enumerate(photos or []):
        content += [_text(f"Reference photo {k + 1}:"), photo_block(p, 768)]
    resp = call_model(client, run, model=model, effort=effort, system=[], messages=[
        {"role": "user", "content": content}], tools=None, cache=False, purpose="brief", max_tokens=3000)
    return "".join(b.text for b in resp.content if b.type == "text").strip()


REVIEW_SHELL = """
How this model is made: the designer DRAWS the body as outlines (side profile, plan, cross-section, several solids) \
and software turns the drawing into bricks, so the skin cannot be hand-placed. Put shape first: list the shape \
defects before any detail defect, and state each as a correction to the drawing - which line or mass is wrong and \
how it should run instead, with rough sizes in studs or as a share of the length or height (for example "the nose \
is a flat wall: lean it back 1 stud and round the top 3 plates into the bonnet", "the tail should slope forward \
from the bumper to the window base instead of standing upright", "the roof is 3 studs too short", "the wheels are \
too wide and sit 1 stud too far in"). Do not ask for sideways-built skins, smooth tiling of the sides or other \
building techniques for the body; brick seams on the body sides are normal and are not a defect. Details (lights, \
grille, trim, mirrors) are hand-placed and can be criticised as usual.
The designer also has purpose-made elements and ready assemblies: real windscreen elements for raked glass, clear \
panels for upright windows, arch bricks over the wheels, round lamps, slatted grille tiles, door mirrors, bar door \
handles, an antenna, seats, a dashboard with steering wheel, and a boot lid, hatch or tailgate that opens on \
hinges. For a vehicle, list as a defect whichever of these is missing or wrong where the real subject has it: glass \
made of stacked clear bricks or slopes, an empty cabin behind the glass, missing mirrors, handles, lamps, \
indicators, grille detail, bumpers, number plates or antenna, a rear end without lamps and trim, no opening part. \
The roof must flow into the body: list as a defect a roof that sits on the cabin like a separate lid - one that \
overhangs the glass, stands on bare glass without pillars and a rail in the body colour under it, or meets the \
pillars with a step - and say that the designer's roof() helper lays it flush on the frame."""


def make_critic(client, run: Run, model="claude-sonnet-5-6", effort="low", rubric=False, bar_image: bytes | None = None,
                bar_label: str = "", shell: bool = False):
    """Independent reviewer. Plain mode returns a short defect list; rubric mode also scores the draft
    (stored on the draft as draft['review']) so that export can be gated on it."""
    def critic(session: Session, draft: dict) -> str:
        content = [_text(f"A LEGO model was built for this request:\n\n{session.prompt}\n")]
        for k, p in enumerate(session.photos):
            content += [_text(f"Reference photo {k + 1}:"), photo_block(p, 768)]
        px = 512 if rubric else 448
        sheet = session.render_sheet(draft["model"], ["front-left", "front", "right", "back-right"], px)
        buf = io.BytesIO()
        sheet.save(buf, "JPEG", quality=86)
        if rubric and bar_image:
            content += [_text(f"For the quality bar only - an official LEGO set of a related subject at the same "
                              f"scale{(' (' + bar_label + ')') if bar_label else ''}. It is NOT the requested subject:"),
                        _image(bar_image)]
        if rubric and getattr(session, "brief", None):
            content.append(_text("Brief the designer was given before the build (judge against it):\n" + session.brief))
        content += [_text(f"Renders of the model under review (draft {draft['n']}, {draft['parts']} parts; views: "
                          f"front-left, front, right, back-right):"), _image(buf.getvalue())]
        if not rubric:
            content.append(_text(
                "You are a demanding LEGO art director. In at most 140 words: would a stranger recognise "
                "the subject at a glance? Then list the 3-5 most important visual defects, most serious "
                "first, each with a concrete fix (which area, what shape/colour/part change). Judge "
                "proportions, silhouette, shaping, colour and missing defining features. Do not praise."))
        else:
            prev = [d for d in session.drafts if d.get("review") and d["n"] < draft["n"]]
            if prev:
                content.append(_text(f"Your review of the earlier draft {prev[-1]['n']} (check whether each defect "
                                     f"was really fixed; do not ask for the opposite of what you asked before):\n"
                                     f"{prev[-1]['review']['text']}"))
            content.append(_text(REVIEW_BRIEF.format(bar=" (the bar picture shows one)" if bar_image else "") +
                                 (REVIEW_SHELL if shell else "")))
        resp = call_model(client, run, model=model, effort=effort, system=[], messages=[
            {"role": "user", "content": content}], tools=None, cache=False, purpose="critic", max_tokens=2500)
        text = "".join(b.text for b in resp.content if b.type == "text").strip()
        if rubric:
            rv = parse_review(text)
            rv["text"] = text
            draft["review"] = rv
            run.log("review", draft=draft["n"], overall=rv["overall"], scores=rv["scores"])
        return "Reviewer: " + text
    return critic


def generate(prompt: str, run_dir: str, *, photos=None, strategy="E", model="claude-opus-5-6", effort="medium",
             target=0.80, hard=2.00, cache=True, fallbacks=True, history="full", meta=None, renderer=None,
             size_hint: str | None = None, part_budget: int | None = None, start_script: str | None = None,
             prior_cost: float = 0.0, api_key: str | None = None, on_event=None) -> dict:
    """Run one generation end to end. Returns the result record (also written to run_dir/result.json)."""
    os.makedirs(run_dir, exist_ok=True)
    meta = dict(meta or {})
    meta.update(strategy=strategy, model=model, effort=effort, cache=cache, history=history)
    run_id = os.path.basename(os.path.normpath(run_dir))
    run = Run(run_dir, run_id, meta, target, hard, on_event=on_event)
    cfg = dict(STRATEGIES[strategy])
    cfg.update(meta.get("cfg_override") or {})
    if part_budget:
        cfg["part_budget"] = int(part_budget)
        meta["part_budget"] = int(part_budget)
    if start_script:
        cfg["start_script"] = start_script
        cfg["critic"] = True                      # a refinement pass always starts from an independent review
        meta["prior_cost_usd"] = round(float(prior_cost), 4)
    client = _client(api_key)
    own_renderer = renderer is None
    if renderer is None:
        from .render import Renderer
        renderer = Renderer()
    try:
        return _generate(client, run, renderer, run_dir, prompt, photos, cfg, meta, model, effort, cache,
                         fallbacks, history, size_hint)
    except _Halt:
        run.log("stop", reason="host", error=scrub(repr(run.stop))[:300])
        raise run.stop from None
    finally:
        if own_renderer:
            try:
                renderer.close()
            except Exception:
                pass
        if not run.transcript.closed:
            run.transcript.close()


def _generate(client, run, renderer, run_dir, prompt, photos, cfg, meta, model, effort, cache, fallbacks, history,
              size_hint) -> dict:
    run_id = run.id
    session = Session(run_dir, prompt, photos or [], cfg, renderer=renderer)
    recs = []
    if cfg.get("exemplars"):
        from . import exemplar
        recs = exemplar.choose(prompt, cfg.get("category", ""), k=int(cfg["exemplars"]),
                               exclude_sets=cfg.get("exclude_sets") or (), part_budget=cfg.get("part_budget"))
        session.exemplars = recs
        meta["exemplars"] = [f"{r['set']} {r['title']}" for r in recs]
    gate = cfg.get("gate")
    if cfg.get("critic") or gate:
        cfg["critic"] = True
        bar = None
        if gate and recs and recs[0].get("preview") and os.path.exists(recs[0]["preview"]):
            bar = open(recs[0]["preview"], "rb").read()
        session.critic = make_critic(client, run, model=cfg.get("critic_model", "claude-sonnet-5-6"),
                                     effort=cfg.get("critic_effort", "low"), rubric=bool(gate), bar_image=bar,
                                     bar_label=(recs[0]["title"] if recs else ""), shell=bool(cfg.get("shell")))
    if cfg.get("brief"):
        try:
            session.brief = make_brief(client, run, prompt, size_hint, photos,
                                       model=cfg.get("brief_model", cfg.get("critic_model", "claude-sonnet-5-6")),
                                       dims=bool(cfg.get("shell")))
            run.log("brief", text=session.brief)
        except Exception as e:  # noqa - the brief is an aid, never a reason to fail
            run.log("api_error", error=scrub(str(e))[:300], error_type="brief")
    if gate:
        until = float(gate.get("until", 1.0))
        session.can_spend = lambda: (run.spent < _spend_to(run, cfg) * until and
                                     session.builds < cfg.get("max_builds", 12))
        if gate.get("auto"):
            session.review_mode = True            # every buildable draft is reviewed, from the first one
        session.can_review = lambda: run.spent + 0.05 < run.hard
    result = {"run": run_id, "prompt": prompt, "photos": photos or [], **{k: v for k, v in meta.items()
                                                                           if k != "cfg_override"},
              "label": cfg["label"], "finished": False, "failure": None}
    try:
        if cfg.get("subassemblies"):
            from .subassembly import run_subassemblies
            run_subassemblies(client, run, session, cfg, model, effort, cache, fallbacks, size_hint)
        else:
            _loop(client, run, session, cfg, model, effort, cache, fallbacks, history, size_hint)
    except Exception as e:  # noqa
        result["failure"] = scrub(f"{type(e).__name__}: {str(e)[:300]}")
        run.log("fatal", error=result["failure"], trace=scrub(traceback.format_exc()[-1500:]))
    try:
        from .export import export_final
        final = export_final(session, run_dir, renderer)
        result["final"] = final
        result["finished"] = bool(final and final.get("buildable"))
        if final is None and not result["failure"]:
            result["failure"] = "no draft produced a model"
    except Exception as e:  # noqa
        result["failure"] = (result["failure"] or "") + scrub(f" export failed: {type(e).__name__}: {str(e)[:300]}")
        run.log("fatal", error=result["failure"], trace=scrub(traceback.format_exc()[-1500:]))
    run.check()
    result.update(cost_usd=round(run.spent, 4), api_calls=len(run.calls), seconds=round(time.time() - run.t0, 1),
                  input_tokens=sum(c["input"] for c in run.calls), output_tokens=sum(c["output"] for c in run.calls),
                  cache_read_tokens=sum(c["cache_read"] for c in run.calls),
                  cache_write_tokens=sum(c["cache_write"] for c in run.calls),
                  builds=session.builds, drafts=len(session.drafts), exported_by_model=session.exported,
                  refs_used=session.refs_used,
                  reviews=[{"draft": d["n"], "overall": d["review"]["overall"], "scores": d["review"]["scores"]}
                           for d in session.drafts if d.get("review")],
                  draft_history=[{"n": d["n"], "parts": d["parts"], "buildable": d["buildable"],
                                  "error": bool(d["error"]), "report": d["report"]} for d in session.drafts],
                  served_models=sorted({c["served"] for c in run.calls}))
    json.dump(result, open(os.path.join(run_dir, "result.json"), "w"), indent=1, default=str)
    run.log("result", **{k: v for k, v in result.items() if k not in ("draft_history",)})
    run.transcript.close()
    return result


GATE_NOTE = """RELEASE REVIEW: export is checked by an independent art director who scores the draft from 1 to 10 \
against the standard of official LEGO sets (real sets score about 7). Below {score}, the export is refused and you \
get the defect list; fix those with repair and export again. Expect several rounds - use them: each round should visibly improve the model \
(shape and proportions first, then surfaces, then details). You can also call compare at any time for a review."""


GATE_NOTE_AUTO = """RELEASE REVIEW: an independent art director scores every buildable draft from 1 to 10 against \
the standard of official LEGO sets (real sets score about 7) and lists the defects, shape first; the review comes \
back with the build result. Export is refused below {score} while budget remains. Use the rounds: each one should \
visibly improve the model - shape and proportions first, then details."""


def first_message(session: Session, cfg: dict, target: float, size_hint: str | None) -> list[dict]:
    content = []
    recs = getattr(session, "exemplars", None)
    if recs:
        from . import exemplar
        ex = exemplar.blocks(recs)
        # the examples are the same for every request of this kind: cache them for an hour, ahead of the request
        ex[-1] = {**ex[-1], "cache_control": {"type": "ephemeral", "ttl": "1h"}}
        content += ex
    content.append(_text(f"Request:\n{session.prompt}"))
    for k, p in enumerate(session.photos):
        content += [_text(f"Reference photo {k + 1} (match its subject, pose, proportions and colours):"),
                    photo_block(p)]
    notes = []
    if getattr(session, "brief", None):
        notes.append("ART DIRECTOR'S BRIEF (the release review judges the model against this):\n" + session.brief + "\n")
    if size_hint:
        notes.append(size_hint)
    if cfg.get("part_budget"):
        from .prompts import budget_note, economy_note
        notes.append((economy_note if cfg.get("shell") else budget_note)(int(cfg["part_budget"])))
    if cfg.get("shell"):
        notes.append("BUDGET: enough for roughly 8 to 12 build/repair rounds; each result tells you how many are left. "
                     "Plan them: one round for the bodies, two or three to correct the drawing, then the details, then "
                     "the review's points. A repair that changes a few numbers costs little; rewriting the whole "
                     "script costs several rounds. Do not stop or export while rounds remain and the views still "
                     "look generic.")
    else:
        notes.append(f"You have about {cfg.get('max_builds', 8)} build/repair calls. Spend them well: a strong "
                     f"complete first draft, then targeted fixes.")
    if cfg.get("gate"):
        notes.append((GATE_NOTE_AUTO if cfg["gate"].get("auto") else GATE_NOTE).format(
            score=cfg["gate"].get("min_score", 7)))
    content.append(_text("\n".join(notes)))
    return content


def _loop(client, run, session, cfg, model, effort, cache, fallbacks, history, size_hint):
    system = system_blocks(cfg)
    tools = session.tool_defs()
    first = first_message(session, cfg, run.target, size_hint)
    if not cache:
        system = [{k: v for k, v in b.items() if k != "cache_control"} for b in system]
        first = [{k: v for k, v in b.items() if k != "cache_control"} for b in first]
    repair_effort = cfg.get("repair_effort")
    if repair_effort == effort or history == "fresh":
        repair_effort = None
    current_effort = effort
    full_draft = max(20, int(0.5 * cfg["part_budget"])) if cfg.get("part_budget") else 40

    def wanted_effort() -> str:
        """Design effort while designing or reshaping; the cheaper effort for mechanical fixes (overlaps, loose
        parts, script errors) once a complete draft exists."""
        if not repair_effort or not any(d["parts"] >= full_draft for d in session.drafts):
            return effort
        last = session.drafts[-1]
        return repair_effort if not last["buildable"] else effort
    if cfg.get("start_script"):
        first = first + refinement_start(session, cfg)
    messages = [{"role": "user", "content": first}]
    nudged = False
    turns = 0
    retried_max = False
    while True:
        run.check()
        turns += 1
        if turns > cfg.get("max_turns", 16):
            run.log("stop", reason="max_turns")
            break
        est = max(0.12, (run.calls[-1]["usd"] if run.calls else 0.3) * 1.5)
        if run.spent + est > run.hard:
            run.log("stop", reason="hard_budget", spent=run.spent)
            break
        if run.spent >= (float(cfg["spend_to"]) * 1.06 if cfg.get("spend_to") else run.target * 1.6):
            run.log("stop", reason="over_target", spent=run.spent)
            break
        # never let one long answer carry the run past the hard limit: cap the output by what is left
        out_price = ledger.price(model)[0][1] / 1e6
        gen = [c for c in run.calls if c["purpose"] == "generate"]
        last_in = max(0.0, gen[-1]["usd"] - gen[-1]["output"] * out_price) if gen else 0.3
        room = run.hard - run.spent - max(0.03, 1.3 * last_in)
        cap = int(room / out_price)
        if cap < 1200:
            run.log("stop", reason="hard_budget", spent=run.spent)
            break
        resp = call_model(client, run, model=model, effort=effort, system=system, messages=messages, tools=tools,
                          cache=cache, fallbacks=fallbacks, max_tokens=min(MAX_TOKENS, cap))
        for b in resp.content:
            if b.type == "text" and b.text.strip():
                run.log("assistant_text", text=b.text[:4000])
            elif b.type == "tool_use":
                inp = b.input if isinstance(b.input, dict) else {}
                short = {k: (v if not isinstance(v, str) or len(v) < 6000 else v[:6000] + "...") for k, v in inp.items()}
                run.log("tool_use", name=b.name, input=short)
        if resp.stop_reason == "refusal":
            run.log("stop", reason="refusal")
            raise RuntimeError("the model declined the request (stop_reason refusal)")
        if resp.stop_reason == "max_tokens":
            if retried_max:
                raise RuntimeError("output was cut off twice at max_tokens")
            retried_max = True
            run.log("stop", reason="max_tokens_retry")
            continue
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "tool_use":
            results = []
            built = False
            for b in resp.content:
                if b.type != "tool_use":
                    continue
                out, err = session.handle(b.name, b.input)
                built = built or b.name in ("build", "repair")
                for blk in out:
                    if blk["type"] == "text":
                        run.log("tool_result", name=b.name, error=err, text=blk["text"][:5000])
                # the API only accepts is_error on text-only results
                flag = bool(err) and all(blk["type"] == "text" for blk in out)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out, "is_error": flag})
            if session.exported:
                run.log("stop", reason="exported")
                break
            note = _budget_note(run, session, cfg)
            if note:
                results.append(_text(note))
            if session.builds >= cfg.get("max_builds", 12) + 1:
                run.log("stop", reason="max_builds")
                break
            if history == "fresh" and built and session.current() is not None:
                messages = [{"role": "user", "content": first + _fresh_context(session, results, note)}]
            elif wanted_effort() != current_effort:
                # A per-message effort change keeps the cached prefix; it takes effect at a user turn that carries
                # new input (a text block, not only tool results).
                current_effort = wanted_effort()
                if not any(r.get("type") == "text" for r in results):
                    results.append(_text("Continue: fix what the check reports." if current_effort == repair_effort
                                         else "Continue: the draft is buildable - now improve how it looks."))
                messages.append({"role": "user", "content": results})
                messages.append({"role": "system", "content": [], "output_config": {"effort": current_effort}})
                run.log("effort_switch", to=current_effort)
            else:
                messages.append({"role": "user", "content": results})
            continue
        # end_turn without export
        if session.current() is not None and (not nudged or (cfg.get("shell") and nudged < 2)):
            nudged = int(nudged) + 1
            left = int(max(0.0, _spend_to(run, cfg) - run.spent) / _round_cost(run))
            d = session.current()
            rv = d.get("review") or {}
            below = (cfg.get("gate") and rv.get("overall") is not None
                     and rv["overall"] < float(cfg["gate"].get("min_score", 7)))
            if cfg.get("shell") and left >= 2 and (below or not d["buildable"]):
                messages.append({"role": "user", "content": [_text(
                    f"Do not stop here: about {left} build/repair rounds are still in the budget and the draft is "
                    f"{'below the bar' if below else 'not buildable'}. Take the first open defect, correct the "
                    f"drawing (or the detail) with repair, and go on. Call export when the rounds are used up or "
                    f"the review passes.")]})
            else:
                messages.append({"role": "user", "content": [_text(
                    "If you are finished, call export. Otherwise continue improving the draft with repair.")]})
            continue
        run.log("stop", reason="end_turn")
        break


def refinement_start(session: Session, cfg: dict) -> list[dict]:
    """Refinement pass: rebuild an existing script as draft 1, get an independent review, and hand both over."""
    out, err = session.handle("build", {"code": cfg["start_script"]})
    review = ""
    d = session.current()
    if d is not None and session.critic is not None:
        try:
            review = session.critic(session, d)
        except Exception as e:  # noqa
            review = ""
    blocks = [_text("You are continuing work on an existing draft of this model, not starting over. Its script:\n\n"
                    f"```python\n{session.script}\n```\n\nResult of running it (draft 1):")]
    blocks.extend(out)
    if review:
        blocks.append(_text(review))
    budget = cfg.get("part_budget")
    blocks.append(_text(
        "Improve it with repair edits (or one rebuild if the structure has to change): fix the most visible flaws "
        "first - silhouette and proportions, then surfaces, then small details." +
        (f" The draft uses {d['parts']} of {budget} budgeted parts; spend the unused parts where they improve the "
         f"look most, and stay within the budget." if budget and d is not None else "") +
        " Keep it buildable, then export."))
    return blocks


def _fresh_context(session: Session, results: list[dict], note: str | None) -> list[dict]:
    """Restart the conversation carrying only the current script and its latest result."""
    d = session.drafts[-1]
    out = [_text(f"You are part-way through this job (draft {d['n']} of your work). Your current script:\n\n"
                 f"```python\n{session.script}\n```\n\nLatest result of running it:")]
    for r in results:
        if r.get("type") == "tool_result":
            out.extend(r["content"])
    if note:
        out.append(_text(note))
    out.append(_text("Continue: improve it with repair (or build), then export."))
    return out
