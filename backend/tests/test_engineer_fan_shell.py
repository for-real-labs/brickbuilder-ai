import networkx as nx
import numpy as np
import pytest

from pip_engineer.fan_shell import rails, sculpt, transplant
from pip_engineer.frames import frame
from pip_engineer.side_trim import finish
from pip_premium_chatgpt.engine.ldraw import Instance


def piece(name, x, y, z, yaw=0, section="a"):
    return Instance(
        name, 1, np.array([x, y, z]), np.array(frame(pitch=90, yaw=yaw)[1]), section
    )


def test_reuse_rigid_branch_at_own_pivot():
    parts = [
        piece("4073", 10, 30, 0),
        piece("4073", -70, -40, -80),
        piece("3832", 100, 40, -8),
        piece("15068", 180, 30, -8),
        piece("3020", -40, -30, -88, section="b"),
    ]
    copy = transplant(parts, {0: [2, 3], 1: [4]}, 1, 0, -90)
    assert all(p.section == "b" for p in copy)
    assert np.allclose(copy[0].xyz, [-60, -130, -88])
    assert np.allclose(
        copy[1].matrix.T @ (copy[0].xyz - copy[1].xyz),
        parts[3].matrix.T @ (parts[2].xyz - parts[3].xyz),
    )
    assert np.array_equal(parts[2].xyz, [100, 40, -8])


@pytest.mark.parametrize("sign", (-1, 1))
def test_find_strip_only_with_complete_trim(sign):
    parts = [piece("4073", sign * 200, -80, 0)]
    parts.extend(piece("2431", sign * 100, y, 0, 90) for y in (-80, 0, 80))
    parts.extend(piece("11477", sign * 120, y, 8) for y in (-90, -30, 30, 90))
    assert rails(parts, [0], sign)[1] == set(range(1, 8))
    assert rails(parts[:-1], [0], sign) is None
    assert sculpt(parts, []) is None


def test_leave_isolated_ribs_alone():
    parts = [piece("92947", 0, 0, z) for z in (0, 24, 80)]
    graph = nx.Graph([(0, 1)])
    graph.add_node(2)
    edits, remove, new = finish(parts, graph)
    assert set(edits) == {0, 1} and not remove and not new
    assert all(p.part == "3941" for p in edits.values())


def test_raise_separate_stalks_and_copy_foundation_course():
    from pip_engineer.display_height import taller

    parts = []
    pairs = []

    def group(bottom, top):
        start = len(parts)
        for name, x in bottom:
            parts.append(Instance(name, 1, np.array([x, -24, 0]), np.eye(3)))
        for n in range(20):
            parts.append(
                Instance(top, 1, np.array([bottom[0][1], -48 - 24 * n, 0]), np.eye(3))
            )
        pairs.extend((i, i + 1) for i in range(start, len(parts) - 1))

    group([("11211", -20), ("11211", 20), ("3010", 0)], "3001")
    group([("3062b", 80)], "30367")
    assert taller(parts, pairs) is None
    group([("3062b", 160)], "30367")
    raised = taller(parts, pairs)
    assert len(raised) == len(parts) + 13
    assert np.array_equal(raised[23].xyz, [100, -120, -20])
    assert np.array_equal(raised[0].xyz, [-20, -48, 0])
