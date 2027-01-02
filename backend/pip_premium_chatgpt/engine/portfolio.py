"""Read measured donor assemblies and advisory methods through the workshop ranker.

A source drawing can teach geometry even when parts or connections have no
workshop profile. Only native helper execution can claim a verified technique.
"""

import json
import re
from functools import lru_cache
from hashlib import sha256
from zipfile import ZipFile

from . import provider
from .paths import REF


def fingerprint(parts, *, ordered=False):
    """The geometry is order-independent. Section indices bind to export order too."""
    lines = [p.line() for p in parts]
    if not ordered:
        lines.sort()
    return sha256("\n".join(lines).encode()).hexdigest()


@lru_cache(maxsize=1)
def catalog():
    records = {}
    for path in sorted((REF / "portfolio").glob("reviewed-*.zip")):
        with ZipFile(path) as book:
            for key, row in json.loads(book.read("index.json")).items():
                if key != row["id"] or key in records or not re.fullmatch("[a-z0-9-]+", key):
                    raise ValueError(f"Duplicate or invalid study {key}")
                if row["kind"] == "model":
                    # Keep whole-subject phrases separate from expanded descriptions,
                    # part aliases and construction advice in the search document.
                    manifest = path.with_suffix(".json")
                    if manifest.is_file():
                        row["keywords"] = json.loads(manifest.read_text()).get("keywords", [])
                if row.get("variant_of"):
                    row["how"] = (
                        f"Alternative to {row['variant_of']}. Use when {row['use_when']}. {row['how']}"
                    )
                records[key] = dict(row, book=path.name)
    return records


def subject_domain(text):
    """Search all model titles and aliases when ordinary classification has no answer."""
    from .hybrid import terms

    query = terms(text)
    if not query:
        return ""
    matches = {}
    for row in catalog().values():
        if row["kind"] != "model" or row.get("visual_only"):
            continue
        for phrase in (row["feature"], *row.get("keywords", ())):
            cue = terms(phrase)
            if cue and cue <= query:
                for domain in row["domains"]:
                    matches[domain] = max(matches.get(domain, 0), len(cue))
    # Prefer a more specific phrase, but don't break cross-category ties by file order.
    best = max(matches.values(), default=0)
    winners = [domain for domain, score in matches.items() if score == best]
    return winners[0] if len(winners) == 1 else ""


def methods():
    for key, row in catalog().items():
        if row["kind"] == "lesson":
            yield (
                key,
                dict(
                    row,
                    mounts=["study-" + d for d in row["domains"]],
                    parts=row.get("parts", row.get("parts_list", [])),
                    advisory=True,
                ),
            )


def document(row):
    kind = "body" if row["kind"] == "model" else "section"
    return f"{kind}:study/{row['id']}"


def documents():
    from .search_catalog import Record

    for row in catalog().values():
        if row["kind"] in ("model", "section"):
            kind, key = document(row).split(":", 1)
            yield Record(
                kind, key, row["feature"], row["shape"] + ". " + row["how"], tuple(row["parts"])
            )


def animal_source():
    """When no species matches, prefer a reviewed body with a load-bearing limb assembly."""
    library = catalog()
    for key, row in library.items():
        if (
            row["kind"] == "model" and "fauna" in row["domains"]
            and row.get("replay_verified") and not row.get("visual_only")
            and all(key + "-" + label in library for label in ("torso", "legs"))
        ):
            return key
    return None


def covers_subject(subject, row):
    """Prefer a full multiword subject match over a single word in a title."""
    from .hybrid import terms

    return len(subject) > 1 and subject <= terms(row["feature"] + " " + row["shape"])


