"""Pip Premium, Claude version 1: the adapter the site calls, its worker protocol and its script isolation."""
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from pip_agent_support import make_library

from pip_premium import generation as premium
from pip_premium_claude_v1 import generation, runtime
from pip_premium_claude_v1.brickforge import sandbox
from src.requests.pipToBricks import PROGRESS
from src.utils.generation_budget import GenerationUsage

BACKEND = Path(generation.__file__).resolve().parent.parent
BRICKS = ("0 Claude v1\n0 STEP\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
          "0 STEP\n1 15 0 -24 0 1 0 0 0 1 0 0 0 1 3001.dat\n")
# Stands in for the worker: records what it was given, then speaks the worker's protocol.
FAKE_WORKER = r'''
import json, os, sys
job = json.loads(sys.stdin.read())
run = job["run_dir"]
os.makedirs(run)
with open(os.path.join(run, "seen.json"), "w") as seen:
    json.dump({"job": {**job, "key": len(job["key"])}, "environment": sorted(os.environ)}, seen)
model = os.path.join(run, "model.ldr")
with open(model, "w") as output:
    output.write(job["prompt"])
print("a line for the log, not for the service", file=sys.stderr)
for kind, data in (
    ("tool_use", {"name": "find_parts"}), ("tool_use", {"name": "build"}),
    ("call", {"served": "claude-opus-5-6", "usd": 0.25, "input": 1200, "output": 300, "cache_read": 900,
              "cache_write": 0}),
    ("tool_use", {"name": "compare"}), ("tool_use", {"name": "export"}),
    ("result", {"finished": True, "model": model, "parts": 2}),
):
    print(json.dumps({"kind": kind, "data": data}), flush=True)
'''


@pytest.fixture
def stored(monkeypatch):
    """The site's own preview step, which needs the parts library and a renderer."""
    previews = []
    monkeypatch.setattr(premium, "_library", lambda: "library")
    monkeypatch.setattr(premium, "_preview", lambda root, library, parts, ldraw, refined=False:
                        previews.append((root, library, len(parts), refined)) or b"png")
    return previews


def worker(monkeypatch, source):
    monkeypatch.setattr(generation, "WORKER", (sys.executable, "-c", source))


def folder(tmp_path, name):
    (tmp_path / name).mkdir()
    return tmp_path / name


def finishing(monkeypatch, outcome, model=BRICKS):
    """A worker that ends with ``outcome``, having written ``model`` where a finished build leaves it."""
    def work(job, folder, on_event):
        path = folder / "model.ldr"
        path.write_text(model)
        return {"model": str(path), **outcome}

    monkeypatch.setattr(generation, "_work", work)


def test_a_build_runs_in_its_own_process_and_returns_what_the_site_stores(tmp_path, monkeypatch, stored):
    worker(monkeypatch, FAKE_WORKER)
    for secret in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SUPABASE_SERVICE_ROLE_KEY"):
        monkeypatch.setenv(secret, "service-secret")
    monkeypatch.setenv("LDRAW_DIR", str(tmp_path / "ldraw"))
    events = []

    ldraw, script, preview = generation.build(tmp_path, BRICKS, [b"jpeg"], "secret-key",
                                              lambda kind, data: events.append((kind, data)), None, 1200)

    assert (ldraw, preview) == (BRICKS, b"png")
    assert script.splitlines() == ["r0=(1,0,0,0,1,0,0,0,1)", "place_ldu('3001',4,(0,0,0),r0)",
                                   "place_ldu('3001',15,(0,-24,0),r0)"]
    assert stored == [(tmp_path, "library", 2, True)]
    seen = json.loads((tmp_path / "claude-v1" / "run" / "seen.json").read_text())
    job = seen["job"]
    # The approved configuration, and the key on the pipe rather than in the worker's environment.
    assert job["key"] == len("secret-key")
    assert (job["model"], job["effort"], job["target"], job["hard"]) == ("claude-opus-5-6", "high", 1.10, 2.00)
    assert job["settings"] == generation.SETTINGS
    assert (job["part_budget"], job["size_hint"]) == (1200, generation.scale(1200))
    assert [Path(photo).read_bytes() for photo in job["photos"]] == [b"jpeg"]
    assert "LDRAW_DIR" in seen["environment"]
    assert not {"ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SUPABASE_SERVICE_ROLE_KEY"} & set(seen["environment"])
    # Progress and spending reach the job in the vocabulary it already understands.
    steps = [data["name"] for kind, data in events if kind == "tool_call"]
    assert steps == ["find_parts", "build", "render", "finish"]
    assert all(step in PROGRESS for step in generation.STEPS.values())
    ledger = GenerationUsage("generation")
    ledger.extend([data["usage"] for kind, data in events if kind == "turn"])
    assert ledger.values()["estimated_cost_usd"] == "0.25"
    assert (ledger.values()["input_tokens"], ledger.values()["output_tokens"]) == (1200, 300)
    assert ledger.calls[0]["model"] == "claude-opus-5-6" and ledger.calls[0]["cache_read_tokens"] == 900
    assert [kind for kind, _ in events][-2:] == ["done", "studio_render"]


