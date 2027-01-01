"""A reference can transfer connections without dictating the coupe's exterior."""

import json
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from pip_premium_chatgpt.engine import body_study, coupe_examples, silhouette
from pip_premium_chatgpt.engine.audit import verify
from pip_premium_chatgpt.engine.car_sections import hood_joints
from pip_premium_chatgpt.engine.export import export
from pip_premium_chatgpt.engine.parts import NAMED
from pip_premium_chatgpt.engine.paths import ROOT, write_json
from pip_premium_chatgpt.engine.repair import construct
from pip_premium_chatgpt.engine.sandbox import interpret
from pip_premium_chatgpt.engine.paths import LIB

pytestmark = pytest.mark.skipif(not (LIB / "parts/3001.dat").is_file(), reason="Needs the LDraw parts library")



def measured_target(parts):
    # Outline and dimensions only. No make, color, file identity or prompt.
    mask = silhouette.body_mask(parts, (65, 9))
    _, xs = np.nonzero(mask)
    top, bottom = [], []
    for x in np.linspace(xs.min(), xs.max(), 30).astype(int):
        ys = np.flatnonzero(mask[:, x])
        if len(ys):
            top.append([int(x), int(ys.min())])
            bottom.append([int(x), int(ys.max())])
    view = {
        "file": "target.jpg",
        "yaw": 65,
        "elevation": 9,
        "source": "photo",
        "confidence": "high",
        "points": top + bottom[::-1],
    }
    return dict(layout="coupe", view=view, **body_study.projections(parts, view))


def test_both_references_can_win_on_geometry_and_repeat_without_rescoring(tmp_path, monkeypatch):
    library = coupe_examples.LIBRARY
    for filename in library:
        source = (ROOT / "examples" / filename).read_text()
        obs = measured_target(construct(source, repair=False).parts)
        folder = tmp_path / filename
        folder.mkdir()
        write_json(folder / "search.json", {"observations": obs})
        first = coupe_examples.evidence(folder)
        result = json.loads((folder / "coupe-example.json").read_text())
        assert result["source"] == f"examples/{filename}"
        assert len(result["candidates"]) == 2
        assert result["assembly_replayed"]
        assert result["images"][0] == "coupe-example.png"
        assert result["candidates"][0]["error"] < result["candidates"][1]["error"]
        with monkeypatch.context() as patch:
            patch.setattr(coupe_examples, "compare", lambda *_: pytest.fail("Compared twice"))
            assert first == coupe_examples.evidence(folder)


def test_skip_missing_invalid_or_unrelated_donors(tmp_path, monkeypatch):
    assert coupe_examples.compare({}, {"missing.lua": ("Unused", "")}) == ([], {})
    monkeypatch.setattr(
        coupe_examples, "construct", lambda *a, **kw: SimpleNamespace(ready=lambda: False)
    )
    assert coupe_examples.compare({}, coupe_examples.LIBRARY) == ([], {})
    write_json(tmp_path / "search.json", {"observations": {"layout": "coupe"}})
    monkeypatch.setattr(coupe_examples, "compare", lambda *_: ([{"outline_iou": 0.3}], {}))
    assert not coupe_examples.evidence(tmp_path)
    assert not (tmp_path / "coupe-example.png").exists()


def test_lookup_can_be_disabled_even_when_body_study_runs(tmp_path, monkeypatch):
    folder = tmp_path / "body-study"
    (folder / "1").mkdir(parents=True)
    write_json(
        folder / "decision.json",
        {"layout": "coupe", "choice": 1, "config": {"span": 26, "shift": 0}},
    )
    for image in ("angle", "side"):
        Image.new("RGB", (64, 64)).save(folder / "1" / f"{image}.png")
    monkeypatch.setattr(coupe_examples, "evidence", lambda *_: pytest.fail("Unexpected lookup"))
    assert body_study.evidence(SimpleNamespace(path=tmp_path, lookup=False))


