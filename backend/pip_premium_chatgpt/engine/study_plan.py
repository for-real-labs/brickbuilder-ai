"""Use the physical scale and stock of retrieved studies before filling the core."""

import re

from . import figure, portfolio, stock_choices


def plan(studies, domain):
    catalog = portfolio.catalog()
    sections = [catalog[s["id"]] for s in studies.get("sections", []) if s["id"] in catalog]
    parent = studies.get("model", {}).get("id")
    if not parent and sections:
        parent = sections[0].get("parent")
    scale = catalog.get(parent)
    if domain == "figure":
        # Prefer an isolated person to the piece count of an entire diorama.
        scale = next(
            (
                r
                for r in catalog.values()
                if parent
                and r.get("parent") == parent
                and r["kind"] == "section"
                and r.get("count")
                and re.search(
                    r"\b(figure|person|humanoid)\b", r.get("section", "").replace("-", " ")
                )
            ),
            scale,
        )
    result = {}
    if scale and scale.get("dimensions_ldu") and scale.get("count"):
        result["scale"] = {
            "id": scale["id"],
            "count": scale["count"],
            "studs": [round(v / 20, 1) for v in scale["dimensions_ldu"]],
        }
        if domain == "figure" and (ids := portfolio.placement_ids(scale)):
            result["mix"] = {
                "rectangular": sum(i in figure.BASIC for i in ids),
                "curves": sum(i in figure.CURVES for i in ids),
                "designs": len(set(ids)),
            }
    rows = []
    for s in sections:
        if not s.get("count"):
            continue
        candidates = s.get("key_parts") or s.get("parts", [])
        ranked = sorted(dict.fromkeys(candidates), key=stock_choices.priority, reverse=True)
        picks = []
        for number in ranked:
            route = stock_choices.specialty_mount(number)
            if route:
                picks.append(
                    {"id": number, "name": stock_choices.index()[0][number][0], "mount": route}
                )
            if len(picks) == 4:
                break
        if picks:
            rows.append({"section": s.get("section", s["id"]), "count": s["count"], "parts": picks})
    if rows:
        result["sections"] = rows
    return result


def describe(data):
    lines = [
        (
            "Plan specialized pieces and their mounting paths first. Reserve clearance for each "
            "hinge, clip, side mount or adapter before sizing the supporting structure. Use plain "
            "stock for bonds and fill. Choose the simplest sound fit among equally expressive options."
        )
    ]
    if scale := data.get("scale"):
        lines.append(
            f"Scale reference {scale['id']}: {scale['count']} pieces, XYZ extents "
            f"{scale['studs']} studs in its original pose. Start near that construction density. "
            "Adapt the pose and design freely. Increase scale only where the brief or fit needs it. "
            "User dimensions and limits take priority. Counts are guidance, never quotas."
        )
    if mix := data.get("mix"):
        lines.append(
            f"Of those pieces, {mix['rectangular']} are plain rectangular bricks, plates "
            f"or tiles. At least {mix['curves']} are curves or rounds. The study uses "
            f"{mix['designs']} distinct designs. Compare your plan before filling volume. "
            "If it needs many layers of plain parts, try a smaller core with shaped pieces "
            "mounted sideways or inverted. Preserve needed support. Do not chase a ratio."
        )
    for row in data.get("sections", []):
        options = " / ".join(f"{p['id']} {p['name']} ({p['mount']})" for p in row["parts"])
        lines.append(f"{row['section']} · {row['count']} pieces in study · {options}")
    lines.append(
        "These are individual catalog routes. Check color, host, orientation and fit. "
        "Use native assemblies for structural joints. A stud mount alone cannot make a hinge."
    )
    return "\n".join(lines)
