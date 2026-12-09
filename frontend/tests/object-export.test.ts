import { expect, it } from 'vitest';
import { strFromU8, unzipSync } from 'fflate';
import { createObjectExport } from '../src/utils/objectExport';

const model = `0 FILE main.ldr
0 !COLOUR Red CODE 4 VALUE #C91A09 EDGE #333333
0 !COLOUR Blue CODE 1 VALUE #0055BF EDGE #333333
1 4 20 0 0 1 0 0 0 1 0 0 0 1 brick.dat
1 1 0 0 0 1 0 0 0 1 0 0 0 1 brick.dat
0 FILE brick.dat
0 !LDRAW_ORG Part
0 BFC CERTIFY CCW
3 16 0 0 0 20 0 0 0 -20 0
2 24 0 0 0 20 0 0`;
const read = (blob: Blob): Promise<ArrayBuffer> => new Promise((resolve, reject) => {
  const reader = new FileReader(); reader.onload = () => resolve(reader.result as ArrayBuffer); reader.onerror = reject; reader.readAsArrayBuffer(blob);
});

it('packages OBJ with linked MTL colors, transformed placements and no edge lines', async () => {
  const result = await createObjectExport(model, '../My model', 'obj');
  expect(result.filename).toBe('My_model_obj.zip');
  const zip = unzipSync(new Uint8Array(await read(result.blob)));
  const obj = strFromU8(zip['My_model.obj']);
  const mtl = strFromU8(zip['My_model.mtl']);
  expect(obj).toContain('mtllib My_model.mtl');
  expect(obj).toContain('v 16 0 0');
  expect(obj.match(/^f /gm)).toHaveLength(2);
  expect(obj).not.toMatch(/^l /m);
  for (const match of obj.matchAll(/^usemtl (.+)$/gm)) expect(mtl).toContain(`newmtl ${match[1]}`);
  expect(mtl.match(/^newmtl /gm)).toHaveLength(2);
  expect(Number(mtl.match(/Kd ([\d.]+)/)?.[1])).toBeCloseTo(201 / 255, 4);
});

it('exports binary STL at physical millimeter scale, Z-up and on the print bed', async () => {
  const result = await createObjectExport(model, 'Model', 'stl');
  expect(result.filename).toBe('Model.stl');
  const data = new DataView(await read(result.blob));
  expect(data.getUint32(80, true)).toBe(2);
  expect(data.byteLength).toBe(184);
  const points: number[][] = [];
  for (let face = 0; face < 2; face++) for (let v = 0; v < 3; v++) {
    points.push([0, 1, 2].map(axis => data.getFloat32(84 + face * 50 + 12 + v * 12 + axis * 4, true)));
  }
  expect(Math.max(...points.map(p => p[0])) - Math.min(...points.map(p => p[0]))).toBeCloseTo(16);
  expect(Math.min(...points.map(p => p[2]))).toBeCloseTo(0);
  expect(Math.max(...points.map(p => p[2]))).toBeCloseTo(8);
});

it('exports each placed part in its own centered STL, including parts inside submodels', async () => {
  const packed = `0 FILE main.ldr
0 !COLOUR Red CODE 4 VALUE #C91A09 EDGE #333333
1 4 20 40 60 1 0 0 0 1 0 0 0 1 assembly.ldr
1 4 -60 20 40 -1 0 0 0 1 0 0 0 1 brick.dat
0 FILE assembly.ldr
1 16 20 0 0 1 0 0 0 1 0 0 0 1 brick.dat
0 FILE brick.dat
0 !LDRAW_ORG Part
0 BFC CERTIFY CCW
1 16 0 0 0 1 0 0 0 1 0 0 0 1 detail.dat
3 16 0 0 0 20 0 0 0 -20 0
0 FILE detail.dat
0 !LDRAW_ORG Subpart
0 BFC CERTIFY CCW
3 16 0 0 0 0 -20 0 0 0 10`;
  const result = await createObjectExport(packed, '../My model', 'stl-parts');
  expect(result.filename).toBe('My_model_parts.zip');
  const files = unzipSync(new Uint8Array(await read(result.blob)));
  expect(Object.keys(files)).toEqual(['1_brick.stl', '2_brick.stl']);
  const normals: number[] = [];
  for (const bytes of Object.values(files)) {
    const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    expect(data.getUint32(80, true)).toBe(2);
    const points = Array.from({ length: 6 }, (_, i) => {
      const offset = 96 + Math.floor(i / 3) * 50 + (i % 3) * 12;
      return [0, 4, 8].map(axis => data.getFloat32(offset + axis, true));
    });
    expect(Math.min(...points.map(point => point[0]))).toBeCloseTo(-4);
    expect(Math.max(...points.map(point => point[0]))).toBeCloseTo(4);
    expect(Math.min(...points.map(point => point[2]))).toBeCloseTo(0);
    expect(Math.max(...points.map(point => point[2]))).toBeCloseTo(8);
    // The reflection shouldn't turn the face in the XZ plane inward.
    const faceNormals = [data.getFloat32(88, true), data.getFloat32(138, true)];
    normals.push(faceNormals.find(normal => Math.abs(normal) > 0.9) ?? 0);
  }
  expect(Math.abs(normals[0])).toBeCloseTo(1);
  expect(normals[1]).toBeCloseTo(normals[0]);
});

