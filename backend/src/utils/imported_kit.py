"""Read an imported model's physical BOM and estimate safe catalog substitutions."""
import csv
import io
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from fable_agent.ldraw import default_library_dir

from .ldraw_upload import MAX_PLACEMENTS
from .parts_catalog import PartsUnavailable, normalize_part_id

Inventory = dict[tuple[str, int], int]
LIBRARY_REFERENCE = re.compile(r'(?:parts/|p/)?(?:s/|8/|48/)?[a-z0-9][a-z0-9_-]{0,79}\.dat')
CUSTOM_GEOMETRY_COMMANDS = {'!TEXMAP', '!:', '!DATA', 'GHOST'}
LIBRARY_GEOMETRY_COMMANDS = CUSTOM_GEOMETRY_COMMANDS | {'BFC', '!COLOUR'}


def _reference_name(value: str) -> str:
    return value.strip().lower().replace('\\', '/')


def _library_name(reference: str) -> str:
    return reference.removeprefix('parts/').removeprefix('p/')


class _PackedLibrary:
    """Verify self-contained exports against the installed LDraw library."""

    def __init__(self, embedded: dict[str, list[str]]):
        self.root = default_library_dir()
        self.embedded = {}
        for name, lines in embedded.items():
            key = _library_name(name)
            if key in self.embedded:
                raise PartsUnavailable('Conflicting embedded part definitions need conversion')
            self.embedded[key] = (name, lines)
        self.paths: dict[str, Path | None] = {}
        self.verified: set[Path] = set()
        self.colors: set[tuple[str, ...]] | None = None

    def _path(self, reference: str) -> Path | None:
        if reference in self.paths:
            return self.paths[reference]
        if LIBRARY_REFERENCE.fullmatch(reference):
            candidates = (self.root / reference,) if reference.startswith(('parts/', 'p/')) else (
                self.root / 'parts' / reference, self.root / 'p' / reference)
            for candidate in candidates:
                if candidate.is_file():
                    self.paths[reference] = candidate
                    return candidate
        self.paths[reference] = None
        return None

    def _geometry_reference(self, reference: str) -> Path:
        path = self._path(reference)
        definition = self.embedded.get(_library_name(reference))
        if path is None or (definition and self._path(definition[0]) != path):
            raise PartsUnavailable('Custom or transformed geometry needs conversion')
        return path

    def _geometry(self, lines: list[str]) -> list[tuple]:
        geometry = []
        for line in lines:
            fields = line.split(None, 14)
            if not fields:
                continue
            if fields[0] == '1' and len(fields) == 15:
                geometry.append((*fields[:14], self._geometry_reference(_reference_name(fields[14]))))
            elif fields[0] in {'1', '2', '3', '4', '5'} or (
                fields[0] == '0' and len(fields) > 1 and fields[1].upper() in LIBRARY_GEOMETRY_COMMANDS
            ):
                geometry.append(tuple(line.split()))
        return geometry

    def check_definitions(self) -> None:
        # An embedded subpart can also shadow a dependency of a library part
        # whose own definition is absent from the export.
        for name, lines in self.embedded.values():
            path = self._path(name)
            if path is None:
                continue
            try:
                canonical = path.read_text(encoding='utf-8', errors='replace').splitlines()
            except OSError as exc:
                raise PartsUnavailable('Embedded part geometry could not be verified') from exc
            actual = self._geometry(lines)
            if not actual or actual != self._geometry(canonical):
                raise PartsUnavailable('Custom or transformed geometry needs conversion')
            self.verified.add(path)

    def check_part(self, reference: str) -> None:
        if _library_name(reference) in self.embedded and self._geometry_reference(reference) not in self.verified:
            raise PartsUnavailable('Custom or transformed geometry needs conversion')

    def check_colors(self, definitions: list[tuple[str, ...]]) -> None:
        if not definitions:
            return
        if self.colors is None:
            try:
                lines = (self.root / 'LDConfig.ldr').read_text(encoding='utf-8', errors='replace').splitlines()
            except OSError as exc:
                raise PartsUnavailable('Embedded colors could not be verified') from exc
            self.colors = {tuple(line.split()) for line in lines if line.split()[:2] == ['0', '!COLOUR']}
        if any(color not in self.colors for color in definitions):
            raise PartsUnavailable('Custom colors need conversion')


