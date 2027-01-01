"""Exercise the persistent tool protocol without an API key."""

from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import designer, pipeline, provider, studio
from pip_premium_chatgpt.engine.paths import LIB

geometry = pytest.mark.skipif(
    not (LIB / "parts/3001.dat").is_file(), reason="Needs LDraw"
)


@geometry
def test_agent_keeps_history_and_exports_only_verified_work(tmp_path, monkeypatch):
    d = designer.Design(
        designer.Options("test", "a bench", workshop=True, persistent=True)
    )
    d.path = tmp_path
    monkeypatch.setattr(studio, "prepare", lambda _: [provider.say("a bench")])
    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(pipeline, "spend", lambda run: 0)
    monkeypatch.setattr(pipeline, "calls", lambda run: [])
    monkeypatch.setattr(studio.review, "choose", lambda d, keys, info: keys[0])

    def reply(phase, items, context, **kw):
        if phase == "studio-1":
            return (
                "@notes Keep seat\n@edit_script\nbrick(0,0,0,2,3,1)\n@run_script\n@view_image side custom",
                "ok",
            )
        if phase == "studio-2":
            assert context[1]["content"].startswith("@notes Keep seat")
            assert any(x["type"] == "image" for x in items)
            assert "custom unavailable" in str(items)
            return "@edit_script\ninvalid()\n@run_script\n@finish_model", "ok"
        assert len(context) == 4
        assert "Only a physically verified version" in str(items)
        return "@finish_model v1", "ok"

    monkeypatch.setattr(d, "call", reply)
    result = pipeline.generate(d)
    assert result["selected"] == "v1"
    assert result["finished"]
    assert (tmp_path / "final/model.ldr").exists()
    assert (tmp_path / "design-notes.json").exists()


def test_workspace_patch_and_tool_boundaries(tmp_path):
    w = studio.Workspace(SimpleNamespace(path=tmp_path))
    w.invoke("edit_script", "a()\nb()")
    w.invoke("edit_script", "b()\n>>>\nc()")
    assert w.code == "a()\nc()"
    for tool, arg in (
        ("read_script", "../secret"),
        ("finish_model", "v1"),
        ("run_shell", "anything"),
        ("edit_script", "missing\n>>>\nreplacement"),
    ):
        with pytest.raises(ValueError):
            w.invoke(tool, arg)
    assert w.invoke("find_examples", "")


@geometry
def test_part_lookup_returns_stocked_tile():
    assert "Tile" in studio.find_parts("3070b")


@geometry
def test_duplicate_socket_reports_piece_ids_to_editor():
    import json

    import numpy as np

    from pip_premium_chatgpt.engine import articulated, ldraw

    piece = ldraw.Instance("3024", 1, np.zeros(3), np.eye(3))
    issues = []
    articulated.connect([piece, piece], {}, lambda *error: issues.append(error))
    assert ["double_socket", 1, 0] in json.loads(json.dumps(issues))


def test_edits_wait_for_actual_feedback_and_final_pending_script_is_checked(
    tmp_path, monkeypatch
):
    d = designer.Design(
        designer.Options("bounded", "an arch", workshop=True, persistent=True)
    )
    d.path = tmp_path
    assert d.o.history == "full"
    monkeypatch.setattr(studio, "prepare", lambda _: [provider.say("an arch")])
    monkeypatch.setattr(provider, "spend", lambda run: 0)
    monkeypatch.setattr(
        pipeline, "summary", lambda design, records, chosen, *args: chosen
    )
    monkeypatch.setattr(studio.review, "choose", lambda d, keys, info: keys[-1])
    versions = []

    def stage(path, name, code):
        versions.append(code)
        return None, {"valid": True, "exportable": True}

    monkeypatch.setattr(studio.review, "stage", stage)

    def respond(phase, items, **kwargs):
        if phase == "studio-1":
            return "@edit_script\nfirst()\n@run_script\n@edit_script\nguessed()", "ok"
        if phase == "studio-2":
            assert "Paused before" in str(items)
            return "@edit_script\nlast()", "ok"
        raise provider.BudgetError("Reserve final review")

    monkeypatch.setattr(d, "call", respond)
    assert pipeline.generate(d) == "v2"
    assert versions == ["first()", "last()"]


def test_workspace_probes_recovery_and_identical_script_reuse(tmp_path, monkeypatch):
    built = []

    def stage(path, name, code):
        built.append(code)
        (path / name).mkdir()
        (path / name / "design.lua").write_text(code)
        return None, {"valid": code != "broken", "exportable": True}

    monkeypatch.setattr(studio.review, "stage", stage)
    w = studio.Workspace(SimpleNamespace(path=tmp_path))
    w.invoke("edit_script", "support")
    w.invoke("run_script", "probe")
    assert not w.candidates()
    with pytest.raises(ValueError, match="Probe"):
        w.invoke("finish_model", "v1")
    for src in ("complete", "broken"):
        w.invoke("edit_script", src)
        w.invoke("run_script", "")
    assert w.candidates() == ["v2"]
    w.invoke("restore", "v2")
    assert w.code == "complete"
    w.invoke("edit_script", "complete")
    w.invoke("run_script", "")
    assert len(built) == 3 and w.current == "v2"
    w.batch(
        "@edit_script\npartial\n@edit_script\nmissing\n>>>\nsomething\n@run_script", 2
    )
    assert w.code == "complete" and w.current == "v2"
    assert (tmp_path / "working.lua").read_text() == "complete"
    with pytest.raises(ValueError):
        w.invoke("restore", "../invalid")
    assert w.code == "complete"


