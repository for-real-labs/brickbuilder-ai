"""Optional cross-subject library. Rebuild every recipe from trusted geometry."""

import hashlib
import re
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np

from . import export, mechanical, parts, physical, study_edits, study_tools
from .paths import write_json


@dataclass
class Module:
    source: str
    section: str
    pieces: list
    roots: int
    leaves: int
    indices: tuple
    tested_angles: tuple = ()

    @property
    def key(self):
        drawing = "\n".join(p.line() for p in self.pieces)
        return self.source + ":" + hashlib.sha256(drawing.encode()).hexdigest()[:16]

    def sockets(self):
        for p in self.pieces[: self.roots]:
            for point in parts.profile(p.part).sockets:
                yield np.rint(p.xyz + p.matrix @ point).astype(int)

    def describe(self):
        coords = np.array([p.xyz for p in self.pieces])
        return {
            "key": self.key,
            "section": self.section,
            "ids": [p.part for p in self.pieces],
            "indices": list(self.indices),
            "sockets": [s.tolist() for s in self.sockets()],
            "extent": np.round(np.ptp(coords, axis=0) / [20, 8, 20])
            .astype(int)
            .tolist(),
        }


def normalize(source, section, pieces, roots, leaves, indices=()):
    host = pieces[0]
    try:
        sockets = parts.profile(host.part).sockets
        if not len(sockets):
            return None
        frame = (
            host.matrix.T
            if roots == 1 and not np.isclose(host.matrix[1, 1], 1)
            else np.eye(3)
        )
        origin = host.xyz + host.matrix @ sockets[0]
        local = [
            replace(
                p,
                xyz=frame @ (p.xyz - origin),
                matrix=frame @ p.matrix,
                section="Assembly / " + section,
            )
            for p in pieces
        ]
        module = Module(source, section, local, roots, leaves, indices)
        if any(s[1] or s[0] % 20 or s[2] % 20 for s in module.sockets()):
            return None
        return module
    except (ValueError, KeyError):
        return None


def branches(model, report, graph):
    edges = report["joint_pairs"]
    adj = [set(row) for row in graph]
    for i, j in edges:
        adj[i].discard(j)
        adj[j].discard(i)
    for group in physical.components(adj):
        region = set(group)
        pairs = [(i, j) for i, j in edges if i in region and j not in region]
        if not pairs or (len(region) > 64 and len(pairs) < 2):
            continue
        hosts = sorted({j for i, j in pairs})
        front = {i for i, j in pairs}
        visited = set()
        order = hosts.copy()
        depth = 0
        while front:
            order.extend(sorted(front))
            visited.update(front)
            # Sample only the mounting layers of large paired loads.
            if len(region) > 64 and (len(order) > 64 or depth > 3):
                break
            if depth in (1, 2, 3) or visited == region:
                yield tuple(order), len(hosts), len(pairs)
            depth += 1
            front = set().union(*(adj[i] for i in front)) - visited


def tips(model, graph):
    """Cut short terminal sprays at a single parent. Preserve the carrier."""
    for root, row in enumerate(graph):
        if len(row) < 2 or not np.isclose(model[root].matrix[1, 1], 1):
            continue
        tips = [
            i
            for i in row
            if len(graph[i]) == 1 and model[i].part not in study_tools.BASIC
        ]
        if tips and len(tips) <= 8:
            yield (root, *sorted(tips)), 1, 0


@lru_cache(maxsize=32)
def extract(source):
    model, _ = study_edits.base(source)
    # Existing bearing keys hash donor-local coordinates. LDraw export rounds
    # world coordinates, which can perturb the final decimal after subtraction.
    # Recover native precision only for a byte-identical ordered drawing.
    from . import portfolio, premium_studies

    if source in premium_studies.CARS:
        native = premium_studies.construct(premium_studies.program(source, "")).parts
        if portfolio.fingerprint(native, ordered=True) == portfolio.fingerprint(
            model, ordered=True
        ):
            model = [
                replace(p, section=q.section)
                for p, q in zip(native, model, strict=True)
            ]
    return extract_model(source, model)


