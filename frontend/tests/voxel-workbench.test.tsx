import React, { act, useEffect } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import { VoxelWorkbench } from '../src/components/VoxelWorkbench';
import { VOXEL_TOOLS } from '../src/voxelTools';
import { validateGrid } from '../src/utils/voxelGrid';
import * as voxelApi from '../src/services/meshToVoxelsApi';
import { GetGenerationApiService } from '../src/services/getGenerationApi';

const initial = '0 0 0 255 0 0';
const edited = '0 0 0 0 0 255';
vi.mock('../src/components/VoxelViewer', () => ({
  VoxelViewer: ({readGridRef}: {readGridRef: React.MutableRefObject<(() => string) | null>}) => {
    useEffect(() => { readGridRef.current = () => edited; }, [readGridRef]);
    return <div>Editable voxel grid</div>;
  },
}));
vi.mock('../src/components/ThreeLDRViewer', () => ({ ThreeLDRViewer: () => <div>Brick preview</div> }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => ({ session:null }) }));
vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => ({ account:null, featureAccess:'locked' }) }));

it.each(['', '1 2 3 0 0', '0 0 0 256 0 0', initial + '\n65 0 0 0 0 0', initial + '\n' + initial])('rejects invalid or oversized grids', text => {
  expect(() => validateGrid(text)).toThrow();
});

it.each(VOXEL_TOOLS.slice(0, 2))('stops at editable voxels on $path and converts only the edited grid on request', async tool => {
  const voxelize = vi.spyOn(voxelApi, 'convertMeshToVoxels').mockResolvedValue({ text: async () => initial } as Blob);
  const submit = vi.spyOn(voxelApi, 'submitVoxelGrid').mockResolvedValue(new Response(JSON.stringify({ generation_id:'built' })));
  vi.spyOn(GetGenerationApiService, 'pollUntilComplete').mockResolvedValue({ldr_content:'0 Bricks'} as Awaited<ReturnType<typeof GetGenerationApiService.pollUntilComplete>>);
  const host = document.createElement('div');
  const root = createRoot(host);
  const click = async (label:string) => act(async () => { [...host.querySelectorAll('button')].find(b => b.textContent === label)!.click(); });
  try {
    await act(async () => root.render(<MemoryRouter><VoxelWorkbench tool={tool}/></MemoryRouter>));
    const input = host.querySelector('input[type=file]')!;
    const file = new File(['mesh'], 'house.' + tool.input);
    Object.defineProperty(input, 'files', { value:[file] });
    await act(async () => { input.dispatchEvent(new Event('change', {bubbles:true})); });
    await click('Voxelize ' + tool.input.toUpperCase());
    expect(voxelize).toHaveBeenCalledWith(file, tool.input, 'xyzrgb', 32, undefined);
    expect(host.textContent).toContain('Editable voxel grid');
    expect(submit).not.toHaveBeenCalled();
    await click('Convert to LEGO');
    expect(submit).toHaveBeenCalledWith(edited, 'house', 'lego', undefined);
    expect(host.textContent).toContain('Brick preview');
    expect(host.textContent).toContain('Editable voxel grid');
  } finally {
    act(() => root.unmount());
    vi.restoreAllMocks();
  }
});