def select(domain, targets, search, issues=None, *, inferred=False, excluded=()):
    """Find one subject study, then match each section independently across donors."""
    if not search:
        return {}
    from .hybrid import terms

    # Generic subject words alone must not select a particular vehicle, bird
    # or component. They remain useful for identifying the search domain.
    subject = terms(search.subject) - {
        "bird",
        "road",
        "coupe",
        "building",
        "boat",
        "ship",
        "display",
        "plane",
        "house",
        "animal",
        "passenger",
        "woodland",
        "tree",
        "architecture",
    }
    library = catalog()
    bodies, sections = [], []
    for row in library.values():
        if row["id"] in excluded:
            continue
        if row["kind"] == "model":
            if domain not in row["domains"]:
                continue
            hit = search.hits.get(0, {}).get(document(row))
            if not hit or not subject:
                continue
            matched = subject & terms(row["feature"] + " " + row["shape"])
            if matched or hit.get("similarity", 0) >= 0.55:
                score = hit["score"] + 0.09 * len(subject & terms(row["feature"]))
                bodies.append((covers_subject(subject, row), score, row["id"], hit))
        elif row["kind"] == "section":
            sections.append(row)
    result = {}
    parent = None
    full_subject = False
    if bodies:
        full_subject, _, parent, hit = max(bodies)
        result["model"] = {"id": parent, "title": library[parent]["feature"], "search": hit}
    # A species-name miss should not cost a four-legged animal its chassis.
    animal = animal_source() if domain == "fauna" else None
    if animal and animal not in excluded and not parent:
        parent = animal
        result["model"] = {
            "id": parent,
            "title": library[parent]["feature"],
            "search": {"basis": "reviewed animal assembly"},
        }
    choices = []
    for f in targets:
        optional = f.get("source") == "inference"
        if f.get("source") == "set" or (optional and not inferred):
            continue
        # Inferred features are local suggestions only. Never spend on expanding
        # guesses or put them in the user's requirements or review checklist.
        hits = search.ranker.query(f) if optional else search.hits.get(f["id"], {})
        heading = terms(f["section"]) - {
            "front",
            "rear",
            "left",
            "right",
            "upper",
            "lower",
            "overall",
            "section",
            "main",
            "detail",
            "side",
            "central",
        }
        if "powerplant" in heading:
            heading.update({"motor", "engine"})
        if "glazed" in heading:
            heading.add("glass")
        cues = heading | terms(f["detail"])
        issue = (issues or {}).get(f["id"], {})
        repair = terms(issue.get("observed", "")) | terms(issue.get("action", ""))
        via = terms(" ".join([*f.get("parents", []), f.get("action", "")]))
        ranked = []
        for row in sections:
            if f.get("family", domain) not in row["domains"]:
                continue
            hit = hits.get(document(row))
            if not hit:
                continue
            labels = terms(row["feature"]) - {
                "front",
                "rear",
                "upper",
                "lower",
                "left",
                "right",
                "main",
            }
            if optional and not (heading & labels):
                continue
            anchors = (cues | set(hit["matches"])) & labels
            # The whole model's title and generic prose cannot justify a section.
            if (
                not hit.get("parts")
                and hit.get("similarity", 0) < 0.55
                and (not anchors or (heading and not (heading | repair | via) & labels))
            ):
                continue
            if "roof" in labels and "steep" in labels and cues & {"low", "shallow", "flat"}:
                continue
            # Prefer a related donor for comparable local matches, even when
            # a different build was chosen for its overall proportions.
            family = subject & terms(row["shape"]) if row.get("parent") else set()
            if optional and subject & labels:
                family = family | (subject & labels)
            score = hit["score"] + 0.12 * len(anchors) + 0.25 * len(heading & labels)
            score += min(0.4, 0.25 * len(family)) + min(0.9, 0.7 * len(repair & labels))
            if set(hit.get("parts", ())).intersection(row.get("key_parts", ())):
                score += 0.25
            if parent and parent == row.get("parent"):
                score += 0.4 if full_subject else 0.1
            evidence = dict(
                hit,
                local=sorted(anchors),
                subject=sorted(family),
                repair=sorted(repair & labels),
                combined=round(score, 5),
            )
            ranked.append((score, row["id"], evidence))
        if ranked:
            score, key, hit = max(ranked)
            choices.append((optional or f.get("priority") == "optional", -score, key, f["id"], hit))
            # A specific visual defect may justify one close alternative within
            # the existing section budget. Cover the other targets first.
            if repair:
                origin = library[key].get("variant_of", key)
                for alt_score, alt, evidence in sorted(ranked, reverse=True):
                    if (
                        alt != key
                        and alt_score >= 0.7 * score
                        and library[alt].get("variant_of", alt) == origin
                    ):
                        choices.append(
                            (2, -alt_score, alt, f["id"], dict(evidence, alternative_to=key))
                        )
                        break
    if animal and parent == animal and not issues:
        for section, terms_for_section in (
            ("torso", {"torso", "chest", "body", "belly", "back", "shoulder"}),
            ("legs", {"leg", "legs", "paw", "paws", "feet", "limb", "limbs"}),
        ):
            key = animal + "-" + section
            if key in excluded:
                continue
            for target in targets:
                if target.get("source") in ("set", "inference"):
                    continue
                if not terms(target["section"]) & terms_for_section:
                    continue
                # Use the measured part of the parent even if search ranked
                # an unrelated fragment higher for this particular noun.
                hit = search.hits.get(target["id"], {}).get(document(library[key]))
                choices.append((-1, 0, key, target["id"], hit or {"basis": "assembly"}))
                break
    picked = {}
    for _, _, key, target, hit in sorted(choices):
        # An editable body already supplies its own geometry. Keep the usual
        # shortlist budget for external sections even when the body matched.
        outside = inferred and parent and library[key].get("parent") != parent
        count = sum(v["parent"] != parent for v in picked.values()) if outside else len(picked)
        if key not in picked and count >= (4 if len(targets) >= 15 else 3):
            continue
        row = library[key]
        item = picked.setdefault(
            key,
            {
                "id": key,
                "parent": row["parent"],
                "section": row.get("section", row["feature"]),
                "lesson": row["how"],
                "targets": [],
                "search": hit,
            },
        )
        if target not in item["targets"]:
            item["targets"].append(target)
    if picked:
        result["sections"] = list(picked.values())
    return result


