import { Box3, Matrix4, Mesh, Vector3, type Group, type Object3D } from 'three';
import { LDrawLoader } from 'three/examples/jsm/loaders/LDrawLoader.js';
import { LDrawConditionalLineMaterial } from 'three/examples/jsm/materials/LDrawConditionalLineMaterial.js';
import { disposeLDrawScene } from '../instancedLDraw';
import type { InstructionView } from '../instructionAssembly';

// Coordinates stay in LDraw space (+Y down). The locator box, zoom, and
// approach arrow use the same projection as the printed triangles.
export type Rect = { x: number; y: number; w: number; h: number };
export type Part = { vertices: Float32Array; paints: Uint32Array; box: Box3 };
export type Angle = ReturnType<typeof angle>;
export const above = new Vector3(0, -1, 0);

export function angle(x: number, y: number, z: number) {
  const eye = new Vector3(x, y, z).normalize();
  const right = new Vector3(-z, 0, x).normalize();
  return { eye, right, down: right.clone().cross(eye) };
}
export const front = angle(0.63, -0.62, -1);
const angles = [front, angle(-0.63, -0.62, -1), angle(-0.63, -0.62, 1), angle(0.63, -0.62, 1),
  angle(0.24, -1.65, -1), angle(-0.24, -1.65, 1)];
angles.push(...angles.map(({ eye }) => angle(eye.x, -eye.y, eye.z)));

function partGeometry(object: Object3D, transform: Matrix4): Part {
  const xyz: number[] = [], paint: number[] = [];
  const point = new Vector3();
  const box = new Box3();
  object.traverse(mesh => {
    if (!(mesh instanceof Mesh)) return;
    const geometry = mesh.geometry, positions = geometry.getAttribute('position');
    const basis = new Matrix4().multiplyMatrices(transform, mesh.matrixWorld);
    const count = geometry.index?.count ?? positions.count;
    const groups = Array.isArray(mesh.material) ? geometry.groups
      : [{ start: 0, count, materialIndex: 0 }];
    for (const group of groups) {
      const mat = Array.isArray(mesh.material) ? mesh.material[group.materialIndex ?? 0] : mesh.material;
      const color = mat.color.getHex();
      // LDrawLoader uses Infinity for the last color group of a printed part.
      const end = Math.min(count, group.start + group.count);
      for (let i = group.start; i < end; i++) {
        point.fromBufferAttribute(positions, geometry.index ? geometry.index.getX(i) : i).applyMatrix4(basis);
        box.expandByPoint(point);
        xyz.push(point.x, point.y, point.z);
        if (i % 3 === 0) paint.push(color);
      }
    }
  });
  if (box.isEmpty()) throw new Error('Missing manual part geometry');
  return { vertices: new Float32Array(xyz), paints: new Uint32Array(paint), box };
}

export async function manualParts(content: string, count: number, tray: Set<number>, signal: AbortSignal) {
  const loader = new LDrawLoader().setConditionalLineMaterial(LDrawConditionalLineMaterial);
  const root = await new Promise<Group>((resolve, reject) => loader.parse(content, resolve, reject));
  try {
    if (!count || root.children.length !== count) throw new Error('The packed file does not match the manual.');
    root.updateMatrixWorld(true);
    const examples = new Map<number, Part>();
    const parts = root.children.map((child, i) => {
      signal.throwIfAborted();
      if (tray.has(i)) examples.set(i, partGeometry(child, child.matrixWorld.clone().invert()));
      return partGeometry(child, new Matrix4());
    });
    return { parts, examples };
  } finally {
    disposeLDrawScene(root);
  }
}

export function project(box: Box3, view: Angle): Rect {
  const center = box.getCenter(new Vector3()), size = box.getSize(new Vector3());
  const width = (axis: Vector3) => Math.abs(axis.x)*size.x + Math.abs(axis.y)*size.y + Math.abs(axis.z)*size.z;
  const w = width(view.right), h = width(view.down);
  return { x: center.dot(view.right) - w/2, y: center.dot(view.down) - h/2, w, h };
}

export function extent(parts: Part[], start: number, end: number, view: Angle): Rect {
  let x = Infinity, y = Infinity, right = -Infinity, bottom = -Infinity;
  for (let i = start; i < end; i++) {
    const b = project(parts[i].box, view);
    x = Math.min(x, b.x); y = Math.min(y, b.y);
    right = Math.max(right, b.x + b.w); bottom = Math.max(bottom, b.y + b.h);
  }
  return { x, y, w: right - x, h: bottom - y };
}

// Penalize looking through previously installed parts. Keep the last angle
// between steps unless rotating exposes a better view of the new fasteners.
export function chooseAngle(parts: Part[], step: InstructionView, axis: Vector3, last?: Angle) {
  const probes: Vector3[] = [];
  const stride = Math.ceil((step.end - step.firstAdded) / 5);
  for (let i = step.firstAdded; i < step.end; i += stride) probes.push(parts[i].box.getCenter(new Vector3()));
  let best = front, score = -Infinity;
  for (const view of angles) {
    const { eye } = view;
    const dot = axis.dot(eye);
    if (dot < 0.18 || dot > 0.94) continue;
    let clear = 0;
    for (const p of probes) {
      let visible = true;
      for (let i = step.scope.start; i < step.firstAdded && visible; i++) {
        const { min, max } = parts[i].box;
        const ax = (min.x-p.x)/eye.x, bx = (max.x-p.x)/eye.x;
        const ay = (min.y-p.y)/eye.y, by = (max.y-p.y)/eye.y;
        const az = (min.z-p.z)/eye.z, bz = (max.z-p.z)/eye.z;
        visible = Math.max(0, Math.min(ax,bx), Math.min(ay,by), Math.min(az,bz)) >=
          Math.min(Math.max(ax,bx), Math.max(ay,by), Math.max(az,bz));
      }
      if (visible) clear++;
    }
    const value = clear / Math.max(1, probes.length) + (last === view ? 0.28 : 0) - Math.abs(dot - 0.5) * 0.15;
    if (value > score) { best = view; score = value; }
  }
  return best;
}

