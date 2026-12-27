import json
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LIB = Path(os.getenv("LDRAW_DIR", DATA / "ldraw")).expanduser()
REF = ROOT / "reference"
CACHE = ROOT / ".cache"
# Each worker has a private directory. Never use another job's files or ledger.
RUNS = Path(os.environ.get("PIP_STUDWORK_JOB", ROOT / "output")) / "runs"


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")
    os.replace(f.name, path)


def native_library(source: Path) -> tuple[Path, bool]:
    """Docker builds both libraries from this context, even when layer timestamps differ."""
    packaged = ROOT / "native"
    name = source.with_suffix(".so").name
    if packaged.is_dir():
        # A missing or broken packaged binary must fail preflight, never invoke a compiler.
        return packaged / name, False
    CACHE.mkdir(exist_ok=True)
    local = CACHE / name
    return local, not local.exists() or local.stat().st_mtime_ns < source.stat().st_mtime_ns
