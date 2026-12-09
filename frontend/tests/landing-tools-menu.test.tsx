const scannerAuth = vi.hoisted(() => ({ user: null as null | { id: string; email: string } }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => scannerAuth }));
vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => ({ featureAccess: 'allowed', getFeatureAccess: () => 'allowed', requireFeature: () => true, enabled: false, openUpgrade: vi.fn(), retryAccess: vi.fn() }) }));
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import { PhotoScannerApi } from '../src/services/photoScannerApi';
import { LandingToolsMenu, type LandingToolsHandle } from '../src/components/LandingToolsMenu';
import { NovaInstructionPlanError, NovaToBricksApiService } from '../src/services/novaToBricksApi';
import { LDrawParser } from '../src/utils/ldrawParser';
import * as exports from '../src/utils/modelExport';
import type { LandingModel } from '../src/hooks/useLandingModel';
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
vi.mock('../src/components/PetCompanion', () => ({ PetSwitchButton: () => <button>Build Buddy</button> }));
vi.mock('../src/components/FeedbackWidget', () => ({ FeedbackWidget: ({ open }: { open: boolean }) => open ? <div role="dialog">Feedback form</div> : null }));
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const button = (label: string) => [...host.querySelectorAll('button')].find(node => node.textContent === label)!;
const model = { content: 'model content', generation: { generation_id: 'castle', name: 'Castle' } } as LandingModel;
beforeEach(() => { host = document.createElement('div'); document.body.append(host); root = createRoot(host); });
afterEach(() => { act(() => root.unmount()); host.remove(); vi.restoreAllMocks(); });
const mount = (selected: LandingModel | null = model, busy = false) => act(() => root.render(<MemoryRouter><LandingToolsMenu page="/" model={selected} busy={busy}
  generationSettings={{ open: false, controls: 'settings', onOpen: vi.fn() }} /></MemoryRouter>));

it('puts Import first and Export second, separates groups, and keeps Community/GitHub together above Feedback/Support', () => {
  mount(); act(() => button('Tools').click());
  const rows = [...host.querySelectorAll('ul[aria-label="Tools"] > li')];
  expect(rows.map(row => row.textContent)).toEqual(['Import', 'Export', 'Edit in BrickBuilder Studio', '', 'Generation settings', '', 'Image to LEGO', 'GLB to LEGO', 'LEGO Instruction Generator', 'OBJ to LEGO', 'GLB to Voxel', 'OBJ to Voxel', 'Voxel to LEGO', 'Voxel', '', 'Build Buddy', '', 'Community', 'GitHub', '', 'Feedback', 'Support']);
  expect(host.querySelectorAll('[role="separator"]')).toHaveLength(5);
  expect(button('Export').querySelector('.lucide-download')).not.toBeNull();
  act(() => button('Import').click());
  expect([...host.querySelectorAll('[aria-label="Import options"] a')].map(node => node.getAttribute('href'))).toEqual(['/use-ai-to-edit-ldraw?format=ldraw', '/use-ai-to-edit-ldraw?format=io']);
  act(() => button('Export').click());
  expect(host.querySelector('[aria-label="Import options"]')).toBeNull();
  expect(button('Download parts list CSV').closest('li')?.className).toContain('border-t');
});

it('omits the settings section and its divider when settings are unavailable', () => {
  act(() => root.render(<MemoryRouter><LandingToolsMenu page="/use-ai-to-edit-ldraw" /></MemoryRouter>));
  act(() => button('Tools').click());
  const rows = [...host.querySelectorAll('ul[aria-label="Tools"] > li')];
  expect(rows.slice(0, 4).map(row => row.textContent)).toEqual(['Import', 'Export', '', 'Image to LEGO']);
  expect(rows.some(row => row.textContent === 'Generation settings')).toBe(false);
  expect(host.querySelectorAll('[role="separator"]')).toHaveLength(4);
});

it.each([['ldraw', 'Download LDraw'], ['io', 'Download IO'], ['csv', 'Download parts list CSV'], ['xml', 'Download parts list XML']] as const)('downloads %s from the displayed model with analytics', (format, label) => {
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => {});
  mount(); act(() => button('Tools').click()); act(() => button('Export').click()); act(() => button(label).click());
  expect(download).toHaveBeenCalledWith(model.content, 'Castle', format);
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_export_clicked', expect.objectContaining({ generation_id: 'castle', format }));
  expect(host.querySelector('ul[aria-label="Tools"]')).toBeNull();
});

it.each([['ldraw', 'Download LDraw'], ['io', 'Download IO']] as const)('exports %s from the original model when available', (format, label) => {
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => {});
  const source = '0 Original LDraw model';
  mount({ ...model, generation: { ...model.generation, ldr_content: source } });
  act(() => button('Tools').click()); act(() => button('Export').click()); act(() => button(label).click());
  expect(download).toHaveBeenCalledWith(source, 'Castle', format);
});

