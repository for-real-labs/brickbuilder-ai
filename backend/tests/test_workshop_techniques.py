"""Repeatable retrieval, compatibility and actual usage checks, without model calls."""

import json
import re
from types import SimpleNamespace

import pytest
from PIL import Image

from pip_premium_chatgpt.engine import evidence, notes, provider, regions, techniques
from pip_premium_chatgpt.engine.paths import ROOT, write_json
from pip_premium_chatgpt.engine.sandbox import interpret


def test_every_registered_method_can_be_found_and_traced():
    catalog = techniques.library()
    hooks = {"diamond-lattice"}  # Reported directly by the sandbox's lattice command.
    for helper in (ROOT / "engine").glob("*.lua"):
        for call in re.findall(r"\btechnique\(([^)]*)\)", helper.read_text()):
            # Some branches select an ID conditionally. Ignore comparison values.
            hooks.update(re.findall(r'(?:^|\band |\bor )"([a-z-]+)"', call))
    assert hooks == set(catalog)
    for key, row in catalog.items():
        feature = {"section": row["feature"], "detail": row["shape"]}
        config = {k: values[0] for k, values in row.get("requires", {}).items()}
        assert row["how"].strip() and row["benefit"].strip() and row["mounts"]
        for mount in row["mounts"]:
            choices = techniques.index().rank(feature, {mount}, config)
            assert key in {choice["id"] for choice in choices}, (key, mount)


def test_combined_section_and_why_each_technique_was_shown(tmp_path):
    feature = {"section": "Doors and mirrors", "detail": "A flush door with compact caps"}
    result = techniques.index().rank(feature, {"coupe"}, {})
    assert {"flat-door", "compact-mirror"} <= {choice["id"] for choice in result}
    write_json(
        tmp_path / "techniques/draft.json",
        {"shown": {"flat-door": [16]}, "options": [{"target": 16, "ranked": result}]},
    )
    rows = notes.reason_rows(tmp_path, [{"id": "flat-door"}, {"id": "compact-mirror"}])
    assert rows[0]["suggested_for"] == [16] and "flush" in rows[0]["matched_cues"]
    assert "matched_cues" not in rows[1]  # Ranked locally, never shown to the designer.


@pytest.mark.parametrize(
    "section,detail,config,expected",
    [
        ("Rear C-pillar", "Broad painted sloping rear post over a short deck", {}, "wrap-pillar"),
        (
            "Bonnet",
            "Taper the long curved nose smoothly into the fixed fenders",
            {},
            "matched-bows",
        ),
        ("Hood", "Twin raised intake scoops", {}, "hood-duct"),
        ("Roofline", "Raised curved center and lower edges", {}, "arched-crown"),
        ("Wheel arches", "Thin round projecting lips", {}, "slim-arch"),
        ("Wheels", "Slender multi-spoke rims with thin sidewalls", {"diameter": 56}, "large-wheel"),
        ("Tyres", "Thick rubber at the rim", {"diameter": 48}, "compact-wheel"),
        ("Door mirrors", "Compact caps", {}, "compact-mirror"),
        ("Windscreen", "Steep upper joint", {"rake": 48}, "screen-seal"),
        ("Side glazing", "Dark tint", {}, "quarter-glass"),
        ("Rear haunch", "High muscular shoulder", {}, "raised-haunch"),
        ("Grille", "Flat horizontal band with four round lamps", {}, "straight-grille"),
    ],
)
def test_known_shape_ranks_in_500_distractors(section, detail, config, expected):
    # Include nearby but unsuitable choices, not just unrelated subjects.
    seed = techniques.library()[expected]
    decoys = {
        f"trial-{i}": dict(
            seed,
            shape=f"corrugated boxed ribbed {i}",
            mounts=["coupe"] if i % 2 else ["architecture"],
        )
        for i in range(500)
    }
    idx = techniques.Index({**decoys, **techniques.library()})
    results = idx.rank({"section": section, "detail": detail}, {"coupe"}, config)
    assert len(results) <= 3 and results[0]["id"] == expected, results


def test_wrong_hardware_is_never_offered_for_similar_words():
    wheel = {"section": "Front wheels", "detail": "Large thin multi-spoke wheel"}
    for config in ({}, {"diameter": 48}):
        rows = techniques.index().rank(wheel, {"coupe"}, config)
        assert "large-wheel" not in {c["id"] for c in rows}
    assert not techniques.index().rank(wheel, {"architecture"}, {})
    assert not techniques.index().rank(
        {"section": "Wing mirror", "detail": "a narrow rim"}, {"plumage"}, {}
    )
    assert not techniques.index().rank(
        {"section": "Body color", "detail": "red hood and black rims"}, {"coupe"}, {}
    )
    assert not techniques.index().rank(
        {"section": "Wing", "detail": "roof and wing"}, {"woodland"}, {}
    )
    assert (
        techniques.index().rank(
            {"section": "Pitched roof", "detail": "overhang"}, {"architecture"}, {}
        )[0]["id"]
        == "hinged-gable"
    )


