import { Mesh, type Material, type Object3D } from 'three';

export function createInstructionStepAppearance(parts: Object3D[], grey: Material) {
  const originalMaterials = new Map<Mesh, Material | Material[]>();
  let visibleCount = parts.length;
  let greyCount = 0;
  let visibleStart = 0;

  return {
    update(nextVisibleCount: number, nextGreyCount: number, nextStart = 0) {
      for (let index = Math.min(visibleCount, nextVisibleCount); index < Math.max(visibleCount, nextVisibleCount); index++) {
        parts[index].visible = index >= nextStart && index < nextVisibleCount;
      }
      for (let index = Math.min(visibleStart, nextStart); index < Math.max(visibleStart, nextStart); index++) {
        parts[index].visible = index >= nextStart && index < nextVisibleCount;
      }
      visibleStart = nextStart;
      visibleCount = nextVisibleCount;

      for (let index = Math.min(greyCount, nextGreyCount); index < Math.max(greyCount, nextGreyCount); index++) {
        parts[index].traverse(object => {
          if (!(object instanceof Mesh)) return;
          if (index < nextGreyCount) {
            originalMaterials.set(object, object.material);
            object.material = grey;
          } else {
            object.material = originalMaterials.get(object)!;
            originalMaterials.delete(object);
          }
        });
      }
      greyCount = nextGreyCount;
    },
    dispose() {
      for (const [mesh, material] of originalMaterials) mesh.material = material;
      originalMaterials.clear();
      grey.dispose();
    },
  };
}
