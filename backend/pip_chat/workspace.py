"""Keep session files in memory between short-lived sandboxed Python processes."""

import os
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
        if (name not in self.files and len(self.files) >= 150) or (
            sum(len(v.encode()) for k, v in self.files.items() if k != name) + len(text.encode()) > 8_000_000
        ):
            raise ValueError("Workspace full")
        self.files[name] = text
        return f"{name} saved ({len(text)} characters)"

    def run(self, code):
        account = None
        if sys.platform == "linux":
            from pip_agent.sandbox_account import script_account

            account = script_account()
            if not account.separate:
                raise RuntimeError("Python workspace requires a separate Linux sandbox account")
        elif sys.platform != "darwin":
            raise RuntimeError("Python workspace requires Linux or macOS")
        # The outer directory stays private to the host even when two jobs use the same guest uid.
        with (
            tempfile.TemporaryDirectory(dir="/dev/shm" if account else None) as temp,
            tempfile.TemporaryFile() as log,
        ):
            root = Path(temp).resolve() / "work"
            root.mkdir(mode=0o700)
            args = [sys.executable, "-ISB", str(Path(__file__).with_name("_guest.py").resolve())]
            if account:
                os.chown(root, account.uid, account.gid)
                args.extend([str(account.uid), str(account.gid)])
            for name, text in (self.files | self.references).items():
                file = root / validate(name)
                file.parent.mkdir(exist_ok=True, parents=True)
                file.write_text(text, encoding="utf-8")
                if account:
                    if name.startswith("refs/"):
                        file.chmod(0o444)
                    else:
                        os.chown(file, account.uid, account.gid)
                    for parent in file.parents:
                        if parent == root:
                            break
                        if name.startswith("refs/"):
                            parent.chmod(0o755)
                        else:
                            os.chown(parent, account.uid, account.gid)
            result = subprocess.run(
                args,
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
