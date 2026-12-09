import subprocess
from pathlib import Path

import pytest
from fable_agent.render import LeoCadRenderer, RenderError, camera, contact_sheet, render_published_model
from PIL import Image

BOUNDS = (0, -80, 0, 200, 0, 100)  # LDU: x 0..200, y -80..0 (up is negative), z 0..100


def test_cameras_look_at_the_centre_from_the_named_side():
    front, target = camera(BOUNDS, "front")
    assert target == [100, -40, 50]
    assert front[0] == pytest.approx(100) and front[2] < 0 and front[1] < -40  # in front of and above the model
    right, _ = camera(BOUNDS, "right")
    assert right[0] > 200 and right[2] == pytest.approx(50)
    back_left, _ = camera(BOUNDS, "back-left")
    assert back_left[0] < 0 and back_left[2] > 100
    top, _ = camera(BOUNDS, "top")
    assert top[1] < -400 and abs(top[0] - 100) < 1
    near, _ = camera((90, -50, 40, 110, -30, 60), "front")
    assert abs(near[2] - 50) < abs(front[2] - 50)  # a small focus region brings the camera closer
    with pytest.raises(RenderError):
        camera(BOUNDS, "underneath")


def fake_leocad(commands, *, fail=False):
    def run(command, **options):
        commands.append(command)
        if not fail:
            picture = Image.new("RGBA", (400, 300), (0, 0, 0, 0))
            picture.paste((200, 30, 30, 255), (150, 100, 250, 200))
            picture.save(command[command.index("--image") + 1])
        return subprocess.CompletedProcess(command, 1 if fail else 0)
    return run


def test_leocad_is_called_per_view_and_images_are_flattened_and_trimmed(tmp_path):
    commands = []
    renderer = LeoCadRenderer(tmp_path / "ldraw", "/opt/leocad", run=fake_leocad(commands))
    views = renderer.render(tmp_path / "model.ldr", tmp_path / "out", ["front-right", "top"], BOUNDS, prefix="r1")
    assert [view.name for view in views] == ["front-right", "top"]
    assert views[0].path.name == "r1-front-right.png"
    with Image.open(views[0].path) as picture:
        assert picture.mode == "RGB" and picture.size == (156, 156)  # cropped to the model plus a margin
        assert picture.getpixel((0, 0)) == (244, 245, 247)
    command = next(c for c in commands if c[c.index("--image") + 1].endswith("front-right.png"))
    assert command[0] == "/opt/leocad" and command[-1].endswith("model.ldr")
    assert command[command.index("--libpath") + 1] == str(tmp_path / "ldraw")
    position = command.index("--camera-position-ldraw")
    assert command[position + 7:position + 10] == ["0", "-1", "0"]
    assert all(isinstance(argument, str) for argument in command)


def test_leocad_publication_preview_includes_late_parts_and_preserves_the_instruction_file(tmp_path):
    model = tmp_path / "model.mpd"
    bricks = [f"1 4 0 {-24 * step} 0 1 0 0 0 1 0 0 0 1 3001.dat".encode() for step in range(300)]
    detail = b"1 1 0 -7200 0 1 0 0 0 1 0 0 0 1 detail.ldr"
    end = [b"0 FILE detail.ldr", bricks[0], b"0 NOFILE"]
    geometry = [b"0 FILE model.ldr", *bricks, detail, *end]
    steps = [line for brick in bricks for line in (brick, b"0 STEP")]
    model.write_bytes(b"\r\n".join([geometry[0], *steps, detail, b"0 ROTSTEP 0 90 0 REL", *end]))
    instructions = model.read_bytes()

    def capture(command, **options):
        assert Path(command[-1]).read_bytes().splitlines() == geometry
        return fake_leocad([])(command, **options)

    renderer = LeoCadRenderer(tmp_path, "/opt/leocad", run=capture)
    preview, = render_published_model(renderer, model, ["front"], BOUNDS)
    assert preview.path.is_file()
    assert model.read_bytes() == instructions


