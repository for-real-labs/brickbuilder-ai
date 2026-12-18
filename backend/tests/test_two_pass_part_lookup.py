import json
from types import SimpleNamespace

import pytest
from unittest.mock import Mock
from experiments.two_pass import agent, part_lookup


def test_local_inspection_bounds_connector_samples(monkeypatch):
    import numpy as np
    library = SimpleNamespace(surface=lambda part: np.array([[0, -4, 0], [20, 24, 20]]),
                              ports=lambda part: (), geometry=lambda part: SimpleNamespace(studs=np.zeros((12, 6))))
    monkeypatch.setattr(part_lookup, "LDrawLibrary", lambda: library)
    facts = part_lookup.inspect_part("4070")
    assert facts["size"] == [20, 28, 20]
    assert facts["connector_count"] == 12 and len(facts["examples"]) == 6


def test_failed_draft_inspects_repeat_and_supplied_parts_only(tmp_path, monkeypatch):
    parts = {
        (p, 4): SimpleNamespace(max_quantity=qty, name=name)
        for p, name, qty in [
            ("3001", "Brick", None),
            ("4070", "Headlight", None),
            ("3823", "Door", 0),
            ("54200", "Slope", None),
        ]
    }
    calls = []
    reads = []

    def measure(part):
        reads.append(part)
        return {"size": [20, 24, 20]}

    def invoke(model, guide, prompt, images, budget):
        calls.append(prompt)
        if len(calls) == 1:
            return json.dumps(
                [
                    ["repeat", 2, 1, 0, 0, ["part", 4, 0, 0, 0, "54200.dat", 0]],
                    ["part", 4, 0, 0, 0, "../../other", 0],
                ]
            ), {"cost": 0.01}
        return '{"replace":[["part",4,0,0,0,"54200",0]]}', {"cost": 0.01}

    monkeypatch.setattr(part_lookup, "inspect_part", measure)
    monkeypatch.setattr(agent, "invoke", invoke)
    result = agent.run(
        "astra",
        "headlight and door",
        [],
        tmp_path,
        SimpleNamespace(parts=parts),
        8,
        lambda *args: [tmp_path / "view.png"],
    )
    assert result["model"] == "stage2.mpd"
    assert '"4070":' in calls[0] and '"54200":' not in calls[0]
    assert '"54200":' in calls[1] and "Unavailable part/color" in calls[1]
    assert reads == ["4070", "3001", "54200"]


def test_edit_reads_source_parts_once(tmp_path, monkeypatch):
    source = ["1 0 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat"]
    catalog = SimpleNamespace(
        parts={
            ("3001", c): SimpleNamespace(name="Brick", max_quantity=None)
            for c in (0, 4)
        }
    )
    prompts, reads = [], []

    def measure(part):
        reads.append(part)
        return {"connector_count": 16}

    def invoke(model, guide, prompt, images, budget):
        prompts.append(prompt)
        return ('{"recolor":[[0,4]]}' if len(prompts) == 1 else '{"keep":true}'), {
            "cost": 0.01
        }

    monkeypatch.setattr(part_lookup, "inspect_part", measure)
    monkeypatch.setattr(agent, "invoke", invoke)
    result = agent.run(
        "astra",
        "make it red",
        [],
        tmp_path,
        catalog,
        5,
        lambda *args: [tmp_path / "view.png"],
        source=source,
    )
    assert result["model"] == "stage2.mpd" and reads == ["3001"]
    assert all('"connector_count":16' in text for text in prompts)


def test_missing_library_stops_before_paid_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(part_lookup, "LDrawLibrary", Mock(side_effect=RuntimeError("missing library")))
    monkeypatch.setattr(
        agent, "invoke", lambda *args: pytest.fail("unexpected provider call")
    )
    catalog = SimpleNamespace(
        parts={("3001", 4): SimpleNamespace(name="Brick", max_quantity=None)}
    )
    with pytest.raises(RuntimeError, match="missing library"):
        agent.run("astra", "brick", [], tmp_path, catalog, 10, None)
    assert not (tmp_path / "reservation.json").exists()
