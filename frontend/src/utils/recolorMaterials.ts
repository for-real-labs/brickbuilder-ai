import * as THREE from 'three';
import type { LDrawLoader } from 'three/addons/loaders/LDrawLoader.js';
import { createDioramaPlastic } from './dioramaPresentation';

const INHERITED_COLOR_OFFSET = 100_000;
const definition = /^0 !COLOUR\s+\S+\s+CODE\s+(\d+)\b/;
const placement = /^(1\s+)(\d+)(?=\s)/;

/** Give inherited faces their own codes, even when fixed details use the very same color. */
export function markRecolorMaterials(content: string) {
  const lines = content.split('\n');
  const firstSection = lines.findIndex(line => /^0 FILE /i.test(line));
  const end = lines.findIndex((line, index) => index > firstSection && /^0 (?:FILE |NOFILE)/i.test(line));
  const root = lines.slice(0, end < 0 ? lines.length : end);
  const used = new Set(root.flatMap(line => placement.exec(line)?.[2] ?? []));
  const inheritedDefinitions = root.flatMap(line => {
    const match = definition.exec(line);
    if (!match || !used.has(match[1])) return [];
    return [line.replace(/(\sCODE\s+)\d+/, (_, prefix: string) => prefix + (Number(match[1]) + INHERITED_COLOR_OFFSET))];
  });
  const firstPlacement = root.findIndex(line => placement.test(line));
  if (firstPlacement >= 0) root.splice(firstPlacement, 0, ...inheritedDefinitions);
  return [...root.map(line => line.replace(placement, (_, prefix: string, code: string) =>
    prefix + (Number(code) + INHERITED_COLOR_OFFSET))), ...lines.slice(end < 0 ? lines.length : end)].join('\n');
}

interface ColorLibrary {
  face: (code: number) => THREE.Material | null;
  edge: (face: THREE.Material, conditional: boolean) => THREE.Material | undefined;
}

export function ldrawRecolorLibrary(loader: LDrawLoader): ColorLibrary {
  // Three's LDraw loader stores edge materials separately from its face palette.
  const { edgeMaterialCache, conditionalEdgeMaterialCache } = loader as LDrawLoader & {
    edgeMaterialCache: WeakMap<THREE.Material, THREE.Material>;
    conditionalEdgeMaterialCache: WeakMap<THREE.Material, THREE.Material>;
  };
  return {
    face: code => loader.getMaterial(String(code)),
    edge: (face, conditional) => {
      const edge = edgeMaterialCache.get(face);
      return edge && conditional ? conditionalEdgeMaterialCache.get(edge) : edge;
    },
  };
}

export function createRecolorMaterials(parts: THREE.Object3D[], library: ColorLibrary, softenEdges: boolean) {
  const faces = new Map<number, THREE.Material>();
  let previous: ReadonlyMap<number, number> = new Map();
  const getFace = (code: number) => {
    const cached = faces.get(code);
    if (cached) return cached;
    const original = library.face(code);
    if (!original) return;
    const face = createDioramaPlastic(original) ?? original.clone();
    faces.set(code, face);
    return face;
  };

  // Always derive replacements from the loaded slots. LDraw shares material arrays across copies.
  const restore = new Map<number, (() => void)[]>();
  const apply = (index: number, code: number | undefined) => {
    restore.get(index)?.forEach(reset => reset());
    restore.delete(index);
    if (code === undefined || !parts[index]) return;
    const originalFace = library.face(code);
    if (!originalFace) return;
    const resets: (() => void)[] = [];
    parts[index].traverseVisible(object => {
      if (!(object instanceof THREE.Mesh || object instanceof THREE.LineSegments)) return;
      const replacement = object instanceof THREE.Mesh ? getFace(code) : library.edge(originalFace, 'isConditionalLine' in object);
      if (!replacement) return;
      if (softenEdges && object instanceof THREE.LineSegments) {
        replacement.transparent = true;
        replacement.opacity = 0.12;
        replacement.depthWrite = false;
      }
      const original = object.material;
      const swap = (material: THREE.Material) =>
        Number(material.userData.code) >= INHERITED_COLOR_OFFSET ? replacement : material;
      object.material = Array.isArray(original) ? original.map(swap) : swap(original);
      resets.push(() => { object.material = original; });
    });
    restore.set(index, resets);
  };

  return {
    update(next: ReadonlyMap<number, number>) {
      for (const index of new Set([...previous.keys(), ...next.keys()])) {
        if (previous.get(index) !== next.get(index)) apply(index, next.get(index));
      }
      previous = next;
    },
    dispose() {
      restore.forEach(resets => resets.forEach(reset => reset()));
      faces.forEach(material => material.dispose());
    },
  };
}
