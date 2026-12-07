import { VOXLoader, type Chunk } from 'three/examples/jsm/loaders/VOXLoader.js';

const gridLimit = 'Use a grid up to 65 cells per side with at most 100,000 voxels.';

export function validateGrid(text: string): string {
  if (text.length > 4 * 1024 * 1024) throw new Error(gridLimit);
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  const occupied = new Set<string>();
  for (const line of text.trim().split(/\r?\n/)) {
    if (!line.trim()) continue;
    const fields = line.trim().split(/\s+/);
    if (fields.length !== 6 || fields.some(value => !/^-?\d{1,7}$/.test(value))) throw new Error('Each XYZRGB row needs six integers: x y z r g b.');
    const values = fields.map(Number);
    if (values.slice(3).some(c => c < 0 || c > 255)) throw new Error('RGB values must be between 0 and 255.');
    const key = values.slice(0, 3).join(',');
    if (occupied.has(key)) throw new Error('The grid contains duplicate voxel coordinates.');
    occupied.add(key);
    for (let i = 0; i < 3; i++) {
      min[i] = Math.min(min[i], values[i]); max[i] = Math.max(max[i], values[i]);
      if (max[i] - min[i] >= 65 || Math.abs(values[i]) > 1_000_000) throw new Error(gridLimit);
    }
    if (occupied.size > 100_000) throw new Error(gridLimit);
  }
  if (!occupied.size) throw new Error('The grid is empty.');
  return text;
}

export async function readVoxelFile(file: File): Promise<string> {
  if (!file.size || file.size > 4 * 1024 * 1024) throw new Error('Choose a nonempty voxel file up to 4 MB.');
  if (/\.xyzrgb$/i.test(file.name)) return validateGrid(await file.text());
  if (!/\.vox$/i.test(file.name)) throw new Error('Choose a .vox or .xyzrgb file.');
  const buffer = await file.arrayBuffer();
  // VOX 200 preserves the version 150 single-model SIZE, XYZI and RGBA chunks.
  if (buffer.byteLength >= 8 && new DataView(buffer).getUint32(4, true) === 200) new DataView(buffer).setUint32(4, 150, true);
  let chunks;
  try { chunks = new VOXLoader().parse(buffer) as Chunk[] | undefined; } catch { throw new Error('Could not read this VOX file.'); }
  if (chunks?.length !== 1 || !chunks[0].data) throw new Error('Choose a single-model MagicaVoxel VOX file.');
  const { data, palette } = chunks[0];
  if (data.length / 4 > 100_000) throw new Error(gridLimit);
  const rows = [];
  for (let i = 0; i < data.length; i += 4) {
    const color = palette[data[i + 3]];
    rows.push([data[i], data[i + 1], data[i + 2], color & 255, (color >>> 8) & 255, (color >>> 16) & 255].join(' '));
  }
  return validateGrid(rows.join('\n'));
}
