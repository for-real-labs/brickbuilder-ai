"""The studio renderer runs a fixed scene on mesh data from the published file."""
import json
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from PIL import Image

from pip_agent import studio
from pip_agent.ldraw import Color


def test_studio_shares_geometry_and_uses_published_transforms(tmp_path):
    (tmp_path / "report.json").write_text('{"bounds":[0,0,0,40,24,20]}')
    (tmp_path / "model.ldr").write_text(
        "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n1 4 20 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n")
    library = Mock()
    library.colors.return_value = {4: Color(4, "Red", "#ff0000", False)}
    library.colored_surface.return_value = (np.array([[[0, 0, 0], [20, 0, 0], [0, 0, 20]]]), None)
    data = studio.geometry(tmp_path, library)
    library.colored_surface.assert_called_once_with("3005")
    assert data["rgb"][4] == [1, 0, 0]
    assert [row[2][0] for row in data["parts"]] == [0, 20]
    assert not data["transparent"] and not data["silver"]


def test_studio_materials_follow_published_colors_without_changing_the_mesh(tmp_path):
    (tmp_path / "report.json").write_text('{"bounds":[0,0,0,80,24,20]}')
    (tmp_path / "model.ldr").write_text("".join(
        f"1 {c} {20*i} 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n"
        for i, c in enumerate((47, 179, 71, 47))
    ))
    library = Mock()
    library.colors.return_value = {
        47: Color(47, "Trans_Clear", "#FFFFFF", True),
        179: Color(179, "Pearl_Silver", "#898788", False),
        71: Color(71, "Light_Bluish_Grey", "#A0A5A9", False),
        36: Color(36, "Trans_Red", "#C91A09", True),
    }
    library.colored_surface.return_value = (np.array([[[0, 0, 0], [20, 0, 0], [0, 0, 20]]]), None)
    data = studio.geometry(tmp_path, library)
    assert data["transparent"] == [47] and data["silver"] == [179]
    assert list(data["mesh"]) == ["3005"] and len(data["parts"]) == 4


@pytest.mark.parametrize("options", [{}, {"refined": True}])
def test_studio_isolated_process_and_fallback(tmp_path, monkeypatch, options):
    monkeypatch.setattr(studio, "LDrawLibrary", Mock())
    monkeypatch.setattr(studio, "geometry", lambda *args: {"parts": []})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private")
    preview = tmp_path / "preview.png"
    preview.write_bytes(b"original")

    def render(command, cwd, env, **kwargs):
        assert "ANTHROPIC_API_KEY" not in env
        assert "--disable-autoexec" in command
        assert Path(command[command.index("--python") + 1]).name == "_studio_scene.py"
        assert json.loads((cwd / "geometry.json").read_text()) == {"parts": [], **options}
        Image.new("RGB", (4, 4)).save(cwd / "Studio.png")

    monkeypatch.setattr(studio.subprocess, "run", render)
    assert studio.studio_preview(tmp_path, **options).name == "studio.png"
    monkeypatch.setattr(studio.subprocess, "run", Mock(side_effect=OSError))
    assert studio.studio_preview(tmp_path) is None
    assert preview.read_bytes() == b"original"