it.each(['novaToBricks', 'pipModelCall'])('downloads the selected %s revision with its build sequence', async endpoint => {
  const first = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat';
  const second = first.replace('3001.dat', '3002.dat');
  const instructions = [first, '0 STEP', second].join('\n');
  const load = vi.spyOn(NovaToBricksApiService, 'instructions').mockResolvedValue(instructions);
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => {});
  mount({ ...model, generation: { ...model.generation, endpoint, ldr_content: [first, second].join('\n') } });
  act(() => button('Tools').click()); act(() => button('Export').click());
  await act(async () => button('Download LDraw').click());
  expect(load).toHaveBeenCalledWith('castle');
  const [content, name, format] = download.mock.calls[0];
  const file = exports.createModelExport(content, name, format);
  const text = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = reject;
    reader.readAsText(file.blob);
  });
  expect(LDrawParser.parseLDRContent(text).steps.map(step => step.parts.length)).toEqual([1, 1]);
});

it('shows an instruction error without downloading the display model', async () => {
  vi.spyOn(NovaToBricksApiService, 'instructions').mockRejectedValue(new Error('Instructions unavailable'));
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => {});
  mount({ ...model, generation: { ...model.generation, endpoint: 'novaToBricks' } });
  act(() => button('Tools').click()); act(() => button('Export').click());
  await act(async () => button('Download LDraw').click());
  expect(host.querySelector('[role="alert"]')?.textContent).toBe('Instructions unavailable');
  expect(download).not.toHaveBeenCalled();
});

it('disables downloads without a finished model and shows recoverable export errors', async () => {
  mount(null); act(() => button('Tools').click()); act(() => button('Export').click());
  expect(button('Download LDraw').disabled).toBe(true);
  mount(model, true); act(() => button('Export').click());
  expect(button('Download IO').disabled).toBe(true);
  mount(model, false);
  vi.spyOn(exports, 'downloadModel').mockImplementation(() => { throw new Error('Try the CSV instead.'); });
  await act(async () => button('Download parts list XML').click());
  expect(host.querySelector('[role="alert"]')?.textContent).toBe('Try the CSV instead.');
  act(() => button('Download parts list XML').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
  expect(document.activeElement).toBe(button('Tools'));
});

vi.mock('../src/components/SupportDialog', () => ({ SupportDialog: ({ open }: { open: boolean }) => open ? <div role="dialog">Support form</div> : null }));
const pet = vi.hoisted(() => ({ openPicker: vi.fn() }));
vi.mock('../src/contexts/PetContext', () => ({ usePet: () => pet }));
const toolRef = React.createRef<LandingToolsHandle>();
const settings = vi.fn();
function Location() { const loc = useLocation(); return <output>{loc.pathname}{loc.search}</output>; }
const mountBuddy = (selected: LandingModel | null = model, busy = false) => act(() => root.render(<MemoryRouter><Location /><LandingToolsMenu ref={toolRef} page="/" model={selected} busy={busy} generationSettings={{ open: false, controls: 'settings', onOpen: settings }} /></MemoryRouter>));
async function run(action: Parameters<LandingToolsHandle['runTool']>[0], id?: string) {
  let reply = ''; await act(async () => { reply = await toolRef.current!.runTool(action, id); }); return reply;
}

it.each(['ldraw', 'io', 'csv', 'xml'] as const)('pet downloads %s exactly once from the expected model', async format => {
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => {});
  mountBuddy();
  expect(await run(`export_${format}`, 'castle')).toBe('Starting your download.');
  expect(download).toHaveBeenCalledExactlyOnceWith(model.content, 'Castle', format);
});
it('refuses missing, changing and busy models and reports download failure', async () => {
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => { throw new Error('Unable to export this model.'); });
  mountBuddy(null); expect(await run('export_csv')).toContain('Open or create');
  mountBuddy(); expect(await run('export_csv', 'old-model')).toContain('selected model changed');
  mountBuddy(model, true); expect(await run('export_csv', 'castle')).toContain('still updating');
  expect(download).not.toHaveBeenCalled();
  mountBuddy(); expect(await run('export_csv', 'castle')).toBe('Unable to export this model.');
});
it.each(['export', 'import'] as const)('pet opens and focuses the %s format choices', async action => {
  mountBuddy(); await run(action);
  expect(host.querySelector(`ul[aria-label="${action === 'export' ? 'Export' : 'Import'} options"]`)).not.toBeNull();
  expect(document.activeElement?.textContent).toBe(action === 'export' ? 'Download LDraw' : 'Import LDraw');
});
it.each([
 ['import_ldraw', '/use-ai-to-edit-ldraw?format=ldraw'], ['import_io', '/use-ai-to-edit-ldraw?format=io'],
 ['convert_image', '/image-to-lego'], ['convert_glb', '/glb-to-lego'], ['convert_obj', '/obj-to-lego'], ['community', '/community'],
] as const)('pet opens the fixed %s destination', async (action, route) => {
 mountBuddy(); await run(action); expect(host.querySelector('output')?.textContent).toBe(route);
});
it('pet opens generation and buddy settings', async () => {
 mountBuddy(); await run('generation_settings'); expect(settings).toHaveBeenCalledWith(button('Tools'));
 await run('buddy_settings'); expect(pet.openPicker).toHaveBeenCalledWith('buddy_chat', button('Tools'));
});
it.each(['feedback', 'support'] as const)('pet opens %s for user submission', async action => {
 const fetch = vi.spyOn(globalThis, 'fetch'); mountBuddy();
 expect(await run(action)).toContain('press Send'); expect(host.querySelector('[role="dialog"]')?.textContent).toContain(action === 'support' ? 'Support' : 'Feedback');
 expect(fetch).not.toHaveBeenCalled();
});

