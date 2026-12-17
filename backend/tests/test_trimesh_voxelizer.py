"""Exercise actual GLB loading and color sampling, including solid PBR materials."""

import numpy as np
import pytest
import trimesh
from PIL import Image

from src.utils.conversions.trimesh_voxelizer import glb_to_xyzrgb


@pytest.mark.parametrize("count", [1, 12])
def test_solid_glb_materials_color_every_voxel_in_their_own_mesh(tmp_path, count):
    scene = trimesh.Scene()
    colors = [(255, 10, 10 * i) for i in range(count)]
    for i, rgb in enumerate(colors):
        mesh = trimesh.creation.box()
        mesh.visual = trimesh.visual.TextureVisuals(
            material=trimesh.visual.material.PBRMaterial(baseColorFactor=[*rgb, 255])
        )
        scene.add_geometry(mesh, transform=trimesh.transformations.translation_matrix([3 * i, 0, 0]))
    path = tmp_path / "solid.glb"
    scene.export(str(path))

    result = glb_to_xyzrgb(str(path), "solid", 4 * (3 * count - 2), tmp_path)
    rows = np.loadtxt(result, dtype=int)
    # Each box spans four grid intervals. Its left edge is 12 intervals from the last one.
    for i, rgb in enumerate(colors):
        box = rows[rows[:, 0] // 12 == i]
        assert len(box) and np.all(box[:, 3:] == rgb)


def test_solid_material_does_not_shift_texture_or_vertex_colors(tmp_path):
    scene = trimesh.Scene()
    solid, textured, painted = (trimesh.creation.box() for _ in range(3))
    solid.visual = trimesh.visual.TextureVisuals(
        material=trimesh.visual.material.PBRMaterial(baseColorFactor=[255, 0, 0, 255])
    )
    textured.visual = trimesh.visual.TextureVisuals(
        uv=np.zeros((len(textured.vertices), 2)),
        material=trimesh.visual.material.PBRMaterial(baseColorTexture=Image.new("RGB", (2, 2), "blue")),
    )
    painted.visual.vertex_colors = [0, 255, 0, 255]
    for i, mesh in enumerate((solid, textured, painted)):
        scene.add_geometry(mesh.apply_translation([3 * i, 0, 0]))
    path = tmp_path / "mixed.glb"
    scene.export(str(path))

    result = glb_to_xyzrgb(str(path), "mixed", 28, tmp_path)
    rows = np.loadtxt(result, dtype=int)
    expected = np.array([[255, 0, 0], [0, 0, 255], [0, 255, 0]])
    assert np.array_equal(rows[:, 3:], expected[rows[:, 0] // 12])