@pytest.mark.parametrize(
    ("lights", "span", "shift", "rake", "back", "door", "count"),
    [
        ("quad", 26, 0, 48, 73, "flush", 4),
        ("single", 23, 1, 40, 68, "crease", 2),
        ("bar", 28, 1, 42, 70, "flush", 0),
    ],
)
def test_independent_coupe_panels(tmp_path, lights, span, shift, rake, back, door, count):
    program = f"""
    finish("smooth")
    local c=roadFrame(0,-22,{span},27,0,0,{shift},"sport",56145)
    coupePanels(c,{{rake={rake},back={back},glass=40,arch="slim",doors="{door}",
        face="straight",lights="{lights}",pillar="solid",duct="twin",deck="raised"}})
    roadSides(c,0)
    roadCabin(c,40,0,72,27,"L")
    roadHood(c,false)
    section("front")
    roadNose(c,80)
    section("rear")
    roadTail(c,"band",36,nil,0)
    """
    d = construct(program, repair=False)
    assert d.ready() and not d.report["weak_links"]
    assert d.report["assembly"]["replay_verified"]
    assert d.report["wheel_sets"] == 4
    assert all(p.color not in (10, 14) for p in d.parts)
    assert sum(p.part == "27507" and p.color == 27 for p in d.parts) == 8
    # Two stocked backing tabs hold the ends of each projecting quarter.
    for q in (p for p in d.parts if p.part == "27507"):
        for offset in ((0, 8, -70), (70, 8, 0)):
            assert any(
                p.part == "3023b" and p.color == 27 and np.allclose(p.xyz, q.xyz + q.matrix @ offset)
                for p in d.parts
            )
    assert sum(p.part == NAMED["sideGlass"] and p.color == 40 for p in d.parts) == 8
    optics = [p for p in d.parts if p.part == NAMED["dot"] and p.section.startswith("front")]
    assert len(optics) == count
    assert len({p.xyz[2] for p in optics}) <= 1
    assert max(hood_joints(d.parts).values()) < 0.5
    bare = body_study.shell({"shift": shift, "span": span, "rake": rake, "back": back})
    view = {"yaw": 50, "elevation": 10}
    for ps in (bare, d.parts):
        assert body_study.projections(ps, view)["ratios"]["rake"] == rake
    assert not any(p.part == NAMED["steeringRim"] for p in bare)
    if lights == "quad":
        stats = export(d, tmp_path, size=240)
        assert stats["lid_motion"]["travel_deg"] == 55
        verify(tmp_path)


def test_reject_unfitted_roof_and_conflicting_grille():
    base = 'local c=roadFrame(0,0,26,4,0,0,0,"sport")\n'
    with pytest.raises(ValueError, match="front rake"):
        interpret(base + "coupePanels(c,{rake=50})")
    with pytest.raises(ValueError, match="custom straight face"):
        interpret(base + 'coupePanels(c,{face="straight"}) roadNose(c,47,8,"pony")')


@pytest.mark.parametrize(
    "hub,rake,back", [(56908, 48, 68), (41896, 42, 70), (56145, 40, 72), (42716, 44, 73)]
)
def test_shared_bearings_clear_independent_quarters_and_roofs(hub, rake, back):
    source = f"""
    local c=roadFrame(0,-22,25,27,0,0,1,"sport",{hub})
    coupePanels(c,{{rake={rake},back={back},pillar="wrap",crown="raised",haunch="high",
      header="{"deep" if rake in (40, 42) else "paint"}",arch="slim",glass=40,doors="crease",
      face="straight", lights="quad",duct="twin"}})
    roadSides(c)
    roadCabin(c,40,0,72)
    roadHood(c,false)
    roadNose(c,47)
    roadTail(c,"band",36)
    """
    model = construct(source, repair=False)
    assert model.ready() and model.report["assembly"]["replay_verified"]
    assert model.report["wheel_sets"] == 4 and not model.report["weak_links"]
    # Saved scripts can request earlier hub IDs. The tire and rim must stay a matched pair.
    rim = "56908" if hub in (56908, 41896) else "56145"
    assert sum(p.part == rim for p in model.parts) == 4
    assert sum(p.part == ("41897" if hub in (56908, 41896) else "15413") for p in model.parts) == 4
    assert not any(p.color == 14 for p in model.parts)


