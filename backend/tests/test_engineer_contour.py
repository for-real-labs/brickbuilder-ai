import pytest

from pip_engineer import __main__ as engine
from pip_engineer import contour, fit
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.paths import LIB

meshes = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires meshes"
)


@meshes
@pytest.mark.parametrize("length,side", [(10, 1), (10, -1), (12, 1), (12, -1)])
def test_blade_on_rotated_mount(length, side, tmp_path):
    script = f"""put('4073',0,0,0,0)
blade({length},272,pivot(0,1,0,25,272,lift=3),side={side})
"""
    review = Workshop().review(script, tmp_path)
    assert review.guide, review.feedback
    assert review.count == 14


@meshes
def test_contours_ignore_plain_plates(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    workshop = Workshop()
    script = "put('3020',272,0,0,0)"
    (source / "build.py").write_text(script)
    (source / "parts.json").write_text('{"joints":[]}')
    assert not contour.add_candidate(workshop, source, tmp_path / "other")


def test_finish_valid_model_after_revision_budget_stop(monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "RUNS", tmp_path)
    monkeypatch.setattr(engine, "Workshop", object)
    monkeypatch.setattr(engine, "study", lambda *a: "")
    monkeypatch.setattr(engine, "design", lambda *a: "draft")
    monkeypatch.setattr(engine, "extract", lambda text: text)
    monkeypatch.setattr(
        engine.provider, "spend", lambda run: engine.provider.USD * 0.76
    )
    monkeypatch.setattr(engine.provider, "calls", lambda run: [])
    finished = []

    def attempt(*args, reserve):
        assert reserve == 0.25
        args[-1]["accepted"] = 0
        raise engine.provider.BudgetError("revision")

    monkeypatch.setattr(engine, "iterate", attempt)
    monkeypatch.setattr(fit, "fit_candidates", lambda *args: [])
    for name in ("finish_design", "refine_details"):
        monkeypatch.setattr(engine, name, lambda *a, name=name: finished.append(name))
    report = engine.generate(["photo"], 1, 4)
    assert finished == ["finish_design", "refine_details"]
    assert report["revision_stop"] == "revision"


@meshes
def test_stepped_pair_needs_both_supports_and_all_stops():
    from pip_engineer.points import points
    from pip_engineer.workshop import instances

    script = """module('fork')
F=frame(2,3,-1,roll=20)
for h in [0,5]:
    put('3666',0,2.5,h,0,f=F)
    put('54200',0,5,h+1,0,90,f=F)
put('3623',0,2,6,0,f=F)
put('54200',0,4,6,0,90,f=F)
"""
    parts = instances(Workshop().runner.run(script).build)
    assert points(parts[:-1])[1] is None
    changed, label = points(parts)
    assert label == "fork"
    assert sorted(p.part for p in changed) == ["3623", "3666", "49668", "61406p05"]


@meshes
def test_plume_match_rejects_displaced_piece():
    from dataclasses import replace

    from pip_engineer.individual import match_plume, templates

    models = templates(Workshop())
    group = models[10, -1, True]
    assert match_plume(group, models)[:2] == (10, -1)
    moved = replace(group[-1], xyz=group[-1].xyz + [0, 0, 1])
    assert match_plume([*group[:-1], moved], models) is None


@meshes
def test_arch_needs_complete_roof_in_local_frame():
    from pip_engineer.workshop import instances

    script = """module('roof')
G=frame(1,20,3,roll=21)
for x in range(-3,4):
    put('3710',272,x,0,-0.5,90,f=G)
for z in [-1.5,0.5]:
    for x in [-2.5,-0.5,1.5]:
        put('15068',272,x,1,z,f=G)
for z in [-2,-1,0,1]:
    put('54200',272,3,1,z,90,f=G)
"""
    parts = instances(Workshop().runner.run(script).build)
    assert contour.rounded_cap(parts[:-1])[1] is None
    changed, label = contour.rounded_cap(parts)
    assert label == "roof"
    assert sum(p.part == "50950" for p in changed) == 8


@meshes
def test_recheck_local_changes_if_deep_vanes_block_assembly(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "build.py").write_text("put('3020',0,0,0,0)")
    (source / "parts.json").write_text('{"joints":[]}')
    monkeypatch.setattr(contour, "fans", lambda w, p, j: (p * 2, [1]))
    monkeypatch.setattr(contour, "rounded_cap", lambda p: (p, "roof"))
    counts = []

    def check(w, folder, parts, metadata):
        counts.append(len(parts))
        return len(parts) == 1

    monkeypatch.setattr(fit, "verify", check)
    assert (
        contour.add_candidate(Workshop(), source, tmp_path / "candidate")
        == tmp_path / "candidate-local"
    )
    assert counts == [2, 1]


@meshes
def test_truncated_attachment_keeps_local_candidates(tmp_path, monkeypatch):
    from pip_engineer import accents

    (tmp_path / "build.py").write_text("put('3020',0,0,0,0)")
    (tmp_path / "parts.json").write_text('{"joints":[]}')
    monkeypatch.setattr(accents, "branches", lambda *a: {0: {1}})

    def truncated(*a):
        raise engine.provider.ProviderError("accents ended with max_tokens")

    monkeypatch.setattr(accents, "propose", truncated)
    monkeypatch.setattr(contour, "add_candidate", lambda w, s, d: d)
    options = accents.detail_candidates(Workshop(), tmp_path, [], "unit", 1.0, "")
    assert options == [tmp_path / "contours"]
    assert "max_tokens" in (tmp_path / "accents-error.txt").read_text()
