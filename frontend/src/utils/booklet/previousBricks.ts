import * as THREE from 'three';

// The completed portion usually contains many copies of the same library geometry.
// Upload their transforms once and grow the instance counts as the booklet advances.
export function createPreviousBricks(parts: THREE.Object3D[]) {
  const group = new THREE.Group();
  const face = new THREE.MeshLambertMaterial({
    color: 0x9daeb9, transparent: true, opacity: 0.38, side: THREE.DoubleSide,
  });
  face.forceSinglePass = true;
  face.polygonOffset = true;
  face.polygonOffsetFactor = 1;
  face.polygonOffsetUnits = 1;
  const ink = new THREE.LineBasicMaterial({ color: 0x778c99, opacity: 0.32, transparent: true, depthWrite: false });
  ink.onBeforeCompile = shader => {
    shader.vertexShader = 'attribute mat4 partMatrix;\n' + shader.vertexShader.replace(
      '#include <begin_vertex>', 'vec3 transformed = (partMatrix * vec4(position, 1.0)).xyz;',
    );
  };

  interface Batch { matrices: THREE.Matrix4[]; advance?: () => void }
  const surfaces = new Map<THREE.BufferGeometry, Batch>();
  const outlines = new Map<THREE.BufferGeometry, Batch>();
  const byPart = parts.map(part => {
    const batches: Batch[] = [];
    part.traverse(object => {
      if (!(object instanceof THREE.Mesh || object instanceof THREE.LineSegments)) return;
      // Conditional curves remain on the full-color pieces. Straight edges give the context its light outline.
      if (object.geometry.hasAttribute('control0')) return;
      const map = object instanceof THREE.Mesh ? surfaces : outlines;
      const batch = map.get(object.geometry) ?? { matrices: [] };
      if (!map.has(object.geometry)) map.set(object.geometry, batch);
      batch.matrices.push(object.matrixWorld);
      batches.push(batch);
    });
    return batches;
  });
  const instances: THREE.InstancedMesh[] = [];
  const edgeGeometries: THREE.InstancedBufferGeometry[] = [];
  for (const [geometry, batch] of surfaces) {
    const mesh = new THREE.InstancedMesh(geometry, face, batch.matrices.length);
    batch.matrices.forEach((matrix, index) => mesh.setMatrixAt(index, matrix));
    mesh.instanceMatrix.needsUpdate = true;
    mesh.layers.enable(1); // Also participate in the depth-only pass.
    mesh.count = 0;
    mesh.frustumCulled = false;
    group.add(mesh);
    instances.push(mesh);
    batch.advance = () => { mesh.count++; };
  }
  for (const [source, batch] of outlines) {
    const geometry = new THREE.InstancedBufferGeometry();
    geometry.setAttribute('position', source.getAttribute('position'));
    geometry.setIndex(source.index);
    const matrices = new Float32Array(batch.matrices.length * 16);
    batch.matrices.forEach((matrix, index) => matrix.toArray(matrices, index * 16));
    geometry.setAttribute('partMatrix', new THREE.InstancedBufferAttribute(matrices, 16));
    geometry.instanceCount = 0;
    const lines = new THREE.LineSegments(geometry, ink);
    lines.renderOrder = 1;
    lines.frustumCulled = false;
    group.add(lines);
    edgeGeometries.push(geometry);
    batch.advance = () => { geometry.instanceCount++; };
  }
  let included = 0;
  return {
    group,
    includeThrough(count: number) {
      while (included < count) {
        for (const batch of byPart[included++]) batch.advance!();
      }
    },
    dispose() {
      instances.forEach(mesh => mesh.dispose());
      edgeGeometries.forEach(geometry => geometry.dispose());
      face.dispose();
      ink.dispose();
    },
  };
}
