"""Bootstrap for local macOS sessions. Run via python -ISB, with input on stdin."""

import ctypes
import json
import os
import resource
import sys


def confine():
    if sys.platform != "darwin":
        raise RuntimeError("Local Python execution requires macOS")
    for limit, value in (
        (resource.RLIMIT_CPU, 8),
        (resource.RLIMIT_FSIZE, 3_000_000),
        (resource.RLIMIT_NOFILE, 48),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(limit, (value, value))
    path = json.dumps(os.getcwd())
    stdlib = json.dumps(f"{sys.base_prefix}/lib")
    profile = f"""(version 1)
    (deny default)
    (allow file-read* (subpath {stdlib}) (subpath "/usr/lib")
                      (subpath "/System/Library") (subpath {path}))
    (allow file-write* (subpath {path}))"""
    error = ctypes.c_char_p()
    lib = ctypes.CDLL("/usr/lib/libsandbox.dylib")
    if lib.sandbox_init(profile.encode(), 0, ctypes.byref(error)):
        raise RuntimeError(error.value)
    sys.path.insert(0, os.getcwd())


if __name__ == "__main__":
    confine()
    # The host launches this file in isolated mode. Only execute input after sandbox_init succeeded.
    exec(compile(sys.stdin.read(), "<workspace>", "exec"), {"__name__": "__main__"})  # noqa: S102