def test_the_designer_can_draw_each_surface_on_a_working_car(tmp_path):
    source = """
    finish("smooth")
    local c=roadFrame(0,-22,25,27,0,0,1,"sport",56908)
    coupePanels(c,{rake=44,back=70,glass=40,arch="slim",doors="crease",face="straight",lights="quad",
      headerSkin=function(w,b,r)
        tile(-6,-1,13,8,1,w)
        tile(2,-1,13,6,1,w)
      end,
      roofSkin=function(x,z,y,w,b,rake)
        plate(x,z+6,y,12,1,w)
        plate(x,z+7,y,12,2,w)
        plate(x,z+7,y+1,12,1,w)
        for i=0,10,2 do piece("sweep",x+i,z,y,i<2 and w or b,"B") end
        for i=0,8,4 do piece("hood",x+i,z+8,y+1,w,"F") end
      end,
      pillarSkin=function(x,z,y,d,w,b)
        tile(x,z,y,1,8,w)
        tile(x,z+8,y,1,4,w)
      end,
      shoulderSkin=function(x,z,y,d,w,b)
        for i=0,8,4 do piece("hood",x,z+i,y,w,d) end
      end,
      windowSkin=function(x,z,y,d,w,b,g)
        for i=0,6,2 do piece("sideGlass",x,z+i,y,i==0 and 0 or g,d=="L" and "R" or "L") end
      end,
      mirrorSkin=function(x,z,y,d,w,b)
        plate(x,z,y,2,2,w)
        piece("curve2",x,z,y+1,w,d)
      end,
      wingSkin=function(x,z,y,d,w,b,bow,n)
        for i=0,2,2 do piece(bow,x+i,z,y,w,"F") end
      end,
      hoodSkin=function(s,bow,w,b)
        for i=0,8,2 do
          tile(i,0,3,2,s,i==4 and b or w)
          piece(bow,i,s,1,w,"F")
        end
      end,
      valance=function(w,b)
        tile(-3,0,1,4,2,w)
        tile(1,0,1,4,2,w)
      end,
      deckSkin=function(x,z,y,w,b)
        for i=0,12,4 do piece("hood",x+i,z,y,w,"B") end
      end
    })
    roadSides(c)
    roadCabin(c,40,0,72)
    roadHood(c,false)
    roadNose(c,47)
    roadTail(c,"band",36)
    """
    model = construct(source, repair=False)
    assert model.ready() and not model.report["weak_links"]
    assert model.report["assembly"]["replay_verified"] and model.report["wheel_sets"] == 4
    stats = export(model, tmp_path, size=240)
    assert stats["lid_motion"]["travel_deg"] == 55
    verify(tmp_path)


def test_invalid_header_collides_before_any_candidate_is_exported():
    with pytest.raises(ValueError, match="Deep header"):
        interpret(
            'local c=roadFrame(0,0,25,4,0,0,0,"sport") coupePanels(c,{rake=44, header="deep"})'
        )

def test_vehicle_fit_keeps_wheel_geometry_without_review_overlay(tmp_path):
    source = (ROOT / "examples" / next(iter(coupe_examples.LIBRARY))).read_text()
    parts = construct(source, repair=False).parts
    obs = measured_target(parts)
    folder = tmp_path / "body-study"
    folder.mkdir()
    write_json(folder / "search.json", {"observations": obs})
    write_json(
        folder / "decision.json",
        {"reference": "target.jpg", "config": {}, "iou": 0.9},
    )
    report = body_study.check_build(tmp_path, parts)
    assert report["built"]["span"] > 0
    assert report["angle"] == [65, 9]
    assert not list(tmp_path.rglob("*.png"))
