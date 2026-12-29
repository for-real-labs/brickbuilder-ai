import io
from zipfile import ZipFile

import pytest
import setup_ldraw


def archive_with(*extra):
    archive = io.BytesIO()
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("ldraw/LDConfig.ldr", "0 Colors")
        zipped.writestr("ldraw/parts/3001.dat", "0 Brick")
        for name in extra:
            zipped.writestr(name, "unexpected")
    archive.seek(0)
    return archive


def test_installs_the_official_archive_and_reuses_a_complete_library(monkeypatch, tmp_path):
    downloads = []

    def download(request, timeout):
        downloads.append(request.full_url)
        return archive_with()

    monkeypatch.setattr(setup_ldraw, "urlopen", download)
    directory = tmp_path / "ldraw"
    setup_ldraw.install_library(directory)
    assert (directory / "parts" / "3001.dat").read_text() == "0 Brick"
    skull = directory / "parts" / "gds-90596.dat"
    assert "43693.dat" in skull.read_text()
    skull.unlink()
    setup_ldraw.install_library(directory)
    assert skull.is_file()
    assert downloads == [setup_ldraw.ARCHIVE_URL]


def test_failed_install_does_not_publish_a_partial_library(monkeypatch, tmp_path):
    monkeypatch.setattr(setup_ldraw, "urlopen", lambda *args, **kwargs: archive_with("ldraw/../escaped"))
    directory = tmp_path / "ldraw"
    with pytest.raises(ValueError, match="Unexpected path"):
        setup_ldraw.install_library(directory)
    assert list(tmp_path.iterdir()) == []


def test_supplier_library_preserves_official_files_and_detects_color_conflicts(tmp_path):
    (tmp_path / "parts").mkdir()
    official = tmp_path / "parts/5058.dat"
    official.write_text("0 New official leaf")
    config = tmp_path / "LDConfig.ldr"
    config.write_text("0 Colors")
    for _ in range(2):
        setup_ldraw.install_supplier_parts(tmp_path)
    assert official.read_text() == "0 New official leaf"
    assert (tmp_path / "parts/s/5058s01.dat").is_file()
    assert config.read_text().count("CODE 60027 ") == 1
    config.write_text("0 !COLOUR Other CODE 60027 VALUE #000000 EDGE #333333")
    with pytest.raises(ValueError, match="conflicts"):
        setup_ldraw.install_supplier_parts(tmp_path)