def test_the_part_budget_follows_the_approved_scale():
    assert "about 16 studs" in generation.scale(160)
    assert "about 31 studs" in generation.scale(900)
    assert generation.SETTINGS["extras"] is False and generation.HARD_USD == 2.00


@pytest.mark.parametrize(("limit", "budget"), [(None, 900), (400, 400), (100_000, 1500)])
def test_the_part_budget_is_the_customers_limit_within_what_was_tested(tmp_path, monkeypatch, stored, limit, budget):
    jobs = []

    def work(job, folder, on_event):
        jobs.append(job)
        (folder / "model.ldr").write_text(BRICKS)
        return {"finished": True, "model": str(folder / "model.ldr")}

    monkeypatch.setattr(generation, "_work", work)
    generation.build(tmp_path, "A boat", None, "key", None, None, limit)
    assert jobs[0]["part_budget"] == budget


def test_a_parts_list_is_refused_before_anything_is_started(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "_work", lambda *_: pytest.fail("a worker was started"))
    with pytest.raises(ValueError, match="cannot build from a parts list"):
        generation.build(tmp_path, "A boat", None, "key", None, inventory=object())
    assert not any(tmp_path.iterdir())


def test_an_unfinished_build_and_a_host_without_isolation_are_told_apart(tmp_path, monkeypatch, stored):
    finishing(monkeypatch, {"finished": False, "failure": "hard budget"})
    with pytest.raises(ValueError, match="could not finish this Premium build"):
        generation.build(folder(tmp_path, "a"), "A boat", None, "key", None)
    finishing(monkeypatch, {"finished": False, "failure": "isolation", "detail": "no script account"})
    with pytest.raises(RuntimeError, match="cannot be isolated"):
        generation.build(folder(tmp_path, "b"), "A boat", None, "key", None)
    assert stored == []


def test_the_finished_model_must_meet_the_sites_rules(tmp_path, monkeypatch, stored):
    finishing(monkeypatch, {"finished": True})
    with pytest.raises(ValueError, match="Reduce the model to 1 pieces or fewer"):
        generation.build(folder(tmp_path, "a"), "A boat", None, "key", None, None, 1)
    finishing(monkeypatch, {"finished": True}, "1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n")
    with pytest.raises(ValueError, match="explicit LDraw colors"):
        generation.build(folder(tmp_path, "b"), "A boat", None, "key", None)
    assert stored == []


def test_the_model_is_read_only_from_the_jobs_own_folder(tmp_path, monkeypatch):
    work = folder(tmp_path, "a")
    outside = tmp_path / "outside.ldr"
    outside.write_text(BRICKS)
    (work / "link.ldr").symlink_to(outside)
    stamped = BRICKS.replace("0 STEP", "0 !LICENSE Redistributable under CCAL version 2.0\n0 STEP", 1)
    (work / "model.ldr").write_text(stamped)
    assert generation._model_text(work, str(work / "model.ldr")) == BRICKS  # no licence claim rides along
    for name in (outside, work / "link.ldr", work / "missing.ldr", work / ".." / "outside.ldr", None, ""):
        with pytest.raises(ValueError, match="could not finish"):
            generation._model_text(work, name)
    monkeypatch.setattr(generation, "MODEL_FILE_BYTES", 10)
    with pytest.raises(ValueError, match="could not finish"):
        generation._model_text(work, str(work / "model.ldr"))


