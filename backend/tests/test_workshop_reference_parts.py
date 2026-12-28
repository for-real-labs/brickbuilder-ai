import pytest
from pip_premium_chatgpt.engine import ldraw, parts, stock_choices


@pytest.mark.skipif(not (ldraw.LIB / "LDConfig.ldr").is_file(), reason="Needs LDraw")
def test_source_finishes_require_stock_and_palette():
    for design, finishes in parts.EXTRA_FINISHES.items():
        assert finishes <= parts.colors(design)
    assert not parts.colors("unknown")


@pytest.mark.parametrize("source", stock_choices.REFERENCE_OPTIONS)
def test_reference_guidance_does_not_enable_edits(source):
    candidates, note = stock_choices.REFERENCE_OPTIONS[source]
    query = f"Import {source}.dat"
    assert stock_choices.search(query) == list(candidates)
    assert note in stock_choices.guidance(query, [])
    assert stock_choices.search(f"{source} 3001")[0] == "3001"
    with pytest.raises(ValueError, match="Unknown supplier ID"):
        stock_choices.mount(source, (0, 0, 0), 1, "F", "detail")