it('exports a self-contained GLB with materials, triangles and meter scaling', async () => {
  const result = await createObjectExport(model, 'Model', 'glb');
  const buffer = await read(result.blob);
  const data = new DataView(buffer);
  expect(data.getUint32(0, true)).toBe(0x46546c67);
  expect(data.getUint32(4, true)).toBe(2);
  expect(data.getUint32(8, true)).toBe(buffer.byteLength);
  const json = JSON.parse(strFromU8(new Uint8Array(buffer, 20, data.getUint32(12, true))));
  expect(json.materials).toHaveLength(2);
  expect(json.buffers[0].uri).toBeUndefined();
  expect(json.nodes.some((node: { matrix?: number[] }) => node.matrix && Math.abs(node.matrix[0] - 0.0004) < 1e-9)).toBe(true);
  expect(json.meshes.flatMap((mesh: { primitives: unknown[] }) => mesh.primitives)).toHaveLength(2);
});

it('rejects missing geometry and empty models rather than exporting incomplete files', async () => {
  await expect(createObjectExport('1 4 0 0 0 1 0 0 0 1 0 0 0 1 https://example.com/part.dat', 'Model', 'stl')).rejects.toThrow('missing packed');
  await expect(createObjectExport('0 Empty', 'Model', 'obj')).rejects.toThrow('No 3D geometry');
});

it('exports the shipped packed house model without external part requests', async () => {
  const { readFileSync } = await import('node:fs');
  const packed = readFileSync('public/assets/ldraw-generation-scenes/house.mpd', 'utf8');
  const result = await createObjectExport(packed, 'House', 'stl');
  const data = new DataView(await read(result.blob));
  expect(data.getUint32(80, true)).toBeGreaterThan(100);
  expect(data.byteLength).toBe(84 + 50 * data.getUint32(80, true));
  const archive = await createObjectExport(packed, 'House', 'stl-parts');
  const parts = unzipSync(new Uint8Array(await read(archive.blob)));
  expect(Object.keys(parts)).toHaveLength(packed.split(/^0 FILE parts\//m)[0].match(/^1 /gm)?.length ?? 0);
});

it('widens only the middle of standard studs in the snug parts download', async () => {
  const { readFileSync } = await import('node:fs');
  const library = readFileSync('public/assets/ldraw-generation-scenes/house.mpd', 'utf8');
  const packed = '0 FILE check.ldr\n0 !COLOUR Red CODE 4 VALUE #C91A09 EDGE #333333\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 parts/3003.dat\n'
    + library.slice(library.indexOf('0 FILE parts/'));
  const result = await createObjectExport(packed, 'check', 'stl-parts-snug');
  expect(result.filename).toBe('check_snug_parts.zip');
  const files = unzipSync(new Uint8Array(await read(result.blob)));
  expect(strFromU8(files['Print first.txt'])).toContain('100%');
  const bytes = files['1_3003.stl'];
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const widthAt = (z: number) => {
    const x: number[] = [];
    for (let face = 0; face < data.getUint32(80, true); face++) {
      for (let corner = 0; corner < 3; corner++) {
        const offset = 96 + face * 50 + corner * 12;
        if (Math.abs(data.getFloat32(offset + 8, true) - z) < 1e-4) x.push(data.getFloat32(offset, true));
      }
    }
    return Math.max(...x) - Math.min(...x);
  };
  expect(widthAt(0)).toBeCloseTo(16); // Outer shell.
  expect(widthAt(10)).toBeCloseTo(8 + 4.96); // 8 mm pitch, measured across two studs.
  expect(widthAt(11.2)).toBeCloseTo(8 + 4.8); // Insertion rim.
  await expect(createObjectExport(model, 'check', 'stl-parts-snug')).rejects.toThrow('no supported standard studs');
});

it('preserves the bore of a hollow stud and ignores other cylinder uses', async () => {
  const { applySnugStudFit } = await import('../src/utils/printableStudFit');
  const inner = '1 16 0 -4 0 4 0 0 0 4 0 0 0 4 p/4-4cyli.dat';
  const outer = '1 16 0 -4 0 6 0 0 0 4 0 0 0 6 p/4-4cyli.dat';
  const primitive = ['0 FILE p/stud2a.dat', '0 !LDRAW_ORG Primitive', '0 BFC CERTIFY CCW',
    '0 BFC INVERTNEXT', inner, outer.replaceAll(' ', '\t')].join('\r\n');
  const socket = ['0 FILE p/stud4.dat', '0 !LDRAW_ORG Primitive', '0 BFC CERTIFY CCW', outer].join('\n');
  const result = applySnugStudFit(primitive + '\r\n' + socket);
  expect(result).toContain('0 BFC INVERTNEXT\r\n' + inner);
  expect(result).toContain(socket);
  expect(result.match(/^4 16 /gm)).toHaveLength(48);
});
