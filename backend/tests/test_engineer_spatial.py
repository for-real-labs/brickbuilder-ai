import pytest

from pip_engineer import multiview
from pip_engineer.design import contract_for
from pip_engineer.workshop import Workshop
from pip_premium_chatgpt.engine.ldraw import load
from pip_premium_chatgpt.engine.paths import LIB


@pytest.mark.skipif(
    not (LIB / "parts/87087.dat").exists(), reason="Requires parts library"
)
@pytest.mark.parametrize("angle", [28, -28])
def test_swivel_build_and_views(tmp_path, angle):
    w = Workshop()
    w.allowed_ids = {"85861", "87087", "3710"}
    script = (
        f'A=swivel(0,0,0,0,{angle},272,f=frame(pitch=90))\nput("3710",272,1.5,0,0,f=A)'
    )
    result = w.review(script, tmp_path)
    assert result.guide, result.feedback
    model = tmp_path / "model.ldr"
    model.write_text(result.guide)
    parts = load(model)
    assert len(parts) == 7
    assert {q.part for q in parts} == w.allowed_ids
    plate = next(q for q in parts if q.part == "3710")
    assert plate.matrix[2, 0] * angle > 0
    review = multiview.review(tmp_path)
    assert set(review["profiles"]) == {"Front", "Side", "Rear", "Three-quarter"}


def test_inventory_prompt_includes_out_of_plane_mount():
    contract = contract_for("Supplied parts list (")
    assert "swivel(" in contract and "spatial plan" in contract


def test_flat_group_veto_needs_identifiable_assembly():
    metrics = {"paired_tips": [24, 24], "left_fan": [18, 24], "right_fan": [20, 32]}
    assert not multiview.flat(metrics)
    metrics["right_fan"] = [0, 0]
    assert multiview.flat(metrics)
    metrics["paired_tips"] = []
    assert not multiview.flat(metrics)


def test_flat_candidate_cannot_win_on_outline_alone(tmp_path, monkeypatch):
    from pip_engineer import __main__ as engine

    source = tmp_path / "v0"
    winner = source / "front-fit"
    depth = source / "depth-fit"
    monkeypatch.setattr(engine.depth_fit, "candidate", lambda *args: depth)
    monkeypatch.setattr(engine.contour_fit, "candidate", lambda *args: None)

    def review(folder):
        angle = 24 if folder == depth else 0
        return {
            "angles": {
                "paired_tips": [angle, angle],
                "left_fan": [28, 28],
                "right_fan": [26, 26],
            }
        }

    monkeypatch.setattr(engine.multiview, "review", review)
    monkeypatch.setattr(
        engine, "outline", lambda p, f: {"iou": 0.76 if f == depth else 0.77}
    )
    monkeypatch.setattr(engine.provider, "spend", lambda run: 0)
    monkeypatch.setattr(engine, "compare", lambda *args: "2\nNEAR")
    data = {"stock_fits": {}}
    selected = engine.review_stock(None, source, winner, ["photo"], "test", 1, data)
    assert selected == depth and not data.get("near_replica")
    assert len(data["stock_views"]) == 3


def test_shell_steps_back_from_widest_middle():
    from ast import literal_eval

    from pip_engineer.contour_fit import shell

    code = shell(("outer", 484, 272, 0, -58, 20, 14))
    layers = [
        literal_eval(line[6 : line.index("]") + 1])
        for line in code.splitlines()
        if line.startswith("sheet(")
    ]
    for layer, width in zip(layers, [12, 8], strict=True):
        assert [sum(row == z for _, row in layer) for z in (0, 6, 13)] == [4, width, 4]


def test_only_complete_repairs_survive_token_limit(monkeypatch):
    from pip_engineer import vision
    from pip_engineer.revision import patch

    monkeypatch.setattr(
        vision.provider,
        "complete",
        lambda *args, **kw: ("<<< 1 1\na=3\n>>>\n<<< 2 2\nb=", "max_tokens"),
    )
    reply = vision.ask("test", "edit-4", "repair", [], 1)
    assert patch("a=1\nb=2", reply) == "a=3\nb=2\n"
    with pytest.raises(vision.TruncatedReply):
        vision.ask("test", "compare", "judge", [], 1)
