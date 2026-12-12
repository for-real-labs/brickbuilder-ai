import { useEffect, useState } from 'react';
import * as THREE from 'three';
import { LDrawLoader } from 'three/addons/loaders/LDrawLoader.js';
import { LDrawConditionalLineMaterial } from 'three/addons/materials/LDrawConditionalLineMaterial.js';
import { decodePackedPart } from '../utils/generationCatalog';
import { disposeLDrawScene } from '../utils/instancedLDraw';
import type { Accessory } from './OrderKit';

export function AccessoryMesh({ part }: { part: Accessory }) {
  const [mesh, setMesh] = useState<THREE.Group>();
  useEffect(() => {
    const controller = new AbortController();
    let loaded: THREE.Group | undefined;
    async function load() {
      const response = await fetch('/assets/generation-parts/' + part.part_id + '.mpd.gz', { signal: controller.signal });
      if (!response.ok) return;
      const source = decodePackedPart(new Uint8Array(await response.arrayBuffer())).replace(/^1 16 /m, '1 ' + part.color + ' ');
      const loader = new LDrawLoader().setConditionalLineMaterial(LDrawConditionalLineMaterial);
      const object = await new Promise<THREE.Group>((resolve, reject) => loader.parse(source, resolve, reject));
      if (controller.signal.aborted) { disposeLDrawScene(object); return; }
      loaded = object;
      setMesh(object);
    }
    void load().catch(() => {});
    return () => { controller.abort(); if (loaded) disposeLDrawScene(loaded); };
  }, [part.part_id, part.color]);
  const handheld = part.group === 'Handheld';
  return mesh ? <primitive object={mesh} scale={0.4} rotation={[Math.PI, 0, 0]} position={handheld ? [9.5, 17.4, 1] : [0, 38.4, 0]} /> : null;
}