export function frame(box: Rect, w: number, h: number, padding: number) {
  const scale = Math.min(w/Math.max(1,box.w), h/Math.max(1,box.h)) / padding;
  const dx = w/2 - (box.x + box.w/2)*scale, dy = h/2 - (box.y + box.h/2)*scale;
  const map = (r: Rect): Rect => ({ x: r.x*scale+dx, y: r.y*scale+dy, w: r.w*scale, h: r.h*scale });
  return { dx, dy, scale, map };
}

// A depth and piece-ID buffer keeps printed contours sharp without relying
// on the device GPU's line-width or antialiasing settings.
export function raster(parts: Part[], start: number, first: number, end: number, view: Angle,
    bounds: Rect, width: number, height: number, padding = 1.1, background = 0xffffff, cutaway = false) {
  const { right: r, down: d, eye: e } = view;
  const { dx, dy, scale, map } = frame(bounds, width, height, padding);
  const pixels = new Uint8ClampedArray(width * height * 4);
  const depth = new Float32Array(width * height).fill(-Infinity);
  const ids = new Int32Array(depth.length).fill(-1);
  const lit = new Float32Array(depth.length);
  for (let i = start; i < end; i++) {
    // In a labelled cutaway, expose the additions while retaining their
    // mutual occlusion and the surrounding context.
    if (cutaway && i === first) depth.fill(-Infinity);
    const { vertices: v, paints, box } = parts[i];
    const crop = map(project(box, view));
    if (crop.x > width || crop.x + crop.w < 0 || crop.y > height || crop.y + crop.h < 0) continue;
    for (let k = 0; k < v.length; k += 9) {
      const x = v[k], y = v[k+1], z = v[k+2];
      const ux = v[k+3]-x, uy = v[k+4]-y, uz = v[k+5]-z;
      const vx = v[k+6]-x, vy = v[k+7]-y, vz = v[k+8]-z;
      const ax = (x*r.x + z*r.z)*scale + dx, ay = (x*d.x+y*d.y+z*d.z)*scale + dy;
      const bx = (ux*r.x + uz*r.z)*scale, by = (ux*d.x+uy*d.y+uz*d.z)*scale;
      const cx = (vx*r.x + vz*r.z)*scale, cy = (vx*d.x+vy*d.y+vz*d.z)*scale;
      const det = bx*cy - by*cx;
      if (Math.abs(det) < 1e-6) continue;
      const left = Math.max(0, Math.ceil(ax + Math.min(0,bx,cx)));
      const right = Math.min(width-1, Math.floor(ax + Math.max(0,bx,cx)));
      const top = Math.max(0, Math.ceil(ay + Math.min(0,by,cy)));
      const bottom = Math.min(height-1, Math.floor(ay + Math.max(0,by,cy)));
      if (left > right || top > bottom) continue;
      const az = x*e.x+y*e.y+z*e.z, bz = ux*e.x+uy*e.y+uz*e.z, cz = vx*e.x+vy*e.y+vz*e.z;
      const nx = by*cz-cy*bz, ny = cx*bz-bx*cz;
      const shade = 0.79 + 0.21*Math.sign(det)*(det/scale-0.55*nx-0.92*ny) /
        Math.sqrt(nx*nx + ny*ny + det*det/(scale*scale));
      const color = paints[k/9];
      const faded = i < first;
      const pigment = (channel: number) => (channel * 0.93 + 15) * shade * (faded ? 0.68 : 1) + (faded ? 78 : 0);
      const red = pigment(color>>16), green = pigment((color>>8)&255), blue = pigment(color&255);
      for (let py = top; py <= bottom; py++) {
        for (let px = left, p = py*width+left; px <= right; px++, p++) {
          const u = ((px-ax)*cy-(py-ay)*cx)/det;
          if (u < -1e-6 || u > 1.000001) continue;
          const t = ((py-ay)*bx-(px-ax)*by)/det;
          if (t < -1e-6 || t+u > 1.000001) continue;
          const distance = az+u*bz+t*cz;
          if (distance <= depth[p]) continue;
          depth[p] = distance; ids[p] = i; lit[p] = shade;
          pixels[p*4] = red; pixels[p*4+1] = green; pixels[p*4+2] = blue;
        }
      }
    }
  }
  for (let p = 0; p < ids.length; p++) {
    const id = ids[p], q = p*4;
    pixels[q+3] = 255;
    if (id < 0) {
      pixels[q] = background>>16; pixels[q+1] = (background>>8)&255; pixels[q+2] = background&255;
      continue;
    }
    const outline = ids[p-1] !== id || ids[p-width] !== id;
    const edge = Math.abs(lit[p]-lit[p-1]) > 0.16 || Math.abs(lit[p]-lit[p-width]) > 0.16;
    if (outline || edge) {
      const amount = id < first ? 0.48 : 0.76;
      const ink = pixels[q]+pixels[q+1]+pixels[q+2] < 165 ? 164 : 25;
      for (let c = q; c < q+3; c++) pixels[c] += (ink-pixels[c])*amount;
    }
  }
  return { pixels, map, ids };
}