def test_render_failures_are_reported_without_leaking_details(tmp_path):
    failing = LeoCadRenderer(tmp_path, "/opt/leocad", run=fake_leocad([], fail=True))
    with pytest.raises(RenderError, match="did not produce"):
        failing.render(tmp_path / "m.ldr", tmp_path / "out", ["front"], BOUNDS)

    def missing(command, **options):
        raise FileNotFoundError("/secret/path/leocad")

    with pytest.raises(RenderError) as failure:
        LeoCadRenderer(tmp_path, "/opt/leocad", run=missing).render(tmp_path / "m.ldr", tmp_path / "o", ["front"], BOUNDS)
    assert "secret" not in str(failure.value)
    with pytest.raises(RenderError, match="at least one view"):
        failing.render(tmp_path / "m.ldr", tmp_path / "out", [], BOUNDS)


def test_a_missing_renderer_explains_how_to_install_it(tmp_path, monkeypatch):
    monkeypatch.setattr("fable_agent.render.find_leocad", lambda: None)
    with pytest.raises(RenderError, match="LEOCAD_BIN"):
        LeoCadRenderer(tmp_path).render(tmp_path / "m.ldr", tmp_path / "out", ["front"], BOUNDS)


def test_contact_sheet_lays_out_labelled_tiles(tmp_path):
    tiles = []
    for index in range(5):
        path = tmp_path / f"{index}.png"
        Image.new("RGB", (60, 40), (index * 40, 0, 0)).save(path)
        tiles.append((f"part {index}", path))
    sheet = contact_sheet(tiles, tmp_path / "sheet.png")
    with Image.open(sheet) as picture:
        assert picture.size == (1000, 568)  # four columns, two rows


def test_software_renderer_projects_colored_parts_and_depth_without_a_display(tmp_path, monkeypatch):
    from fable_agent.ldraw import LDrawLibrary
    from fable_agent.software_render import SoftwareRenderer

    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("LEOCAD_BIN", raising=False)
    (tmp_path / "parts").mkdir()
    (tmp_path / "p").mkdir()
    (tmp_path / "LDConfig.ldr").write_text("0 !COLOUR Red CODE 4 VALUE #FF0000\n0 !COLOUR Blue CODE 1 VALUE #0000FF\n")
    (tmp_path / "p" / "square.dat").write_text("4 16 -20 -20 0 20 -20 0 20 20 0 -20 20 0\n")
    (tmp_path / "parts" / "panel.dat").write_text("1 16 0 0 0 1 0 0 0 1 0 0 0 1 square.dat\n")
    (tmp_path / "parts" / "printed.dat").write_text("1 1 0 0 0 1 0 0 0 1 0 0 0 1 square.dat\n")
    model = tmp_path / "model.ldr"
    model.write_text("1 4 0 0 -12 1 0 0 0 1 0 0 0 1 panel.dat\n"
                     "1 4 0 0 12 1 0 0 0 1 0 0 0 1 printed.dat\n")
    renderer = SoftwareRenderer(LDrawLibrary(tmp_path), size=(200, 180))
    front, back = renderer.render(model, tmp_path / "out", ["front", "back"],
                                  (-20, -20, -12, 20, 20, 12), elevation=0)
    for view, expected_channel in [(front, 0), (back, 2)]:
        with Image.open(view.path) as picture:
            pixel = picture.getpixel((picture.width // 2, picture.height // 2))
            assert picture.mode == "RGB"
            assert pixel[expected_channel] > 100
            assert pixel[2 - expected_channel] == 0


def test_contact_shading_marks_only_boundaries_between_visible_pieces():
    import numpy as np
    from fable_agent.software_render import _contact_shading

    depth = np.full((15, 20), 0.01, dtype=np.float32)
    ids = np.ones(depth.shape, dtype=np.int32)
    ids[:, 10:] = 2
    rgba = np.full((*depth.shape, 4), 240, dtype=np.uint8)
    _contact_shading(depth, ids, rgba, 100.0)
    assert rgba[7, 10, 0] < rgba[7, 8, 0] == rgba[7, 12, 0] == 240
    assert np.all(rgba[:, :, 3] == 240)
