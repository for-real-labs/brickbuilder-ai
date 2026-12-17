"""Optional catalogue checks for repeated assemblies expected to join two named sections."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import math
import re
from pathlib import Path

from ..kit import Placement
from ..ldraw import LDrawError, normalize_part_id


@dataclass(frozen=True)
class ConnectionTarget:
    aliases: list[str]
    members: list[str]
    first_anchor: list[str]
    second_anchor: list[str]
    instruction: str

    @classmethod
    def load(cls, path: Path):
        if not path.is_file():
            return None
        try:
            rule = cls(**json.loads(path.read_text(encoding="utf-8")))
            for terms in (rule.aliases, rule.members, rule.first_anchor, rule.second_anchor):
                if not isinstance(terms, list) or not terms or not all(isinstance(t, str) and t.strip() for t in terms):
                    raise ValueError("expected a nonempty list of terms")
            if not isinstance(rule.instruction, str) or not rule.instruction.strip():
                raise ValueError("missing construction instruction")
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid connection target in {path.name}: {exc}") from exc
        return rule

    def matches_request(self, request: str) -> bool:
        # Match a whole, unqualified request. A location, exclusion or second edit takes precedence.
        words = " ".join(request.lower().strip().rstrip(".!?").split())
        aliases = "|".join(re.escape(alias.lower()) for alias in self.aliases)
        member = rf"(?:(?:the|these) )?(?:{aliases})"
        return bool(re.fullmatch(rf"(?:please )?(?:(?:fix|repair|improve) {member}|"
                                 rf"make {member} (?:look )?(?:more realistic|better))", words))

    def sections(self, names):
        def matching(terms):
            return {name for name in names if any(re.search(r"\b" + re.escape(term) + r"\b", name, re.I)
                                                  for term in terms)}
        members = matching(self.members)
        first, second = matching(self.first_anchor) - members, matching(self.second_anchor) - members
        if len(members) == 1 and first and second and first.isdisjoint(second):
            return next(iter(members)), first, second
        return None


def _section_contacts(parts, edges):
    """For each connected group inside a section, count which other sections it directly touches."""
    adjacent = defaultdict(set)
    for a, b in edges:
        adjacent[a].add(b)
        adjacent[b].add(a)
    pending = set(range(len(parts)))
    patterns = defaultdict(Counter)
    while pending:
        start = pending.pop()
        section = parts[start].module
        queue, touching = [start], set()
        while queue:
            for neighbor in adjacent[queue.pop()]:
                other = parts[neighbor].module
                if other != section:
                    touching.add(other)
                elif neighbor in pending:
                    pending.remove(neighbor)
                    queue.append(neighbor)
        patterns[section][tuple(sorted(touching))] += 1
    return patterns


def measured_target(rules, source, checker):
    """Measure the selected flat LDraw once. Return first-round evidence and the persistent target."""
    parts = []
    module = "model"
    try:
        for line in source.splitlines():
            if line.startswith("0 // "):
                module = line[5:].strip()
            elif line.startswith("1 "):
                fields = line.split(maxsplit=14)
                if len(fields) != 15 or not fields[14].lower().endswith(".dat"):
                    return None
                pose = tuple(map(float, fields[2:14]))
                if not all(map(math.isfinite, pose)):
                    return None
                parts.append(Placement(normalize_part_id(fields[14]), int(fields[1], 0), pose[:3], pose[3:], module))
        names = {part.module for part in parts}
        candidates = [(rule, sections) for rule in rules if (sections := rule.sections(names))]
        if not candidates:
            return None
        edges = checker.measured_joint_pairs(parts)
    except (ValueError, LDrawError):
        return None
    patterns = _section_contacts(parts, edges)
    targets = []
    for rule, (section, first, second) in candidates:
        groups = patterns[section]
        attached = sum(n for anchors, n in groups.items() if first.intersection(anchors))
        missing = sum(n for anchors, n in groups.items()
                      if first.intersection(anchors) and second.isdisjoint(anchors))
        if missing * 2 > sum(groups.values()):
            targets.append(f"Edit target for this request: {section}. {attached} assemblies attach to "
                           f"{', '.join(sorted(first))}; {missing} of those have no measured contact with "
                           f"{', '.join(sorted(second))}. {rule.instruction}")
    if len(targets) != 1:
        return None
    lines = ["Starting model, measured connections. Counts group pieces joined within one named section "
             "by the other sections they directly touch."]
    for section, groups in sorted(patterns.items()):
        contacts = "; ".join(f"{n} to {(' + '.join(anchors) or 'no other section')}"
                             for anchors, n in groups.most_common())
        lines.append(f"{section}: {contacts}.")
    return {"summary": "\n".join(lines)[:1600], "target": targets[0]}
