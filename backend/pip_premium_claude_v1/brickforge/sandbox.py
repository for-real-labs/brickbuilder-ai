"""Runs construction scripts in an isolated child process: syntax allow-list, no network, no access to the
user's files, write access only to the run directory and the geometry cache.

A construction script is code the model wrote, so it is treated as untrusted. The allow-list below is the first
barrier. The second depends on the platform: on macOS the child runs under sandbox-exec; on a server the host
application sets ``guest`` so that the child runs in a directory of its own under a separate operating-system
account, and the child lowers its own limits and gives up network access and program execution before it
reads the script (``runner.confine``)."""
from __future__ import annotations

import ast
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field

import numpy as np

from . import ROOT, CACHE_DIR, PLACES
from .model import Model, Placement

BANNED_NAMES = {"exec", "eval", "compile", "open", "input", "globals", "locals", "vars", "getattr", "setattr",
                "delattr", "__import__", "breakpoint", "exit", "quit", "help", "memoryview", "object", "type",
                "super", "classmethod", "staticmethod", "property"}
# Handles that lead from an ordinary object to interpreter frames, code objects and module globals.
BANNED_ATTR_PREFIXES = ("_", "gi_", "cr_", "ag_", "f_", "tb_", "co_")
BANNED_ATTRS = {"mro", "func_globals", "func_code"}
PY_HOME = os.path.dirname(os.path.dirname(os.path.realpath(sys.executable)))
RESULT_LIMIT = 64 * 1024 * 1024
MAX_RESULT_PARTS = 6000                       # the same ceiling the build functions enforce (api.MAX_PARTS)
PART_NAME = re.compile(r"^[A-Za-z0-9_\-./]{1,80}$")
GROUP_UNSAFE = re.compile(r"[^\w .:+\-]")      # a group name ends up in a comment line of the model file


@dataclass(frozen=True)
class Guest:
    """How a host application isolates the child on a server.

    ``enter(directory)`` is called once the child's own directory exists; it hands that directory to the script
    account and returns the keyword arguments that make ``subprocess.run`` switch to it (``user``, ``group``,
    ``extra_groups``), or nothing where scripts share the caller's account. ``limits`` is passed to the child,
    which applies it to itself: ``{"rlimits": {"CPU": 125, ...}, "deny": ["socket", "execve", ...]}``.
    """

    enter: object = None
    limits: dict = field(default_factory=dict)


guest: Guest | None = None      # set by the host application; None keeps the local (macOS) behaviour


def check_source(code: str) -> str | None:
    """Static allow-list check. Returns an error message or None."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        line = (code.split("\n")[e.lineno - 1].strip() if e.lineno and e.lineno <= len(code.split("\n")) else "")
        return f"SyntaxError at line {e.lineno}: {e.msg}: {line[:120]}"
    for node in ast.walk(tree):
        ln = getattr(node, "lineno", 0)
        if isinstance(node, ast.Attribute) and (node.attr.startswith(BANNED_ATTR_PREFIXES)
                                                or node.attr in BANNED_ATTRS):
            return f"line {ln}: access to '{node.attr}' is not allowed in a construction script"
        if isinstance(node, ast.Name) and (node.id in BANNED_NAMES or node.id.startswith("__")):
            return f"line {ln}: '{node.id}' is not allowed in a construction script"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for m in mods:
                if m.split(".")[0] not in ("math", "random", "itertools", "functools", "collections"):
                    return (f"line {ln}: import of '{m}' is not allowed (only math, random, itertools, functools, "
                            f"collections); the build functions are already defined")
        if isinstance(node, (ast.Global, ast.Nonlocal, ast.AsyncFunctionDef, ast.Await, ast.ClassDef)) and \
                not isinstance(node, (ast.Global, ast.Nonlocal)):
            return f"line {ln}: {type(node).__name__} is not allowed in a construction script"
    return None


def _profile(run_dir: str) -> str:
    home = os.path.expanduser("~")
    # the interpreter, its packages (a virtual environment may sit outside ROOT) and the engine's own places
    allow_read = [ROOT, PY_HOME, sys.prefix, sys.base_prefix, run_dir] + [os.environ[k] for k in PLACES
                                                                         if os.environ.get(k)]
    return "\n".join([
        "(version 1)",
        "(allow default)",
        "(deny network*)",
        f'(deny file-read* (subpath "{home}"))',
        "(allow file-read* " + " ".join(f'(subpath "{p}")' for p in allow_read) + ")",
        f'(allow file-read-metadata (subpath "{home}"))',
        '(deny file-write* (subpath "/"))',
        "(allow file-write* " + " ".join(f'(subpath "{p}")' for p in (run_dir, CACHE_DIR)) +
        ' (literal "/dev/null") (literal "/dev/stdout") (literal "/dev/stderr"))',
    ])


def _failed(message: str):
    return None, {"error": {"line": 0, "where": "", "message": message}, "printed": [], "notes": []}


def _read_result(path: str) -> dict | None:
    """The child's answer, read without following a link the child may have put in its place."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > RESULT_LIMIT:
            return None
        try:
            data = json.loads(f.read())
        except ValueError:
            return None
    return data if isinstance(data, dict) else None


