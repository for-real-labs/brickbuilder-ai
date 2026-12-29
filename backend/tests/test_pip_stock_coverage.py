"""End-to-end checks on the shipped palette, search-only molds and exact finishes."""
import csv
import json
from pathlib import Path

import pytest

from pip_agent.catalog import PartFinder
from pip_agent.kit import Kit, to_ldraw
from pip_agent.ldraw import LDrawLibrary
from pip_agent.palette import load_palette
from pip_agent.shape import ShapeLibrary
from pip_premium_chatgpt.engine import export, ldraw, parts, repair, stock_choices
from pip_premium_chatgpt.engine.catalog import db
from src.utils.supplier_catalog import DEFAULT_CATALOG
from src.utils.supplier_colors import FINISHES, color_reference

LIBRARY = pytest.mark.skipif(not (ldraw.LIB / "parts/3001.dat").is_file(), reason="Needs LDraw")


def test_all_building_products_reach_search_without_leaking_skus(tmp_path,monkeypatch):
    with DEFAULT_CATALOG.open() as source:
        rows = list(csv.DictReader(source))
    omitted = [r for r in rows if not r["part_id"] and not r["sku"].startswith(("GDS-", "WCN-SZ563-"))]
    assert all("Card" in r["name"] or r["sku"] in {"B0000", "B1569"} for r in omitted)
    suggestions = stock_choices.unmapped()
    assert sum(len(v[1]) for v in suggestions.values()) + len(omitted) == sum(not r["part_id"] for r in rows)
    assert not suggestions
    # A future supplier addition without geometry remains search-only.
    from src.utils.supplier_catalog import design_only

    source = tmp_path / "new.csv"
    source.write_text(
        "part_id,color_id,name,sku\n,0,Pin and Axle Separator,GDS-TEST-001\n"
    )
    pending = design_only(source)
    key = next(iter(pending))
    assert key not in db("available")
    monkeypatch.setattr(stock_choices, "unmapped", lambda: pending)
    monkeypatch.setattr(stock_choices, "index", stock_choices.index.__wrapped__)
    assert key in stock_choices.search("pin and axle separator")
    message = stock_choices.guidance(key, [])
    assert "flagMount" in message and "GDS-" not in message
    with pytest.raises(ValueError, match="Missing CAD mapping"):
        stock_choices.mount(key, ldraw.ZERO, 0, "F", "separator")


def test_unknown_changed_finish_is_not_silently_relabelled():
    with pytest.raises(ValueError, match="Changed supplier finish"):
        color_reference(dict(color_id="027", ldraw_color_id="/", color_hex_value="#000000", color_name="Egg White"))


@LIBRARY
def test_both_designers_can_find_every_product_and_keep_exact_paints():
    library = LDrawLibrary(ldraw.LIB)
    standard = load_palette(library)
    finder = PartFinder(library, standard)
    assert set(standard.part_ids()) | standard.design_only.keys() == stock_choices.index()[0].keys()
    for n, stock in db("available").items():
        assert parts.colors(n) == set(map(int, stock))
        if n in standard.design_only:
            assert not standard.colors_for(n)
        else:
            assert set(standard.colors_for(n)) == parts.colors(n)
    for key, (_, colors) in standard.design_only.items():
        color = min(colors)
        result = finder.search(key, color=color)[0]
        assert result.part_id == key and "Design only" in result.description
        assert not standard.allows(key, color)
    assert not load_palette(library, inventory_csv="part_id,color_id\n3024,0\n").design_only
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    swatches = json.loads((frontend / "src/utils/ldrawColorSwatches.json").read_text())
    for code, name, rgb, pearl in FINISHES.values():
        assert library.colors()[code].hex == rgb
        assert ldraw.palette()[code] == (name, int(rgb[1:], 16), False, pearl)
        assert swatches[str(code)] == [name.replace("_", " "), rgb]
    kit = Kit(library, ShapeLibrary(library), standard, finder)
    kit.place("3024", 60027, 0, 0, 0)
    assert "CODE 60027 VALUE #EFDBB2" in to_ldraw(kit.build)


