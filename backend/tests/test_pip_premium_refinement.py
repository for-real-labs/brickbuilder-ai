"""Shape selection, revision retention and the physical display frame."""

import sys
from collections import Counter
from types import SimpleNamespace

import pytest

from pip_agent.ldraw import default_library_dir
from pip_premium import kit, refinement, subject
from pip_premium.geometry import Library, expand, sections
from pip_premium.tools import Studio

OPTIONS = {
    "length": "long",
    "guard": "swept",
    "fittings": "blue",
    "binding": "brown",
    "wrap": "crossed",
    "metal": "steel",
    "gem": "gold",
    "mark": "three triangles in a pyramid",
}


def observations(display="lift", **options):
    cues = dict.fromkeys(subject.FIELDS, "observed")
    cues.update(display=display, blade=options)
    return subject.read_subject(
        SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="describe", input=cues)])
    )


def test_frame_selection_needs_a_complete_enumerated_profile_and_removable_display():
    assert observations(**OPTIONS)["blade"] == OPTIONS
    assert observations(**(OPTIONS | {"wrap": "four-sided"}))["blade"]["wrap"] == "four-sided"
    for kwargs in ({"guard": "curved"}, {"gem": 1}, {"extra": "x"}, {"length": "long\nimport os"}):
        assert "blade" not in observations(**(OPTIONS | kwargs))
    assert "blade" not in observations(display="fixed", **OPTIONS)
    assert "blade" not in observations(metal="dark")
    schema = subject.observation("test")["tools"][0]["input_schema"]
    assert "blade" not in schema["required"] and "blade" in schema["properties"]


@pytest.mark.parametrize(
    "prompt",
    [
        "A red Master Sword from Zelda",
        "Master Sword from Zelda without a stand",
        "Master Sword from Zelda with a plain grip",
        "Master sword from Zelda, 25 cm",
        "Master Sword from Zelda and a shield",
        "A sword on a pedestal",
        [{"type": "text", "text": "Master sword from zelda"}, {"type": "image"}],
    ],
)
def test_custom_requests_and_reference_images_leave_the_preset_unselected(prompt):
    assert subject.sword_preset(prompt) is None


@pytest.mark.parametrize(
    ("prompt", "count", "wrapped"),
    [
        ("Master sword from zelda", 885, False),
        ("Build the Master Sword from The Legend of Zelda!", 885, False),
        ("Master Sword from Zelda with a four-sided grip", 1008, True),
        ("Zelda’s Master Sword with a turquoise four sided diamond wrap", 1008, True),
    ],
)
def test_display_recipes_keep_their_distinct_handles_and_blades(
    tmp_path, monkeypatch, prompt, count, wrapped
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "kit", kit)
    from pip_premium import details

    monkeypatch.setitem(sys.modules, "details", details)
    from pip_premium import blade

    cues = subject.sword_preset(prompt)
    assert cues["display"] == "lift"
    blade.build(**cues["blade"])
    groups = sections((tmp_path / "model.mpd").read_text())
    assert [p.name for p in groups["main.ldr"]] == ["stand.ldr", "object.ldr"]
    assert len(expand(groups)) == count
    stand, sword = (expand(groups, name) for name in ("stand.ldr", "object.ldr"))
    assert sum(p.name == "35787.dat" and p.color == 297 for p in stand) == 3
    marks = [p for p in sword if p.name == "35787.dat" and p.color == 297]
    assert Counter(p.xyz[2] for p in marks) == {-50: 3, 50: 3}
    diamonds = [p for p in sword if p.name == "3068b.dat" and -440 < p.xyz[0] < -120]
    assert Counter(p.xyz[0] for p in diamonds) == {x: 4 if wrapped else 2 for x in range(-410, -150, 60)}
    if wrapped:
        assert Counter((p.xyz[1] - 38, p.xyz[2]) for p in diamonds) == {
            (42, 0): 5,
            (-42, 0): 5,
            (0, 42): 5,
            (0, -42): 5,
        }
        assert sum(p.color == 3 for p in sword) == 64
        assert sum(p.name == "85984.dat" and p.color == 15 for p in sword) == 112
        assert {p.name for p in sword if p.xyz[0] == 1340} >= {"78443.dat", "78444.dat"}
        assert any(p.name == "3943b.dat" and p.xyz[0] == -528 for p in sword)
    else:
        assert all(p.color == 272 for p in diamonds)
        assert sum(p.name == "88930.dat" and p.color == 71 for p in sword) == 56
        assert not any(p.name == "4733.dat" for p in sword)