def test_delete_patch_and_lost_neighbors(monkeypatch):
    assert studio.edit("a()\nb()", "b()\n>>>") == "a()\n"
    monkeypatch.setattr(
        studio.study_edits, "interfaces", lambda *_: ([{1}, {0, 2}, {1}], [])
    )
    meta = {"source": "x", "ordered_sha256": "test", "original": 3, "removed": [2]}
    assert "{3: [2]}" in studio.cut_neighbors(meta, [["disconnected", 1, 2]])
    assert studio.cut_neighbors(meta, [["disconnected", 2]]) == ""


def test_repeated_compile_failure_restores_last_good_script(tmp_path, monkeypatch):
    def stage(path, key, code):
        (path / key).mkdir()
        (path / key / "design.lua").write_text(code)
        if code == "complete()":
            return None, {"valid": True, "exportable": True}
        return None, {"valid": False, "errors": [["compile", "Bad transform"]]}

    monkeypatch.setattr(studio.review, "stage", stage)
    w = studio.Workspace(SimpleNamespace(path=tmp_path))
    for turn, code in enumerate(("complete()", "bad()", "retry()"), 1):
        blocks = w.batch(f"@edit_script\n{code}\n@run_script", turn)
    assert "Automatically restored v1" in str(blocks)
    assert w.current == "v1" and w.code == "complete()"
    assert w.invoke("read_script", "v3") == "retry()"
    assert w.candidates() == ["v1"]
    assert w.recoveries == [{"turn": 3, "failed": "v3", "restored": "v1"}]


def test_study_retention_is_descriptive(tmp_path):
    w = studio.Workspace(SimpleNamespace(path=tmp_path))
    w.current = "v1"
    w.records["v1"] = {
        "valid": True,
        "exportable": True,
        "study_adaptation": {
            "section_plan": {"boom": {"retained": 15, "removed": 0}},
        },
    }
    assert "15/15" in w.progress()
    assert "not edit targets" in w.progress()
    assert "Keep compatible chains intact" in studio.TOOLS
    assert "remove the excess segments" not in studio.TOOLS


def test_fit_measured_section_without_a_graft_key(tmp_path):
    import numpy as np

    from pip_premium_chatgpt.engine import ldraw, section_fit
    from pip_premium_chatgpt.engine.seated_figure import rotation

    base = ldraw.Instance("3022", 1, np.zeros(3), np.eye(3))
    tile = ldraw.Instance("3070b", 4, np.array([10, -8, 10]), np.eye(3))
    host = ldraw.Instance("3022", 0, np.array([20, 0, 0]), rotation(90))
    model = [host, tile]
    index = {
        section_fit.pose(p.part, p.xyz, p.matrix): i for i, p in enumerate(model, 1)
    }
    d = SimpleNamespace(
        path=tmp_path,
        section_host=(model, index),
        section_fits={"cap": ([base, tile], {})},
    )
    w = studio.Workspace(d)
    w.invoke("edit_script", "body()")
    w.invoke("fit_section", "cap 1:1")
    assert 'studyLocal(1, "3070b", 4, 10, -8, 10, 0, 0, 0)' in w.code
    assert "studyRemove" not in w.code
    assert "3022" in w.invoke("extract_assembly", "cap")
    for arg in ["cap 1:1", "cap 1:2", "cap 1:0", "cap 1", "unknown 1"]:
        with pytest.raises(ValueError):
            w.invoke("fit_section", arg)


@geometry
def test_section_search_finds_repeated_supports_without_forcing_inferred_features(
    tmp_path,
):
    import json

    from pip_premium_chatgpt.engine import features, section_fit, study_edits

    d = designer.Design(
        designer.Options(
            "local", "a dog", workshop=True, persistent=True, retrieval="keywords"
        )
    )
    d.path = tmp_path
    d.target = [
        {
            "id": n,
            "section": label,
            "detail": label,
            "source": "inference",
            "priority": "optional",
        }
        for n, label in enumerate(["head", "paws", "tail"], 1)
    ]
    (tmp_path / "target.json").write_text(
        json.dumps({"subject": "dog", "features": d.target})
    )
    features.refresh(d, "dog")
    base = study_edits.select(d)
    assert base == "medieval-dragon-31161"
    assert all(f["source"] == "inference" for f in d.target)
    assert not set(d.retrieval.hits).intersection({1, 2, 3})
    assert "studyLocal" in section_fit.prepare(d, base)
    rows = json.loads((tmp_path / "section-options.json").read_text())
    assert sorted(
        sum(m["add"] for m in r["anchors"].values()) for r in rows.values()
    ) == [7, 12, 39]
    assert sum(len(r["lessons"]) for r in rows.values()) == 4