@LIBRARY
def test_real_printed_eye_and_supplier_finish_export(tmp_path):
    draft = repair.construct('plate(0,0,0,1,1,60027) preferPart("98138p07",0,0,1,15,"B","eye")')
    assert draft.ready() and draft.parts[-1].part == "98138p07"
    assert export.export(draft, tmp_path, size=180)["exportable"]
    model = (tmp_path / "model.ldr").read_text()
    assert "CODE 60027 VALUE #EFDBB2" in model and "98138p07.dat" in model


@LIBRARY
def test_previews_match_the_exact_renderable_stock():
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    directory = frontend / "public/assets/generation-parts"
    packed = json.loads((directory / "catalog.json").read_text())
    standard = load_palette(LDrawLibrary(ldraw.LIB))
    assert {item["id"] for item in packed} == set(standard.part_ids())
    for item in packed:
        assert set(item["colors"]) == parts.colors(item["id"])
        assert (directory / (item["id"] + ".mpd.gz")).is_file()


@LIBRARY
def test_overhanging_studs_still_need_a_matching_plate_socket():
    from pip_premium_chatgpt.engine import mechanical
    from scripts import check_mechanical_fits as fits

    pose = mechanical.registry()["3065"]
    assert pose["kind"] == "top_stud" and fits.clear("3065", pose)
    bad = dict(pose, offset=[pose["offset"][0] - 2, 8, 0])
    assert not fits.clear("3065", bad)


def test_local_supplier_shapes_are_distinct_orderable_parts():
    from scripts.refresh_brickwith_catalog import LOCAL_PART_IDS

    with DEFAULT_CATALOG.open() as source:
        rows = list(csv.DictReader(source))
    for code, part in LOCAL_PART_IDS.items():
        if not part.startswith("gds-"):
            continue
        finishes = [r for r in rows if r["sku"].startswith(code + "-")]
        assert finishes and {r["part_id"] for r in finishes} == {part}
        assert {int(r["color_id"]) for r in finishes} == set(map(int, db("available")[part]))
        assert part not in stock_choices.unmapped()
    assert "gds-90136" in stock_choices.search("cat")
    assert LOCAL_PART_IDS["GDS-2145"] != "6558"


@LIBRARY
def test_supplier_profiles_keep_clip_pin_and_tire_constraints():
    from pip_premium_chatgpt.engine import mechanical
    from scripts import check_mechanical_fits as fits

    for number, kind in (
        ("32017", "pin_hole"),
        ("3648", "axle_hole"),
        ("32606", "bar_stem"),
        ("4006", "snap_clip"),
        ("30699", "tire"),
    ):
        entry = mechanical.registry()[number]
        assert entry["kind"] == kind
        assert fits.clear(number, entry) and fits.engaged(number, entry)
        offset = entry["offset"].copy()
        offset[1 if kind in ("pin_hole", "axle_hole") else 0] += 2
        assert not fits.clear(number, dict(entry, offset=offset)), number
    tire = mechanical.registry()["30699"]
    assert not fits.clear("30699", dict(tire, host="3464b"))
    assert not fits.clear("30699", dict(tire, offset=[0, 0, 3]))


@LIBRARY
def test_fractional_inserts_still_require_their_exact_receiver():
    from dataclasses import replace

    from pip_premium_chatgpt.engine import physical
    from scripts import check_mechanical_fits as fits

    model = fits.fixture("51266")
    i = next(i for i, piece in enumerate(model) if piece.part == "51266")
    assert physical.analyze(model)[0]["exportable"]
    for j in (0, i):
        moved = model.copy()
        moved[j] = replace(model[j], xyz=model[j].xyz + [0, 0.25, 0])
        with pytest.raises(ValueError, match="Invalid placement"):
            physical.analyze(moved)