def _execute(code: str, work: str, timeout: float):
    """Run the script in ``work``. Returns (result dict or None, failure message or None)."""
    script = os.path.join(work, "build.py")
    result = os.path.join(work, "build_result.json")
    with open(script, "w", encoding="utf-8") as f:
        f.write(code)
    if os.path.lexists(result):
        os.remove(result)
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": ROOT, "PYTHONDONTWRITEBYTECODE": "1", "HOME": work,
           "TMPDIR": work, "LANG": "en_US.UTF-8"}
    env.update({k: os.environ[k] for k in PLACES if os.environ.get(k)})
    cmd = [sys.executable, "-m", "brickforge.runner", script, result]
    switch = {}
    if guest is not None:
        # -P keeps the child's own directory out of its import path; the file names are relative because the
        # directory above ``work`` is closed to the script account.
        cmd = [sys.executable, "-P", "-m", "brickforge.runner", "build.py", "build_result.json"]
        switch = (guest.enter(work) if guest.enter else None) or {}
        # the child refuses to read the script unless it really runs under the account it was switched to
        limits = {**guest.limits, "uid": switch.get("user")}
        env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", BRICKFORGE_LIMITS=json.dumps(limits))
    elif sys.platform == "darwin" and os.path.exists("/usr/bin/sandbox-exec"):
        cmd = ["/usr/bin/sandbox-exec", "-p", _profile(work)] + cmd
    try:
        proc = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=timeout, **switch)
    except subprocess.TimeoutExpired:
        return None, f"the script ran longer than {timeout:.0f} s (an endless loop?)"
    data = _read_result(result)
    if data is None:
        tail = (proc.stderr or proc.stdout or "")[-600:]
        return None, "the script crashed before finishing: " + tail
    if switch.get("user") is not None and data.get("uid") != switch["user"]:
        return None, "the build process did not run under its own account; its result was discarded"
    return data, None


def run_script(code: str, run_dir: str | None = None, timeout: float = 90.0, name: str = "model"):
    """Execute a construction script. Returns (model or None, info dict).
    info: {'error': {...} | None, 'printed': [...], 'notes': [...]}"""
    msg = check_source(code)
    if msg:
        return _failed(msg)
    run_dir = os.path.realpath(run_dir or tempfile.mkdtemp(prefix="bf_run_"))
    os.makedirs(run_dir, exist_ok=True)
    if guest is None:
        data, failure = _execute(code, run_dir, timeout)
    else:
        # The child works in a directory of its own, inside one that only the host can enter: nothing the host
        # writes later (model files, pictures) sits where the script account can write, and two builds running
        # under the same account cannot reach each other's files.
        with tempfile.TemporaryDirectory(prefix="bf_guest_") as private:
            work = os.path.join(os.path.realpath(private), "work")
            os.mkdir(work, 0o700)
            data, failure = _execute(code, work, timeout)
        with open(os.path.join(run_dir, "build.py"), "w", encoding="utf-8") as f:
            f.write(code)
        if data is not None:
            with open(os.path.join(run_dir, "build_result.json"), "w") as f:
                json.dump(data, f)
    if data is None:
        return _failed(failure)
    try:
        return _model(data, name)
    except (KeyError, TypeError, ValueError) as e:
        return _failed(f"the build process returned a result that could not be used ({type(e).__name__})")


def _model(data: dict, name: str):
    """The child's answer as a model. The answer comes from a process that ran untrusted code, so every field
    is checked before the host uses it."""
    parts = data["parts"]
    if not isinstance(parts, list) or len(parts) > MAX_RESULT_PARTS:
        raise ValueError("too many parts")
    model = Model(name=name)
    for p in parts:
        part, group = p["part"], p.get("group") or ""
        if not isinstance(part, str) or not PART_NAME.match(part) or ".." in part:
            raise ValueError("part name")
        M = np.eye(4)
        M[:3, :] = np.array(p["M"], dtype=float).reshape(3, 4)
        if not np.isfinite(M).all():
            raise ValueError("transform")
        model.placements.append(Placement(part=part, color=int(p["color"]), M=M,
                                          group=GROUP_UNSAFE.sub("", str(group))[:80], line=int(p.get("line") or 0)))
    movable = (data.get("meta") or {}).get("movable")
    if movable:
        model.meta["movable"] = movable
    error = data.get("error")
    return model, {"error": error if isinstance(error, dict) else None,
                   "printed": [str(s)[:2000] for s in (data.get("printed") or [])][:200],
                   "notes": [str(s)[:2000] for s in (data.get("notes") or [])][:20]}


def keep_measurements():
    """On a server the child only reads the cache, so the host stores what it measured while checking a draft
    and the next child starts warm."""
    if guest is None:
        return
    try:
        from . import catalog
        catalog.save_info()
    except OSError:
        pass
