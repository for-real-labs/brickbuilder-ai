"""Serialize Nova occurrences, sharing the exact step mapping with build review."""
from __future__ import annotations

import heapq
import json
import math
import sys
from pathlib import Path

MAX_INSTANCES = 100_000
MAX_PARTS_PER_STEP = 5


class DisconnectedInstructions(ValueError):
    """No connected placement sequence exists for the supplied graph."""

    def __init__(self, message, *, remaining=()):
        super().__init__(message)
        self.remaining = remaining


def connection_neighbors(count, contacts):
    neighbors = [set() for _ in range(count)]
    for contact in contacts:
        a, b = contact['instances']
        if (type(a) is not int or type(b) is not int or not 0 <= a < count
                or not 0 <= b < count or contact['status'] not in ('confirmed', 'potential')):
            raise DisconnectedInstructions('Incomplete connector evidence')
        if a != b:
            neighbors[a].add(b)
            neighbors[b].add(a)
    return neighbors


def connection_groups(occurrences, contacts):
    """Sample each disconnected assembly so the agent can isolate and retest its mounts."""
    neighbors = connection_neighbors(len(occurrences), contacts)
    seen, groups = set(), []
    for index in range(len(occurrences)):
        if index in seen:
            continue
        stack = [index]
        seen.add(index)
        size = 0
        while stack:
            size += 1
            adjacent = neighbors[stack.pop()] - seen
            seen.update(adjacent)
            stack.extend(adjacent)
        groups.append((size, index))
    groups.sort(key=lambda group: (-group[0], group[1]))
    samples = []
    for size, index in groups[:50]:
        part = occurrences[index]
        samples.append({'size': size, 'occurrence': index, 'part': part.part_code[:80],
                        'section': part.path[-1].model.name[:120],
                        'position': [float(getattr(part.position, axis)) for axis in ('x', 'y', 'z')]})
    return {'group_count': len(groups), 'groups': samples}


def contact_axes(occurrences, contacts, parts):
    """Carry the matched connector axes into the construction evidence.

    Nova's geometry JSON records feature IDs but omits frames. Read those exact
    features from the cached part geometry, including reviewed Technic ports,
    and transform their axes to world space. No new contacts are inferred.
    """
    from ldraw_tools.technic import definition, local_features, canonical

    features, result = {}, []
    for contact in contacts:
        kinds = contact.get('kinds', [])
        axle = ('axle' in kinds and ('pin_hole' in kinds or 'axle_hole' in kinds)
                and all(fid and fid.startswith('technic:') for fid in contact.get('feature_ids', [])))
        if not axle and set(kinds) != {'stud', 'stud_receptacle'}:
            result.append(contact)
            continue
        axes, centres = [], []
        for index, feature_id in zip(contact['instances'], contact['feature_ids']):
            occurrence = occurrences[index]
            code = occurrence.part_code.casefold()
            if code not in features:
                local = parts.geometry(code)
                ports = list(local.connections)
                entry = definition(local)
                if entry is not None:
                    ports.extend(local_features(canonical(code), entry))
                features[code] = {feature.feature_id: feature for feature in ports}
            if feature_id not in features[code]:
                raise DisconnectedInstructions('Matched connector axis evidence is unavailable')
            feature = features[code][feature_id]
            axis = occurrence.matrix * feature.axis
            if axle:
                centres.append(occurrence.position + occurrence.matrix * feature.position)
            axes.append([float(axis.x), float(axis.y), float(axis.z)])
        enriched = dict(contact, axes=axes)
        if axle:
            male = kinds.index('axle')
            hole = centres[1 - male]
            enriched['shaft_station'] = sum(a * b for a, b in zip(axes[male], (hole.x, hole.y, hole.z)))
        result.append(enriched)
    return result


