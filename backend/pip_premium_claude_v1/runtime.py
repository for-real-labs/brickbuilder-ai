"""Where the engine's files live on this machine and how its build scripts are isolated.

The engine (the ``brickforge`` package beside this file) reads its locations from the environment when it is
first imported, so ``engine()`` has to be the way it is first reached. Only the worker process calls it.
"""

from __future__ import annotations

import gzip
import hashlib
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from pip_agent.ldraw import default_library_dir
from pip_agent.sandbox_account import script_account
from pip_agent.shape import default_cache_dir

from . import warm

HOME = Path(__file__).resolve().parent
DATA = HOME / "data"
SHADOW_ARCHIVE = DATA / "ldcad-shadow.zip"
PARTS_INDEX = DATA / "rebrickable_index.json.gz"
SCRIPT_SECONDS = 300  # a build script takes a few seconds; the rest is room for a slow or busy host
MEBIBYTE = 1024 * 1024
# What a build script's process gives up, for good, before it reads the script: the network, running other
# programs, starting processes or threads, and any hold on other processes or on the kernel.
DENIED_CALLS = (
    "socket", "socketpair", "connect", "bind", "listen", "accept", "accept4", "sendto", "sendmsg", "sendmmsg",
    "execve", "execveat", "fork", "vfork", "clone", "clone3",
    "ptrace", "process_vm_readv", "process_vm_writev", "kill", "tkill", "tgkill", "pidfd_open",
    "pidfd_send_signal", "pidfd_getfd",
    "mount", "umount2", "unshare", "setns", "chroot", "pivot_root", "open_by_handle_at", "name_to_handle_at",
    "bpf", "perf_event_open", "userfaultfd", "io_uring_setup", "keyctl", "add_key", "request_key",
    "init_module", "finit_module", "delete_module", "kexec_load", "kexec_file_load", "reboot", "swapon",
    "swapoff", "sethostname", "setdomainname", "memfd_create", "memfd_secret",
)

_engine = None
_warmup = warm.Warmup()


def start_warm_up() -> None:
    """Begin measuring the engine's own parts, where build scripts cannot fill the cache themselves."""
    if _engine is not None and _engine.sandbox.guest is not None:
        _warmup.start()


def engine():
    """The engine package, with its files in place and its build scripts isolated."""
    global _engine
    if _engine is None:
        _engine = _load()
    return _engine


def _load():
    if f"{__package__}.brickforge" in sys.modules:
        raise RuntimeError("The engine was imported before its files were placed")
    # Resolved, because the script account cannot follow a link that starts in the API's home directory.
    library = default_library_dir().resolve()
    if not (library / "parts").is_dir():
        raise RuntimeError(f"No LDraw library found at {library} (set LDRAW_DIR)")
    cache = _cache(library)
    places = {
        "BRICKFORGE_ROOT": HOME, "BRICKFORGE_DATA": cache, "BRICKFORGE_LDRAW": library,
        "BRICKFORGE_SHADOW": _shadow(cache), "BRICKFORGE_CACHE": cache, "BRICKFORGE_RUNS": cache / "runs",
    }
    _parts_index(cache)
    for palette in DATA.glob("palette_*.txt"):
        _place(cache / palette.name, lambda target, source=palette: shutil.copyfile(source, target))
    os.environ.update({name: str(place) for name, place in places.items()})
    os.environ["BRICKFORGE_LEDGER"] = "off"  # the web service keeps the accounts
    from . import brickforge
    from .brickforge import sandbox

    sandbox.guest = _guest(sandbox.Guest)
    return brickforge


def _cache(library: Path) -> Path:
    """This version's own corner of Pip's cache. The API writes it; the script account only reads it."""
    tag = hashlib.sha256(str(library).encode())
    for packaged in (SHADOW_ARCHIVE, PARTS_INDEX, *sorted(DATA.glob("palette_*.txt"))):
        tag.update(packaged.read_bytes())
    folder = default_cache_dir() / f"claude-v1-{tag.hexdigest()[:12]}"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o755)
    return folder.resolve()


def _place(target: Path, write) -> Path:
    """Create ``target`` in one step, so a reader never sees a half-written file or folder."""
    if target.exists():
        return target
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".staging-") as scratch:
        staged = Path(scratch) / target.name
        write(staged)
        staged.chmod(0o755 if staged.is_dir() else 0o644)
        try:
            staged.replace(target)
        except OSError:
            if not target.exists():  # another worker placed it first
                raise
    return target


def _shadow(cache: Path) -> Path:
    """The connection-point library, unpacked from the archive shipped with this version."""
    digest = hashlib.sha256(SHADOW_ARCHIVE.read_bytes()).hexdigest()[:12]

    def unpack(folder: Path):
        with zipfile.ZipFile(SHADOW_ARCHIVE) as archive:
            for item in archive.infolist():
                name = PurePosixPath(item.filename)
                if name.is_absolute() or ".." in name.parts or "\\" in item.filename:
                    raise ValueError("Unexpected path in the connection-point archive")
            archive.extractall(folder)

    return _place(cache / f"shadow-{digest}", unpack)


def _parts_index(cache: Path) -> Path:
    def unpack(target: Path):
        with gzip.open(PARTS_INDEX, "rb") as source, target.open("wb") as output:
            shutil.copyfileobj(source, output)

    return _place(cache / "rebrickable_index.json", unpack)


def _guest(guest_type):
    """How build scripts are isolated here: under the shared script account, with limits they cannot lift."""
    account = script_account()
    linux = sys.platform.startswith("linux")
    if sys.platform == "darwin" and not account.separate:
        return None  # a developer's Mac: the engine's own sandbox-exec profile applies

    def enter(work: str) -> dict:
        # The script's process only reads the cache, so what a script can name is measured before it runs.
        _warmup.wait()
        try:
            warm.fill(warm.named_parts(Path(work, "build.py").read_text(encoding="utf-8")))
        except OSError:
            pass
        if not account.separate:
            return {}
        os.chown(work, account.uid, account.gid)
        return {"user": account.uid, "group": account.gid, "extra_groups": []}

    limits = {"CPU": SCRIPT_SECONDS + 10, "FSIZE": 64 * MEBIBYTE, "NOFILE": 1024, "NPROC": 64, "CORE": 0}
    if linux:
        limits["AS"] = 4096 * MEBIBYTE
    return guest_type(enter=enter, limits={"rlimits": limits, "deny": list(DENIED_CALLS) if linux else []})