def test_a_worker_that_breaks_the_protocol_or_dies_fails_the_build_without_leaking_a_key(tmp_path, monkeypatch):
    worker(monkeypatch, "print('not json', flush=True)")
    with pytest.raises(RuntimeError, match="could not be read"):
        generation._work({"key": "k"}, folder(tmp_path, "a"), None)
    worker(monkeypatch, "import sys; print('sk-ant-" + "a" * 30 + " rejected', file=sys.stderr); sys.exit(3)")
    with pytest.raises(RuntimeError, match=r"without a result \(exit 3\)") as failure:
        generation._work({"key": "k"}, folder(tmp_path, "b"), None)
    assert "rejected" in str(failure.value) and "a" * 30 not in str(failure.value)


def test_cancelling_the_job_stops_the_worker(tmp_path, monkeypatch):
    mark = tmp_path / "pid"
    worker(monkeypatch, f"import os, time; open({str(mark)!r}, 'w').write(str(os.getpid())); time.sleep(120)")
    monkeypatch.setattr(generation, "TICK_SECONDS", 0.2)

    class Cancelled(Exception):
        pass

    def on_event(kind, data):
        if kind == "checkpoint" and mark.exists() and mark.read_text():  # the job looks between steps
            raise Cancelled

    with pytest.raises(Cancelled):
        generation._work({"key": "k"}, folder(tmp_path, "a"), on_event)
    with pytest.raises(ProcessLookupError):
        os.kill(int(mark.read_text()), 0)


@pytest.mark.parametrize("script", [
    "g = (x for x in [1])\nf = g.gi_frame.f_back\n",  # a generator's frame leads back to the host's globals
    "x = ().__class__\n", "f = (lambda: 0).__globals__\n", "import os\n", "from subprocess import run\n",
    "open('/etc/passwd')\n", "getattr(add, 'x')\n", "eval('1')\n", "class A: pass\n", "__builtins__\n",
])
def test_scripts_cannot_reach_past_the_build_functions(script):
    assert sandbox.check_source(script)


def test_an_ordinary_build_script_passes_the_static_check():
    assert sandbox.check_source(
        "import math\nfor i in range(4):\n    add('3001', i * 4, 0, 0, 'red', rot=90)\nprint(math.pi)\n") is None


def test_a_script_processes_answer_is_checked_before_it_is_used(tmp_path, monkeypatch):
    row = {"part": "3001.dat", "color": 4, "M": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0], "group": "body\n1 x", "line": 3}
    model, info = sandbox._model({"parts": [row], "printed": ["hello"], "error": "not a record"}, "model")
    assert len(model.placements) == 1 and model.placements[0].group == "body1 x"
    assert info == {"error": None, "printed": ["hello"], "notes": []}
    for bad in ({"part": "../../etc/passwd"}, {"part": "3001.dat\n1 0"}, {"M": [float("nan")] * 12}, {"M": [1, 2]}):
        with pytest.raises((ValueError, TypeError)):
            sandbox._model({"parts": [{**row, **bad}]}, "model")
    with pytest.raises(ValueError, match="too many parts"):
        sandbox._model({"parts": [row] * (sandbox.MAX_RESULT_PARTS + 1)}, "model")
    # A link left where the answer is expected is not followed, and an oversized answer is not read.
    answer = tmp_path / "build_result.json"
    answer.write_text(json.dumps({"parts": []}))
    (tmp_path / "link.json").symlink_to(answer)
    assert sandbox._read_result(str(answer)) == {"parts": []}
    assert sandbox._read_result(str(tmp_path / "link.json")) is None
    monkeypatch.setattr(sandbox, "RESULT_LIMIT", 4)
    assert sandbox._read_result(str(answer)) is None


