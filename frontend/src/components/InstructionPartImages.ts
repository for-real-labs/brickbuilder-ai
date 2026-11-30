import { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { LDrawLoader } from 'three/examples/jsm/loaders/LDrawLoader.js';
import { LDrawConditionalLineMaterial } from 'three/examples/jsm/materials/LDrawConditionalLineMaterial.js';

import { disposeLDrawScene } from '../utils/instancedLDraw';

interface Part {
  filename: string;
  colorCode: number;
}

export const instructionPartKey = ({ filename, colorCode }: Part) => `${colorCode}:${filename}`;
const identity = '0 0 0 1 0 0 0 1 0 0 0 1';
const previewFile = (index: number) => `__brickbuilder_thumbnail_${index}.ldr`;

export function buildInstructionThumbnailMpd(parts: Part[], header: string, definitions: string) {
  const files = new Map<string, string>();
  for (const [, filename] of definitions.matchAll(/^0 FILE (.+)$/gm)) {
    const path = filename.trim();
    files.set(path.toLowerCase(), path);
  }
  const placements: string[] = [];
  const previews: string[] = [];
  parts.forEach((part, index) => {
    const filename = part.filename.toLowerCase().replaceAll('\\', '/');
    const path = files.get(filename) ?? files.get(`parts/${filename}`) ?? files.get(`p/${filename}`) ?? files.get(`models/${filename}`);
    if (!path || !Number.isInteger(part.colorCode)) return;
    const preview = previewFile(index);
    placements.push(`1 ${part.colorCode} ${identity} ${preview}`);
    previews.push(`0 FILE ${preview}\n0 !LDRAW_ORG Model\n1 16 ${identity} ${path}`);
  });
  if (!previews.length) return '';
  const colors = header.split('\n').filter(line => /^0\s+!COLOUR\s/.test(line.trim()));
  return ['0 FILE __brickbuilder_thumbnails.ldr', ...colors, ...placements, ...previews, definitions].join('\n');
}

export function useInstructionPartImages(parts: Part[], header: string, definitions: string, active: boolean) {
  const cacheRef = useRef<{ header: string; definitions: string; images: Map<string, string> } | null>(null);
  const [result, setResult] = useState<typeof cacheRef.current>(null);

  useEffect(() => {
    if (!active || !definitions) return;
    if (cacheRef.current?.header !== header || cacheRef.current.definitions !== definitions) {
      cacheRef.current = { header, definitions, images: new Map() };
    }
    const cache = cacheRef.current;
    const missing = parts.filter(part => !cache.images.has(instructionPartKey(part)));
    setResult(previous => previous?.header === header && previous.definitions === definitions && previous.images.size === cache.images.size
      ? previous : { ...cache, images: new Map(cache.images) });
    if (!missing.length) return;

    let cancelled = false;
    let frame = 0;
    let group: THREE.Group | undefined;
    let renderer: THREE.WebGLRenderer | undefined;
    const release = () => {
      if (group) disposeLDrawScene(group);
      group = undefined;
      renderer?.dispose();
      renderer?.forceContextLoss();
      renderer = undefined;
    };

    // Let rapid step changes settle before parsing or allocating a WebGL context.
    const timer = window.setTimeout(() => {
      const content = buildInstructionThumbnailMpd(missing, header, definitions);
      if (!content) return;
      const loader = new LDrawLoader();
      loader.setConditionalLineMaterial(LDrawConditionalLineMaterial);
      void new Promise<THREE.Group>((resolve, reject) => loader.parse(content, resolve, reject)).then(model => {
        if (cancelled) {
          disposeLDrawScene(model);
          return;
        }
        group = model;
        const previewRenderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
        renderer = previewRenderer;
        previewRenderer.setSize(144, 112);
        const scene = new THREE.Scene();
        const light = new THREE.DirectionalLight(0xffffff, 2);
        light.position.set(-3, 5, 4);
        scene.add(new THREE.HemisphereLight(0xffffff, 0x87949b, 2), light);
        const camera = new THREE.PerspectiveCamera(35, 144 / 112, 0.1, 10000);
        const direction = new THREE.Vector3(-2, 1.5, 2.4).normalize();
        const previews = new Map(model.children.map(child => [child.name, child]));
        let index = 0;

        const renderNext = () => {
          try {
            const part = missing[index];
            const preview = previews.get(previewFile(index));
            index++;
            if (preview) {
              preview.rotation.x = Math.PI;
              scene.add(preview);
              try {
                const bounds = new THREE.Box3().setFromObject(preview);
                if (!bounds.isEmpty()) {
                  const { center, radius } = bounds.getBoundingSphere(new THREE.Sphere());
                  camera.position.copy(direction).multiplyScalar(Math.max(1, radius) / Math.sin(THREE.MathUtils.degToRad(camera.fov / 2)) * 1.1).add(center);
                  camera.lookAt(center);
                  previewRenderer.render(scene, camera);
                  cache.images.set(instructionPartKey(part), previewRenderer.domElement.toDataURL());
                }
              } finally {
                model.add(preview);
              }
            }
            if (index < missing.length) {
              frame = requestAnimationFrame(renderNext);
            } else {
              setResult({ ...cache, images: new Map(cache.images) });
              release();
            }
          } catch {
            release();
          }
        };
        frame = requestAnimationFrame(renderNext);
      }).catch(release);
    }, 80);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      cancelAnimationFrame(frame);
      release();
    };
  }, [parts, header, definitions, active]);

  return result?.header === header && result.definitions === definitions ? result.images : undefined;
}
