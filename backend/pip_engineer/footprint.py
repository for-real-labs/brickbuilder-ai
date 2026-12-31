"""Search individual LDraw parts by measured footprint and exposed top studs."""

import re
from functools import lru_cache

import numpy as np

from pip_premium_chatgpt.engine.ldraw import geometry
from pip_premium_chatgpt.engine.paths import LIB


@lru_cache(maxsize=1)
def index():
    # Read only part headers. Defer mesh loading until the dimensions match.
    by_size = {}
    for path in sorted((LIB / "parts").glob("*.dat")):
        if not re.fullmatch(r"\d+[a-z]?", path.stem):
            continue
        with path.open(errors="replace") as stream:
            name = stream.readline()[2:].strip()
        if name.startswith(("~", "=", "_", "Minifig", "Duplo")):
            continue
        m = re.search(r"\b(\d{1,2})\s*x\s*(\d{1,2})\b", name)
        if m:
            by_size.setdefault(tuple(sorted(map(int, m.groups()))), []).append(
                (path.stem, name)
            )
    return by_size


def grid(mesh):
    # Do not confuse bars or side studs with the visible planar grid.
    top = mesh.studs
    if not len(top):
        return
    top = top[(top[:, 4] < -0.999) & (abs(top[:, 1] - mesh.low[1]) < 4.1)]
    if not len(top):
        return
    x, z = [np.unique(np.round(top[:, i], 2)) for i in (0, 2)]
    if (
        len(x) * len(z) == len(top)
        and np.allclose(np.diff(x), 20)
        and np.allclose(np.diff(z), 20)
    ):
        return len(x), len(z)


@lru_cache(maxsize=32)
def matches(w, d, cols, rows):
    if not (1 <= cols <= w <= 24 and 1 <= rows <= d <= 24 and w * d >= 12):
        return ()
    result = []
    for pid, name in index().get(tuple(sorted((w, d))), ())[:100]:
        try:
            mesh = geometry(pid)
        except (ValueError, FileNotFoundError):
            continue
        width, _height, depth = mesh.high - mesh.low
        shape = grid(mesh)
        if not shape:
            continue
        for yaw in (0, 90):
            if (
                abs(width - 20 * w) < 1
                and abs(depth - 20 * d) < 1
                and shape == (cols, rows)
            ):
                result.append((pid, name, yaw))
                break
            width, depth = depth, width
            shape = shape[::-1]
    return tuple(
        sorted(
            result,
            key=lambda item: geometry(item[0]).high[1] - geometry(item[0]).low[1],
        )
    )


def nearby(w, d, cols, rows):
    """Tolerate perspective error in one dimension of a partly studded panel."""
    if not (1 <= cols <= w <= 24 and 1 <= rows <= d <= 24):
        return
    if min(cols, rows) < 2 or cols * rows >= w * d or w * d < 30:
        return
    sizes = []
    for delta in (-2, -1, 1, 2):
        for x, z in ((w + delta, d), (w, d + delta)):
            if not (cols <= x <= 24 and rows <= z <= 24):
                continue
            error = max(abs(x / w - 1), abs(z / d - 1))
            if error <= 0.20 + 1e-9 and cols * rows < x * z:
                sizes.append((error, x, z))
    for _, x, z in sorted(sizes):
        found = matches(x, z, cols, rows)
        if found:
            for pid, title, yaw in found[:3]:
                yield (
                    pid,
                    f"{pid} {title} at yaw {yaw} measures {x}x{z}, top {cols}x{rows} (photo estimate {w}x{d})",
                )
            return


def searches(brief):
    queries = re.findall(
        r"\bFIND\s+(\d{1,2})[x×](\d{1,2})\s+STUDS\s+(\d{1,2})[x×](\d{1,2})\b",
        brief,
        re.IGNORECASE,
    )
    results = {}
    uncertain = []
    for query in list(dict.fromkeys(queries))[:4]:
        w, d, c, r = map(int, query)
        exact = matches(w, d, c, r)
        if not exact:
            uncertain.append((w, d, c, r))
        for pid, title, yaw in exact[:3]:
            results[pid] = f"{pid} {title} at yaw {yaw} fits {w}x{d}, top {c}x{r}"
    for query in uncertain:
        for pid, description in nearby(*query):
            results.setdefault(pid, description)
    return results
