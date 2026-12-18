"""Extract part names and colour swatches from an installed LDraw library.

Run with: python3 frontend/scripts/build-parts-list-catalog.py ~/ldraw
"""
import gzip
import json
import re
import sys
from pathlib import Path


def build_catalog(library: Path, output: Path, color_file: Path) -> None:
    names = {}
    for part in sorted((library / 'parts').glob('*.dat')):
        part_id = part.stem.lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', part_id):
            continue
        with part.open(encoding='utf-8-sig', errors='replace') as source:
            header = source.readline().strip()
        if header.startswith('0 '):
            name = ' '.join(header[2:].lstrip('~_=').split())
            if name and not name.startswith(('!', 'Moved to ', 'Obsolete')):
                names[part_id] = name

    colors = {}
    pattern = r'^0 !COLOUR (\S+)\s+CODE\s+(\d+)\s+VALUE\s+(#[a-fA-F0-9]{6})\b'
    for name, code, value in re.findall(pattern, (library / 'LDConfig.ldr').read_text(encoding='utf-8-sig'), re.M):
        if code not in {'16', '24'}:
            colors[code] = [name.replace('_', ' '), value]

    if not names or not colors:
        raise ValueError('The LDraw library must contain parts and LDConfig.ldr')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(gzip.compress(json.dumps(names, separators=(',', ':')).encode(), mtime=0))
    color_file.write_text(json.dumps(colors, indent=2) + '\n')
    print(f'Indexed {len(names)} parts and {len(colors)} colours')


if __name__ == '__main__':
    frontend = Path(__file__).resolve().parents[1]
    build_catalog(Path(sys.argv[1]).expanduser(), frontend / 'public/assets/parts-list/names.json.gz',
                  frontend / 'src/utils/ldrawColorSwatches.json')
