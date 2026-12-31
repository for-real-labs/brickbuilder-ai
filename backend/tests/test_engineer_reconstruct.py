from dataclasses import replace

import networkx as nx
import numpy as np

from pip_engineer import exchange, fan_infill, panel_fit, reconstruct
from pip_engineer.frames import frame
from pip_premium_chatgpt.engine.ldraw import Instance


def mounted(dx, detail):
    def at(pid, x, z, name):
        return Instance(pid, 1, np.array([x + dx, 0, z]), np.eye(3), name)

    parts = [at("3937", 0, z, "bank") for z in (-20, 20)]
    parts.extend(at("3938", 0, z, "bank") for z in (-20, 20))
    parts.extend(
        at("3024", 20 * i, 0, "stripe" if detail and i == 9 else "crest")
        for i in range(10)
    )
    parts.extend(at("3001", 0, 0, "fixed") for _ in range(20))
    links = (
        [(0, 2), (1, 3), (0, 14), (1, 14)]
        + [(i, i + 1) for i in range(2, 13)]
        + [(i, i + 1) for i in range(14, 33)]
    )
    return parts, links


def test_exchange_preserves_hinge_origins_and_rejects_mismatched_mount():
    host = mounted(30, False)
    parts, links = mounted(100, True)
    fixed, moving, name = next(exchange.swaps(*host, parts, links))
    assert name == "bank" and len(fixed) == 20
    assert moving[-1].section == "stripe"
    assert moving[-1].xyz.tolist() == [210, 0, 0]
    assert not list(exchange.swaps(*host, parts, links + [(13, 14)]))
    parts[1].xyz[2] += 20
    assert not list(exchange.swaps(*host, parts, links))


def test_panel_needs_both_aligned_rails_on_each_side():
    shell = Instance(
        "45705", 1, np.array([40, 20, 0]), np.array(frame(pitch=90)[1]), "cover"
    )
    rails = [
        replace(
            shell,
            part="2431",
            matrix=shell.matrix @ frame(yaw=90)[1],
            section="rim",
            xyz=shell.xyz + shell.matrix @ [x, 40, z],
        )
        for x in (-70, 70)
        for z in (0, -80)
    ]
    assert len(panel_fit.flanks(rails, shell)) == 4
    assert panel_fit.flanks(rails[:-1], shell) is None
    rails[-1] = replace(rails[-1], color=2)
    assert panel_fit.flanks(rails, shell) is None


def test_seats_require_a_free_terminal_cap():
    part = Instance("3070b", 1, np.array([10, 0, 0]), np.array(frame(pitch=90)[1]))
    parts = [part, replace(part, part="4073"), replace(part, color=2)]
    graph = nx.Graph([(0, 1), (1, 2)])
    assert list(fan_infill.seats(parts, graph, [1], 1)) == [0]
    graph.add_edge(0, 2)
    assert not list(fan_infill.seats(parts, graph, [1], 1))


def test_no_verified_revision_no_exchange(tmp_path):
    assert (
        reconstruct.combine(
            None, tmp_path, tmp_path, None, {"attempts": [{"version": 4, "steps": 0}]}
        )
        is None
    )


def test_short_tail_requires_an_aligned_upper_seat(monkeypatch):
    from pip_engineer import tail_fit

    basis = np.array(frame(pitch=90)[1])
    parts = [
        Instance("50950", 272, np.array([x, -82, -44]), basis, "tail")
        for x in (-30, -10, 10, 30)
    ]
    graph = nx.path_graph(5)
    assert tail_fit.short_slopes(parts, graph) is None
    parts.append(Instance("3020", 321, np.array([0, -136, -48]), basis, "body"))
    monkeypatch.setattr(
        tail_fit,
        "spread",
        lambda parts, graph, left, right, tips, parent: (left, right),
    )
    left, right = tail_fit.short_slopes(parts, graph)
    assert left.xyz.tolist() == [-20, -166, -72]
    assert right.xyz.tolist() == [20, -166, -72]
    parts[-1].xyz[0] += 10
    assert tail_fit.short_slopes(parts, graph) is None
