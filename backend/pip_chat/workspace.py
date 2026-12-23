"""Keep session files in memory between short-lived sandboxed Python processes."""

import re
import subprocess
import sys
import tempfile
from pathlib import Path


def validate(name):
    if (
        not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_ ./-]{0,119}", name)
        or any(not s or s.startswith(".") or s.endswith(" ") for s in name.split("/"))
        or Path(name).suffix.lower() not in {".mpd", ".ldr", ".py", ".md", ".csv", ".txt", ".json"}
    ):
        raise ValueError("Use a relative Python, LDraw or text file path")
    return name


class Workspace:
    def __init__(self, references):
        self.references = references
        self.files = {}

    def read(self, name):
        validate(name)
        if name in self.references:
            return self.references[name]
        return self.files[name]

    def write(self, name, text):
        validate(name)
        if name.lower().startswith("refs/"):
            raise ValueError("References are read only")
        if len(text.encode()) > 3_000_000:
            raise ValueError("File too large")
        self.files[name] = text
        return f"{name} saved ({len(text)} characters)"

    def run(self, code):
        if sys.platform != "darwin":
            raise RuntimeError("Python workspace currently requires macOS")
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryFile() as log:
            root = Path(temp).resolve()
            for name, text in (self.files | self.references).items():
                file = root / validate(name)
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_text(text, encoding="utf-8")
            result = subprocess.run(
                [sys.executable, "-ISB", str(Path(__file__).with_name("_guest.py").resolve())],
                cwd=root,
                env={"LANG": "en_US.UTF-8"},
                timeout=12,
                input=code.encode(),
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            )
            log.seek(0)
            output = log.read(16000).decode(errors="replace")
            if result.returncode:
                raise ValueError(f"Python exited {result.returncode}: {output}")
            snapshot = {}
            size = 0
            for i, file in enumerate(root.rglob("*")):
                if i > 200:
                    raise ValueError("Too many scratch files")
                if file.is_symlink() or not file.is_file() or file.resolve() != file:
                    continue
                name = file.relative_to(root).as_posix()
                if name.lower().startswith("refs/"):
                    continue
                size += file.stat().st_size
                if size > 8_000_000:
                    raise ValueError("Workspace exceeds 8 MB")
                snapshot[validate(name)] = file.read_text(encoding="utf-8")
            self.files = snapshot
            return output or "OK"
