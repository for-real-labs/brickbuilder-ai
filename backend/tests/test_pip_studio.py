"""The studio renderer runs a fixed scene on mesh data from the published file."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
from PIL import Image

from pip_agent import studio


def test_studio_shares_geometry_and_uses_published_transforms(tmp_path):
    (tmp_path / "report.json").write_text('{"bounds":[0,0,0,40,24,20]}')
    (tmp_path / "model.ldr").write_text(
        "1 4 0 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n1 4 20 0 0 1 0 0 0 1 0 0 0 1 3005.dat\n")
    library = Mock()
    library.colors.return_value = {4: SimpleNamespace(hex="#ff0000")}
    library.colored_surface.return_value = (np.array([[[0, 0, 0], [20, 0, 0], [0, 0, 20]]]), None)
    data = studio.geometry(tmp_path, library)
    library.colored_surface.assert_called_once_with("3005")
    assert data["rgb"][4] == [1, 0, 0]
    assert [row[2][0] for row in data["parts"]] == [0, 20]


def test_studio_isolated_process_and_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "LDrawLibrary", Mock())
    monkeypatch.setattr(studio, "geometry", lambda *args: {"parts": []})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private")
    preview = tmp_path / "preview.png"
    preview.write_bytes(b"original")

    def render(command, cwd, env, **kwargs):
        assert "ANTHROPIC_API_KEY" not in env
        assert "--disable-autoexec" in command
        assert Path(command[command.index("--python") + 1]).name == "_studio_scene.py"
        assert json.loads((cwd / "geometry.json").read_text()) == {"parts": []}
        Image.new("RGB", (4, 4)).save(cwd / "Studio.png")

    monkeypatch.setattr(studio.subprocess, "run", render)
    assert studio.studio_preview(tmp_path).name == "studio.png"
    monkeypatch.setattr(studio.subprocess, "run", Mock(side_effect=OSError))
    assert studio.studio_preview(tmp_path) is None
    assert preview.read_bytes() == b"original"
