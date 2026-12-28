import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from pip_agent.sandbox_account import script_account


def interpret(source, *, methods=None):
    if len(source) > 160000:
        raise ValueError("Program too long")
    account = script_account()
    switch = {}
    if account.separate:
        switch = dict(user=account.uid, group=account.gid, extra_groups=[])
    with tempfile.TemporaryDirectory(prefix="studwork-") as work:
        if account.separate:
            os.chown(work, account.uid, account.gid)
        try:
            res = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).with_name("worker.py").resolve())],
                input=source,
                text=True,
                capture_output=True,
                cwd=work,
                env={"LANG": "C.UTF-8"},
                timeout=6,
                **switch,
            )
            data = json.loads(res.stdout) if not res.returncode else {}
        except (subprocess.TimeoutExpired, ValueError):
            data = {}
    if "error" in data:
        raise ValueError(data["error"])
    if not data.get("commands"):
        raise ValueError("No construction commands or sandbox limit reached")
    if methods is not None:
        methods.extend(data.get("methods", []))
        if any(c[0] == "lattice" for c in data["commands"]):
            methods.append("diamond-lattice")
        if any(c[0] == "face" and c[6:7] == ["framedEye"] for c in data["commands"]):
            methods.append("flush-eye")
    return data["commands"]
