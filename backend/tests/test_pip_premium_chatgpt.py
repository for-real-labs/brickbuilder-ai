"""Integration with the website, the saved engine, and a real isolated script process. No model calls."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

from pip_premium_chatgpt import generation, worker
from pip_premium_chatgpt.engine import catalog, portfolio, provider, sandbox
from pip_premium_chatgpt.engine.parts import APPROVED, COMPONENTS, LAYOUT, MODULES
from src.utils.parts_catalog import PartsCatalog, PartsUnavailable
from src.utils.supplier_catalog import catalog_path

BRICK = "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n"
MODEL = "0 Test\n" + BRICK + "0 STEP\n" + BRICK.replace("4 0 0", "4 0 -24")


def save_model(work, model):
    folder = work / "runs" / "build" / "final"
    folder.mkdir(parents=True)
    (folder / "model.ldr").write_text(model)


def test_site_passes_input_to_its_own_worker_and_keeps_editable_steps(tmp_path, monkeypatch):
    monkeypatch.setenv("UNRELATED_TOKEN", "never inherit this")
    monkeypatch.setenv("OPENAI_API_KEY", "test-vector-key")
    monkeypatch.setenv("PIP_RETRIEVAL", "hybrid+sonnet")
    monkeypatch.delenv("PIP_PERSISTENT_AGENT", raising=False)
    key = "fake-test-credential"
    def run(work, job, on_event):
        assert job["persistent"] is True
        assert job["prompt"].startswith("Red house") and "at most 4" in job["prompt"]
        assert job["key"] == key
        assert job["embedding_key"] == "test-vector-key" and job["retrieval"] == "hybrid+sonnet"
        assert Path(job["photos"][0]).read_bytes() == b"photo"
        env = generation._environment(work)
        assert "OPENAI_API_KEY" not in env and "test-vector-key" not in str(env)
        assert key not in str(env) and "UNRELATED_TOKEN" not in env and str(work) == env["PIP_STUDWORK_JOB"]
        assert "pip_premium_chatgpt.worker" in generation.WORKER
        save_model(work, MODEL)
    monkeypatch.setattr(generation, "_work", run)
    monkeypatch.setattr(generation.premium, "_library", lambda: None)
    monkeypatch.setattr(generation.premium, "_preview", lambda *a, **kw: b"png")
    events = []
    text, script, preview = generation.build(tmp_path, "Red house", [b"photo"], key,
                                             lambda name, data: events.append(name), max_parts=4)
    assert text == MODEL and script.count("place_ldu(") == 2 and preview == b"png"
    assert events == ["tool_call", "done", "studio_render"]


def test_rejects_unsupported_inventory_before_starting(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "_work", Mock(side_effect=AssertionError))
    with pytest.raises(ValueError, match="parts list"):
        generation.build(tmp_path, "Car", [], "key", None, inventory=object())


@pytest.mark.parametrize("model", ["0 Empty\n", BRICK.replace("1 4 ", "1 16 "), MODEL, None])
def test_limits_and_no_unchecked_fallback(tmp_path, monkeypatch, model):
    def run(work, job, on_event):
        if model:
            save_model(work, model)
    monkeypatch.setattr(generation, "_work", run)
    with pytest.raises(ValueError):
        generation.build(tmp_path, "Car", [], "key", None, max_parts=1)


def test_usage_reports_settled_calls_once_and_excludes_other_jobs(tmp_path):
    path = tmp_path / "spend.sqlite"
    model = provider.MODELS["opus"]
    call, _ = provider.reserve("build", "draft", model, "medium", True, 1000, 8000, provider.USD, path)
    events = []
    def emit(kind, data):
        if kind == "turn":
            events.append(data["usage"])
    assert generation._progress(tmp_path, emit, 0) == 0 and not events
    provider.settle(call, "ok", 1, {"input_tokens": 500, "output_tokens": 40, "cache_read_input_tokens": 13}, path=path)
    last = generation._progress(tmp_path, emit, 0)
    assert generation._progress(tmp_path, emit, last, final=True) == last
    assert generation._progress(tmp_path / "other", emit, 0) == 0
    assert len(events) == 1 and events[0]["cache_read_tokens"] == 13
    assert float(events[0]["estimated_cost_usd"]) == provider.spend(path=path) / provider.USD


def test_job_cancellation_terminates_process(tmp_path, monkeypatch):
    monkeypatch.setattr(generation, "POLL", 0.05)
    monkeypatch.setattr(generation, "WORKER", (sys.executable, "-c", "import time; time.sleep(10)"))
    def cancel(name, data):
        raise InterruptedError
    processes = []
    launch = subprocess.Popen
    def record(*args, **kwargs):
        processes.append(launch(*args, **kwargs))
        return processes[-1]
    monkeypatch.setattr(subprocess, "Popen", record)
    with pytest.raises(InterruptedError):
        generation._work(tmp_path, {"key": "placeholder"}, cancel)
    assert processes[0].returncode != 0


def test_saved_public_data_is_complete():
    stock = catalog.db("available")
    expected = PartsCatalog.load(catalog_path(), id_column="part_id")
    assert {(n, int(c)) for n, cs in stock.items() for c in cs} == set(expected.parts)
    assert APPROVED == (LAYOUT - MODULES.keys()) | COMPONENTS
    assert APPROVED <= stock.keys()
    assert APPROVED.isdisjoint(MODULES)
    evidence = catalog.db("evidence")
    assert evidence and evidence.keys() <= APPROVED
    assert all(cs and cs.keys() <= stock[n].keys() for n, cs in evidence.items())
    assert catalog.find_sets("cabin")
    models = [v for v in portfolio.catalog().values() if v["kind"] == "model"]
    assert models and all(row["author"] and row["license"] for row in models)
    assert all(row["book"].startswith("reviewed-") for row in models)


@pytest.mark.parametrize("number, color", [("3001", 1), ("alias", 4), ("6267", 40)])
def test_worker_cannot_return_an_unstocked_part_finish_or_studio_alias(
    tmp_path, monkeypatch, number, color
):
    source = tmp_path / "limited.csv"
    source.write_text("part_id,color_id,studio_part_id\n3001,4,alias\n")
    monkeypatch.setenv("BRICKBUILDER_PARTS_CATALOG", str(source))

    def run(work, job, on_event):
        assert generation._environment(work)["BRICKBUILDER_PARTS_CATALOG"] == str(source.resolve())
        save_model(work, BRICK.replace("1 4 ", f"1 {color} ").replace("3001.dat", number + ".dat"))

    monkeypatch.setattr(generation, "_work", run)
    monkeypatch.setattr(generation.premium, "_preview", Mock(side_effect=AssertionError))
    with pytest.raises(PartsUnavailable):
        generation.build(tmp_path, "Brick", [], "key", None)


def test_lua_script_cannot_read_files_or_use_python():
    assert sandbox.interpret("brick(0,0,0,2,4,4)")[0][0] == "brick"
    for code in ('io.open("secret")', 'require("os")', 'python.eval("1")', 'os.getenv("KEY")', 'load("bad")'):
        with pytest.raises(ValueError):
            sandbox.interpret(code)


def test_missing_geometry_stops_before_any_paid_call(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"key": "fake"})))
    monkeypatch.setattr(os, "nice", lambda _: None)
    monkeypatch.setattr(os, "umask", lambda _: None)
    monkeypatch.setattr(Path, "write_text", Mock())
    monkeypatch.setattr(worker, "preflight", Mock(side_effect=RuntimeError))
    monkeypatch.setattr(provider, "_post", Mock(side_effect=AssertionError))
    assert worker.main() == 2
    provider._post.assert_not_called()


@pytest.mark.parametrize("tool", ["contact", "raster"])
def test_native_library_uses_packaged_binary_even_after_source_timestamp_changes(tmp_path, monkeypatch, tool):
    from pip_premium_chatgpt.engine import paths

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(paths, "CACHE", tmp_path / ".cache")
    source = tmp_path / f"{tool}.cpp"
    source.touch()
    packaged = tmp_path / "native" / f"{tool}.so"
    packaged.parent.mkdir()
    packaged.touch()
    os.utime(packaged, (1, 1))
    assert paths.native_library(source) == (packaged, False)
    packaged.unlink()
    assert paths.native_library(source) == (packaged, False)
    assert not paths.CACHE.exists()


def test_native_library_rebuilds_missing_or_stale_local_cache(tmp_path, monkeypatch):
    from pip_premium_chatgpt.engine import paths

    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(paths, "CACHE", tmp_path / ".cache")
    source = tmp_path / "contact.cpp"
    source.touch()
    local = paths.CACHE / "contact.so"
    assert paths.native_library(source) == (local, True)
    local.touch()
    assert paths.native_library(source) == (local, False)
    os.utime(local, (1, 1))
    assert paths.native_library(source) == (local, True)


def test_premium_worker_uses_construction_study_by_default(monkeypatch):
    from pip_premium_chatgpt.engine import embeddings, pipeline

    job = {"key": "fake", "prompt": "A fireman", "photos": []}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(job)))
    monkeypatch.setattr(os, "nice", lambda _: None)
    monkeypatch.setattr(os, "umask", lambda _: None)
    monkeypatch.setattr(Path, "write_text", Mock())
    monkeypatch.setattr(worker, "preflight", Mock())
    for module in (provider, embeddings):
        monkeypatch.setattr(module, "api_key", None, raising=False)
    run = Mock(return_value={"finished": True})
    monkeypatch.setattr(pipeline, "run", run)
    assert worker.main() == 0
    options = run.call_args.args[0]
    assert options.persistent
    assert options.workshop and options.strategy == "G" and options.invent
    assert options.retrieval == "auto" and options.cap == 2.0
