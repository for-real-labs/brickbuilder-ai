"""Region-level render evidence and transactional edits of complete Lua blocks."""

import hashlib
import json
import re
from collections import defaultdict

from .features import feature_terms
from .paths import write_json
from .provider import image_block, say
from .references import keywords
from .render import render

MARKER = re.compile(r"(?m)^[ \t]*--[ \t]*@section[ \t]+([a-zA-Z0-9_-]{1,64})[ \t]*\r?\n")
DIRECTIVE = re.compile(r"(?mi)^[ \t]*--[ \t]*@section\b")


def sections(code):
    """Offsets into the original source. Ambiguous boundaries disable editing."""
    markers = list(MARKER.finditer(code))
    if len(markers) != len(DIRECTIVE.findall(code)):
        return {}
    offsets = {}
    for i, m in enumerate(markers):
        key = m[1]
        stop = markers[i + 1].start() if i + 1 < len(markers) else len(code)
        if key in offsets or not code[m.end() : stop].strip():
            return {}
        offsets[key] = (m.start(), m.end(), stop)
    return offsets


def corrected_edit(response, combined):
    """Use an explicit full correction, never guess at overlapping partial patches."""
    blocks = list(re.finditer(r"```(?:lua|Lua)?[ \t]*\n([\s\S]*?)\n```", response))
    if len(blocks) != 2 or response[blocks[-1].end() :].strip():
        return combined
    first, second = blocks
    bridge = response[first.end() : second.start()]
    if not re.search(r"\b(corrected|replacement|instead|supersedes)\b", bridge, re.IGNORECASE):
        return combined
    original = sections(first[1])
    if original and original.keys() == sections(second[1]).keys():
        return second[1].strip()
    return combined


def apply(code, response, *, limit=3):
    """Do not accept a partial rewrite, a truncated file, or edits outside named blocks."""
    old = sections(code)
    edits = sections(response)
    if (
        not edits
        or not edits.keys() <= old.keys()
        or response[: next(iter(edits.values()))[0]].strip()
    ):
        raise ValueError("Expected edits to existing sections only")
    changes = {}
    for name, (_, a, b) in edits.items():
        _, start, end = old[name]
        body = response[a:b].rstrip()
        if body == code[start:end].rstrip():
            continue
        if not any(row.strip() and not row.lstrip().startswith("--") for row in body.splitlines()):
            raise ValueError("Empty section replacement")
        changes[name] = body
    if not 0 < len(changes) <= limit:
        raise ValueError(f"Expected 1 to {limit} changed sections, got {len(changes)}")
    for name, (_, a, b) in reversed(old.items()):
        if name in changes:
            code = code[:a] + changes[name] + code[a + len(code[a:b].rstrip()) :]
    return code, list(changes)


RULES = """Revision format overrides the initial generation format. Keep the complete original
program in mind, especially shared constants, names, function calls and supports. Return ONE
fenced lua block with ONLY the one to three changed sections. Start each with its exact original
-- @section identifier line followed by the entire new body of that section. No other text,
patch syntax, placeholders, new section IDs or unmodified blocks. Other sections will stay
byte-for-byte unchanged. Do not delete a section. Preserve all cross-section dependencies.
Resolve any physical failures first. If the current design works, make only high-impact changes
to the weakest visible features. Preserve successful sections. An edit must still assemble."""


def instructions(system):
    return (
        system.replace(
            "Output one fenced lua code block containing the COMPLETE executable program.", ""
        ).replace("Output only the finished program.", "")
        + "\n"
        + RULES
    )


def closeups(path, out, parts, limit=4):
    file = path / "feature-studies.json"
    if not file.exists():
        return
    groups = defaultdict(list)
    for p in parts:
        groups[p.section.split(" /")[0]].append(p)
    if len(groups) < 2:
        return
    features = json.loads(file.read_text())["features"]
    options = []
    for name, group in groups.items():
        terms = keywords(name)
        if not terms or len(group) < 2 or len(group) > len(parts) * 0.8:
            continue
        if any(p.part == "60607" for p in group):
            terms |= {"lattice", "diamond"}
        if any(p.part == "2417" for p in group):
            terms |= {"branch"}
        scores = []
        for f in features:
            primary, _ = feature_terms(dict(section=f["section"], detail=""))
            overlap = primary & terms
            if overlap:
                score = (
                    4 * len(overlap) + 2 * bool(f["references"]) + int(f["priority"] == "essential")
                )
                scores.append((score, f["id"]))
        if scores:
            scores.sort(key=lambda pair: -pair[0])
            options.append(
                (scores[0][0], name, [i for s, i in scores if s >= scores[0][0] - 2], group)
            )
    chosen = []
    seen = set()
    for _, name, ids, group in sorted(options, key=lambda x: -x[0]):
        if not set(ids) - seen:
            continue
        seen.update(ids)
        file = out / f"detail-{len(chosen) + 1}.png"
        yaw = 165 if re.search(r"\b(?:back|rear)\b", name, re.I) else 14
        # Frame the region but keep the rest of the actual build, including
        # any obstructing part. A hidden door must still look hidden.
        render(parts, (yaw, 10), size=360, framing=group).save(file)
        chosen.append(
            dict(
                section=name,
                ids=ids,
                parts=len(group),
                file=file.name,
                sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
            )
        )
        if len(chosen) >= limit:
            break
    write_json(out / "details.json", chosen)


def details(folder):
    path = folder / "details.json"
    return json.loads(path.read_text()) if path.exists() else []


def evidence(folder):
    for item in details(folder):
        yield say(
            f"Close-up of this same display for target IDs {item['ids']}. Only judge what is visible."
        )
        yield image_block(folder / item["file"], 360)
