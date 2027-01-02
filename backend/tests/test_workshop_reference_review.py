"""Exercise a paused website job through both sides of the private worker boundary."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException

from pip_premium_chatgpt import generation
from pip_premium_chatgpt.engine import designer, features, reference_review, study_edits, targets
from src.requests import reference_review as api

FRAME = "reviewed-ultimate-human-frame"
ELBOW = FRAME + "-elbow"
FISH = "reviewed-waters-edge"
OWNER = {"user_id": "one", "authenticated": True}


def design(tmp_path, monkeypatch):
    d = designer.Design(designer.Options("build", "android", workshop=True, retrieval="keywords",
                                         persistent=True, review_references=True))
    d.path = tmp_path / "runs/build"
    d.start()
    monkeypatch.setattr(targets.api, "spend", lambda *_: 0)

    def complete(run, phase, *args, **kwargs):
        assert phase == "target"
        return json.dumps({"subject": "android", "features": [
            dict(section="elbow", detail="bent arm", source="request"),
            dict(section="hand", detail="mechanical grip", source="inference")
        ]}), "ok"
    monkeypatch.setattr(targets.api, "complete", complete)
    return d


def test_review_before_drafting_more_then_section_only(tmp_path, monkeypatch):
    d = design(tmp_path, monkeypatch)
    rounds = []

    def choose(kind, offer):
        assert kind == "reference_review"
        assert not (d.path / "draft.txt").exists()
        rounds.append(offer)
        if len(rounds) == 1:
            assert FRAME in offer["ids"] and ELBOW in offer["ids"]
            return {"action": "more", "selected": [ELBOW]}
        assert offer["selected"] == [ELBOW] and FISH in offer["ids"]
        assert len(set(offer["ids"])) == len(offer["ids"])
        return {"action": "build", "selected": [ELBOW]}

    import time
    with ThreadPoolExecutor(1) as pool:
        work = pool.submit(targets.prepare, d)
        end = time.monotonic() + 10
        try:
            while not work.done() and time.monotonic() < end:
                generation._check_references(tmp_path, choose)
                time.sleep(0.05)
            work.result(timeout=1)
        finally:
            # Release the worker on a failed assertion too.
            if not work.done():
                monkeypatch.setattr(reference_review, "exchange", lambda *_: {"action": "build", "selected": []})
                generation._check_references(tmp_path, lambda *_: {"action": "build", "selected": []})
    targets.prepare(d)
    assert len(rounds) == 2
    assert study_edits.candidate(d) is None
    assert ELBOW in str(features.blocks(d))
    assert "model" not in d.feature_plan["studies"]


@pytest.mark.parametrize("selected,source", [([], None), ([FRAME], "ultimate-human-frame")])
def test_denials_prevent_implicit_sources_and_sections(tmp_path, monkeypatch, selected, source):
    d = design(tmp_path, monkeypatch)
    monkeypatch.setattr(reference_review, "exchange", lambda *_: {"action": "build", "selected": selected})
    targets.prepare(d)
    assert study_edits.candidate(d) == source
    assert ELBOW not in str(features.blocks(d))
    assert d.feature_plan["studies"]["sections"] == []


def test_only_owner_can_submit_current_picks_once(monkeypatch):
    token = "a" * 32
    offer = dict(review_id=token, ids=[FRAME], selected=[FRAME], exhausted=False)
    row = dict(user_id="one", user_type="authenticated", status="processing")
    storage = MagicMock()
    storage.get_generation = AsyncMock(return_value=row)
    storage.save_example_selection = AsyncMock()
    table = storage.client.table.return_value
    table.update.return_value = table.select.return_value = table.eq.return_value = table
    result = SimpleNamespace(data=[row])
    monkeypatch.setattr(api, "execute_query", AsyncMock(return_value=result))
    review = api.Review()
    progress = AsyncMock()
    assert asyncio.run(review.poll(storage, "job", offer, progress)) is None
    row["example_selection"] = storage.save_example_selection.await_args.args[1]
    cards = asyncio.run(api.read(storage, "job", OWNER))["cards"]
    assert cards[0]["image"].startswith("data:image/webp;base64,")
    for auth, key, code in [({}, FRAME, 404), (OWNER, FISH, 422)]:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(api.decide(storage, "job", auth, api.Decision(review_id=token, action="build", selected=[key])))
        assert exc.value.status_code == code
    choice = api.Decision(review_id=token, action="build", selected=[])
    asyncio.run(api.decide(storage, "job", OWNER, choice))
    table.eq.assert_any_call("example_selection->>review_id", token)
    row.update(table.update.call_args.args[0])
    assert asyncio.run(review.poll(storage, "job", offer, progress))["selected"] == []
    with pytest.raises(HTTPException) as exc:
        asyncio.run(api.decide(storage, "job", OWNER, choice))
    assert exc.value.status_code == 409


def test_no_more_results_still_waits_for_explicit_build(tmp_path, monkeypatch):
    d = design(tmp_path, monkeypatch)
    monkeypatch.setattr(reference_review, "alternatives", lambda *_: {})
    offers = []

    def respond(folder, offer):
        offers.append(offer)
        return {"action": "build" if offer["exhausted"] else "more", "selected": []}

    monkeypatch.setattr(reference_review, "exchange", respond)
    targets.prepare(d)
    assert len(offers) == 2 and offers[1]["exhausted"]
    assert not offers[1]["selected"] and not d.approved_references


def test_expired_review_never_starts_build():
    review = api.Review()
    review.expires = 0
    with pytest.raises(ValueError, match="expired"):
        asyncio.run(review.poll(None, "job", {}, AsyncMock()))