def extract_model(source, model):
    report, _, _, graph = physical.analyze(model)
    from .section_motion import pairs_of

    report["joint_pairs"] = list(pairs_of(model, report, graph).items())
    found = {}
    # Complete registered sections can travel as a rigid unit when the boundary
    # exposes a coplanar clutch. Other connection types use branches below.
    from . import portfolio

    for row in portfolio.catalog().values():
        if (
            row.get("parent") != "reviewed-" + source
            or not portfolio.catalog()[row["parent"]].get("replay_verified")
            or not 2 <= row.get("count", 0) <= 96
        ):
            continue
        region = [i for i, p in enumerate(model) if p.section == row["section"]]
        if len(region) != row["count"] or [
            model[i].line() for i in region
        ] != portfolio.placements(row):
            continue
        boundary = [i for i in region if any(j not in region for j in graph[i])]
        if not boundary:
            continue
        order = boundary + [i for i in region if i not in boundary]
        module = normalize(
            source,
            row["section"],
            [model[i] for i in order],
            len(boundary),
            0,
            tuple(i + 1 for i in order),
        )
        if module:
            found[module.key] = module
    for ids, roots, leaves in [*branches(model, report, graph), *tips(model, graph)]:
        pieces = [model[i] for i in ids]
        module = normalize(
            source, pieces[0].section, pieces, roots, leaves, tuple(i + 1 for i in ids)
        )
        if module:
            found.setdefault(module.key, module)
    return found


@lru_cache(maxsize=512)
def compose(number):
    """Construct a chain backwards from a requested accessory through its receivers."""
    if number not in mechanical.registry() or not study_tools.receiver(number):
        return None
    host, _ = study_tools.receiver(number)
    try:
        stack = study_tools.mount(
            number, parts.match(number, 0), parts.match(host, 0), 0, 0, 0, 0
        )
        return normalize("stock-" + number, export.title(number), stack, 1, 0)
    except (KeyError, ValueError):
        return None


def resolve(key):
    source = key.partition(":")[0]
    if source.startswith("rolling-"):
        from .connector_fit import rolling

        module = rolling(source[8:])
    elif source.startswith("review-"):
        from .assembly_library import snapshot

        module = snapshot().get(key)
    elif source.startswith("stock-"):
        module = compose(source[6:])
    elif source in study_edits.sources():
        module = extract(source).get(key)
    else:
        module = None
    if not module or module.key != key:
        raise ValueError("Unknown or changed assembly")
    return module


def place(module, origin, turn, color, mirror=False):
    rotation = parts.rotation(turn)
    reflection = np.diag([-1, 1, 1]) if mirror else np.eye(3)
    output = []
    for p in module.pieces:
        number = p.part
        if mirror:
            # Only substitute known opposite hands and X-symmetric rectangular parts.
            hands = {
                "41769": "41770",
                "41770": "41769",
                "41749": "41750",
                "41750": "41749",
            }
            if number not in hands and not any(
                number in group for group in parts.RECT.values()
            ):
                raise ValueError("No certified mirror for " + number)
            number = hands.get(number, number)
        c = color if color != 16 and color in parts.colors(number) else p.color
        output.append(
            replace(
                p,
                part=number,
                color=c,
                xyz=rotation @ reflection @ p.xyz + origin,
                matrix=rotation @ reflection @ p.matrix @ reflection,
            )
        )
    return output


def verified(model):
    try:
        report, _, order, _ = physical.analyze(model)
    except ValueError:
        return None
    if (
        report["exportable"]
        and not report["weak_links"]
        and report["assembly"]["replay_verified"]
    ):
        return report, order
    return None


def fixture(module):
    """Use a narrow support under each bearing, leaving overhangs free."""
    mounts = []
    for p in module.pieces[: module.roots]:
        sockets = parts.profile(p.part).sockets
        if not len(sockets):
            return []
        for s in sockets:
            pt = p.xyz + p.matrix @ s
            mounts.append(tuple(np.rint(pt).astype(int)))
    if not mounts:
        return []
    lo = np.min(mounts, axis=0)
    hi = np.max(mounts, axis=0)
    for number in sorted(
        parts.RECT["plate"], key=lambda n: len(parts.profile(n).sockets)
    ):
        for turn in ("B", "L"):
            base = parts.standard(number, 0, 0, -1, 0, turn)
            studs = [
                base.xyz + base.matrix @ s[:3] for s in parts.profile(number).studs
            ]
            if studs and np.all(np.ptp(studs, axis=0) >= hi - lo):
                return [replace(base, xyz=base.xyz + lo - np.min(studs, axis=0))]
    return []


