"""One disposable interpreter per run. Instrumentation never touches the app's agent."""
import json
import os
import shutil
import sys
import time
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

from .api import BACKEND, read, save


def clean(value):
    if isinstance(value, (tuple, list)):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        if value.get("type") in ("image", "input_image"):
            return "[image]"
        return {str(k): clean(v) for k, v in value.items()
                if k not in ("signature", "encrypted_content", "data", "openai_item") and not str(k).startswith("_")}
    return value


class Trace:
    def __init__(self, root, config):
        self.root = root
        self.config = config
        self.stage = "setup"
        self.started = time.monotonic()
        self.files = set()
        self.views = 0
        self.stream = (root / "trace.jsonl").open("w", encoding="utf-8")
        self.prefixes = [(str(root) + os.sep, "run/"),
                         (str(Path(os.getenv("LDRAW_DIR", "~/ldraw")).expanduser()) + os.sep, "ldraw/"),
                         (str(BACKEND) + os.sep, "")]

    def log(self, name, data, stage=None):
        record = dict(stage=stage or self.stage, name=name, data=clean(data),
                      seconds=round(time.monotonic() - self.started, 2))
        self.stream.write(json.dumps(record, default=str) + "\n")
        self.stream.flush()

    def audit(self, event, args):
        if event != "open" or not isinstance(args[0], str) or not str(args[1]).startswith("r"):
            return
        for prefix, label in self.prefixes:
            if args[0].startswith(prefix):
                path = label + args[0][len(prefix):].replace(os.sep, "/")
                if path.startswith(("pip_engineer/", "pip_agent/", "pip_premium_chatgpt/", "src/data/", "ldraw/", "run/")):
                    if "__pycache__" not in path and (self.stage, path) not in self.files:
                        self.files.add((self.stage, path))
                        self.log("File read", path)
                break

    @contextmanager
    def scope(self, stage, name, source):
        previous, self.stage = self.stage, stage
        self.log(name, source)
        try:
            yield
        finally:
            self.stage = previous

    def capture_views(self, paths):
        # Keep each revision even when the engine reuses its output folder.
        folder = self.root / "views"
        folder.mkdir(exist_ok=True)
        for path in paths:
            self.views += 1
            shutil.copyfile(path, folder / f"{self.views}.png")
            self.log("View", dict(number=self.views, file=path.name))

    def observe(self, owner, method, stage, describe=None, views=None):
        original = getattr(owner, method)
        source = original.__module__.replace(".", "/") + ".py"

        @wraps(original)
        def traced(*args, **kwargs):
            with self.scope(stage, original.__qualname__, source):
                result = original(*args, **kwargs)
                if views:
                    self.capture_views(views(result, *args, **kwargs))
                if describe:
                    self.log("Result", describe(result))
                return result
        setattr(owner, method, traced)

    def prompt(self, stage, system, messages, **settings):
        extra = self.config.get(stage) if stage in ("design", "review") else None
        if extra:
            system += "\n\n" + extra
        self.log("Prompt", dict(system=system, messages=messages, **settings))
        return system

    def event(self, kind, data):
        if kind in ("thinking", "text"):  # recorded once in the complete reply
            return
        stage = {"example_selection": "search", "recipe_suggestions": "search",
                 "tool_call": "build", "tool_result": "build", "done": "finish"}.get(kind)
        if kind == "turn" and self.stage == "setup":
            stage = "design"
        self.log(kind, data, stage)


class Sample:
    """Scripted tool choices, real Pip execution. Never calls a provider."""
    model = "gpt-6.2-sol"
    first = True

    def send(self, system, tools, messages, **kwargs):
        from pip_agent.provider import ModelReply

        if not tools:
            return ModelReply([dict(type="text", text="READY")], "end_turn",
                              dict(input_tokens=0, output_tokens=0), self.model)
        if self.first:
            name = "build"
            args = dict(code='''module("tower")
for course in range(5):
    fill(rect(0, 0, 4, 4), course * 3, "Red" if course % 2 == 0 else "White")
fill(rect(-1, -1, 5, 5), 15, "Black", kind="plate")
fill(rect(1, 1, 3, 3), 16, "Yellow")
fill(rect(0, 0, 4, 4), 19, "Red", kind="plate")''', notes="Check the lantern platform.")
            self.first = False
        else:
            name = "finish"
            args = dict(title="Beacon", summary="Striped lighthouse with a yellow lantern.")
        return ModelReply([dict(type="tool_use", name=name, input=args, id=name)], "tool_use", dict(input_tokens=0, output_tokens=0), self.model)


