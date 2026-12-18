import { gunzipSync, strFromU8 } from 'fflate';
import swatches from './ldrawColorSwatches.json';

export type PartNames = Readonly<Record<string, string>>;

let namesRequest: Promise<PartNames> | undefined;
export function loadPartsListNames(): Promise<PartNames> {
  namesRequest ??= fetch('/assets/parts-list/names.json.gz').then(async response => {
    if (!response.ok) throw new Error('Could not load LDraw part names.');
    const bytes = new Uint8Array(await response.arrayBuffer());
    return JSON.parse(strFromU8(bytes[0] === 0x1f && bytes[1] === 0x8b ? gunzipSync(bytes) : bytes));
  }).catch(error => { namesRequest = undefined; throw error; });
  return namesRequest;
}

export function partDisplayName(names: PartNames, id: string): string {
  return Object.hasOwn(names, id) ? names[id] : 'Uncatalogued part';
}

export function partType(name: string): string {
  if (/\b(?:slope|wedge)\b/i.test(name)) return 'Slopes & wedges';
  if (/\b(?:door|window|shutter|windscreen)\b/i.test(name)) return 'Doors & windows';
  if (/^brick \d+\s*x\s*\d+/i.test(name) && !/\b(?:round|arch|curve|corner)\b/i.test(name)) return 'Rectangular bricks';
  if (/^brick\b/i.test(name)) return 'Other bricks';
  if (/^baseplate\b/i.test(name)) return 'Baseplates';
  if (/^plate\b/i.test(name)) return 'Plates';
  if (/^tile\b/i.test(name)) return 'Tiles';
  if (/\btechnic\b/i.test(name)) return 'Technic';
  if (/\b(?:wheel|tyre|tire)\b/i.test(name)) return 'Wheels & tires';
  if (/\b(?:minifig|figure)\b/i.test(name)) return 'Figures & accessories';
  return 'Miscellaneous';
}

export function colorSwatch(id: number) {
  const [name, hex] = (swatches as Record<string, string[]>)[id] ?? [`LDraw ${id}`, undefined];
  return { value: String(id), name, hex };
}

export const partsListColors = Object.keys(swatches).map(Number).map(colorSwatch)
  .sort((first, second) => first.name.localeCompare(second.name));
