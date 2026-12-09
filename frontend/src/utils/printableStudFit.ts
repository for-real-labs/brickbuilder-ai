// The LDraw library uses a 16-sided, 6 LDU radius for standard studs.
// Keep the original rim at both ends so the cap, body and insertion lead-in still match.
const STUD_RADIUS = 6;
const GRIP_RADIUS = STUD_RADIUS + 0.08 / 0.4;
const unitCircle = Array.from({ length: 16 }, (_, i) => {
  const angle = i * Math.PI / 8;
  return [Math.cos(angle), Math.sin(angle)].map(value => Number(value.toFixed(4)));
});

function studWall() {
  const rings = [[0, STUD_RADIUS], [-1, GRIP_RADIUS], [-3, GRIP_RADIUS], [-4, STUD_RADIUS]];
  const point = (side: number, [y, radius]: number[]) => {
    const [x, z] = unitCircle[side % unitCircle.length];
    return [x * radius, y, z * radius].join(' ');
  };
  const faces: string[] = [];
  for (let band = 1; band < rings.length; band++) {
    for (let side = 0; side < unitCircle.length; side++) {
      const bottom = rings[band - 1];
      const top = rings[band];
      faces.push(`4 16 ${point(side, bottom)} ${point(side + 1, bottom)} ${point(side + 1, top)} ${point(side, top)}`);
    }
  }
  return faces.join('\n');
}

function isStandardOuterWall(line: string) {
  const fields = line.trim().split(/\s+/);
  if (fields.length !== 15 || fields[0] !== '1' || fields[1] !== '16'
      || !/^(?:p[\\/])?4-4cyli\.dat$/i.test(fields[14])) return false;
  const transform = fields.slice(2, 14).map(Number).join(' ');
  return transform === '0 0 0 6 0 0 0 -4 0 0 0 6'
    || transform === '0 -4 0 6 0 0 0 4 0 0 0 6';
}

/** Replace the outside wall of certified library studs, preserving hollow bores and mating sockets. */
export function applySnugStudFit(content: string) {
  let changed = false;
  const modified = content.split(/(?=^0[ \t]+FILE[ \t])/gim).map(section => {
    if (!/^0[ \t]+FILE[ \t]+(?:p[\\/])?stud(?:2a?)?\.dat[ \t]*\r?$/im.test(section)
        || !/^0\s+!LDRAW_ORG\s+Primitive\b/im.test(section)
        || !/^0\s+BFC\s+CERTIFY\s+CCW\b/im.test(section)) return section;
    const lines = section.split('\n');
    const wall = lines.findIndex(isStandardOuterWall);
    if (wall < 0) return section;
    lines[wall] = studWall();
    changed = true;
    return lines.join('\n');
  }).join('');
  if (!changed) throw new Error('This model has no supported standard studs. Use the separate STL parts download.');
  return modified;
}