def standard(trace, sample):
    from pip_agent import app, checks, lean, repair, runner, software_render, tools

    c = trace.config
    trace.observe(app, "lean_v2_system_prompt", "setup")
    for method in ("_add_recipes", "_add_examples", "_vehicle_start", "_describe_example_reference"):
        trace.observe(app, method, "search")
    trace.observe(lean.LeanAgent, "_act", "build")
    trace.observe(lean.LeanAgent, "_request", "design")
    trace.observe(lean.LeanAgent, "_look_up", "search")
    trace.observe(tools.Toolbox, "publish", "finish")
    trace.observe(lean.LeanAgent, "_review_shape", "review")
    trace.observe(runner.SubprocessScriptRunner, "run", "build",
                  lambda r: dict(error=r.error, line=r.line, output=r.output))
    trace.observe(checks.ModelChecker, "check", "checks", lambda r: r.to_dict())
    trace.observe(repair.BuildRepairer, "repair", "checks", lambda r: vars(r[1]))
    trace.observe(software_render.SoftwareRenderer, "render", "render",
                  views=lambda result, *a, **kw: [v.path for v in result])

    def instrument(client):
        send = client.send

        def traced(system, tools, messages, **kwargs):
            stage = trace.stage if trace.stage in ("search", "review") else "design"
            if system.startswith(("Review the rendered", "Inspect the rendered")):
                stage = "review"
            with trace.scope(stage, client.model, send.__module__.replace(".", "/") + ".py"):
                system = trace.prompt(stage, system, messages, tools=tools, max_tokens=kwargs.get("max_tokens"))
                reply = send(system, tools, messages, **kwargs)
                for block in reply.content:
                    if block["type"] in ("thinking", "reasoning"):
                        trace.log("Reasoning summary", block.get("thinking") or block.get("summary"))
                    elif block["type"] in ("text", "tool_use"):
                        trace.log("Response", block.get("text", block))
                trace.log("Usage", reply.usage)
                return reply

        client.send = traced
        return client

    factory = app._client
    app._client = lambda *a, **kw: instrument(factory(*a, **kw))
    options = app.Options(method="lean-v2", software_rendering=True, pip_recovery=True,
                          model=Sample.model if sample else c["model"], effort=c["effort"],
                          budget_usd=c["budget"], max_steps=c["rounds"], max_parts=c["parts"],
                          examples=c["examples"] and not sample, example_query=c["search"] or None,
                          jev_key="" if sample else None)
    session = trace.root / "session"
    brief = "A striped lighthouse" if sample else c["prompt"]
    trace.log("Request", brief)
    result = app.start_build(brief, session, options, on_event=trace.event,
                             client=instrument(Sample()) if sample else None)
    meta = app.Session.load(session).meta
    for key in ("recipe_search", "active_recipes", "example_selection"):
        if key in meta:
            trace.log(key, meta[key], "search")
    trace.log("Outcome", result.published or result.reason, "finish")
    if result.published:
        artifacts(trace, session / result.published["path"])
    elif result.rejected:
        artifacts(trace, session / result.rejected)
    return dict(status=result.status, reason=result.reason, cost=str(result.spent_usd))


def artifacts(trace, folder):
    for name in ("model.ldr", "preview.png", "build.py", "design.lua", "bom.csv", "parts.csv"):
        if (folder / name).is_file():
            shutil.copyfile(folder / name, trace.root / name)


def premium(trace):
    os.environ["PIP_STUDWORK_JOB"] = str(trace.root)
    from pip_premium_chatgpt.engine import embeddings, provider

    provider.api_key = os.environ["ANTHROPIC_API_KEY"]
    embeddings.api_key = os.getenv("OPENAI_API_KEY")
    complete = provider.complete

    def traced(run, phase, system, messages, **kwargs):
        stage = "design"
        if phase.startswith(("search", "body-selection", "example-selection")):
            stage = "search"
        elif phase not in ("draft", "target", "retry", "fresh", "invent"):
            stage = "review"
        with trace.scope(stage, phase, "pip_premium_chatgpt/engine/provider.py"):
            system = trace.prompt(stage, system, messages, **kwargs)
            answer = complete(run, phase, system, messages, **kwargs)
            trace.log("Response", answer[0])
            return answer

    provider.complete = traced
    from pip_premium_chatgpt.worker import preflight
    from pip_premium_chatgpt.engine import pipeline, review, invention, targets

    trace.log("Request", trace.config["prompt"])
    preflight()
    trace.observe(targets, "prepare", "search")
    trace.observe(invention, "study", "design", lambda study: study)
    trace.observe(pipeline.Design, "draft", "design")
    trace.observe(pipeline, "construct", "build")
    trace.observe(review, "construct", "build")
    trace.observe(review, "views", "render",
                  views=lambda result, parts, folder, **kw: sorted(Path(folder).glob("*.png")))
    trace.observe(pipeline, "stage", "checks", lambda pair: pair[1])
    trace.observe(pipeline, "choose", "review", str)
    trace.observe(pipeline, "export", "finish")
    c = trace.config
    result = pipeline.run(pipeline.Options(run="build", prompt=c["prompt"], workshop=True, cache=True,
                                           effort=c["effort"], revisions=c["rounds"] - 1,
                                           cap=c["budget"], reference_search=c["examples"]))
    folder = trace.root / "runs/build"
    for name in ("request", "target", "retrieval", "refinement"):
        path = folder / f"{name}.json"
        if path.is_file():
            trace.log(name, read(path), "review" if name == "refinement" else "search")
    trace.log("Outcome", result, "finish")
    if result["finished"]:
        artifacts(trace, folder / "final")
        preview = folder / str(result["selected"]) / "angle.png"
        if preview.exists():
            shutil.copyfile(preview, trace.root / "preview.png")
            trace.log("Selected view", preview.name, "render")
    return dict(status="published" if result["finished"] else "failed", cost=result["cost_usd"])


def main(root):
    record = read(root / "config.json")
    trace = Trace(root, record["config"])
    sys.addaudithook(trace.audit)
    try:
        if not record["sample"] and trace.config["model"] == "pip-engineer":
            from .engineer import engineer
            result = engineer(trace)
        elif not record["sample"] and trace.config["model"] == "premium":
            result = premium(trace)
        else:
            result = standard(trace, record["sample"])
    except FileNotFoundError as exc:
        missing = Path(str(exc.filename or exc)).name
        result = dict(status="failed", reason=f"Missing {missing}. Check the LDraw installation and LDRAW_DIR.")
    except Exception as exc:
        import traceback
        traceback.print_exc()
        result = dict(status="failed", reason=f"{type(exc).__name__} · See local backend log")
    result["artifacts"] = [p.name for p in root.iterdir() if p.name == "parts.json" or p.suffix in (".png", ".ldr", ".lua", ".py", ".csv")]
    save(root / "result.json", result)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
