"""Compare verified placements with their actual selected reference."""

from collections import Counter

from . import ldraw, portfolio
from .figure import BASIC


def compare(row, model):
    """Measure reuse with quantities. Same design IDs need not mean identical placements."""
    original = Counter(portfolio.placement_ids(row))
    built = Counter(piece.part for piece in model)

    def shaped(counts):
        return round(
            100 * sum(n for k, n in counts.items() if k not in BASIC) / counts.total(),
            1,
        )

    low, high = ldraw.bounds(model)
    return {
        "reference_pieces": original.total(),
        "reference_shaped_percent": shaped(original),
        "shaped_percent": shaped(built),
        "reference_dimensions_ldu": row["dimensions_ldu"],
        "dimensions_ldu": (high - low).round(2).tolist(),
        "shared_parts": sum((original & built).values()),
        "shared_designs": sorted(original.keys() & built.keys()),
    }


def revision(path, draft):
    """Measure the actual revision separately from the optional study."""
    meta = draft.report.get("study_adaptation") or draft.report.get("figure_adaptation")
    if not meta or not draft.parts:
        return None
    source = meta["source"]
    key = source if source.startswith("reviewed-") else "reviewed-" + source
    row = portfolio.catalog().get(key)
    if row:
        return {"source": key, **compare(row, draft.parts)}
    return None