def preflight(module):
    base = fixture(module)
    if not base:
        return False
    if verified(base + module.pieces):
        return True
    if not module.leaves and not module.source.startswith(("stock-", "rolling-")):
        return False
    # A cantilever needs ground clearance and a counterweight during bench tests.
    depth = max(int(max(p.xyz[1] for p in module.pieces) // 24) + 2, 3)
    if depth > 16:
        return False
    for i in range(depth):
        base.append(parts.standard("3004", 0, 0, -4 - 3 * i, 0))
    base.append(parts.standard("41539", -3, -4, -2 - depth * 3, 0))
    return bool(verified(base + module.pieces))


def words(text):
    return set(re.findall("[a-z]{3,}", text.lower())) - {
        "the",
        "with",
        "and",
        "for",
        "from",
    }


def rank(prompt, rows):
    """Score physical requirements across domains. No subject-to-donor mappings."""
    terms = words(prompt)
    functions = {
        "tail articulated sweeping spiked trailing": {"60471", "44567b"},
        "open lid opening hinged hinge folding pivot": {"3937", "48336"},
        "articulated joint arms legs movable gripping": {
            "14417",
            "22890",
            "14418",
            "2429",
            "60897",
            "61252",
        },
        "delicate branches veins branching fine thin": {
            "2417",
            "2423",
            "30374",
            "15712",
            "3062b",
        },
    }

    def score(r):
        labels = words(r["section"]) - {"long", "main", "and"}
        ids = r["ids"]
        matches = sum(
            len(words(k) & terms) for k, v in functions.items() if ids[0] in v
        )
        return (
            3 * matches + 2 * len(terms & labels),
            int(4 <= len(ids) <= 24),
            -abs(len(ids) - 7),
        )

    used = set()
    for row in sorted(rows, key=score, reverse=True):
        signature = (row["key"].split(":")[0], row["section"], row["ids"][0])
        if not score(row)[0] or signature in used:
            continue
        used.add(signature)
        yield row


def inventions(prompt):
    from . import ldraw, stock_choices

    if not (ldraw.LIB / "LDConfig.ldr").is_file():
        return

    terms = words(prompt)
    for group in [
        "veins branching branch rod bar plant stem twig",
        "wheel tyre tire spare rim",
        "gripping claw clip hand",
        "spiked tail horn blade spike",
        "gold treasure jewel lock",
    ]:
        if terms & words(group):
            terms.update(words(group))
    choices = [n for n in mechanical.registry() if study_tools.receiver(n)]

    def score(n):
        chain = study_tools.receiver(n)
        return (
            len(terms & words(export.title(n))) + 2 * bool(chain[1]),
            stock_choices.priority(n),
        )

    used = set()
    for n in sorted(choices, key=score, reverse=True)[:100]:
        if not terms & words(export.title(n)):
            continue
        module = compose(n)
        if not module or module.section in used:
            continue
        if preflight(module):
            used.add(module.section)
            yield module.describe()
        if len(used) >= 4:
            break


def guidance(design, index, *, choices=None):
    import json

    rows = json.loads(index.read_text()) if choices is None else []
    prompt = design.o.prompt
    goals = " ".join(f.get("section", "") for f in design.target or [])
    selected = (
        list(rank(prompt + " " + goals, rows))[:6] if choices is None else choices
    ) + list(inventions(prompt))
    write_json(design.path / "assembly-options.json", selected)
    if not selected:
        return ""
    lines = []
    for row in selected:
        seats = [(x // 20, z // 20) for x, y, z in row["sockets"]]
        lines.append(
            f"{row['key']} {row['section']}: {len(row['ids'])} parts {','.join(row['ids'][:6])}; anchor studs XZ {seats[:12]}; center span XYZ {row['extent']}."
        )
    return (
        """EXECUTABLE CROSS-SUBJECT ASSEMBLIES. Plan the feature needing a real mechanism FIRST. Actively use graft when a candidate fits. Build a sound connected core with exposed studs for it. Call graft("key",x,z,y,color,"B") at the end of your program, up to four. Coordinates ALWAYS in stud grid x,z and positive height y in plates (LDraw X/20,Z/20,-Y/8), including editStudy. First socket sits at that stud. 16 preserves colors. B original, L/R/F quarter/half turns when supported. The solver tries nearby seats within two studs and shorter attached variants then keeps the core on failure. Each graft includes the full attached geometry. Do not duplicate it or fill its clearance. Use multiple assemblies or assemble new details around it. Keep needed existing mechanisms if they already do the job. Keep other mandatory source edits. Suggested modules below have been replayed on test stands. Orientations and fit in context still need checking.\n"""
        + "\n".join(lines)
    )


def positions(model, point, module, turn):
    surfaces = study_edits.surfaces(model)
    sites = {
        (x, y, z)
        for (y, _, _), grid in surfaces.items()
        for (x, z), (_, covers) in grid.items()
        if not covers
    }
    nearby = sorted(
        (p for p in sites if max(abs(np.subtract(p, point))) <= 40),
        key=lambda p: (sum(abs(np.subtract(p, point))), p),
    )
    for heading in dict.fromkeys([turn, "B", "F", "L", "R"]):
        offsets = [parts.rotation(heading) @ s for s in module.sockets()]
        for p in nearby:
            if all(tuple(p + d) in sites for d in offsets):
                yield p, heading


def alternate(module, placed, preferred=None):
    """Rigid displacement of an entire moving payload, including paired bearings."""
    if not module.leaves:
        return
    host = placed[0]
    leaf = placed[module.roots]
    from .connector_fit import rotations

    for angles, other in rotations(host, leaf, preferred):
        transform = other.matrix @ leaf.matrix.T
        moving = [
            replace(
                p,
                xyz=other.xyz + transform @ (p.xyz - leaf.xyz),
                matrix=transform @ p.matrix,
            )
            for p in placed[module.roots :]
        ]
        yield angles, placed[: module.roots] + moving


def sizes(module):
    yield module
    if module.leaves and module.source in study_edits.sources():
        options = extract(module.source).values()
        shorter = [
            m
            for m in options
            if len(m.indices) < len(module.indices)
            and module.indices[: len(m.indices)] == m.indices
            and m.roots == module.roots
        ]
        yield from sorted(shorter, key=lambda m: -len(m.indices))


def customize(module, option):
    """Only permit edits backed by measured donor variants or equivalent mounts."""
    if not option:
        return module
    if option == "mirror":
        return replace(module, pieces=place(module, np.zeros(3), "B", 16, True))
    if (
        option in ("longer", "shorter")
        and module.leaves
        and module.source in study_edits.sources()
    ):
        candidates = extract(module.source).values()
        for candidate in sorted(
            candidates, key=lambda m: abs(len(m.indices) - len(module.indices))
        ):
            if (len(candidate.indices) > len(module.indices)) != (option == "longer"):
                continue
            size = min(len(candidate.indices), len(module.indices))
            if (
                candidate.roots == module.roots
                and candidate.indices != module.indices
                and candidate.indices[:size] == module.indices[:size]
            ):
                return candidate
    if option.startswith("swap:") and module.source.startswith("stock-"):
        number = option[5:]
        alternative = compose(number)
        if alternative and [p.line() for p in module.pieces[:-1]] == [
            p.line() for p in alternative.pieces[:-1]
        ]:
            return alternative
    raise ValueError("No compatible assembly variant")


def fits(model, module, point, turn):
    from itertools import islice

    for candidate in sizes(module):
        for origin, heading in islice(positions(model, point, candidate, turn), 3):
            yield candidate, origin, heading


def install(draft, requests):
    from .connector_fit import placements

    if len(requests) > 4:
        raise ValueError("At most four grafts")
    actions = []
    alternates = []
    for cmd in requests:
        option = ""
        if len(cmd) == 8 and isinstance(cmd[-1], str):
            cmd, option = cmd[:-1], cmd[-1]
        match cmd:
            case ["graft", str(key), int(x), int(z), int(y), int(c), str(turn)] if (
                turn in ("B", "F", "L", "R")
            ):
                if (
                    max(abs(x), abs(z), abs(y)) > 4000
                    or c not in parts.palette()
                    or c == 24
                ):
                    raise ValueError("Invalid assembly placement")
            case _:
                raise ValueError("Expected graft(key,x,z,y,color,turn)")
        module = customize(resolve(key), option)
        record = {"key": key, "section": module.section, "installed": False, "tried": 0}
        if option:
            record["option"] = option
        actions.append(record)
        if not draft.ready():
            record["reason"] = "Core failed verification"
            continue
        if len(draft.parts) + len(module.pieces) > 8000:
            raise ValueError("Assembly exceeds model limit")
        for chosen, origin, heading, group, extra in placements(
            draft.parts, module, (20 * x, -8 * y, 20 * z), turn, c
        ):
            module = chosen
            record["tried"] += 1
            add = extra + group
            trial = draft.parts + add
            if len(trial) > 8000:
                continue
            check = verified(trial)
            if not check or any(not verified(alt + add) for alt in alternates):
                continue
            pose = None
            for angles, other in alternate(module, group):
                candidate = draft.parts + extra + other
                if verified(candidate):
                    from .section_motion import pairs_of, sampled_path

                    report, _, _, graph = physical.analyze(trial, planning=False)
                    start = len(trial) - len(group) + module.roots
                    moving = list(range(start, len(trial)))
                    mounts = {
                        i: j
                        for i, j in pairs_of(trial, report, graph).items()
                        if start <= i < start + module.leaves and j < start
                    }
                    if len(mounts) != module.leaves:
                        continue
                    crossing = {(i, j) for i in moving for j in graph[i] if j < start}
                    if crossing != set(mounts.items()):
                        continue
                    samples = sampled_path(trial, moving, mounts, candidate)
                    if samples < 0:
                        continue
                    record["samples"] = samples
                    pose = candidate
                    record["angles"] = angles
                    break
            if (
                pose is None
                and module.leaves
                and group[module.roots].part
                in ("44567b", "3938", "60470a", "26047", "14418", "3679")
            ):
                continue
            alternates = [a + add for a in alternates]
            if pose:
                alternates.append(pose)
            report, order = check
            first = len(draft.parts)
            # Attribute the physical host, independent of intended target labels.
            contacts = physical.analyze(trial, planning=False)[3]
            record["target"] = sorted(
                {
                    trial[j].section
                    for i in range(first, len(trial))
                    for j in contacts[i]
                    if j < first
                }
            )
            for k in ("study_adaptation", "figure_adaptation"):
                if k in draft.report:
                    report[k] = draft.report[k]
            draft = replace(draft, parts=trial, report=report, order=order, raw=trial)
            record.update(
                resolved=module.key,
                donor=module.source,
                donor_section=module.section,
                installed=True,
                origin=list(map(float, origin)),
                adapters=[p.part for p in extra],
                heading=heading,
                pieces=[p.line() for p in add],
                source_indices=list(module.indices),
            )
            break
        if not record["installed"]:
            record["reason"] = "No verified mount near requested stud"
    draft.report["assembly_transfers"] = actions
    return draft


def proposals(folder):
    """Private review candidates only. Never promote generated geometry on its own."""
    from . import audit, ldraw

    audit.verify(folder)
    model = ldraw.load(folder / "model.ldr")
    for module in extract_model("candidate", model).values():
        if preflight(module):
            yield {**module.describe(), "drawing": [p.line() for p in module.pieces]}


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--publish-index", action="store_true")
    parser.add_argument(
        "--review", type=Path, help="Export proposals from an audited final folder"
    )
    args = parser.parse_args()
    if args.review:
        write_json(args.output, list(proposals(args.review)))
        return
    rows = []
    for source in study_edits.sources():
        found = extract(source)
        valid = [module.describe() for module in found.values() if preflight(module)]
        rows.extend(valid)
        print(source, len(found), len(valid), flush=True)
    write_json(args.output, rows)
    if args.publish_index:
        from .opportunities import publish

        publish(rows)


if __name__ == "__main__":
    main()
