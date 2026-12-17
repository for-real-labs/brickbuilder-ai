import * as THREE from 'three';
import { LineMaterial } from 'three/addons/lines/LineMaterial.js';
import { LineSegments2 } from 'three/addons/lines/LineSegments2.js';
import { LineSegmentsGeometry } from 'three/addons/lines/LineSegmentsGeometry.js';

export function highlightRecolorPart(part: THREE.Object3D) {
  if (!part.parent) return;

  // Put the wireframe beside the part so its line meshes cannot receive piece clicks.
  part.updateWorldMatrix(true, true);
  const fromWorld = part.matrixWorld.clone().invert();
  const transform = new THREE.Matrix4();
  const vertex = new THREE.Vector3();
  const positions: number[] = [];
  part.traverseVisible(object => {
    if (!(object instanceof THREE.Mesh)) return;
    transform.multiplyMatrices(fromWorld, object.matrixWorld);
    const edges = new THREE.EdgesGeometry(object.geometry, 25);
    const points = edges.getAttribute('position');
    for (let index = 0; index < points.count; index++) {
      vertex.fromBufferAttribute(points, index).applyMatrix4(transform);
      positions.push(vertex.x, vertex.y, vertex.z);
    }
    edges.dispose();
  });
  if (!positions.length) return;

  const geometry = new LineSegmentsGeometry().setPositions(positions);
  const highlight = new THREE.Group();
  highlight.name = 'recolor-wireframe';
  highlight.matrix.copy(part.matrix);
  highlight.matrixAutoUpdate = false;

  const layers = [
    { color: 0x22ff44, linewidth: 9, opacity: 0.13, blending: THREE.AdditiveBlending },
    { color: 0x38ff60, linewidth: 5, opacity: 0.32, blending: THREE.AdditiveBlending },
    { color: 0x9aff9e, linewidth: 1.8, opacity: 1, blending: THREE.NormalBlending },
  ].map((layer, index) => {
    const material = new LineMaterial({
      ...layer,
      transparent: true,
      depthWrite: false,
      toneMapped: false,
      fog: false,
      polygonOffset: true,
      polygonOffsetFactor: -1,
      polygonOffsetUnits: -1,
    });
    const lines = new LineSegments2(geometry, material);
    lines.renderOrder = 20 + index;
    highlight.add(lines);
    return material;
  });
  part.parent.add(highlight);

  return () => {
    highlight.removeFromParent();
    geometry.dispose();
    layers.forEach(material => material.dispose());
  };
}
