from dataclasses import replace

import pytest

from pip_engineer.fit import verify
from pip_engineer.water import rebuild
from pip_engineer.workshop import Workshop, instances
from pip_premium_chatgpt.engine.paths import LIB

pytestmark = pytest.mark.skipif(
    not (LIB / "LDConfig.ldr").exists(), reason="requires part meshes"
)


def example(w, offset):
    script = f"""module('foundation')
F=frame({offset},0,{offset})
sheet([(i,j) for i in range(-10,10) for j in range(-10,10) if (i+.5)**2+(j+.5)**2<=100],0,0,F,layers=5)
module('pool')
for i in range(-5,5):
    for j in range(2,6):
        put('3070b',43 if i<0 else 47,i,5,j,f=F)
module('column')
put('3005',15,0,5,0,f=F)
"""
    return instances(w.runner.run(script).build)


@pytest.mark.parametrize("offset", [0.5, 3])
def test_deck_supports_existing_column(tmp_path, offset):
    w = Workshop()
    parts = example(w, offset)
    trial = rebuild(parts, [])
    assert trial[-1] is parts[-1]
    assert sum(p.part == "6162" for p in trial) == 4
    assert verify(w, tmp_path / "round", trial, {})


def test_preserves_occupied_water_and_unrelated_surfaces():
    parts = example(Workshop(), 0.5)
    assert rebuild(parts, [(len(parts) - 2, len(parts) - 1)]) is parts
    dry = [replace(p, color=4) if p.color == 43 else p for p in parts]
    assert rebuild(dry, []) is dry


def test_separate_blue_plate_layer_can_carry_pool():
    ps = example(Workshop(), 0.5)
    ps = [
        replace(p, section="bed", color=321)
        if p.section == "foundation" and p.xyz[1] == -40
        else p
        for p in ps
    ]
    deck = next(i for i, p in enumerate(ps) if p.section == "bed")
    assert rebuild(ps, [(deck, len(ps) - 2)]) is not ps
    ps[deck] = replace(ps[deck], color=4)
    assert rebuild(ps, [(deck, len(ps) - 2)]) is ps