def test_packaged_files_are_placed_whole_and_a_hostile_archive_is_refused(tmp_path, monkeypatch):
    writes = []
    target = tmp_path / "index.json"
    for _ in range(2):  # the second worker finds it in place
        runtime._place(target, lambda staged: writes.append(staged) or staged.write_text("{}"))
    assert target.read_text() == "{}" and len(writes) == 1 and list(tmp_path.glob(".staging-*")) == []

    archive = tmp_path / "shadow.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("parts/3001.dat", "0 shadow")
        bundle.writestr("../escaped.dat", "0 outside")
    monkeypatch.setattr(runtime, "SHADOW_ARCHIVE", archive)
    cache = tmp_path / "cache"
    cache.mkdir()
    with pytest.raises(ValueError, match="Unexpected path"):
        runtime._shadow(cache)
    assert not (tmp_path / "escaped.dat").exists() and list(cache.iterdir()) == []


def test_a_build_gives_way_to_the_service_it_runs_beside():
    """Checked in a process of its own, because a process cannot take its priority back."""
    code = "\n".join([
        "import os, pathlib",
        "from pip_premium_claude_v1 import worker",
        "worker.step_aside()",
        "score = pathlib.Path('/proc/self/oom_score_adj')",
        "print(os.nice(0), score.read_text().strip() if score.exists() else 'none')"])
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    priority, first_to_go = done.stdout.split()
    assert int(priority) >= 10 and first_to_go in ("1000", "none")


def test_every_file_the_engine_loads_at_run_time_is_in_the_repository():
    """A fresh checkout holds only what is committed, so a file lost to an ignore rule fails here, not in a build."""
    home = runtime.HOME
    needed = ["data/ldcad-shadow.zip", "data/rebrickable_index.json.gz", "render/page.html", "render/three/LICENSE",
              "render/three/build/three.module.js", "render/three/build/three.core.js",
              "render/three/examples/jsm/loaders/LDrawLoader.js",
              "render/three/examples/jsm/materials/LDrawConditionalLineMaterial.js",
              "render/three/examples/jsm/environments/RoomEnvironment.js", "brickforge/shadow_extra/parts/5852.dat"]
    assert [name for name in needed if not (home / name).is_file()] == []
    assert len(list((home / "data").glob("palette_*.txt"))) == 1
    with zipfile.ZipFile(runtime.SHADOW_ARCHIVE) as archive:
        names = set(archive.namelist())
    assert {"LICENSE.md", "p/stud.dat", "parts/3003.dat"} <= names and len(names) > 4000


def engine_process(tmp_path, code):
    """Run ``code`` in a fresh interpreter, as the worker starts: the engine reads its places once, at import."""
    environment = {name: os.environ[name] for name in ("PATH", "HOME", "LANG", "TMPDIR") if name in os.environ}
    environment.update(LDRAW_DIR=str(make_library(tmp_path / "ldraw")), PIP_AGENT_CACHE=str(tmp_path / "cache"),
                       PYTHONPATH=str(BACKEND))
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=environment, capture_output=True,
                          text=True, timeout=600)


def test_one_brick_is_built_in_isolation_before_any_paid_call(tmp_path):
    """The worker's first step, end to end: packaged files placed, a script run under this host's isolation."""
    run = engine_process(tmp_path, f"""
from pip_premium_claude_v1 import runtime, worker
engine = runtime.engine()
print("REFUSED", worker.probe({str(tmp_path / "a")!r}))
print("GUEST", engine.sandbox.guest is not None)
""")
    assert "REFUSED None" in run.stdout, run.stdout + run.stderr
    # On Linux the script's process confines itself; a developer's Mac uses the system sandbox instead.
    assert f"GUEST {sys.platform.startswith('linux')}" in run.stdout
    built = json.loads((tmp_path / "a" / "probe" / "build_result.json").read_text())
    assert [part["part"] for part in built["parts"]] == ["3001.dat"] and built["error"] is None
    cache = next((tmp_path / "cache").glob("claude-v1-*"))
    assert (cache / "rebrickable_index.json").is_file() and any(cache.glob("shadow-*/p/stud.dat"))