def placements(row):
    """Return the complete ordered placements, independent of sampled excerpts."""
    if row.get("visual_only"):
        return []
    with ZipFile(REF / "portfolio" / row["book"]) as book:
        return json.loads(book.read(row["id"] + ".json"))["placements"]


def placement_ids(row):
    return [line.split()[-1].removesuffix(".dat") for line in placements(row)]


def example(root, key, label):
    """Keep only a measured neighborhood in context. Retain evidence for the review log."""
    row = catalog().get(key)
    if row is None:  # A saved plan can name an example retired since the last draft.
        return []
    path = root / "studies" / (key + ".webp")
    path.parent.mkdir(exist_ok=True)
    with ZipFile(REF / "portfolio" / row["book"]) as book:
        path.write_bytes(book.read(key + ".webp"))
        if row.get("visual_only"):
            return [
                provider.say(f"{label} · {key} · {row['feature']} by {row['author']}. {row['how']}"),
                provider.image_block(path, 360),
            ]
        data = json.loads(book.read(key + ".json"))
    lines = [f"{i} {data['placements'][i]}" for i in data["sample"]]
    text = (
        f"{label} · {key} · {row['feature']} by {row['author']}. {row['how']} "
        f"{row['count']} parts, XYZ extent {row['dimensions_ldu']} LDU. 20 per stud, +Y down, 8 per plate. "
        "Measured excerpts for shape and connections only. Adapt to supported Lua commands, "
        "parts and mounts. Do not copy the donor or assume this excerpt stands alone. "
        f"Stud sites [index,x,y,z,nx,ny,nz] {data['studs_index_xyz_normal'][:4]}\n"
    )
    from .parts import APPROVED, NAMED

    aliases = {part: label for label, part in NAMED.items()}
    available = [p for p in row["parts"] if p in APPROVED]
    shaped = [f"{p} ({aliases[p]})" for p in available if p in aliases][:10]
    if shaped:
        text += (
            "Profiled parts in this study, ID and workshop name. Check the exact color "
            "and host before choosing. " + ", ".join(shaped) + ".\n"
        )
    detail = "\n".join(lines)
    if row.get("lua") and len(row["lua"]) <= 64:
        detail = (
            "Matching workshop Lua fixture at the origin, x,z,y. Translate all rows "
            "together onto supported studs and revalidate in context.\n" + "\n".join(row["lua"])
        )
    return [provider.say(text + detail), provider.image_block(path, 360)]


def blocks(design, focus, plan=None):
    if plan is None:
        plan = design.feature_plan.get("studies", {})
    result = []
    if "model" in plan and focus is None:
        result.extend(example(design.path, plan["model"]["id"], "Subject study"))
    if focus is None:
        for model in plan.get("additional", []):
            result.extend(example(design.path, model["id"], "Additional subject study"))
    for item in plan.get("sections", []):
        ids = [i for i in item["targets"] if focus is None or i in focus]
        if ids:
            other = item.get("search", {}).get("alternative_to")
            label = (
                f"Alternative to {other} for {ids}. Compare fit and choose one"
                if other
                else f"Section for {ids}"
            )
            result.extend(example(design.path, item["id"], label))
    return result


def method_examples(design, shown, plan):
    if hasattr(design, "approved_references"):
        return []
    result = []
    library = catalog()
    search = getattr(design, "retrieval", None)
    used = {r["id"] for r in plan.get("sections", [])}
    used.add(plan.get("model", {}).get("id"))
    for key, targets in shown.items():
        row = catalog().get(key)
        if not row:
            continue
        candidates = [key] if row.get("count") else row.get("studies", [])
        if candidates and not used.intersection(candidates):
            hits = search.combined(targets) if search and len(candidates) > 1 else {}
            best = max(candidates, key=lambda k: hits.get(document(library[k]), {}).get("score", 0))
            result.extend(example(design.path, best, f"Worked example for {targets}"))
            used.add(best)
        if len(result) >= 4:
            break
    return result
