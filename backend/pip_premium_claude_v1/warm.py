"""Fills the cache that build scripts read.

On a server a build script's process may read Pip's cache but not write to it, and measuring one part from the
library takes about half a second. So the worker measures, ahead of the scripts, the parts a script can name:
the ones the engine's own tables use (once per deployment, in the background, while the model writes its first
draft) and the ones a script spells out (just before that script runs).

Only names come from a script. Every measurement is made here, from the library, by the worker.
"""

from __future__ import annotations

import ast
import multiprocessing
import os
import re
import threading
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

SEPARATORS = re.compile(r"[^0-9A-Za-z_.\-]+")
PROCESSES = max(1, min(3, (os.cpu_count() or 2) - 1))
SMALL_BATCH = 8  # not worth starting processes for
MOST_SECONDS = 20 * 60


def named_parts(source: str) -> set[str]:
    """Library files named by the string constants of a piece of Python source."""
    from .brickforge.ldraw import library

    lib = library()
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for word in SEPARATORS.split(node.value):
                if 3 <= len(word) <= 16 and word[0].isdigit() and lib.has(word):
                    names.add(lib.fname(word))
    return {name for name in names if name.endswith(".dat")}


def engine_parts() -> set[str]:
    """Every part the engine's own code names: its palette, and the tables its builders choose from."""
    from . import brickforge

    names = set()
    for module in Path(brickforge.__file__).parent.glob("*.py"):
        names |= named_parts(module.read_text(encoding="utf-8"))
    return names


def measure(name: str):
    """Measure one part and store its shape. Returns what belongs in the shared measurements file."""
    from .brickforge import catalog, shapes
    from .brickforge.ldraw import library

    lib = library()
    try:
        info = catalog.part_info(lib.part_id(name))
        shapes.shape(info["file"])
        shapes.shape(name)
        return info["file"], info
    except Exception:  # a file that is not a placeable part: nothing to store
        return None


def _known(name: str) -> bool:
    from .brickforge import catalog, shapes
    from .brickforge.ldraw import library

    try:
        current = library().canonical(name)
    except Exception:
        return True
    return catalog.has_info(current) and shapes.is_cached(current) and shapes.is_cached(name)


def fill(names, processes: int = 1) -> int:
    """Measure the named parts that are not in the cache yet. Returns how many were measured."""
    from .brickforge import catalog

    todo = sorted(name for name in names if not _known(name))
    if not todo:
        return 0
    if processes > 1 and len(todo) > SMALL_BATCH:
        # Started fresh rather than copied from this process, which by now runs a browser and its threads.
        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=processes, mp_context=context) as pool:
            measured = list(pool.map(measure, todo, chunksize=4))
    else:
        measured = [measure(name) for name in todo]
    for item in measured:
        if item:
            catalog.add_info(*item)
    catalog.save_info()
    return len(todo)


class Warmup:
    """The once-per-deployment fill, run beside the model's first calls."""

    def __init__(self):
        self._finished = threading.Event()
        self._finished.set()

    def start(self) -> None:
        self._finished.clear()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            fill(engine_parts(), PROCESSES)
        except Exception:  # a cold cache makes builds slower, never wrong
            pass
        finally:
            self._finished.set()

    def wait(self) -> None:
        self._finished.wait(MOST_SECONDS)
