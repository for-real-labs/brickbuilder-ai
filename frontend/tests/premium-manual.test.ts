import { afterEach, expect, it, vi } from 'vitest';
import { Box3, Vector3 } from 'three';
import { LDrawParser } from '../src/utils/ldrawParser';
import { bookletParts } from '../src/utils/booklet/createBooklet';
import { above, angle, chooseAngle, extent, manualParts, raster, type Part } from '../src/utils/booklet/manualArt';
import { arrowTarget, premiumManual } from '../src/utils/booklet/premiumManual';

const brick = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 block.dat';
const mount = '1 16 0 0 0 1 0 0 0 1 0 0 0 1 Assembly-1.ldr';
const guide = ['0 FILE premium.ldr', '0 Pip Premium', brick, '0 STEP', mount,
  '0 !BRICKBUILDER APPROACH 1 0 0', '0 STEP', '0 FILE Assembly-1.ldr', brick, '0 STEP',
  '0 !BRICKBUILDER APPROACH 0 0.6 -0.8', brick, '0 STEP', '0 NOFILE'].join('\n');

afterEach(() => vi.restoreAllMocks());

it('keeps the mount separate from its bench steps and charges each physical piece once', () => {
  const model = LDrawParser.parseLDRContent(guide);
  const { pieces, steps } = bookletParts(model);
  expect(model.steps.map(step => step.view!.approach)).toEqual([undefined, undefined, [0, 0.6, -0.8], [1, 0, 0]]);
  expect(model.steps[3].view).toMatchObject({ attachments: ['Assembly-1'], firstAdded: 1, end: 3 });
  expect(steps[3]).toEqual([]);
  expect(pieces[0].quantity).toBe(3);
  const malformed = LDrawParser.parseLDRContent('0 !BRICKBUILDER APPROACH 0 0 0\n' + brick);
  expect(malformed.steps[0].view!.approach).toBeUndefined();
});

const face = (z: number): Part => {
  const vertices = new Float32Array([-10,-10,z, 10,-10,z, 10,10,z, -10,-10,z, 10,10,z, -10,10,z]);
  return { vertices, paints: new Uint32Array([0xff0000, 0xff0000]), box: new Box3().setFromArray(vertices) };
};

it('uses depth for the tip, reveals a hidden placement in a cutaway, and spaces arrows apart', () => {
  const camera = angle(0,0,-1);
  const parts = [face(-1), face(1)];
  const bounds = extent(parts,0,2,camera);
  const render = (cutaway: boolean) => raster(parts,0,1,2,camera,bounds,180,180,1.5,0xffffff,cutaway);
  const hidden = render(false);
  expect(arrowTarget(hidden,1,2,180,hidden.map(bounds),above,camera)).toBeUndefined();
  const visible = render(true);
  const first = arrowTarget(visible,1,2,180,visible.map(bounds),above,camera)!;
  const second = arrowTarget(visible,1,2,180,visible.map(bounds),above,camera,[first])!;
  expect(visible.ids[first.y*180+first.x]).toBe(1);
  expect(first.y).toBe(30);
  expect(Math.abs(second.x-first.x)).toBeGreaterThan(30);
  expect(first.v).toBe(-1);
});

it('moves to the insertion side for an underside mount', () => {
  const view = { scope: { name: '', start: 0, end: 2 }, firstAdded: 1, end: 2, rootStep: 2, attachments: [] };
  const parts = [face(1),face(2)];
  const before = chooseAngle(parts,view,above);
  const after = chooseAngle(parts,view,above.clone().negate(),before);
  expect(before.eye.y).toBeLessThan(0);
  expect(after.eye.y).toBeGreaterThan(0);
});

it('bounds the last color group of a patterned part in the tray and build', async () => {
  const content = [
    '0 !COLOUR Red CODE 4 VALUE #C91A09 EDGE #333333',
    '0 !COLOUR White CODE 15 VALUE #FFFFFF EDGE #333333',
    brick, '0 FILE block.dat', '0 Printed tile', '0 !LDRAW_ORG Part',
    '0 BFC CERTIFY CCW', '3 16 -10 0 -10 10 0 -10 10 0 10', '3 15 -10 0 -10 10 0 10 -10 0 10',
  ].join('\n');
  // Fail at the first invalid vertex if an unbounded group reaches the loop again.
  const read = Vector3.prototype.fromBufferAttribute;
  vi.spyOn(Vector3.prototype, 'fromBufferAttribute').mockImplementation(function (this: Vector3, attr, i) {
    if (i >= attr.count) throw new Error('Vertex outside the printed mesh');
    return read.call(this, attr, i);
  });
  const { parts, examples } = await manualParts(content, 1, new Set([0]), new AbortController().signal);
  for (const mesh of [parts[0], examples.get(0)!]) {
    expect(mesh.vertices).toHaveLength(18);
    expect(mesh.vertices.every(Number.isFinite)).toBe(true);
    expect(mesh.paints).toHaveLength(2);
    expect(new Set(mesh.paints).size).toBe(2);
    expect(mesh.box.getSize(new Vector3()).toArray()).toEqual([20, 0, 20]);
  }
});

it('prints two steps per sheet with a numbered build range, mount, arrows and inventory', async () => {
  const repeated = guide.replace('0 FILE Assembly-1.ldr', [
    '0 FILE Assembly-1.ldr', '0 !BRICKBUILDER COPY 2 4', '0 !BRICKBUILDER ORIENTATION -1 0 0 0 1 0 0 0 -1',
  ].join('\n'));
  const model = LDrawParser.parseLDRContent(repeated, 'Bench test');
  const content = [brick,brick,brick,'0 FILE block.dat','0 Block','0 !LDRAW_ORG Part',
    '3 16 -10 -10 0 10 -10 0 10 10 0'].join('\n');
  vi.spyOn(HTMLCanvasElement.prototype,'getContext').mockReturnValue({
    createImageData: (w: number,h: number) => ({ data: new Uint8ClampedArray(w*h*4) }),
    putImageData: vi.fn(),
  } as unknown as CanvasRenderingContext2D);
  vi.spyOn(HTMLCanvasElement.prototype,'toBlob').mockImplementation(done => {
    // Minimal JPEG frame for jsPDF's dimension reader. Raster contents are tested above.
    const frame = [255,216,255,192,0,17,8,0,1,0,1,3,1,17,0,2,17,0,3,17,0,255,217];
    done({arrayBuffer: async () => new Uint8Array(frame).buffer} as Blob);
  });
  const pdf = await premiumManual({ model, content, url: '', colors: new Map(), names: new Map(),
    progress: vi.fn(), signal: new AbortController().signal }, bookletParts(model));
  expect(pdf.getNumberOfPages()).toBe(4);
  const pages = pdf.internal.pages.flat().join('\n');
  expect(pages).toContain('Steps 2-3');
  expect(pages).toContain('Attach Assembly  2/4');
  expect(pages).toContain('2 of 4');
  expect(pages).toContain('Face 180');
  expect(pages).toContain('PARTS INVENTORY');
  expect(pages).toContain('3x');
  expect(pages).not.toContain('undefined');
});
