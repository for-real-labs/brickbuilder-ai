"""Keeps the Anthropic API key out of everything this package writes.

The host application passes the key to ``agent.generate``; this version never reads one from a file or from
the environment."""
from __future__ import annotations

import re

_PAT = re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")


def load_key() -> str:
    raise RuntimeError("no Anthropic API key was passed to this run")


def scrub(text: str) -> str:
    """Remove anything that looks like a key from text before it is logged."""
    return _PAT.sub("sk-ant-***", text)