def test_repeat_fit_requires_the_same_support_pattern():
    import numpy as np

    from pip_premium_chatgpt.engine import ldraw, section_fit

    def piece(part, x):
        return ldraw.Instance(part, 4, np.array([x, 0, 0]), np.eye(3))

    section = [piece("3022", 0), piece("3024", 20), piece("3070b", 40)]
    body = section[:2] + [piece("3022", 100), piece("3070b", 140)]
    index = {
        section_fit.pose(p.part, p.xyz, p.matrix): i for i, p in enumerate(body, 1)
    }
    assert list(section_fit.options(section, body, index)) == [1]
    # A non-grid offset must not silently snap to a different placement.
    assert not section_fit.options([section[0], piece("3024", 20.5)], body, index)


@geometry
def test_swivel_transfers_a_separate_load_without_overwriting_edits(
    tmp_path, monkeypatch
):
    import numpy as np

    from pip_premium_chatgpt.engine import assemblies, ldraw, section_fit
    from pip_premium_chatgpt.engine.seated_figure import rotation

    def piece(n, pos, color=0):
        return ldraw.Instance(n, color, np.array(pos), np.eye(3))

    module = assemblies.Module(
        "fixture",
        "pivot",
        [
            piece("3680", [0, 0, 0]),
            piece("3679", [0, 0, 0], 71),
            piece("3795", [0, -8, 0]),
        ],
        1,
        1,
        (),
    )
    host = ldraw.Instance("3022", 0, np.ones(3), rotation(30, 0))
    lines = ['studyLocal(1, "3022", 0, 0, -8, 60, 0, 0, 0)']
    design = SimpleNamespace(
        path=tmp_path,
        section_host=([host], {}),
        section_fits={"platform": ([], {1: ([1], lines)})},
        swivels={module.key: module},
    )
    workspace = studio.Workspace(design)
    workspace.code = "body()"
    workspace.invoke("fit_section", "platform 1")
    assert "3679" in workspace.invoke("extract_assembly", module.key)
    arg = "platform 1 swivel " + module.key
    with pytest.raises(ValueError):
        section_fit.append(workspace.code, arg + "x", design)
    import json

    design.feature_plan = {
        "studies": {"sections": [{"section": "platform", "id": "platform"}]}
    }
    (tmp_path / "bearing-options.json").write_text(
        json.dumps([{"key": module.key, "targets": ["platform swivel"]}])
    )
    original = workspace.code
    workspace.current = "v1"
    workspace.records["v1"] = {"valid": True, "exportable": True}
    assert not section_fit.alternative(design, original, validate=lambda src: False)

    def preflight(src):
        assert '"3679"' in src and '"3680"' in src
        return SimpleNamespace(ready=lambda: True)

    monkeypatch.setattr(studio.review, "construct", preflight)
    suggestion = workspace.progress()
    assert list(studio.commands(suggestion)) == [
        ("fit_section", arg),
        ("run_script", ""),
        ("view_image", "rear side"),
    ]
    assert workspace.code == original
    assert arg not in workspace.progress()
    workspace.invoke("fit_section", arg)
    for part in ("3680", "3679", "3795", "3022"):
        assert workspace.code.count(f'"{part}"') == 1
    assert "studyRemove" not in workspace.code
    for code in (workspace.code, original.replace("60,", "80,")):
        with pytest.raises(ValueError):
            section_fit.append(code, arg, design)


def test_alternative_matches_inferred_load_named_by_support():
    from pip_premium_chatgpt.engine.section_fit import target_match

    arm = {"section": "arm", "detail": "Carries the platform on its end"}
    load = {
        "section": "platform",
        "source": "inference",
        "goal": "travel",
        "mechanism": "pose",
    }
    assert target_match("platform", ["arm"], [arm, load])
    assert not target_match("platform", ["arm"], [arm, dict(load, mechanism="fixed")])
    assert not target_match("platform", ["arm"], [arm, dict(load, source="user")])
    assert not target_match("platform", ["base"], [arm, load])
    other = {"section": "boom", "goal": "travel", "mechanism": "pivot"}
    assert target_match("platform", ["boom"], [other, load])
    assert not target_match("platform", ["boom"], [other, dict(load, goal="fold")])


def test_alternative_prefers_load_with_visible_rotation():
    from pip_premium_chatgpt.engine.section_fit import motion_priority

    a = 'studyLocal(1, "3022", 0, 0, -8, 0, 0, 0, 0)'
    b = 'studyLocal(1, "3022", 0, 0, -16, 0, 0, 0, 0)'
    c = 'studyLocal(1, "3022", 0, 0, -8, 40, 0, 0, 0)'
    design = SimpleNamespace(
        section_fits={
            "stack": ([], {1: ([1], [a, b])}),
            "arm": ([], {1: ([1], [a, c])}),
        }
    )
    assert motion_priority({"id": "stack"}, design) == 0
    assert motion_priority({"id": "arm"}, design) == 40
