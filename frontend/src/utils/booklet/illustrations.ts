import type { InstructionScope, InstructionView } from '../instructionAssembly';
import * as THREE from 'three';
import { LDrawLoader } from 'three/examples/jsm/loaders/LDrawLoader.js';
import { LDrawConditionalLineMaterial } from 'three/examples/jsm/materials/LDrawConditionalLineMaterial.js';
import { disposeLDrawScene } from '../instancedLDraw';
import { createPreviousBricks } from './previousBricks';

export const coverPaper = '#d9e9ef';
export const assemblyPaper = '#edf4f6';
export const plateWidth = 186;
export const plateHeight = 80;
const assembly = new THREE.Vector3(-1, 0.82, 1.25).normalize();
export const views = [
  { name: 'Assembly', x: 0, y: 0, w: 86, h: 80, direction: assembly },
  { name: 'Front', x: 90, y: 0, w: 31, h: 39, direction: new THREE.Vector3(0, 0, 1) },
  { name: 'Right', x: 122.5, y: 0, w: 31, h: 39, direction: new THREE.Vector3(1, 0, 0) },
  { name: 'Left', x: 155, y: 0, w: 31, h: 39, direction: new THREE.Vector3(-1, 0, 0) },
  { name: 'Back', x: 90, y: 41, w: 47, h: 39, direction: new THREE.Vector3(0, 0, -1) },
  { name: 'Top', x: 139, y: 41, w: 47, h: 39, direction: new THREE.Vector3(0, 1, 0) },
];

function frame(camera: THREE.OrthographicCamera, bounds: THREE.Box3, direction: THREE.Vector3, aspect: number) {
  const center = bounds.getCenter(new THREE.Vector3());
  const size = bounds.getSize(new THREE.Vector3());
  const radius = Math.max(size.length(), 1);
  camera.up.set(0, 1, 0);
  if (direction.y === 1) camera.up.set(0, 0, -1);
  camera.position.copy(center).addScaledVector(direction, radius * 1.5);
  camera.lookAt(center);
  camera.updateMatrixWorld();
  const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
  const up = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
  const extent = (axis: THREE.Vector3) => Math.abs(axis.x) * size.x + Math.abs(axis.y) * size.y + Math.abs(axis.z) * size.z;
  const half = Math.max(extent(up), extent(right) / aspect, 1) * 0.54;
  camera.top = half;
  camera.bottom = -half;
  camera.left = -half * aspect;
  camera.right = half * aspect;
  camera.near = 0.01;
  camera.far = radius * 3;
  camera.updateProjectionMatrix();
}