def stud_neighbors(occurrences, contacts):
    """Identify upright support/cover pairs with vertical matched connectors."""
    connection_neighbors(len(occurrences), contacts)
    above = [set() for _ in occurrences]
    below = [set() for _ in occurrences]

    def upright(occurrence):
        return all(math.isclose(occurrence.matrix.rows[row][1], value,
                                rel_tol=0, abs_tol=1e-6)
                   for row, value in enumerate((0, 1, 0)))

    for contact in contacts:
        kinds = contact.get('kinds')
        if kinds == ['stud', 'stud_receptacle']:
            lower, upper = contact['instances']
        elif kinds == ['stud_receptacle', 'stud']:
            upper, lower = contact['instances']
        else:
            continue
        axes = contact.get('axes')
        if axes is None or len(axes) != 2:
            raise DisconnectedInstructions('Matched connector axes are required for insertion review')
        if not all(len(axis) == 3 and all(math.isfinite(value) for value in axis) for axis in axes):
            raise DisconnectedInstructions('Invalid matched connector axes')
        if not all(math.isclose(axis[0], 0, abs_tol=1e-6)
                   and math.isclose(abs(axis[1]), 1, abs_tol=1e-6)
                   and math.isclose(axis[2], 0, abs_tol=1e-6) for axis in axes):
            continue
        if (upright(occurrences[lower]) and upright(occurrences[upper])
                and occurrences[lower].position.y > occurrences[upper].position.y + 1e-6):
            above[lower].add(upper)
            below[upper].add(lower)
    return above, below


def trapped_parts(index, placed, above, below):
    """Missing studded chains enclosed between index and an existing part."""
    def enclosed(direction):
        parents, found = {}, set()
        frontier = [index]
        while frontier:
            current = frontier.pop()
            for neighbor in direction[current]:
                if neighbor in placed:
                    if current != index:
                        found.add(current)
                else:
                    if neighbor not in parents:
                        parents[neighbor] = set()
                        frontier.append(neighbor)
                    if current != index:
                        parents[neighbor].add(current)
        frontier = list(found)
        while frontier:
            for parent in parents[frontier.pop()]:
                if parent not in found:
                    found.add(parent)
                    frontier.append(parent)
        return found
    return enclosed(above) | enclosed(below)


def shaft_stacks(contacts):
    """Index the measured positions of receivers along each reviewed axle."""
    shafts = {}
    for contact in contacts:
        if 'shaft_station' in contact:
            male = contact['kinds'].index('axle')
            shaft, receiver = contact['instances'][male], contact['instances'][1 - male]
            shafts.setdefault(shaft, []).append((contact['shaft_station'], receiver))
    by_receiver = {}
    for shaft, stack in shafts.items():
        by_receiver.setdefault(shaft, []).append((shaft, None, stack))
        for at, receiver in stack:
            by_receiver.setdefault(receiver, []).append((shaft, at, stack))
    return by_receiver


def trapped_on_shaft(index, placed, stacks):
    blocked = set()
    for shaft, at, stack in stacks.get(index, ()):
        if shaft != index and shaft not in placed:
            continue
        seated = [other for other, receiver in stack if receiver in placed]
        if at is not None:
            seated.append(at)
        if len(seated) > 1:
            low, high = min(seated), max(seated)
            blocked.update(receiver for other, receiver in stack
                           if low + 1e-6 < other < high - 1e-6 and receiver not in placed and receiver != index)
    return blocked


def baseplate_foundation(occurrences, geometry, parts):
    """Find upright receivers on the complete model's physical ground plane.

    Use rendered bounds, not part origins: wheel origins sit above the road,
    and a car's chassis receivers are above its tires. A receiver must be at
    the bottom surface and aligned to the baseplate's 20-LDU stud grid.
    """
    floor = float(geometry['bounds']['max'][1])
    if not math.isfinite(floor):
        raise DisconnectedInstructions('Invalid ground-plane evidence')
    foundation, cache = set(), {}
    grid_origin = None
    for index, occurrence in enumerate(occurrences):
        if not all(math.isclose(occurrence.matrix.rows[row][1], value, abs_tol=1e-6)
                   for row, value in enumerate((0, 1, 0))):
            continue
        code = occurrence.part_code.casefold()
        if code not in cache:
            cache[code] = parts.geometry(code)
        for feature in cache[code].connections:
            if feature.kind != 'stud_receptacle' or feature.occupied:
                continue
            point = occurrence.matrix * feature.position + occurrence.position
            axis = occurrence.matrix * feature.axis
            if (math.isclose(float(point.y), floor, rel_tol=0, abs_tol=1e-4)
                    and math.isclose(abs(float(axis.y)), 1, abs_tol=1e-6)
                    and math.isclose(float(axis.x), 0, abs_tol=1e-6)
                    and math.isclose(float(axis.z), 0, abs_tol=1e-6)):
                if grid_origin is None:
                    grid_origin = (float(point.x), float(point.z))
                if all(math.isclose((float(value) - origin) / 20,
                                    round((float(value) - origin) / 20), rel_tol=0, abs_tol=1e-6)
                       for value, origin in zip((point.x, point.z), grid_origin)):
                    foundation.add(index)
                    break
    return foundation


