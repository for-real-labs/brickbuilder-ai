from dataclasses import dataclass, replace

import numpy as np
import pytest

from pip_engineer.frames import frame
from pip_engineer.rebond import exchange


@dataclass
class Brick:
    part: str
    position: tuple
    matrix: tuple
    module: str = "skin"
    step: int = 1
    color: int = 1


@dataclass
class Model:
    placements: list


@pytest.mark.parametrize("side", [1, -1])
def test_seam_moves_only_along_tilted_course(side):
    m = np.array(frame(roll=-23)[1])
    axis = side * m[:, 0]
    a = Brick("3010", (20, 86, -7), tuple(m.flat))
    b = replace(a, part="3005", position=tuple(a.position + 50 * axis))
    build = Model([a, b])
    message = "No connected order seats the remaining studded faces): #0 3010 Blue"
    moved, indices = exchange(build, message)
    c, d = moved.placements
    assert indices == [0, 1]
    assert build.placements == [a, b]
    np.testing.assert_allclose(c.position, a.position + 20 * axis)
    np.testing.assert_allclose(d.position, a.position - 30 * axis)
    for change in [
        {"module": "other"},
        {"step": 2},
        {"color": 4},
        {"position": a.position},
    ]:
        assert not exchange(Model([a, replace(b, **change)]), message)
    assert not exchange(build, "overlap #0 3010 Blue")


def test_offset_leaf_sockets_match_as_batch():
    from types import SimpleNamespace

    from pip_engineer.seating import overhangs, seats

    shapes = {
        "stem": SimpleNamespace(
            lo=(-10, 0, -10),
            hi=(10, 8, 10),
            studs=((0, 0, 0, 0, -1, 0),),
            width=1,
            depth=1,
        ),
        "leaf": SimpleNamespace(
            lo=(-10, 0, -25.8),
            hi=(27.6, 8, 10),
            studs=((0, 0, 0, 0, -1, 0),),
            width=1.88,
            depth=1.79,
        ),
    }
    m = tuple(np.eye(3).flat)
    parts = [Brick("stem", (x, 0, 0), m) for x in (0, 80)] + [
        Brick("leaf", (x - 10, -8, 10), m) for x in (0, 80)
    ]
    entries = list(seats(parts, shapes))
    groups = [{0, 1}, {2}, {3}]
    result = overhangs(Model(parts), groups, entries, shapes)
    assert [p.position for p in result.placements[2:]] == [(0, -8, 0), (80, -8, 0)]
    # An ambiguous nearby support must never be guessed.
    entries.append((0, True, np.array([-20, 0, 0]), np.array([0, -1, 0])))
    assert not overhangs(Model(parts), groups, entries, shapes)
