"""Install the official LDraw parts library for the local app and the API image."""
from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from src.utils.supplier_colors import FINISHES, definitions

ARCHIVE_URL = "https://library.ldraw.org/library/updates/complete.zip"


def library_installed(directory: Path) -> bool:
    return (directory / "LDConfig.ldr").is_file() and (directory / "parts").is_dir()


def install_supplier_parts(directory: Path) -> None:
    config = directory / "LDConfig.ldr"
    content = config.read_text(encoding="utf-8-sig")
    installed = {int(match.group(1)): line for line in content.splitlines()
                 if (match := re.search(r"^0 !COLOUR .*? CODE\s+(\d+)\b", line))}
    additions = []
    for code, *_ in FINISHES.values():
        line, = definitions([code])
        if code not in installed:
            additions.append(line)
        elif installed[code] != line:
            raise ValueError(f"Supplier color conflicts with library code {code}")
    if additions:
        with TemporaryDirectory(dir=directory) as scratch:
            updated = Path(scratch) / config.name
            updated.write_text(content.rstrip() + "\n" + "\n".join(additions) + "\n", encoding="utf-8")
            updated.replace(config)

    extras = Path(__file__).with_name("supplier_parts")
    for part in extras.rglob("*.dat"):
        target = directory / "parts" / part.relative_to(extras)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Never overwrite an official part when a future release adds it.
        if target.is_file() and (part.stem != "gds-90596" or target.read_bytes() == part.read_bytes()):
            continue
        with TemporaryDirectory(dir=target.parent) as scratch:
            staged = Path(scratch) / part.name
            shutil.copyfile(part, staged)
            staged.replace(target)


def install_library(directory: Path) -> None:
    directory = directory.expanduser().resolve()
    if library_installed(directory):
        install_supplier_parts(directory)
        print(f"LDraw parts library already installed at {directory}")
        return
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise ValueError(f"{directory} already exists but does not contain a complete LDraw library. "
                         "Use a separate LDRAW_DIR or complete the existing installation.")
    directory.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading the official LDraw parts library to {directory}…", flush=True)
    with TemporaryDirectory(prefix=".ldraw-install-", dir=directory.parent) as scratch:
        temporary = Path(scratch)
        archive = temporary / "complete.zip"
        request = Request(ARCHIVE_URL, headers={"User-Agent": "Mozilla/5.0 (compatible; BrickBuilder/1.0)"})
        with urlopen(request, timeout=60) as response, archive.open("wb") as output:
            shutil.copyfileobj(response, output)
        with ZipFile(archive) as zipped:
            for item in zipped.infolist():
                name = PurePosixPath(item.filename)
                if not name.parts or name.parts[0] != "ldraw" or ".." in name.parts or "\\" in item.filename:
                    raise ValueError("Unexpected path in the official LDraw archive")
            zipped.extractall(temporary)
        staged = temporary / "ldraw"
        if not library_installed(staged):
            raise ValueError("The downloaded LDraw archive is missing the parts library")
        try:
            if directory.is_dir() and not any(directory.iterdir()):
                directory.rmdir()
            staged.replace(directory)
        except OSError:
            if not library_installed(directory):
                raise
    install_supplier_parts(directory)
    print(f"LDraw parts library ready at {directory}")


def local_directory() -> Path:
    from dotenv import dotenv_values

    settings = dotenv_values(Path(__file__).with_name(".env"))
    for name in ("LDRAW_DIR", "LDRAWDIR"):
        value = os.environ.get(name, settings.get(name))
        if value:
            return Path(value)
    return Path.home() / "ldraw"


if __name__ == "__main__":
    try:
        install_library(Path(sys.argv[1]) if len(sys.argv) > 1 else local_directory())
    except (OSError, ValueError, BadZipFile) as error:
        sys.exit(f"Could not install the LDraw parts library: {error}")