def validate_foundation(neighbors, foundation):
    """A display baseplate must never disguise a disconnected source model."""
    foundation = set(foundation)
    if any(type(index) is not int or not 0 <= index < len(neighbors) for index in foundation):
        raise DisconnectedInstructions('Invalid baseplate support evidence')
    if foundation:
        reached, frontier = {0}, [0]
        while frontier:
            for neighbor in neighbors[frontier.pop()] - reached:
                reached.add(neighbor)
                frontier.append(neighbor)
        if len(reached) != len(neighbors):
            raise DisconnectedInstructions('Model is disconnected without the display baseplate',
                                           remaining=sorted(set(range(len(neighbors))) - reached))
    return foundation


def connected_instruction_order(occurrences, contacts, foundation=()):
    """Grow an attached assembly without trapping an unplaced studded part.

    Seat verified ground receivers on the display baseplate first. Otherwise
    LDraw's positive Y points down, so start with the lowest part origin.
    Prefer lower placements, then authored order among safe attachments. A part
    can still attach from underneath a bridge while its lower support is absent. This checks upright
    stud sandwiches, not general insertion clearance or balance.
    """
    neighbors = connection_neighbors(len(occurrences), contacts)
    if not occurrences:
        raise DisconnectedInstructions('Missing physical placements')
    above, below = stud_neighbors(occurrences, contacts)
    stacks = shaft_stacks(contacts)
    foundation = validate_foundation(neighbors, foundation)
    seed = max(range(len(occurrences)), key=lambda i: (occurrences[i].position.y, -i))
    def priority(index):
        return (index not in foundation, -float(occurrences[index].position.y), index)
    seeds = foundation or {seed}
    frontier = [priority(index) for index in seeds]
    heapq.heapify(frontier)
    discovered, scheduled = set(seeds), set(seeds)
    waiting = [set() for _ in occurrences]
    placed, order = set(), []
    while frontier:
        _, _, index = heapq.heappop(frontier)
        scheduled.remove(index)
        blockers = trapped_parts(index, placed, above, below) | trapped_on_shaft(index, placed, stacks)
        if blockers:
            for middle in blockers:
                waiting[middle].add(index)
            continue
        order.append(index)
        placed.add(index)
        for candidate in waiting[index]:
            if candidate not in placed and candidate not in scheduled:
                heapq.heappush(frontier, priority(candidate))
                scheduled.add(candidate)
        for neighbor in neighbors[index]:
            if neighbor not in discovered:
                discovered.add(neighbor)
                heapq.heappush(frontier, priority(neighbor))
                scheduled.add(neighbor)
    if len(order) != len(occurrences):
        raise DisconnectedInstructions('Remaining pieces are disconnected or require a blocked placement',
                                       remaining=sorted(set(range(len(occurrences))) - placed))
    return order


def verify_instruction_order(order, contacts, occurrences, foundation=()):
    """Independently check every prefix for attachment and trapped parts."""
    neighbors = connection_neighbors(len(order), contacts)
    if sorted(order) != list(range(len(order))) or len(occurrences) != len(order):
        raise ValueError('Instruction order must contain every physical placement exactly once')
    foundation = validate_foundation(neighbors, foundation)
    above, below = stud_neighbors(occurrences, contacts)
    stacks = shaft_stacks(contacts)
    placed = set()
    for index in order:
        if index not in foundation and foundation - placed:
            raise DisconnectedInstructions('Place baseplate-supported pieces before building above them')
        if placed and index not in foundation and not neighbors[index].intersection(placed):
            raise DisconnectedInstructions('Placement requires a later connection; repair the model')
        # Deliberately validate the prefix directly rather than trust the
        # planner's incremental blocked-candidate queue.
        if trapped_parts(index, placed, above, below) or trapped_on_shaft(index, placed, stacks):
            raise DisconnectedInstructions('Placement closes over an unplaced supported part; repair the sequence')
        placed.add(index)


