"""Parts usable in an original design, with conservative LDraw identity resolution."""

from collections import defaultdict
from dataclasses import replace
from functools import lru_cache

import numpy as np

from .geometry import placement


class Identities:
    """Only a single inherited-color identity placement in a trusted redirect counts."""

    def __init__(self, library, stock):
        self.library = library
        self.stock = stock
        self.canonical = lru_cache(maxsize=4096)(self._canonical)
        self.by_target = defaultdict(list)
        for part in sorted(stock):
            self.by_target[self.canonical(part)].append(part)

    def _canonical(self, part):
        name = part + ".dat"
        if not self.library.titles.get(name, "").startswith(("~Moved to ", "=")):
            return part
        try:
            lines = self.library.files[name].read_text(errors="replace").splitlines()
            geometry = [line for line in map(str.strip, lines) if line and line[0] != "0"]
            if len(geometry) != 1 or not geometry[0].startswith("1 "):
                return part
            child = placement(geometry[0])
            if (
                child.color == 16
                and not child.xyz.any()
                and np.array_equal(child.rotation, np.eye(3))
                and child.name in self.library.titles
            ):
                return child.name.removesuffix(".dat")
        except (OSError, KeyError, ValueError):
            pass
        return part

    def resolve(self, piece):
        """Never change a color or substitute a similar design."""
        original = piece.name.removesuffix(".dat")
        if piece.color not in self.stock.get(original, ()):
            for part in self.by_target.get(self.canonical(original), ()):
                if piece.color in self.stock[part]:
                    return replace(piece, name=part + ".dat")
        return piece
