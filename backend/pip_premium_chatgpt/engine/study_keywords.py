"""Build search cues at registration time without changing measured inventories."""

import re

# Only expand a local cue. A human subject does not make the dog's feet human,
# and a torso does not imply that a particular joint was built.
FIGURE_GROUPS = (
    "human humans humanoid humanoids person people",
    "fisher fisherman fishermen angler",
    "seated sitting",
    "head heads facial face",
    "torso body chest",
    "grip gripping grasp grasping holding",
    "foot feet",
    "shoe shoes footwear",
    "hip hips pelvis",
)


def _phrases(values):
    if not isinstance(values, list) or len(values) > 32:
        raise ValueError("Use a list of up to 32 keyword phrases")
    for value in values:
        if not isinstance(value, str) or not value.strip() or len(value) > 80:
            raise ValueError("Use nonempty keyword phrases of at most 80 characters")
        yield " ".join(value.split())


def expanded(domain, entry, label, inventory, *, title=""):
    """Keep part descriptions attached to the exact study, section or method."""
    names = entry.get("part_keywords", {})
    if not isinstance(names, dict) or names.keys() - set(inventory):
        raise ValueError("Part keywords must refer to parts in this record")
    phrases = list(_phrases(entry.get("keywords", [])))
    for values in names.values():
        phrases.extend(_phrases(values))
    if domain == "figure":
        words = set(re.findall("[a-z]+", " ".join([title, label, *phrases]).lower()))
        for group in FIGURE_GROUPS:
            if words.intersection(group.split()):
                phrases.extend(group.split())
    # Preserve the human-written label, spelling and phrase order.
    seen = set(label.lower().split())
    extra = []
    for phrase in phrases:
        if phrase.lower() not in seen:
            extra.append(phrase)
            seen.add(phrase.lower())
    result = " ".join([label, *extra])
    if extra and len(result.encode()) > 1200:
        raise ValueError("Keep expanded search cues under 1200 bytes")
    return result


def require_metadata(brief):
    """Apply to editable input, never infer a missing method or part association."""

    def check(row):
        keywords = list(_phrases(row.get("keywords")))
        if len({k.casefold() for k in keywords}) < 2:
            raise ValueError(f"{row['id']} needs distinct search phrases")
        parts = row.get("part_keywords")
        if (
            not isinstance(parts, dict)
            or not parts
            or not all(list(_phrases(v)) for v in parts.values())
        ):
            raise ValueError(f"{row['id']} needs part keywords")

    check(brief)
    for section in brief["sections"]:
        check(section)
        for technique in section.get("techniques", []):
            check(technique)