def instruction_assemblies(order, contacts, occurrences):
    """Group an upright support with the small underside assembly it unlocks.

    Keep the verified placement order. Only group consecutive descendants that
    have no connection to the earlier model, and whose connections to the group
    are all vertical studs above them. The support itself must seat on studs
    below it. This is connector evidence, not a general collision simulation.
    """
    neighbors = connection_neighbors(len(occurrences), contacts)
    above, below = stud_neighbors(occurrences, contacts)
    placed, assemblies = set(), {}
    cursor = 0
    while cursor < len(order):
        anchor = order[cursor]
        mounts = neighbors[anchor] & placed
        group = {anchor}
        end = cursor + 1
        if mounts and mounts <= below[anchor]:
            while end < len(order):
                candidate = order[end]
                attachments = neighbors[candidate] & group
                if (neighbors[candidate] & placed or not attachments
                        or not attachments <= above[candidate]):
                    break
                group.add(candidate)
                end += 1
                # Never split a larger dependent assembly just to meet the cap.
                if len(group) > MAX_PARTS_PER_STEP:
                    break
        if 1 < len(group) <= MAX_PARTS_PER_STEP:
            assemblies[cursor] = len(group)
            placed.update(group)
            cursor = end
        else:
            placed.add(anchor)
            cursor += 1
    return assemblies


def stud_mount_steps(occurrences, contacts, baseline, foundation):
    from stud_order import BlockedStudPlacement, StudMounts, merge_bench_steps

    studs = []
    for contact in contacts:
        kinds = contact.get('kinds', ())
        if set(kinds) == {'stud', 'stud_receptacle'}:
            male = kinds.index('stud')
            studs.append((contact['instances'][male], contact['instances'][1 - male], contact['axes'][male]))
    above, below = stud_neighbors(occurrences, contacts)
    stacks = shaft_stacks(contacts)
    try:
        mounts = StudMounts(len(occurrences), studs)
        order, bench = mounts.arrange(baseline, connection_neighbors(len(baseline), contacts), foundation,
                                      MAX_PARTS_PER_STEP, lambda i, p: trapped_parts(i, p, above, below)
                                      | trapped_on_shaft(i, p, stacks))
    except BlockedStudPlacement as exc:
        raise DisconnectedInstructions(str(exc)) from exc
    groups = merge_bench_steps(instruction_assemblies(order, contacts, occurrences), bench, order, mounts.supports)
    positions = {part: pos for pos, part in enumerate(order)}
    mounts_by_position = [{positions[j] for j in mounts.motion[i]} for i in order]
    return order, groups, mounts_by_position


def instruction_steps(occurrences, assemblies=None, mounts=()):
    """Keep small assemblies intact; otherwise retain authored boundaries and heights."""
    assemblies = assemblies or {}
    previous, previous_height, number, result, count = None, None, 0, [], 0
    assembly_end = -1
    step_start = 0
    for index, occurrence in enumerate(occurrences):
        path = occurrence.path
        depth = max((i for i, item in enumerate(path) if len(item.model.steps) > 1), default=0)
        key = (*[id(item.piece) for item in path[:depth]], id(path[depth].model), path[depth].local_step)
        height = float(occurrence.position.y)
        height_changed = previous_height is not None and not math.isclose(
            height, previous_height, rel_tol=0, abs_tol=1e-6)
        joins_this_step = mounts and any(step_start <= other < index for other in mounts[index])
        if (index in assemblies or index == assembly_end or
                (index >= assembly_end and (joins_this_step or key != previous or count == MAX_PARTS_PER_STEP or height_changed))):
            number += 1
            step_start = index
            count = 0
        if index in assemblies:
            assembly_end = index + assemblies[index]
        result.append(number)
        count += 1
        previous = key
        previous_height = height
    return result


def serialize_placements(original, occurrences, *, instructions=False, assemblies=None, mounts=()):
    from ldraw_tools.document import section_table, is_part

    lines = ['0 BrickBuilder construction export from LDraw Nova' if instructions else
             '0 BrickBuilder display export from LDraw Nova', '0 Name: model.ldr']
    assemblies = assemblies or {}
    steps = instruction_steps(occurrences, assemblies, mounts) if instructions else [1] * len(occurrences)
    previous = None
    for index, (occurrence, step) in enumerate(zip(occurrences, steps)):
        if instructions and previous is not None and step != previous:
            lines.append('0 STEP')
        previous = step
        if instructions and index in assemblies:
            lines.append('0 !BRICKBUILDER BUILD_TOGETHER')
        p = occurrence.position
        values = [p.x, p.y, p.z, *(number for row in occurrence.matrix.rows for number in row)]
        transform = ' '.join(format(float(number), '.12g') for number in values)
        lines.append(f'1 {occurrence.colour.code} {transform} {occurrence.reference}')
    if instructions and previous is not None:
        lines.append('0 STEP')
    parts = [section for section in section_table(original).values() if is_part(section)]
    if parts:
        lines.insert(0, '0 FILE model.ldr')
        for section in parts:
            lines.append('0 FILE ' + section.name)
            lines.extend(str(obj) for obj in section.objects)
    return '\n'.join(lines) + '\n'


