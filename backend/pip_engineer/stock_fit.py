"""Fit inventory-built fans and pillars before optional paid comparisons."""

import json
from collections import Counter

from pip_premium_chatgpt.engine.ldraw import load

from . import (
    cutout,
    fan_edges,
    fan_rebuild,
    fanfit,
    layout,
    slender,
    stem_fit,
    twin_tips,
    wedge_fit,
)
from .fit import verify
from .inventory import usage
from .outline import outline
from .workshop import instances


def refine(workshop, source, photo, stock=()):
    info = json.loads((source / "parts.json").read_text())
    counts = info["counts"]
    fan = counts.get("3565", 0) >= 2 and "85861" in counts
    tips = sum(counts.get(pid, 0) for pid in twin_tips.TEETH) >= 2
    if (
        not tips
        and not fan
        and counts.get("3941", 0) < 11
        and not ("30374" in counts and counts.get("85861", 0) >= 9)
    ):
        return
    initial = outline(photo, source)
    if not initial:
        return
    metrics = {source.name: initial["iou"]}
    best = source

    def consider(folder):
        nonlocal best
        if folder:
            entry = outline(photo, folder)
            if entry:
                metrics[folder.name] = entry["iou"]
                if entry["iou"] > metrics[best.name] + 0.001:
                    best = folder

    if fan:
        script = source / (
            "seated.py" if (source / "seated.py").exists() else "build.py"
        )
        result = workshop.runner.run(script.read_text())
        if not result.error and result.build:
            trial, edits = fanfit.optimize(
                instances(result.build), info["joints"], photo, workshop=workshop
            )
            if edits and verify(workshop, source / "span-fit", trial, {"fan": edits}):
                consider(source / "span-fit")
        for i in range(2):
            start = best
            consider(layout.candidate(workshop, best, source / f"mount-fit-{i}", photo))
            for j in range(2):
                prior = best
                consider(
                    wedge_fit.candidate(
                        workshop, best, source / f"tip-fit-{i}-{j}", photo
                    )
                )
                if best == prior:
                    break
            if best == start:
                break
    consider(slender.candidate(workshop, best, source / "rail-fit", photo))
    stem = stem_fit.candidate(workshop, best, source / "stem-fit", photo, stock)
    if stem:
        previous = best
        consider(stem)
        if best == previous and stem.name in metrics:
            # Thin supports can reveal real gaps that the silhouette alone penalizes.
            evidence = json.loads((stem / "fit.json").read_text())
            if (
                metrics[stem.name] >= metrics[previous.name] - 0.06
                and evidence["tilt_before"] - evidence["tilt_after"] > 0.2
                and evidence["after"] < 0.95 * evidence["before"]
            ):
                best = stem
    if fan:
        rebuilt = fan_rebuild.candidate(workshop, best, source / "fan-rebuild", photo)
        if rebuilt:
            consider(rebuilt)
            edged = fan_edges.candidate(workshop, rebuilt, source / "edge-fit", photo)
            consider(edged)
            consider(
                wedge_fit.candidate(
                    workshop, edged or rebuilt, source / "fan-finish", photo
                )
            )
            if best in (rebuilt, edged, source / "fan-finish"):
                caps = cutout.candidate(
                    workshop, best, source / "cap-fit", photo, stock
                )
                if caps:
                    previous = best
                    consider(caps)
                    if best == previous and prefers_stock(
                        previous, caps, metrics, stock
                    ):
                        best = caps
    if tips:
        consider(twin_tips.candidate(workshop, best, source / "tip-pair", photo))
    if best != source:
        return best, metrics


def prefers_stock(previous, candidate, metrics, stock):
    """Break near ties in outline using actual available colors and counts."""
    if (
        candidate.name not in metrics
        or metrics[candidate.name] < metrics[previous.name] - 0.001
    ):
        return False
    inventory = Counter({(pid, c): n for pid, c, n in stock})

    def matches(folder):
        return usage(inventory, load(folder / "model.ldr"))["matched"]

    return matches(candidate) > matches(previous)
