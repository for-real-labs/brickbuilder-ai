"""Exercise the persistent tool protocol without an API key."""

from types import SimpleNamespace

import pytest

from pip_premium_chatgpt.engine import designer, pipeline, provider, studio
from pip_premium_chatgpt.engine.paths import LIB

geometry = pytest.mark.skipif(not (LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")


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
