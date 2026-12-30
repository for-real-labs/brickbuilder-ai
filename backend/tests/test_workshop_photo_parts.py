import json
from unittest.mock import Mock

import pytest
from PIL import Image

from pip_premium_chatgpt.engine import (
    body_study,
    designer,
    embeddings,
    photo_parts,
    premium_studies,
    provider,
    targets,
)


@pytest.fixture
def photo(tmp_path, monkeypatch):
    path = tmp_path / "private-name.png"
    Image.new("RGB", (16, 12)).save(path)
    monkeypatch.setattr(provider, "LEDGER", tmp_path / "cost.sqlite")
    monkeypatch.setattr(photo_parts, "RUNS", tmp_path)
    monkeypatch.setattr(designer, "RUNS", tmp_path)
    return path


def piece(number):
    return dict(
        id=number,
        name="brick",
        region="roof",
        color="red",
        cue="top row",
        confidence="medium",
        x=20,
        y=1000,
    )


def response(obj):
    result = Mock(status_code=200)
    result.json.return_value = dict(
        status="completed",
        usage=dict(input_tokens=100, output_tokens=200),
        output=[dict(type="message", content=[dict(type="output_text", text=json.dumps(obj))])],
    )
    return result


def test_blind_report_separates_suggestions_and_caches_by_photo(photo, monkeypatch):
    report = photo.parent / "test/photo-parts.json"
    calls = []

    def post(key, body):
        assert key == "secret" and body["store"] is False
        assert "tools" not in body and "private-name" not in str(body)
        text, image = body["input"][0]["content"]
        assert image["detail"] == "high"
        calls.append(body)
        if len(calls) == 1:
            assert text["text"] == photo_parts.OBSERVE
            return response({"pieces": [piece("3001"), piece(""), piece("3001")]})
        assert json.loads(report.read_text())["stand_ins"] == {}
        assert "3001" not in text["text"]
        return response({"matches": {"1": "9999", "2": "3002"}})

    monkeypatch.setattr(photo_parts, "_post", post)
    data = photo_parts.analyze(photo, "test", 2, "secret")
    assert data["ids"] == ["3001"] and data["stand_ins"] == {"2": "3002"}
    assert data["pieces"][1]["id"] == ""
    assert "secret" not in report.read_text()
    assert photo_parts.analyze(photo, "test", 2, "secret") == data
    assert len(calls) == 2
    assert provider.spend("test") == 2 * (100 * 8000 + 200 * 40000)
    photo.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed"):
        photo_parts.analyze(photo, "test", 2, "secret")


@pytest.mark.parametrize(
    "change", [{"id": "../x"}, {"x": True}, {"y": -1}, {"confidence": "certain"}, {"cue": None}]
)
def test_invalid_predictions_rejected(change):
    with pytest.raises(ValueError):
        photo_parts._observations({"pieces": [piece("3001") | change]})


def test_cost_cap_and_failed_second_call(photo, monkeypatch):
    post = Mock(side_effect=[response({"pieces": [piece("")]}), Mock(status_code=429)])
    monkeypatch.setattr(photo_parts, "_post", post)
    with pytest.raises(provider.BudgetError):
        photo_parts.analyze(photo, "small", 0.01, "key")
    post.assert_not_called()
    result = photo_parts.analyze(photo, "partial", 2, "key")
    assert result["status"] == "partial" and result["stand_ins"] == {}
    assert result["pieces"] == [piece("")]
    assert provider.calls("partial")[-1]["charged"] == 0


@pytest.mark.parametrize("enabled", [True, False])
def test_workshop_only_advises_with_first_pass_ids(photo, monkeypatch, enabled):
    opts = designer.Options(
        run="build",
        prompt="private brief",
        photos=(str(photo),),
        workshop=True,
        invent=False,
        detect_photo_parts=enabled,
        cap=2,
    )
    d = designer.Design(opts, lookup=False)
    d.start()
    monkeypatch.setattr(embeddings, "api_key", "secret")
    post = Mock(
        side_effect=[
            response({"pieces": [piece("3001"), piece("")]}),
            response({"matches": {"2": "3333"}}),
        ]
    )
    monkeypatch.setattr(photo_parts, "_post", post)
    for module in (targets, body_study):
        monkeypatch.setattr(module, "prepare", lambda design: None)
    monkeypatch.setattr(premium_studies, "evidence", lambda design: [provider.say("study")])
    monkeypatch.setattr(d, "input", lambda: [provider.say(opts.prompt)])
    call = Mock(return_value=("brick(0,0,0,2,4,4)", "ok"))
    monkeypatch.setattr(d, "call", call)
    d.draft()
    assert post.call_count == (2 if enabled else 0)
    assert "private brief" not in str(post.call_args_list)
    crops = d.path / "photo-crops.png"
    assert crops.exists() == enabled
    if enabled:
        evidence = json.loads((d.path / "photo-guidance.json").read_text())
        assert evidence["observations"][0][4] == "top row"
        assert "Use brick" in evidence["routes"]["3001"]
        assert any(getattr(block, "path", None) == crops for block in call.call_args.args[1])
    items = str(call.call_args.args[1])
    assert ("3001" in items) == enabled
    assert "3333" not in str([block for block in call.call_args.args[1] if block["type"] == "text"])


def test_section_counts_only_include_compiled_predictions():
    from types import SimpleNamespace
    from pip_premium_chatgpt.engine.photo_evidence import uptake

    report = {"ids": ["3001", "3002"], "stand_ins": {"2": "3003"}}
    parts = [SimpleNamespace(part="3001", section="left")] * 2 + [
        SimpleNamespace(part="3001", section="right"),
        SimpleNamespace(part="3003", section="base"),
    ]
    assert uptake(report, SimpleNamespace(parts=parts)) == {
        "3001": {"left": 2, "right": 1},
        "3002": {},
    }


def test_detection_requires_one_photo_and_workshop():
    with pytest.raises(ValueError, match="one workshop"):
        designer.Options(run="x", prompt="bird", detect_photo_parts=True).check()
    with pytest.raises(ValueError, match="one workshop"):
        designer.Options(
            run="x", prompt="bird", photos=("a", "b"), workshop=True, detect_photo_parts=True
        ).check()


def test_standalone_photo_can_start_one_build_without_rebilling(photo, monkeypatch):
    post = Mock(return_value=response({"pieces": [piece("3001")]}))
    monkeypatch.setattr(photo_parts, "_post", post)
    monkeypatch.setattr(embeddings, "api_key", "secret")
    photo_parts.analyze(photo, "saved", 2, "secret")
    opts = designer.Options(
        run="saved", prompt="bird", photos=(str(photo),), workshop=True, detect_photo_parts=True
    )
    design = designer.Design(opts, lookup=False)
    design.start()
    with pytest.raises(FileExistsError):
        design.start()
    assert post.call_count == 1