export async function createBookletIllustrations(content: string, partCount: number, signal: AbortSignal) {
  const loader = new LDrawLoader().setConditionalLineMaterial(LDrawConditionalLineMaterial);
  const model = await new Promise<THREE.Group>((resolve, reject) => loader.parse(content, resolve, reject));
  let renderer: THREE.WebGLRenderer | undefined;
  const contexts = new Map<InstructionScope | undefined, ReturnType<typeof createPreviousBricks>>();
  const depth = new THREE.MeshBasicMaterial({ colorWrite: false, side: THREE.DoubleSide,
    polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  const dispose = () => {
    depth.dispose();
    for (const context of contexts.values()) context.dispose();
    disposeLDrawScene(model);
    renderer?.dispose();
    renderer?.forceContextLoss();
  };
  try {
    signal.throwIfAborted();
    if (!partCount || model.children.length !== partCount) throw new Error('The 3D parts do not match the building steps.');
    model.rotation.x = Math.PI;
    model.updateMatrixWorld(true);
    const prepared = new Set<THREE.Material>();
    model.traverse(object => {
      if (!(object instanceof THREE.Mesh || object instanceof THREE.LineSegments)) return;
      for (const material of Array.isArray(object.material) ? object.material : [object.material]) {
        if (prepared.has(material)) continue;
        prepared.add(material);
        if (material instanceof THREE.MeshStandardMaterial) {
          // Matte plastic and open shadows keep dark and metallic parts readable on paper.
          material.roughness = 0.72;
          material.metalness = Math.min(material.metalness, 0.15);
          material.color.lerp(new THREE.Color(0xffffff), 0.018);
          if (material.transparent) material.opacity = Math.max(material.opacity, 0.62);
        } else if (material.transparent) {
          material.opacity = 0.95;
          if (material instanceof THREE.LineBasicMaterial) material.color.set(0x536673);
          else if (material instanceof THREE.ShaderMaterial && material.uniforms.diffuse) {
            material.uniforms.diffuse.value.set(0x536673);
            material.uniforms.opacity.value = 0.95;
          }
        }
      }
    });
    const parts = model.children;
    const bounds = parts.map(part => new THREE.Box3().setFromObject(part));
    if (bounds.some(box => box.isEmpty())) throw new Error('Some pieces are missing their 3D geometry.');
    const completeBounds = bounds.reduce((box, part) => box.union(part), new THREE.Box3());
    const scene = new THREE.Scene();
    const light = new THREE.DirectionalLight(0xffffff, 2.25);
    light.position.set(-5, 9, 1.5);
    const sky = new THREE.HemisphereLight(0xffffff, 0xa7b4c2, 1.8);
    scene.add(model, sky, light);
    const previousScene = new THREE.Scene();
    previousScene.add(sky.clone(), light.clone());
    let currentContext: ReturnType<typeof createPreviousBricks> | undefined;
    renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    const gl = renderer;
    gl.setPixelRatio(1);
    gl.autoClear = false;
    const camera = new THREE.OrthographicCamera();
    function resize(w: number, h: number, background: string) {
      if (gl.getContext().isContextLost()) throw new Error('The browser lost its 3D drawing context.');
      if (gl.domElement.width !== w || gl.domElement.height !== h) gl.setSize(w, h, false);
      gl.setScissorTest(false);
      gl.setClearColor(background);
      gl.clear();
    }
    function draw(box: THREE.Box3, direction: THREE.Vector3, x: number, y: number, w: number, h: number, color: string, hasPrevious = false) {
      gl.setViewport(x, y, w, h);
      gl.setScissor(x, y, w, h);
      gl.setScissorTest(true);
      gl.setClearColor(color);
      gl.clear();
      frame(camera, box, direction, w / h);
      if (hasPrevious) {
        // Apply translucency once to the outside of the build. Internal faces would
        // otherwise stack opacity until old bricks obscure the new placement.
        camera.layers.set(1);
        previousScene.overrideMaterial = depth;
        gl.render(previousScene, camera);
        camera.layers.set(0);
        previousScene.overrideMaterial = null;
        gl.render(previousScene, camera);
        gl.clearDepth();
      }
      gl.render(scene, camera);
    }
    async function image() {
      const blob = await new Promise<Blob>((resolve, reject) => gl.domElement.toBlob(
        value => value ? resolve(value) : reject(new Error('Could not encode a booklet illustration.')), 'image/jpeg', 0.92,
      ));
      signal.throwIfAborted();
      return new Uint8Array(await blob.arrayBuffer());
    }
    const progressBounds = new THREE.Box3();
    let visibleEnd = 0;
    let visibleStart = 0;
    return {
      async cover() {
        resize(1280, 1040, coverPaper);
        draw(completeBounds, assembly, 0, 0, 1280, 1040, coverPaper);
        return image();
      },
      async piece(index: number) {
        // Reuse the packed geometry, removing its model placement for a consistent parts inventory.
        const piece = parts[index].clone();
        piece.position.set(0, 0, 0);
        piece.rotation.set(Math.PI, 0, 0);
        piece.scale.set(1, 1, 1);
        piece.updateMatrix();
        model.visible = false;
        scene.add(piece);
        try {
          resize(216, 132, '#ffffff');
          draw(new THREE.Box3().setFromObject(piece), assembly, 0, 0, 216, 132, '#ffffff');
          return await image();
        } finally {
          scene.remove(piece);
          model.visible = true;
        }
      },
      async step(count: number, view?: InstructionView) {
        if (visibleEnd === 0) parts.forEach(part => { part.visible = false; });
        for (let i = visibleStart; i < visibleEnd; i++) parts[i].visible = false;
        const start = view?.scope.start ?? 0;
        const scopeEnd = view?.scope.end ?? parts.length;
        const key = view?.scope;
        let context = contexts.get(key);
        if (!context) {
          context = createPreviousBricks(parts.slice(start, scopeEnd));
          contexts.set(key, context);
        }
        const previousEnd = visibleEnd;
        visibleStart = view?.firstAdded ?? visibleEnd;
        visibleEnd = view?.end ?? visibleStart + count;
        if (currentContext !== context) {
          if (currentContext) previousScene.remove(currentContext.group);
          previousScene.add(context.group);
          currentContext = context;
          progressBounds.makeEmpty();
        }
        const firstBound = progressBounds.isEmpty() ? start : previousEnd;
        for (let i = firstBound; i < visibleEnd; i++) progressBounds.union(bounds[i]);
        context.includeThrough(visibleStart - start);
        for (let i = visibleStart; i < visibleEnd; i++) parts[i].visible = true;
        const detail = new THREE.Box3();
        if (view?.xray) {
          for (let i = visibleStart; i < visibleEnd; i++) detail.union(bounds[i]);
          detail.expandByScalar(Math.max(20, detail.getSize(new THREE.Vector3()).length() * 0.4));
        }
        // All six angles share a single canvas readback and JPEG encoding per step.
        const scale = 6;
        resize(plateWidth * scale, plateHeight * scale, '#ffffff');
        for (const view of views) {
          const topMargin = 7;
          const bottomMargin = 2;
          draw(view.name === 'Assembly' && !detail.isEmpty() ? detail : progressBounds, view.direction, view.x * scale, (plateHeight - view.y - view.h + bottomMargin) * scale,
            view.w * scale, (view.h - topMargin - bottomMargin) * scale, view.name === 'Assembly' ? assemblyPaper : '#ffffff', visibleStart > start);
        }
        return image();
      },
      dispose,
    };
  } catch (error) {
    dispose();
    throw error;
  }
}