def _object(count=12, offset=0, replacement=0, recolor=0):
    model = kit.Model()
    for group in ("stand.ldr", "object.ldr"):
        model.add(group, 16, offset, 0, 0)
    for n in range(80):
        model.add(3005, 0, 20 * n, 24, 0, group="stand.ldr")
    for n in range(count):
        model.add(
            3024 if n < replacement else 3005, 1 if n < recolor else 4, 20 * n, 0, 0, group="object.ldr"
        )
    return "\n".join(f"0 FILE {name}\n" + "\n".join(lines) for name, lines in model.groups.items())


def test_stand_does_not_mask_a_replacement_or_recolor():
    original = _object()
    assert refinement.retained(original, _object(offset=30, replacement=3), True)
    assert not refinement.retained(original, _object(replacement=9), True)
    assert not refinement.retained(original, _object(recolor=4), True)
    assert not refinement.retained(original, _object(count=25), True)


def test_relief_and_bearings_in_a_rotated_local_frame(monkeypatch):
    monkeypatch.setitem(sys.modules, "kit", kit)
    from pip_premium import details

    model = kit.Model()
    details.triangles(model, "main.ldr", (70, 38, -34), 71, 297, kit.rz(90))
    details.diamond(model, "main.ldr", (0, 0, 50), 0, 1, kit.ry(180))
    for latch in (False, True):
        details.rest(model, "main.ldr", (200 * latch, 80, 0), 179, latch)
    parts = expand(sections("\n".join(model.groups["main.ldr"])))
    marks = [p for p in parts if p.name == "35787.dat"]
    assert len(marks) == 3 and all(p.color == 297 and p.xyz[2] == -50 for p in marks)
    assert marks[0].xyz[0] > marks[1].xyz[0] and sorted(p.xyz[1] for p in marks) == [8, 38, 68]
    assert any(p.name == "3068b.dat" and p.xyz[2] == 66 for p in parts)
    assert [p.xyz.tolist() for p in parts if p.name == "3023b.dat"] == [[200, 80, 0]]


@pytest.mark.skipif(
    sys.platform != "darwin" or not (default_library_dir() / "LDConfig.ldr").exists(),
    reason="uses the local Premium sandbox and an installed LDraw library",
)
def test_frames_pass_real_catalog_joint_assembly_and_release_checks():
    studio = Studio(Library(default_library_dir()), {}, {})
    refinement.prepare(studio, {"display": "lift"})
    for changes in (
        {},
        {"fittings": "blue-violet", "binding": "green"},
        {"fittings": "blue-violet", "binding": "teal", "wrap": "four-sided"},
        {"wrap": "four-sided", "length": "short", "metal": "ice-blue", "mark": "diamond"},
        {"length": "medium", "metal": "ice-blue", "fittings": "violet"},
        {
            "length": "short",
            "fittings": "black",
            "wrap": "bands",
            "guard": "straight",
            "mark": "none",
            "gem": "red",
        },
        {
            "length": "short",
            "fittings": "green",
            "metal": "dark",
            "wrap": "plain",
            "mark": "diamond",
            "gem": "none",
        },
    ):
        options = OPTIONS | changes
        assert refinement._frame(studio, options)
        report = studio.check_model()
        assert report["steps"] and report["collisions"] == 0
        assert report["release_studs"] == 2 and report["components"] == 1
        model = studio.published[0]
        assert len(expand(sections(model))) == len(expand(sections(studio.instructions)))
        if options["mark"].startswith("three"):
            assert model.count("35787.dat") == 9
            assert refinement.retained(model, model, True, marked=True)
            assert not refinement.retained(
                model, model.replace("35787.dat", "3024.dat", 1), True, marked=True
            )
        else:
            assert "35787.dat" not in model
