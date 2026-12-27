"""Runs one construction script inside the sandboxed child process and writes the placed parts as JSON."""
from __future__ import annotations

import json
import os
import sys
import traceback

SAFE_BUILTINS = ["abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "frozenset", "int",
                 "isinstance", "len", "list", "map", "max", "min", "pow", "range", "repr", "reversed", "round", "set",
                 "sorted", "str", "sum", "tuple", "zip", "True", "False", "None", "ValueError", "TypeError",
                 "Exception", "KeyError", "IndexError", "ZeroDivisionError", "StopIteration"]
ALLOWED_IMPORTS = {"math", "random", "itertools", "functools", "collections"}


def execute(code: str, name: str = "model"):
    """Returns (builder, printed lines, error or None)."""
    import builtins
    from .api import Builder, BuildError, namespace, SCRIPT_NAME

    b = Builder(name)
    out: list[str] = []
    ns = namespace(b, out)

    def _imp(modname, globals=None, locals=None, fromlist=(), level=0):
        if modname.split(".")[0] not in ALLOWED_IMPORTS:
            raise BuildError(f"import of '{modname}' is not allowed in a construction script "
                             f"(allowed: {sorted(ALLOWED_IMPORTS)}); the build functions are already defined")
        return __import__(modname, globals, locals, fromlist, level)

    safe = {k: getattr(builtins, k) for k in SAFE_BUILTINS if hasattr(builtins, k)}
    safe["__import__"] = _imp
    safe["print"] = ns["print"]
    ns["__builtins__"] = safe
    ns["__name__"] = "__build__"
    err = None
    try:
        exec(compile(code, SCRIPT_NAME, "exec"), ns)
    except BaseException as e:  # noqa - report everything back to the author
        tb = traceback.extract_tb(e.__traceback__)
        lines = [f for f in tb if f.filename == SCRIPT_NAME]
        src = code.split("\n")
        if isinstance(e, SyntaxError) and e.filename == SCRIPT_NAME:
            ln = e.lineno or 0
            where = f"line {ln}: {src[ln - 1].strip() if 0 < ln <= len(src) else ''}"
            msg = f"SyntaxError: {e.msg}"
        else:
            ln = lines[-1].lineno if lines else 0
            where = f"line {ln}: {src[ln - 1].strip() if 0 < ln <= len(src) else ''}" if ln else "unknown line"
            kind = "" if isinstance(e, BuildError) else type(e).__name__ + ": "
            msg = kind + str(e)
        err = {"line": ln, "where": where[:200], "message": msg[:1200]}
    _real_finishes(b)
    if err is None:
        _swing_lids(b)
    return b, out, err


def _swing_lids(b):
    """Simulates each lid opening and tells the author how far it really swings and what stops it."""
    from . import export, validate
    try:
        moved = export.swing(b.model)
    except Exception as e:  # noqa - never let the simulation break a build
        b.notes.append(f"lid swing was not simulated ({type(e).__name__}: {str(e)[:120]})")
        return
    for m in moved:
        hit = m.get("blocked")
        if hit is None:
            continue
        if m["angle"] >= 45:
            continue                                        # open enough to show and to reach inside
        what = validate.describe(b.model, hit["other"])
        mine = validate.describe(b.model, hit["lid_part"])
        if True:
            b.notes.append(f"lid '{m['name']}' opens only {m['angle']} degrees: at {hit['angle']} its part {mine} "
                           f"meets {what}. Keep the space the lid swings through clear - nothing standing proud "
                           f"of the wall within the lid's height below its lower edge, and nothing within 1 stud "
                           f"behind it.")


def _real_finishes(b):
    """Parts asked for in a metal finish they are not produced in are built in the nearest finish that exists."""
    try:
        from . import catalog
        from .ldraw import library, colour_name
        lib = library()
        changed = {}
        for p in b.model.placements:
            pid = lib.part_id(p.part)
            new = catalog.real_finish(pid, int(p.color))
            if new != int(p.color):
                changed.setdefault((colour_name(int(p.color)), colour_name(new)), []).append(pid)
                p.color = new
        for (was, now), pids in sorted(changed.items()):
            ids = sorted(set(pids))
            b.notes.append(f"{len(pids)} parts are not produced in {was.replace('_', ' ').lower()} and were built in "
                           f"{now.replace('_', ' ').lower()} instead ({', '.join(ids[:6])}"
                           f"{', ...' if len(ids) > 6 else ''}). Tiles, curved slopes and round 1 x 1 parts exist in "
                           f"metallic silver; plates and bricks do not.")
    except Exception:
        pass


def dump(b, out, err) -> dict:
    parts = []
    for p in b.model.placements:
        parts.append({"part": p.part, "color": int(p.color), "M": [round(float(v), 5) for v in p.M[:3, :].reshape(-1)],
                      "group": p.group, "line": int(p.line)})
    return {"parts": parts, "printed": out, "error": err, "notes": b.notes[:20],
            "meta": {"movable": list(b.model.meta.get("movable") or [])},
            "uid": os.getuid() if hasattr(os, "getuid") else None}


DENY_ERRNO = 0x00050000      # SCMP_ACT_ERRNO; the errno goes in the low 16 bits
ALLOW = 0x7FFF0000           # SCMP_ACT_ALLOW


def confine():
    """Applies the limits the host asked for to this process, before any script text is read.

    ``BRICKFORGE_LIMITS`` is JSON: ``rlimits`` maps resource names (CPU, AS, FSIZE, NPROC, NOFILE, CORE) to a
    value, and ``deny`` lists system calls this process gives up for good (sockets, running other programs).
    A limit that was asked for and cannot be applied stops the run: the script is never executed."""
    spec = os.environ.pop("BRICKFORGE_LIMITS", "")
    if not spec:
        return
    limits = json.loads(spec)
    expected = limits.get("uid")
    if expected is not None and os.getuid() != int(expected):
        raise RuntimeError("the build process is not running under its own account")
    if sys.platform.startswith("linux"):
        import ctypes
        # not dumpable: other processes of the same account cannot open this one through /proc or trace it
        if ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0):
            raise RuntimeError("could not close this process to others")
    import resource
    for name, value in (limits.get("rlimits") or {}).items():
        resource.setrlimit(getattr(resource, "RLIMIT_" + name), (int(value), int(value)))
    deny = limits.get("deny") or []
    if not deny:
        return
    import ctypes
    import errno
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_init.argtypes = [ctypes.c_uint32]
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    policy = lib.seccomp_init(ALLOW)
    if not policy:
        raise RuntimeError("seccomp could not be initialised")
    blocked = 0
    for name in deny:
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number < 0:
            continue                    # this machine's architecture has no such call (fork on arm64)
        if lib.seccomp_rule_add(policy, DENY_ERRNO | errno.EPERM, number, 0):
            raise RuntimeError(f"could not block the system call {name}")
        blocked += 1
    if not blocked or lib.seccomp_load(policy):
        raise RuntimeError("the system call filter could not be loaded")


def main():
    script, result = sys.argv[1], sys.argv[2]
    confine()
    code = open(script, encoding="utf-8").read()
    b, out, err = execute(code)
    try:
        from . import catalog
        catalog.save_info()
    except Exception:
        pass
    json.dump(dump(b, out, err), open(result, "w"))


if __name__ == "__main__":
    main()