def physical_occurrences(physical):
    occurrences = []
    for occurrence in physical.iter_occurrences():
        if len(occurrences) >= MAX_INSTANCES:
            raise ValueError('Nova model exceeds the display export placement limit')
        occurrences.append(occurrence)
    return occurrences


def require_valid_geometry(diagnostics, output):
    errors = [item for item in diagnostics if item.get('severity') == 'error']
    if errors:
        output.with_suffix('.review.json').write_text(json.dumps({
            'error': 'Validation failed; repair the reported parts before publication.',
            'diagnostics': errors[:50],
        }), encoding='utf-8')
        raise DisconnectedInstructions('Validation errors block publication')


def main():
    import sys
    import ldraw_tools.common as common
    import ldraw_tools.document as document

    instructions = '--instructions' in sys.argv
    publication = '--publication' in sys.argv
    source, output, library = map(Path, [arg for arg in sys.argv[1:] if arg not in {'--instructions', '--publication'}])
    common.CACHE = document.CACHE = output.parent / 'cache'
    parts = common.get_parts(library)
    if publication:
        from ldraw_tools.validation import validate_file
        original, diagnostics = validate_file(source, parts, assembly=True, instance_limit=MAX_INSTANCES)
        require_valid_geometry(diagnostics, output)
        if original is None:
            raise DisconnectedInstructions('Validation did not produce a model')
    else:
        original = document.parse_source(source)
    physical, physical_parts = document.physical_context(original, parts)
    occurrences = physical_occurrences(physical)
    assemblies, mounts = {}, ()
    if instructions:
        from ldraw_tools.geometry import analyze_geometry, profiles
        from material_collision import review_material
        from material_surfaces import exposed_overlaps, triangle_loader
        geometry = analyze_geometry(original, parts, contacts='all', detail='full',
                                    output_limit=MAX_INSTANCES, pair_limit=20, instance_limit=MAX_INSTANCES)
        require_valid_geometry(geometry['diagnostics'], output)
        if (geometry['complete'] is not True or geometry['contacts_checked'] is not True
                or geometry['contacts_truncated'] or geometry['instances_truncated']
                or geometry['occurrence_count'] != len(occurrences)
                or len(geometry['instances']) != len(occurrences)
                or geometry['contact_count'] != len(geometry['contacts'])):
            raise DisconnectedInstructions('Complete connector evidence is required to order instructions')
        collisions = review_material(occurrences, profiles())
        exposed_overlaps(occurrences, geometry['instances'], triangle_loader(physical_parts), collisions)
        if collisions:
            output.with_suffix('.review.json').write_text(json.dumps({
                'error': 'Solid parts overlap; repair the reported placements.',
                'diagnostics': collisions,
            }), encoding='utf-8')
            raise DisconnectedInstructions('Solid parts overlap')
        contacts = contact_axes(occurrences, geometry['contacts'], physical_parts)
        try:
            foundation = baseplate_foundation(occurrences, geometry, physical_parts)
            order = connected_instruction_order(occurrences, contacts, foundation)
            verify_instruction_order(order, contacts, occurrences, foundation)
            order, assemblies, mounts = stud_mount_steps(occurrences, contacts, order, foundation)
        except DisconnectedInstructions as exc:
            # Private repair evidence for the publication tool. Public API
            # failures still use the fixed message in the .error sidecar.
            output.with_suffix('.review.json').write_text(json.dumps({
                'error': str(exc), 'remaining_count': len(exc.remaining),
                **connection_groups(occurrences, contacts),
                'remaining_parts': [{'occurrence': index, 'part': occurrences[index].part_code,
                                     'position': [float(getattr(occurrences[index].position, axis))
                                                  for axis in ('x', 'y', 'z')]}
                                    for index in exc.remaining[:50]],
            }), encoding='utf-8')
            raise
        occurrences = [occurrences[index] for index in order]
    output.write_text(serialize_placements(original, occurrences, instructions=instructions,
                                          assemblies=assemblies, mounts=mounts), encoding='utf-8')


if __name__ == '__main__':
    try:
        main()
    except DisconnectedInstructions:
        # Fixed feedback only; no agent source or geometry report crosses the API.
        Path(sys.argv[2]).with_suffix('.error').write_text('Repair disconnected or blocked parts before opening instructions.')
        raise