def test_reason_and_execution_are_separate():
    source = (ROOT / "examples/mustang-2020.lua").read_text()
    source += "\n-- @technique bucket-seats | Distinct backrests in the two-seat cockpit\n-- @technique wrapped-nose | not executed"
    methods = []
    commands = interpret(source, methods=methods)
    rows = {r["id"]: r for r in techniques.applied(methods, source)}
    assert commands and set(rows) == set(methods)
    assert (
        rows["bucket-seats"]["basis"] == "designer" and "backrests" in rows["bucket-seats"]["why"]
    )
    assert rows["clip-hood"]["basis"] == "method description"
    assert "wrapped-nose" not in rows
    assert all(
        k in rows for k, v in techniques.library().items() if v.get("example") == "mustang-2020.lua"
    )
    with pytest.raises(ValueError):
        interpret('technique("large-wheel")')


def test_scoped_revision_and_bounded_options(tmp_path):
    write_json(
        tmp_path / "body-study/decision.json", {"layout": "coupe", "config": {"diameter": 48}}
    )
    d = SimpleNamespace(
        path=tmp_path,
        target=[
            {"section": "Wheels", "detail": "Black", "id": 1},
            {"section": "Rear pillar", "detail": "Painted", "id": 2},
        ],
        lookup=True,
        feature_plan={},
        sys="",
        o=SimpleNamespace(workshop=True, strategy="G"),
    )
    blocks = techniques.suggestions(
        d,
        review={
            "focus": [2],
            "checks": [{"id": 2, "action": "replace abrupt step with a custom tapered pillar"}],
        },
        phase="vision-1",
    )
    shown = json.loads((tmp_path / "techniques/vision-1.json").read_text())["shown"]
    assert blocks and "custom-pillar" in shown and all(ids == [2] for ids in shown.values())
    assert "large-wheel" not in str(blocks)


def test_images_keep_exact_provider_pixels_and_provenance_without_text(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "RUNS", tmp_path)
    root = tmp_path / "camera"
    root.mkdir()
    photo = tmp_path / "sensitive-name.jpg"
    Image.new("RGB", (100, 80), "green").save(photo)
    block = provider.image_block(photo, 60)
    assert "sensitive" not in json.dumps(block)
    for n, phase in enumerate(("draft", "critique-1")):
        evidence.capture(
            "camera", phase, n, [{"content": [provider.say("private message"), block]}]
        )
    write_json(root / "attempt.json", {"selected": "v1", "variants": {"v1": {}}, "finished": True})
    write_json(
        root / "v1/validation.json",
        {"techniques": [{"id": "slim-arch", "why": "Thin ribs", "basis": "designer"}]},
    )
    result = notes.save(root)
    assert "private message" not in str(result) and "sensitive" not in str(result)
    assert len(result["images"]) == 1
    record = result["images"][0]
    assert record["seen_in"] == ["draft", "critique-1"]
    assert Image.open(root / record["link"]).size == (60, 48)
    assert result["techniques"][0]["why"] == "Thin ribs"


def test_fixing_a_complete_section_twice_in_one_response():
    fence = chr(96) * 3

    def block(name, color):
        return f"{fence}lua\n-- @section {name}\nbrick(0,0,0,2,2,{color})\n{fence}"

    first = block("hood", 1)
    correction = block("hood", 2)
    assert regions.corrected_edit(
        first + " Use this corrected version instead.\n" + correction, "both"
    ).endswith(",2)")
    assert regions.corrected_edit(first + correction, "both") == "both"
    assert regions.corrected_edit(first + " instead " + block("tail", 2), "both") == "both"


def test_unavailable_charcoal_keeps_dark_rims(monkeypatch):
    from pip_premium_chatgpt.engine import parts
    from pip_premium_chatgpt.engine.paths import LIB

    if not (LIB / "LDConfig.ldr").is_file():
        # The lightweight CI job has the real inventory but no LDraw RGB data.
        # This match should resolve from available color codes before RGB lookup.
        monkeypatch.setattr(parts, "palette", lambda: dict.fromkeys(parts.COLOR_CODES))
        monkeypatch.setattr(parts, "colors", parts.colors.__wrapped__)
        monkeypatch.setattr(parts, "match", parts.match.__wrapped__)
    for rim in parts.ROAD_RIMS:
        assert parts.match(rim, 72) == (72 if 72 in parts.colors(rim) else 0)
        assert all(parts.match(rim, c) == c for c in parts.colors(rim))
