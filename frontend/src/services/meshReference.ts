import type { MeshFormat } from '../voxelConverters';
import { MAX_REFERENCE_PHOTOS, type ReferencePhoto } from '../utils/referencePhotos';
import { downloadImageModel } from './imageToModel';
import { disposeModel, loadStandaloneMesh } from './modelFormatConversion';

export function usesMeshReference(source?: { endpoint?: string; glb_url?: string | null } | null) {
  const endpoint = source?.endpoint;
  return endpoint === 'glbToBricks' || endpoint === 'objToBricks' ||
    (Boolean(source?.glb_url) && (endpoint === 'imageToBricks' || endpoint === 'textToBricks' || endpoint === 'resizeModel'));
}

export async function meshEditPhotos(url: string | null | undefined, photos: ReferencePhoto[]) {
  if (!url || !/^https?:\/\//i.test(url)) throw new Error('The original 3D model is unavailable. Upload it again to edit it.');
  if (photos.length >= MAX_REFERENCE_PHOTOS) throw new Error('Attach up to three photos to leave room for the 3D model.');
  // OBJ conversions also store a self-contained GLB.
  const file = await downloadImageModel(url, new AbortController().signal);
  const views = await renderMeshViews(file, 'glb', Math.min(2, MAX_REFERENCE_PHOTOS - photos.length));
  return [...views, ...photos];
}

/** Fit the original mesh independently of the preview size, zoom and device pixel ratio. */
export async function renderMeshViews(file: File, format: MeshFormat, count = 2): Promise<ReferencePhoto[]> {
  const [THREE, { RoomEnvironment }] = await Promise.all([
    import('three'), import('three/examples/jsm/environments/RoomEnvironment.js'),
  ]);
  const model = await loadStandaloneMesh(file, format);
  let renderer: import('three').WebGLRenderer | undefined;
  let environment: import('three').WebGLRenderTarget | undefined;
  try {
    const scene = new THREE.Scene();
    scene.add(model);
    const bounds = new THREE.Box3().setFromObject(model, true);
    const center = bounds.getCenter(new THREE.Vector3());
    const size = bounds.getSize(new THREE.Vector3());
    const span = size.length();
    if (!Number.isFinite(span) || !span) throw new Error('No visible geometry found in this model.');
    renderer = new THREE.WebGLRenderer({ antialias: true });
    const capture = renderer;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    scene.background = new THREE.Color(0xeef2f5);
    const room = new RoomEnvironment();
    const generator = new THREE.PMREMGenerator(renderer);
    try {
      environment = generator.fromScene(room, 0.04);
      scene.environment = environment.texture;
    } finally {
      generator.dispose();
      room.dispose();
    }
    // Look across the long axis so a ship or train doesn't appear end-on.
    const directions = [new THREE.Vector3(0.45, 0.38, 1), new THREE.Vector3(-0.55, 1, -1)];
    return directions.slice(0, count).map(direction => {
      if (size.z > size.x) [direction.x, direction.z] = [direction.z, direction.x];
      const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, span / 100, span * 4);
      camera.position.copy(center).addScaledVector(direction.normalize(), span * 2);
      camera.lookAt(center);
      camera.updateMatrixWorld();
      const frame = bounds.clone().applyMatrix4(camera.matrixWorldInverse).getSize(new THREE.Vector3());
      const scale = Math.max(frame.x, frame.y) * 0.55;
      const width = Math.max(frame.x * 0.55, scale / 2);
      const height = Math.max(frame.y * 0.55, scale / 2);
      Object.assign(camera, { left: -width, right: width, bottom: -height, top: height });
      camera.updateProjectionMatrix();
      capture.setSize(Math.round(1152 * width / scale), Math.round(1152 * height / scale), false);
      capture.render(scene, camera);
      const data = capture.domElement.toDataURL('image/jpeg', 0.93);
      if (!capture.info.render.triangles || capture.getContext().isContextLost() || !data.startsWith('data:image/jpeg;base64,')) {
        throw new Error('Could not capture the 3D model. Try again with WebGL enabled.');
      }
      return { imageBase64: data.split(',')[1], imageMediaType: 'image/jpeg' };
    });
  } finally {
    environment?.dispose();
    disposeModel(model);
    renderer?.dispose();
    renderer?.forceContextLoss();
  }
}