def imported_inventory(content: str) -> Inventory:
    sections = {'': []}
    current = ''
    custom_sections = set()
    color_definitions = defaultdict(list)
    embedded = {}
    for line in content.splitlines():
        fields = line.split(None, 14)
        if not fields:
            continue
        command = fields[1].upper() if fields[0] == '0' and len(fields) > 1 else ''
        if command == 'FILE':
            if len(fields) < 3:
                raise PartsUnavailable('Missing submodel name')
            current = _reference_name(line.split(None, 2)[2])
            if current in sections:
                raise PartsUnavailable('Duplicate submodel definition')
            sections[current] = []
            if current.endswith('.dat'):
                embedded[current] = []
            continue
        if command == 'NOFILE':
            current = ''
            continue
        if current in embedded:
            embedded[current].append(line)
            continue
        if command == '!COLOUR':
            color_definitions[current].append(tuple(line.split()))
        if command in CUSTOM_GEOMETRY_COMMANDS:
            custom_sections.add(current)
        if fields[0] == '0':
            continue
        if fields[0] == '1':
            if len(fields) != 15:
                raise PartsUnavailable('Invalid part placement')
            reference = _reference_name(fields[14])
            color = int(fields[1], 16 if fields[1].lower().startswith('0x') else 10)
            matrix = tuple(float(value) for value in fields[5:14])
            rows = (matrix[:3], matrix[3:6], matrix[6:])
            for i, row in enumerate(rows):
                if any(not abs(sum(x*y for x, y in zip(row, other)) - (i == j)) < 0.002
                       for j, other in enumerate(rows)):
                    custom_sections.add(current)
            sections[current].append((reference, color))
        elif fields[0] in {'2', '3', '4', '5'}:
            custom_sections.add(current)

    work = 0
    library = _PackedLibrary(embedded)
    library.check_definitions()

    @lru_cache(maxsize=32)
    def expand(name, inherited_color, depth):
        nonlocal work
        if depth >= 64:
            raise PartsUnavailable('Model nesting is too deep')
        if name.endswith('.dat') or name in custom_sections:
            raise PartsUnavailable('Custom or transformed geometry needs conversion')
        library.check_colors(color_definitions[name])
        inventory = Counter()
        total = 0
        for reference, color in sections[name]:
            color = inherited_color if color == 16 else color
            if reference in sections and not reference.endswith('.dat'):
                nested, size = expand(reference, color, depth + 1)
                total += size
                if total > MAX_PLACEMENTS:
                    raise PartsUnavailable('Expanded model is too large')
                work += len(nested)
                if work > 5 * MAX_PLACEMENTS:
                    raise PartsUnavailable('Expanded model is too complex')
                inventory.update(nested)
            else:
                if not reference.endswith('.dat'):
                    raise PartsUnavailable('Model contains a non-inventory reference')
                library.check_part(reference)
                total += 1
                if total > MAX_PLACEMENTS:
                    raise PartsUnavailable('Expanded model is too large')
                inventory[(normalize_part_id(reference), color)] += 1
        return inventory, total

    root = next((name for name in sections if name), '')
    if root and (sections[''] or '' in custom_sections):
        raise PartsUnavailable('Geometry outside the root model needs conversion')
    if root:
        library.check_colors(color_definitions[''])
    inventory, count = expand(root, 16, 0)
    if not count:
        raise PartsUnavailable('No physical parts to price')
    return dict(inventory)


@lru_cache(maxsize=1)
def color_values():
    with (Path(__file__).resolve().parents[2] / 'gobrick_colors.csv').open() as source:
        colors = {}
        for row in csv.DictReader(source):
            try:
                code = int(row['LDraw'].split()[0])
                value = row['RGB']
                if len(value) == 6:
                    colors[code] = tuple(int(value[i:i+2], 16) for i in (0, 2, 4))
            except (ValueError, IndexError):
                continue
    return colors


def estimated_inventory(inventory: Inventory, catalog) -> Inventory | None:
    """Keep exact pieces first, then look for close colors of the same part.

    Known mold variants are candidates for estimates only. Never quote a partial BOM.
    """
    def mold_family(part_id):
        # LDraw uses letter suffixes for mold variants; prints and arbitrary
        # IDs are not treated as dimensionally equivalent.
        match = re.fullmatch(r'(\d{3,7})[a-d]?', part_id)
        return match.group(1) if match else part_id

    by_family = defaultdict(list)
    for part in catalog.parts.values():
        if part.unit_price is not None and part.weight_kg is not None:
            by_family[mold_family(part.part_id)].append(part)
    colors = color_values()

    def distance(left, right):
        if left == right:
            return 0
        source = colors.get(left)
        if source is None and 0x2000000 <= left <= 0x2FFFFFF:
            source = ((left >> 16) & 255, (left >> 8) & 255, left & 255)
        target = colors.get(right)
        if source is None or target is None:
            return float('inf')
        return sum((a - b) ** 2 for a, b in zip(source, target))

    used, result, remainder = Counter(), Counter(), []
    for (part_id, color), quantity in inventory.items():
        part = catalog.parts.get((part_id, color))
        if part and part.unit_price is not None and part.weight_kg is not None and (
            part.max_quantity is None or used[part.sku] + quantity <= part.max_quantity
        ):
            used[part.sku] += quantity
            result[(part_id, color)] += quantity
        else:
            remainder.append((part_id, color, quantity))
    for part_id, color, quantity in remainder:
        candidates = by_family[mold_family(part_id)]
        for part in sorted(candidates, key=lambda part: (part.part_id != part_id,
                           distance(color, part.color_id), part.part_id, part.color_id)):
            if distance(color, part.color_id) == float('inf'):
                continue
            available = quantity if part.max_quantity is None else min(quantity, part.max_quantity - used[part.sku])
            used[part.sku] += available
            result[(part.part_id, part.color_id)] += available
            quantity -= available
            if quantity == 0:
                break
        if quantity:
            return None
    return {key: quantity for key, quantity in result.items() if quantity}


def fulfillment_csv(inventory: Inventory) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['LdrawId', 'LDrawColorId', 'Qty'])
    writer.writerows((f'{part}.dat', color, quantity) for (part, color), quantity in sorted(inventory.items()))
    return output.getvalue()
