"""Select the shared unprivileged account for both Pip script runtimes."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

SANDBOX_USER_ENV = "PIP_SANDBOX_USER"
FALLBACK_ACCOUNT = "nobody"


class SandboxError(RuntimeError):
    """Build scripts cannot be run safely in this environment, so none are run."""


@dataclass(frozen=True)
class Account:
    """The operating-system account build scripts run under."""

    name: str
    uid: int | None
    gid: int | None
    separate: bool  # False when scripts share the caller's account (a developer's machine)


def script_account(environ: Mapping[str, str] | None = None) -> Account:
    """Decide which account runs build scripts, or refuse.

    - ``PIP_SANDBOX_USER`` names the account to use. Only root can switch to it, so a caller
      that is neither root nor that account is refused.
    - Root never runs a script itself: without the setting it switches to ``nobody``.
    - Any other caller without the setting runs scripts as itself. That suits a developer's
      machine; a shared service must set the variable.
    """
    environ = os.environ if environ is None else environ
    wanted = (environ.get(SANDBOX_USER_ENV, environ.get("FABLE_SANDBOX_USER", ""))).strip()
    if not hasattr(os, "geteuid"):  # no POSIX accounts to switch between
        if wanted:
            raise SandboxError(f"{SANDBOX_USER_ENV} is set, but this system cannot switch accounts")
        return Account("caller", None, None, False)
    import pwd

    caller = os.geteuid()
    if not wanted and caller != 0:
        return Account("caller", caller, os.getegid(), False)
    name = wanted or FALLBACK_ACCOUNT
    try:
        entry = pwd.getpwnam(name)
    except KeyError:
        raise SandboxError(f"The build-script account {name!r} does not exist") from None
    if entry.pw_uid == 0:
        raise SandboxError("Build scripts must not run as root")
    if entry.pw_uid == caller:
        return Account(name, caller, os.getegid(), False)
    if caller != 0:
        raise SandboxError(f"Only root can run build scripts as {name!r}, and this process is not root")
    return Account(name, entry.pw_uid, entry.pw_gid, True)