const studio = vi.hoisted(() => ({ send: vi.fn().mockResolvedValue(undefined) }));
vi.mock('../src/utils/studioTransfer', () => ({ sendModel: studio.send, STUDIO_ORIGIN: 'https://studio.brickbuilder.ai' }));
it('opens the selected model in Studio from Tools and disables it during generation', async () => {
  mount(); act(() => button('Tools').click());
  await act(async () => button('Edit in BrickBuilder Studio').click());
  expect(studio.send).toHaveBeenCalledWith('https://studio.brickbuilder.ai/', { name: 'Castle', content: model.content });
  mount(model, true);
  expect(button('Edit in BrickBuilder Studio').disabled).toBe(true);
  mount(null);
  expect(button('Edit in BrickBuilder Studio')).toBeUndefined();
});

vi.mock('../src/utils/objectExport', () => ({ downloadObject: vi.fn() }));
it.each([['obj', 'Download OBJ'], ['glb', 'Download GLB'], ['stl', 'Download STL'], ['stl-parts', 'Download separate STL parts (ZIP)'], ['stl-parts-snug', 'Download snug-fit STL parts (ZIP)']] as const)('exports %s in the 3D objects section', async (format, label) => {
  const { downloadObject } = await import('../src/utils/objectExport');
  mount(); act(() => button('Tools').click()); act(() => button('Export').click());
  expect(host.textContent).not.toContain('3D objects');
  expect(button('Download OBJ').closest('li')?.className).toContain('border-t');
  await act(async () => button(label).click());
  expect(downloadObject).toHaveBeenCalledWith(model.content, 'Castle', format);
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_export_clicked', expect.objectContaining({ format }));
});

it('shows asynchronous 3D export errors and allows retrying', async () => {
  const { downloadObject } = await import('../src/utils/objectExport');
  vi.mocked(downloadObject).mockRejectedValueOnce(new Error('Missing geometry'));
  mount(); act(() => button('Tools').click()); act(() => button('Export').click());
  await act(async () => button('Download STL').click());
  expect(host.querySelector('[role="alert"]')?.textContent).toBe('Missing geometry');
  expect(button('Download STL').disabled).toBe(false);
});

 it('shows Photo Scanner only after the server approves the account', async () => {
  const check = vi.spyOn(PhotoScannerApi, 'access').mockResolvedValue({ allowed: false });
  scannerAuth.user = { id: 'other', email: 'someone@example.com' };
  await act(async () => { mount(); }); act(() => button('Tools').click());
  expect(host.querySelector('a[href="/photo-scanner"]')).toBeNull();
  check.mockResolvedValue({ allowed: true });
  scannerAuth.user = { id: 'approved', email: 'approved@example.com' };
  await act(async () => { mount(); });
  expect(host.querySelector('a[href="/photo-scanner"]')?.textContent).toBe('Photo Scanner');
  expect(host.querySelector('ul[aria-label="Tools"] > li')?.textContent).toBe('Photo Scanner');
  scannerAuth.user = null;
 });

it('exports the original LDraw of an unverified Pip draft without requesting verified instructions', async () => {
  const load = vi.spyOn(NovaToBricksApiService, 'instructions').mockRejectedValue(new Error('No verified instructions'));
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => {});
  const draft = '0 Unverified LDraw model';
  mount({ ...model, generation: { ...model.generation, endpoint: 'pipModelCall', status: 'failed',
    is_unverified_draft: true, ldr_content: draft } });
  act(() => button('Tools').click()); act(() => button('Export').click());
  await act(async () => button('Download LDraw').click());
  expect(download).toHaveBeenCalledWith(draft, 'Castle', 'ldraw');
  expect(load).not.toHaveBeenCalled();
});

it.each([['ldraw', 'Download LDraw'], ['io', 'Download IO']] as const)('exports %s when construction steps fail validation', async (format, label) => {
  vi.spyOn(NovaToBricksApiService, 'instructions').mockRejectedValue(new NovaInstructionPlanError());
  const download = vi.spyOn(exports, 'downloadModel').mockImplementation(() => {});
  mount({ ...model, generation: { ...model.generation, endpoint: 'novaToBricks', ldr_content: '0 Original' } });
  act(() => button('Tools').click()); act(() => button('Export').click());
  await act(async () => button(label).click());
  expect(download).toHaveBeenCalledWith('0 Original', 'Castle', format);
});
