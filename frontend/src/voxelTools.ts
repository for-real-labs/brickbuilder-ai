export const VOXEL_TOOLS = [
  { path: '/glb-to-voxel', name: 'GLB to Voxel', input: 'glb', description: 'Voxelize a GLB mesh and its embedded colors. Edit the voxel grid in 3D, export VOX or XYZRGB, or turn it into LEGO bricks.' },
  { path: '/obj-to-voxel', name: 'OBJ to Voxel', input: 'obj', description: 'Turn a Wavefront OBJ mesh into editable voxels. Choose the resolution, paint or sculpt the result, and export a VOX or XYZRGB file.' },
  { path: '/voxel-to-lego', name: 'Voxel to LEGO', input: 'voxels', description: 'Upload a MagicaVoxel VOX or XYZRGB file, edit your voxels in 3D, and convert the grid into a LEGO build with a parts list.' },
  { path: '/voxel', name: 'Voxel', input: 'voxels', description: 'Open a VOX or XYZRGB model in the online voxel editor. Sculpt and paint in 3D, export your edits, or preview a LEGO build while you keep working.' },
] as const;
export type VoxelTool = typeof VOXEL_TOOLS[number];
