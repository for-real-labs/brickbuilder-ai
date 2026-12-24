"""Bootstrap for isolated design scripts. Run via python -ISB, with input on stdin."""

import ctypes
import json
import os
import resource
import sys


def linux():
    """Only this trusted bootstrap runs as root. Load libraries before sealing the filesystem."""
    import errno
    import importlib

    modules = (
        "array base64 bisect cmath collections.abc colorsys copy csv dataclasses datetime decimal "
        "difflib enum fractions functools glob gzip hashlib heapq io itertools json math operator "
        "pathlib pprint random re shutil socket statistics string struct subprocess textwrap time "
        "traceback typing uuid zipfile"
    )
    for module in modules.split():
        importlib.import_module(module)

    uid, gid = map(int, sys.argv[1:])
    if uid <= 0 or gid <= 0:
        raise RuntimeError("Expected an unprivileged workspace account")
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    lib.seccomp_load.argtypes = [ctypes.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
    # Default EPERM. No sockets, new processes, exec, signals to other jobs, or kernel control.
    policy = lib.seccomp_init(0x00050000 | errno.EPERM)
    if not policy:
        raise RuntimeError("Failed to initialize seccomp")
    allowed = (
        "read write readv writev close lseek fstat newfstatat statx getdents64 readlinkat "
        "openat mkdirat unlinkat renameat renameat2 faccessat ftruncate pread64 pwrite64 "
        "getcwd chdir fcntl ioctl brk mmap munmap mremap madvise mprotect "
        "rt_sigaction rt_sigprocmask rt_sigreturn futex sched_yield clock_gettime "
        "gettimeofday getrandom getpid gettid getuid geteuid getgid getegid exit exit_group"
    )
    if os.uname().machine == "x86_64":
        allowed += " open stat lstat readlink mkdir unlink rename rmdir access"
    for name in allowed.split():
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number < 0 or lib.seccomp_rule_add(policy, 0x7FFF0000, number, 0):
            raise RuntimeError(f"Failed to allow {name}")
    resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
    os.chroot(".")
    os.chdir("/")
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)
    if os.getresuid() != (uid,) * 3 or os.getresgid() != (gid,) * 3 or lib.seccomp_load(policy):
        raise RuntimeError("Failed to isolate the workspace")
    sys.path[:] = ["/"]


def confine():
    for limit, value in (
        (resource.RLIMIT_CPU, 8),
        (resource.RLIMIT_FSIZE, 3_000_000),
        (resource.RLIMIT_NOFILE, 48),
        (resource.RLIMIT_CORE, 0),
    ):
        resource.setrlimit(limit, (value, value))
    if sys.platform == "linux":
        return linux()
    if sys.platform != "darwin":
        raise RuntimeError("Unsupported workspace platform")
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
    # The host launches this file in isolated mode. Only execute input after confinement succeeds.
    exec(compile(sys.stdin.read(), "<workspace>", "exec"), {"__name__": "__main__"})  # noqa: S102