def test_a_part_is_measured_a_chunk_of_samples_at_a_time_with_the_same_result(tmp_path):
    """Holding every surface sample of a large plate at once took gigabytes. In pieces, nothing changes."""
    run = engine_process(tmp_path, """
import numpy as np
from pip_premium_claude_v1 import runtime
runtime.engine()
from pip_premium_claude_v1.brickforge import shapes
from pip_premium_claude_v1.brickforge.ldraw import library
whole = shapes.build_shape("3001.dat")
shapes.SAMPLE_CHUNK = 5
pieces = shapes.build_shape("3001.dat")
fields = ("origin", "voxel", "depth", "pts", "lo", "hi", "volume", "com")
print("FIELDS", all(np.array_equal(getattr(whole, name), getattr(pieces, name)) for name in fields))
# The test points as the engine first chose them: every sample at once, the first one in each cell.
triangles, _ = library().mesh("3001.dat")
samples = shapes.sample_tris(triangles, whole.voxel * 0.5)
cell = np.floor(samples / 2.0).astype(np.int64)
key = (cell[:, 0] * 73856093) ^ (cell[:, 1] * 19349663) ^ (cell[:, 2] * 83492791)
_, first = np.unique(key, return_index=True)
print("POINTS", np.array_equal(pieces.pts, samples[first].astype(np.float32)), len(pieces.pts) > 8)
print("CHUNKS", sum(1 for _ in shapes.sample_chunks(triangles, whole.voxel * 0.5, 5)) > 8, whole.volume > 0)
""")
    assert "FIELDS True" in run.stdout, run.stdout + run.stderr
    assert "POINTS True True" in run.stdout and "CHUNKS True True" in run.stdout, run.stdout


CONFINED = """
import json, os, resource, socket, sys, threading
from pip_premium_claude_v1.brickforge import runner
runner.confine()
assert "BRICKFORGE_LIMITS" not in os.environ
refused = []
for name, attempt in (
    ("socket", socket.socket), ("fork", os.fork), ("exec", lambda: os.execv(sys.executable, [sys.executable, "-V"])),
    ("thread", lambda: threading.Thread(target=print).start()), ("signal", lambda: os.kill(os.getppid(), 0)),
):
    try:
        attempt()
    except (PermissionError, RuntimeError):
        refused.append(name)
import numpy
assert numpy.allclose(numpy.linalg.inv(numpy.eye(3) * 2), numpy.eye(3) / 2)
with open(sys.executable, "rb") as readable:
    assert readable.read(4)
limits = [resource.getrlimit(limit)[1] for limit in (resource.RLIMIT_CPU, resource.RLIMIT_CORE)]
print("REFUSED", ",".join(refused), *limits)
"""


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="The system call filter is Linux's")
def test_a_script_process_gives_up_the_network_other_programs_and_other_processes(tmp_path):
    limits = runtime._guest(lambda enter, limits: limits)
    assert {"socket", "connect", "execve", "clone", "clone3", "ptrace", "kill"} <= set(limits["deny"])
    environment = {"PATH": os.environ["PATH"], "PYTHONPATH": str(BACKEND), "OMP_NUM_THREADS": "1",
                   "OPENBLAS_NUM_THREADS": "1", "BRICKFORGE_LIMITS": json.dumps(limits)}
    run = subprocess.run([sys.executable, "-P", "-c", CONFINED], cwd=tmp_path, env=environment,
                         capture_output=True, text=True, timeout=120)
    assert f"REFUSED socket,fork,exec,thread,signal {runtime.SCRIPT_SECONDS + 10} 0" in run.stdout, run.stderr


def test_a_script_process_refuses_to_run_under_the_wrong_account(tmp_path):
    environment = {"PATH": os.environ["PATH"], "PYTHONPATH": str(BACKEND),
                   "BRICKFORGE_LIMITS": json.dumps({"uid": os.getuid() + 1})}
    run = subprocess.run(
        [sys.executable, "-c", "from pip_premium_claude_v1.brickforge import runner; runner.confine()"],
        cwd=tmp_path, env=environment, capture_output=True, text=True, timeout=120)
    assert run.returncode != 0 and "not running under its own account" in run.stderr
