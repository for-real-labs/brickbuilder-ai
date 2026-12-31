"""Offer one more verified variant, reusing the same job's photo and assemblies."""

from . import (
    exchange,
    fan_infill,
    hinge_deck,
    layout,
    ornaments,
    panel_fit,
    skin_fit,
    tail_fit,
    wedge_fit,
)


def from_mold(workshop, mold, photo, data):
    """Keep the original foundation while fitting the changed silhouette."""
    current = mold
    for name, fit, args in (
        ("registered", layout.candidate, (photo,)),
        ("wider", wedge_fit.candidate, (photo,)),
        ("extended", wedge_fit.candidate, (photo,)),
        ("grown", fan_infill.candidate, (photo,)),
        ("banked", hinge_deck.candidate, ()),
        ("clad", panel_fit.candidate, ()),
        ("mounted", ornaments.candidate, ()),
    ):
        if name == "mounted" and not ornaments.allowed(data):
            continue
        current = fit(workshop, current, mold / name, *args) or current
    return current


def combine(workshop, root, source, photo, data):
    """Try a different hinge assembly after wing fitting, using only accepted geometry."""
    revisions = [
        root / f"v{a['version']}"
        for a in reversed(data.get("attempts", ()))
        if a.get("steps")
        and a["version"] != data.get("accepted")
        and (root / f"v{a['version']}" / "model.ldr").is_file()
    ]
    if not revisions:
        return
    mold = skin_fit.candidate(
        workshop, source, source / "matched", data.get("tested_mounts")
    )
    current = exchange.candidate(
        workshop, mold or source, source / "swap", photo, revisions[:3]
    )
    if not current:
        return mold
    current = panel_fit.candidate(workshop, current, source / "polish") or current
    if ornaments.allowed(data):
        current = (
            ornaments.candidate(workshop, current, source / "mounted_detail") or current
        )
    return tail_fit.candidate(workshop, current, source / "fanned") or current
