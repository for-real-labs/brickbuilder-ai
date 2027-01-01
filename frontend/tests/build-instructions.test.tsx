vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => ({ featureAccess: 'allowed', getFeatureAccess: () => 'allowed', requireFeature: () => true, enabled: false, openUpgrade: vi.fn(), retryAccess: vi.fn() }) }));
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import { LandingModelWorkspace } from '../src/components/LandingModelWorkspace';
import { InstructionsPage } from '../src/pages/InstructionsPage';
import { GeneratedModelRedirect } from '../src/components/GeneratedModelRedirect';
import { GetGenerationApiService } from '../src/services/getGenerationApi';
import { LdrToMpdApiService } from '../src/services/ldrToMpdApi';
import { PipAgentApiService, InstructionPlanError } from '../src/services/pipAgentApi';
import { LDrawParser } from '../src/utils/ldrawParser';
import type { LandingModel } from '../src/hooks/useLandingModel';
import { readFileSync } from 'node:fs';
import { LDrawLoader } from 'three/examples/jsm/loaders/LDrawLoader.js';
import { LDrawConditionalLineMaterial } from 'three/examples/jsm/materials/LDrawConditionalLineMaterial.js';
import { buildInstructionThumbnailMpd } from '../src/components/InstructionPartImages';
import { BoxGeometry, Group, Mesh, MeshBasicMaterial, PerspectiveCamera } from 'three';
import { createInstructionStepAppearance } from '../src/utils/instructionStepAppearance';
import { createInstructionPartPicker, createPlacedPartPicker, type InstructionPartHover } from '../src/utils/instructionPartPicking';

const authState = vi.hoisted(() => ({ configured: false }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => ({ user: null, isSupabaseConfigured: authState.configured }) }));
vi.mock('../src/contexts/GenerationNotificationsContext', () => ({ useGenerationNotifications: () => ({ markViewed: vi.fn() }) }));
vi.mock('../src/components/LandingModelOrdering', () => ({ LandingModelOrdering: () => null }));
vi.mock('../src/components/ThreeLDRViewer', () => ({ ThreeLDRViewer: (props: { currentStepIndex?: number; highlightNewParts?: boolean; preserveOrientation?: boolean; initialCameraState?: {position: {x: number}}; onCameraChange?: (state: unknown) => void; onInstructionPartHover?: (part: InstructionPartHover | null) => void }) => <div data-testid={props.currentStepIndex === undefined ? 'model-viewer' : 'instructions-viewer'} data-highlight={String(props.highlightNewParts)} data-preserve-orientation={String(props.preserveOrientation)} data-camera-x={props.initialCameraState?.position.x}>Step {(props.currentStepIndex ?? 0) + 1}<div data-testid="hover-test-piece" onMouseEnter={() => props.onInstructionPartHover?.({ filename: "parts/5152.dat", colorCode: 15, x: 150, y: 180, stepIndex: props.currentStepIndex ?? 0 })} onMouseLeave={() => props.onInstructionPartHover?.(null)} /><button aria-label="Rotate test model" onClick={() => props.onCameraChange?.({position: {x: 12, y: 10, z: 10}, target: {x: 0, y: 0, z: 0}})} /></div> }));
vi.mock('../src/components/InstructionPartImages', async original => ({
  ...await original<typeof import('../src/components/InstructionPartImages')>(),
  useInstructionPartImages: (parts: Array<{filename: string; colorCode: number}>) =>
    new Map(parts.map(part => [`${part.colorCode}:${part.filename}`, `/preview/${part.colorCode}/${part.filename}.png`])),
}));
vi.mock('../src/components/SEO', () => ({ SEO: () => null }));
vi.mock('../src/components/SiteFooter', () => ({ SiteFooter: () => null }));
vi.mock('../src/components/ProfileMenu', () => ({ ProfileMenu: () => null }));
vi.mock('../src/components/NotificationMenu', () => ({ NotificationMenu: () => <button aria-label="Notifications" /> }));
vi.mock('../src/lib/supabase', () => ({ supabase: { auth: { getSession: async () => ({ data: { session: null } }) } } }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));

const instructions = '0 FILE model.ldr\n1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n0 STEP\n1 14 0 -24 0 1 0 0 0 1 0 0 0 1 custom.dat\n0 STEP\n0 FILE custom.dat\n0 !LDRAW_ORG Unofficial_Part\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat\n';

const chimneyInstructions = `0 BrickBuilder construction export from LDraw Nova
1 15 0 -96 0 1 0 0 0 1 0 0 0 1 3001.dat
0 STEP
0 !BRICKBUILDER BUILD_TOGETHER
1 15 0 -120 0 0 0 1 0 1 0 -1 0 0 5152.dat
1 15 -30 -96 -30 -1 0 0 0 1 0 0 0 -1 2420.dat
0 STEP
1 15 0 -144 0 1 0 0 0 1 0 0 0 1 3001.dat
0 STEP
0 FILE parts/5152.dat
0 Brick 1 x 2 with Groove
0 FILE parts/2420.dat
0 Plate 2 x 2 Corner
`;

it('updates only changed step ranges and restores the original materials when switching colors or going back', () => {
  const geometry = new BoxGeometry();
  const red = new MeshBasicMaterial({ color: 0xff0000 });
  const yellow = new MeshBasicMaterial({ color: 0xffff00 });
  const grey = new MeshBasicMaterial({ color: 0x888888 });
  const parts = [new Mesh(geometry, red), new Mesh(geometry, [red, yellow]), new Mesh(geometry, yellow)];
  const appearance = createInstructionStepAppearance(parts, grey);

  appearance.update(2, 1);
  expect(parts.map(part => part.visible)).toEqual([true, true, false]);
  expect(parts.map(part => part.material)).toEqual([grey, [red, yellow], yellow]);
  const unchanged = vi.spyOn(parts[0], 'traverse');
  appearance.update(3, 2);
  expect(unchanged).not.toHaveBeenCalled();
  expect(parts.map(part => part.material)).toEqual([grey, grey, yellow]);

  appearance.update(3, 0);
  expect(parts.map(part => part.material)).toEqual([red, [red, yellow], yellow]);
  appearance.update(1, 0);
  expect(parts.map(part => part.visible)).toEqual([true, false, false]);
  appearance.update(3, 2);
  appearance.dispose();
  expect(parts.map(part => part.material)).toEqual([red, [red, yellow], yellow]);
  geometry.dispose();
  red.dispose();
  yellow.dispose();
});

it('shows step controls and part details while the 3D conversion is still pending', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  let finishConversion!: (result: Awaited<ReturnType<typeof LdrToMpdApiService.convertLdrToMpd>>) => void;
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockReturnValue(new Promise(resolve => { finishConversion = resolve; }));
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/instructions?id=nova']}><InstructionsPage /></MemoryRouter>));
    expect(container.querySelector('h1')?.textContent).toBe('Building Instructions');
    expect(container.querySelector('.instructions-canvas [role="status"]')?.getAttribute('aria-label')).toBe('Loading building instructions');
    expect(container.querySelector('.instructions-parts')?.textContent).toContain('Parts added in this step');
    const next = [...container.querySelectorAll('button')].find(button => button.textContent === 'Next')!;
    await act(async () => next.click());
    expect(container.querySelector<HTMLInputElement>('[aria-label="Instruction step"]')?.value).toBe('2');
    await act(async () => finishConversion({ mpd_content: instructions, message: 'ok' }));
    expect(container.querySelector('.instructions-canvas [role="status"]')).toBeNull();
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 2');
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.restoreAllMocks();
  }
});

it('keeps the chimney pair together and limits assembly metadata to its own step', () => {
  const model = LDrawParser.parseLDRContent(chimneyInstructions);
  expect(model.steps.map(step => step.parts.length)).toEqual([1, 2, 1]);
  expect(model.steps.map(step => !!step.buildTogether)).toEqual([false, true, false]);
  expect(model.steps[1].parts.map(part => part.filename)).toEqual(['5152.dat', '2420.dat']);
  expect(model.steps[1].cumulativeParts).toHaveLength(3);
  const withoutTrailingStep = chimneyInstructions.split('0 STEP').slice(0, 2).join('0 STEP');
  expect(LDrawParser.parseLDRContent(withoutTrailingStep).steps[1].buildTogether).toBe(true);
  expect(LDrawParser.parseLDRContent('0 !BRICKBUILDER BUILD_TOGETHER\n' + instructions).steps[0].buildTogether).toBeUndefined();
});

it('shows assemble-first guidance and both chimney pieces only on their grouped step', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'chimney', endpoint: 'novaToBricks', status: 'completed', ldr_content: 'flat preview' } as never);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(chimneyInstructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: chimneyInstructions } as never);
  const { InstructionsViewer } = await import('../src/pages/InstructionsPage');
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  const next = () => Array.from(container.querySelectorAll('button')).find(button => button.textContent?.trim() === 'Next')!;
  try {
    await act(async () => root.render(<MemoryRouter><InstructionsViewer generationId="chimney" embedded /></MemoryRouter>));
    expect(container.querySelector('.instructions-assembly-note')).toBeNull();
    await act(async () => next().click());
    expect(container.querySelector('.instructions-step-heading')?.textContent).toContain('Add 2 parts');
    expect(container.querySelector('.instructions-assembly-note')?.textContent).toBe('Connect these pieces first, then attach them to the model.');
    const parts = container.querySelector('.instructions-parts[data-build-together="true"]')!;
    const rows = [...parts.querySelectorAll('li')];
    expect(rows).toHaveLength(2);
    expect(rows[0].firstElementChild?.querySelector('img')?.getAttribute('src')).toBe('/preview/15/5152.dat.png');
    expect(rows[1].firstElementChild?.querySelector('img')?.getAttribute('src')).toBe('/preview/15/2420.dat.png');
    expect(parts.querySelectorAll('img')).toHaveLength(2);
    const testPiece = container.querySelector('[data-testid="hover-test-piece"]')!;
    act(() => testPiece.dispatchEvent(new MouseEvent('mouseover', { bubbles: true })));
    expect(container.querySelector('[role="tooltip"]')?.textContent).toBe('Type: Brick 1x2 with GrooveColor: White');
    expect(rows[0].hasAttribute('data-inspected')).toBe(true);
    expect(rows[1].hasAttribute('data-inspected')).toBe(false);
    act(() => testPiece.dispatchEvent(new MouseEvent('mouseout', { bubbles: true })));
    expect(container.querySelector('[role="tooltip"]')).toBeNull();
    expect(rows[0].hasAttribute('data-inspected')).toBe(false);
    expect(parts.textContent).toContain('Brick 1x2 with Groove');
    expect(parts.textContent).toContain('Plate 2x2 Corner');
    expect(parts.textContent).not.toContain('.dat');
    await act(async () => next().click());
    expect(container.querySelector('.instructions-assembly-note')).toBeNull();
    expect(container.querySelector('.instructions-step-heading')?.textContent).toContain('Add 1 part');
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});

it('packs separate colored thumbnail models from the existing part definitions', async () => {
  const mpd = buildInstructionThumbnailMpd([
    { filename: 'tile.dat', colorCode: 4 },
    { filename: 'missing.dat', colorCode: 4 },
    { filename: 'tile.dat', colorCode: 14 },
  ], [
    '0 FILE source.ldr',
    '0 !COLOUR Red CODE 4 VALUE #C91A09 EDGE #333333',
    '0 !COLOUR Yellow CODE 14 VALUE #F2CD37 EDGE #333333',
  ].join('\n'), [
    '0 FILE parts/tile.dat',
    '0 !LDRAW_ORG Part',
    '3 16 0 0 0 10 0 0 0 0 10',
  ].join('\n'));
  const loader = new LDrawLoader().setConditionalLineMaterial(LDrawConditionalLineMaterial);
  const model = await new Promise<Group>((resolve, reject) => loader.parse(mpd, resolve, reject));
  expect(model.children.map(child => child.name)).toEqual(['__brickbuilder_thumbnail_0.ldr', '__brickbuilder_thumbnail_2.ldr']);
  expect(model.children.map(child => child.userData.colorCode)).toEqual(['4', '14']);
  expect(model.children.every(child => child.children.length === 1)).toBe(true);
});

it('picks current-step pieces but keeps occlusion from earlier pieces', () => {
  const camera = new PerspectiveCamera(45, 1, 0.1, 100);
  camera.position.z = 10;
  camera.updateMatrixWorld();
  const part = (filename: string, colorCode: string, z: number) => {
    const group = new Group();
    group.name = filename;
    group.userData.colorCode = colorCode;
    const mesh = new Mesh(new BoxGeometry(1, 1, 1), new MeshBasicMaterial());
    group.add(mesh);
    group.position.z = z;
    group.updateMatrixWorld(true);
    return group;
  };
  const back = part('parts/3001.dat', '4', 0);
  const front = part('parts/3002.dat', '15', 2);
  const hidden = part('parts/3003.dat', '14', 4);
  hidden.visible = false;
  const pick = createInstructionPartPicker([back, front, hidden], 1);
  expect(pick(camera, 0, 0)).toEqual({ filename: 'parts/3002.dat', colorCode: 15 });
  const pickPlacement = createPlacedPartPicker([back, front, hidden], 0);
  expect(pickPlacement(camera, 0, 0)).toEqual({ filename: 'parts/3002.dat', colorCode: 15, index: 1 });
  expect(pick(camera, 0.9, 0.9)).toBeUndefined();
  // The nearer copy is from a previous step, even though the same piece is also added now.
  const previousCopy = part('parts/3002.dat', '15', 4);
  const pickThroughPrevious = createInstructionPartPicker([previousCopy, front], 1);
  expect(pickThroughPrevious(camera, 0, 0)).toBeUndefined();
});

it('does not show a notification bell in the guest instructions header', async () => {
  authState.configured = true;
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'nova', endpoint: 'novaToBricks', status: 'completed', name: 'Garden cottage', prompt: 'cottage', ldr_content: 'flat preview' } as never);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const container = document.createElement('div'); document.body.appendChild(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/instructions?id=nova']}><InstructionsPage /></MemoryRouter>));
    expect(container.querySelector('header [aria-label="Notifications"]')).toBeNull();
  } finally {
    act(() => root.unmount());
    container.remove();
    authState.configured = false;
  }
});

it('loads Nova construction steps into the existing viewer and supports Previous/Next without playback', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'nova', endpoint: 'novaToBricks', status: 'completed', name: 'Garden cottage', prompt: 'cottage', ldr_content: 'flat preview' } as never);
  const get = vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  const pack = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const styles = document.createElement('style');
  styles.textContent = readFileSync('src/pages/InstructionsViewer.css', 'utf8');
  document.head.append(styles);
  const container = document.createElement('div'); document.body.appendChild(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/instructions?id=nova']}><InstructionsPage /></MemoryRouter>));
    expect(get).toHaveBeenCalledWith('nova', expect.any(AbortSignal));
    expect(pack).toHaveBeenCalledWith(instructions, 'cottage', undefined, expect.any(AbortSignal));
    expect(container.querySelector('iframe')).toBeNull();
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 1');
    const colors = container.querySelector<HTMLButtonElement>('.instructions-canvas > .instructions-colors-toggle')!;
    expect(getComputedStyle(colors).position).toBe('absolute');
    expect(getComputedStyle(colors).top).toBe('8px');
    expect(getComputedStyle(colors).minHeight).toBe('44px');
    const next = Array.from(container.querySelectorAll('button')).find(button => button.textContent?.includes('Next'))!;
    act(() => next.click());
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 2');
    expect(container.textContent).toContain('Custom part');
    expect(container.textContent).not.toContain('custom.dat');
    const previous = Array.from(container.querySelectorAll('button')).find(button => button.textContent?.includes('Previous'))!;
    act(() => previous.click());
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 1');
  } finally { act(() => root.unmount()); container.remove(); styles.remove(); }
});

it('does not count embedded part geometry as extra building placements or steps', () => {
  const model = LDrawParser.parseLDRContent(instructions);
  expect(model.parts).toHaveLength(2);
  expect(model.steps).toHaveLength(2);
  expect(model.steps[1].parts[0].filename).toBe('custom.dat');
  expect(LDrawParser.embeddedDefinitions(instructions)).toContain('0 FILE custom.dat');
});


it('shows repair guidance when connected instruction planning fails', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ endpoint: 'novaToBricks', status: 'completed' } as never);
  vi.spyOn(PipAgentApiService, 'instructions').mockRejectedValue(new InstructionPlanError());
  const container = document.createElement('div'); document.body.appendChild(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/instructions?id=nova']}><InstructionsPage /></MemoryRouter>));
    expect(container.textContent).toContain('Edit the model to repair those connections');
    expect(container.querySelector('[data-testid="instructions-viewer"]')).toBeNull();
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});


function LocationProbe() {
  const location = useLocation();
  return <output data-testid="location">{location.pathname}{location.search}</output>;
}
const landingModel = (id: string): LandingModel => ({
  generation: { generation_id: id, endpoint: 'novaToBricks', status: 'completed', name: 'Garden cottage', prompt: 'cottage' },
  content: 'flat preview',
} as LandingModel);

it('loads a linked instruction step and keeps standalone step links working', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/instructions?id=nova&step=2']}><LocationProbe /><InstructionsPage /></MemoryRouter>));
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 2');
    act(() => Array.from(container.querySelectorAll('button')).find(el => el.textContent?.trim() === 'Previous')!.click());
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe('/instructions?id=nova&step=1');
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});

it('resumes saved instructions per model and gives linked steps precedence', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => landingModel(id).generation);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(chimneyInstructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: chimneyInstructions } as never);
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  const open = (url: string) => act(async () => root.render(
    <MemoryRouter key={url} initialEntries={[url]}><LocationProbe /><InstructionsPage /></MemoryRouter>,
  ));
  const stepInput = () => container.querySelector<HTMLInputElement>('input[aria-label="Instruction step"]')!;
  const clickNext = () => act(() => Array.from(container.querySelectorAll('button')).find(el => el.textContent?.trim() === 'Next')!.click());
  try {
    await open('/instructions?id=nova');
    expect(stepInput().value).toBe('1');
    clickNext();
    expect(stepInput().value).toBe('2');

    await open('/instructions?id=other');
    expect(stepInput().value).toBe('1');
    await open('/instructions?id=nova');
    expect(stepInput().value).toBe('2');
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe('/instructions?id=nova&step=2');

    await act(async () => root.render(<MemoryRouter key="landing" initialEntries={['/?id=nova']}>
      <LocationProbe />
      <LandingModelWorkspace model={landingModel('nova')} busy={false}>{null}</LandingModelWorkspace>
    </MemoryRouter>));
    await act(async () => container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!.click());
    expect(stepInput().value).toBe('2');
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe('/?id=nova&instructions=1&step=2');

    await open('/instructions?id=nova&step=3');
    expect(stepInput().value).toBe('3');
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(stepInput(), '1');
      stepInput().dispatchEvent(new Event('input', { bubbles: true }));
    });
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe('/instructions?id=nova&step=1');
    await open('/instructions?id=nova');
    expect(stepInput().value).toBe('1');
  } finally { act(() => root.unmount()); container.remove(); }
});

it('resumes a locally opened model without mixing progress across model contents', async () => {
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  const open = (key: string, ldrContent?: string) => act(async () => root.render(
    <MemoryRouter key={key} initialEntries={[{
      pathname: '/instructions',
      state: ldrContent ? { ldrContent, modelName: 'same-name.ldr', mpdContent: ldrContent } : null,
    }]}><InstructionsPage /></MemoryRouter>,
  ));
  const step = () => container.querySelector<HTMLInputElement>('input[aria-label="Instruction step"]')?.value;
  try {
    await open('first', instructions);
    act(() => Array.from(container.querySelectorAll('button')).find(el => el.textContent?.trim() === 'Next')!.click());
    expect(step()).toBe('2');
    await open('cached');
    expect(step()).toBe('2');
    await open('different-model', chimneyInstructions);
    expect(step()).toBe('1');
    await open('first-again', instructions);
    expect(step()).toBe('2');
  } finally { act(() => root.unmount()); container.remove(); }
});

it('lets an embedded instruction load recover without leaving the dialogue', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  const load = vi.spyOn(PipAgentApiService, 'instructions').mockRejectedValueOnce(new InstructionPlanError()).mockResolvedValueOnce(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const { InstructionsViewer } = await import('../src/pages/InstructionsPage');
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter><InstructionsViewer generationId="nova" embedded /></MemoryRouter>));
    expect(container.querySelector('[role="alert"]')?.textContent).toContain('Edit the model to repair those connections');
    await act(async () => container.querySelector<HTMLButtonElement>('.instructions-retry')!.click());
    expect(load).toHaveBeenCalledTimes(2);
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 1');
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});

it('keeps the instructions visible and allows retrying a stalled request', async () => {
  vi.useFakeTimers();
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  const load = vi.spyOn(PipAgentApiService, 'instructions')
    .mockReturnValueOnce(new Promise(() => {}))
    .mockResolvedValueOnce(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const { InstructionsViewer } = await import('../src/pages/InstructionsPage');
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter><InstructionsViewer generationId="nova" embedded /></MemoryRouter>));
    await act(async () => vi.advanceTimersByTimeAsync(60_000));
    expect(load.mock.calls[0][1]?.aborted).toBe(true);
    expect(container.querySelector('.instructions-canvas [role="alert"]')?.textContent).toContain('took too long');
    expect(container.querySelector('.instructions-navigation')).not.toBeNull();
    await act(async () => container.querySelector<HTMLButtonElement>('.instructions-retry')!.click());
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 1');
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.restoreAllMocks();
    vi.useRealTimers();
  }
});

it('ignores instruction results from a model that has been replaced', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => landingModel(id).generation);
  let resolveOld!: (value: string) => void;
  vi.spyOn(PipAgentApiService, 'instructions').mockImplementation(id => id === 'old' ? new Promise(resolve => { resolveOld = resolve; }) : Promise.resolve(instructions));
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const { InstructionsViewer } = await import('../src/pages/InstructionsPage');
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  const render = (id: string) => root.render(<MemoryRouter><InstructionsViewer generationId={id} embedded /></MemoryRouter>);
  try {
    await act(async () => render('old'));
    expect(container.querySelector('.instructions-canvas [role="status"]')?.getAttribute('aria-label')).toBe('Loading building instructions');
    await act(async () => render('new'));
    await act(async () => resolveOld(instructions));
    expect(convert).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 1');
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});


it('opens instructions from the landing footer and preserves steps, colors and dialogue when toggling views', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  const get = vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  const styles = document.createElement('style');
  styles.textContent = readFileSync('src/components/LandingModelWorkspace.css', 'utf8')
    + readFileSync('src/pages/InstructionsViewer.css', 'utf8');
  document.head.append(styles);
  const button = (text: string) => Array.from(container.querySelectorAll('button')).find(el => el.textContent?.trim() === text)!;
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/?id=nova&exact=1']}><LocationProbe />
      <LandingModelWorkspace model={landingModel('nova')} busy={false}><input aria-label="Dialogue" defaultValue="Keep my conversation" /></LandingModelWorkspace>
    </MemoryRouter>));
    const dialogue = container.querySelector('input[aria-label="Dialogue"]');
    const toggle = container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!;
    await act(async () => { toggle.click(); await new Promise(resolve => setTimeout(resolve, 0)); });
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 1');
    expect(container.querySelector('.landing-model-heading')).toBeNull();
    const colors = container.querySelector<HTMLButtonElement>('.instructions-colors-toggle')!;
    const xray = button('X-ray');
    act(() => xray.click());
    expect(xray.getAttribute('aria-pressed')).toBe('true');
    expect(posthog.capture).toHaveBeenCalledWith('instructions_xray_toggled', expect.objectContaining({ enabled: true }));
    act(() => xray.click());
    expect(xray.getAttribute('aria-pressed')).toBe('false');
    expect(colors.textContent).toBe('Show colors');
    expect(colors.getAttribute('aria-pressed')).toBe('false');
    expect(getComputedStyle(colors).top).toBe('64px');
    expect(getComputedStyle(colors).minHeight).toBe('44px');
    const back = button('Back to model');
    expect(back.nextElementSibling).toBe(button('Parts list'));
    expect(back.closest('.instructions-step-heading')).not.toBeNull();
    expect(toggle.isConnected).toBe(false);
    act(() => button('Next').click());
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 2');
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe('/?id=nova&exact=1&instructions=1&step=2');
    act(() => colors.click());
    expect(colors.textContent).toBe('Hide colors');
    expect(colors.getAttribute('aria-pressed')).toBe('true');
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.getAttribute('data-highlight')).toBe('false');
    act(() => back.click());
    expect(container.querySelector('[data-testid="model-viewer"]')).not.toBeNull();
    expect(container.querySelector('[data-testid="instructions-viewer"]')).toBeNull();
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe('/?id=nova&exact=1');
    act(() => button('Show instructions').click());
    expect(get).toHaveBeenCalledTimes(1);
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.textContent).toBe('Step 2');
    expect(container.querySelector('[data-testid="instructions-viewer"]')?.getAttribute('data-highlight')).toBe('false');
    expect(container.querySelector('input[aria-label="Dialogue"]')).toBe(dialogue);
    expect((dialogue as HTMLInputElement).value).toBe('Keep my conversation');
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe('/?id=nova&exact=1&instructions=1&step=2');
    expect(container.querySelector('iframe')).toBeNull();
  } finally { act(() => root.unmount()); container.remove(); styles.remove(); vi.restoreAllMocks(); }
});

it('shows desktop and mobile 3D controls and closes the help before closing expanded instructions', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/?id=nova&instructions=1']}>
      <LandingModelWorkspace model={landingModel('nova')} busy={false}>{null}</LandingModelWorkspace>
    </MemoryRouter>));
    const viewer = container.querySelector('.landing-model-panel')!;
    const toggle = viewer.querySelector<HTMLButtonElement>('.instructions-canvas button[aria-label="3D controls"]')!;
    const help = document.getElementById(toggle.getAttribute('aria-controls')!)!;
    expect(help.hidden).toBe(true);
    expect(toggle.querySelector('.lucide-info')).not.toBeNull();
    await act(async () => toggle.click());
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(toggle.getAttribute('aria-label')).toBe('Close 3D controls');
    expect(toggle.querySelector('.lucide-info')).toBeNull();
    expect(toggle.querySelector('.lucide-x')).not.toBeNull();
    expect(help.hidden).toBe(false);
    expect(document.activeElement).toBe(help);
    expect([...help.querySelectorAll('thead th')].map(heading => heading.textContent)).toEqual(['Desktop', 'Mobile']);
    expect([...help.querySelectorAll('tbody tr')].map(row => [...row.children].map(cell => cell.textContent))).toEqual([
      ['Rotate', 'Left-click and drag', 'One-finger drag'],
      ['Pan', 'Right-click and drag', 'Two-finger drag'],
      ['Zoom', 'Scroll', 'Pinch in or out'],
    ]);
    expect(posthog.capture).toHaveBeenCalledWith('instructions_viewer_controls_opened', { generation_id: 'nova', source: 'landing' });
    const wheel = new Event('wheel', { bubbles: true, cancelable: true });
    help.dispatchEvent(wheel);
    expect(wheel.defaultPrevented).toBe(false);

    await act(async () => help.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })));
    expect(help.hidden).toBe(true);
    expect(document.activeElement).toBe(toggle);
    expect(viewer.getAttribute('data-expanded')).toBe('true');

    await act(async () => toggle.click());
    await act(async () => toggle.click());
    expect(help.hidden).toBe(true);
    expect(toggle.getAttribute('aria-label')).toBe('3D controls');
    expect(toggle.querySelector('.lucide-info')).not.toBeNull();
    expect(document.activeElement).toBe(toggle);
    expect(posthog.capture).toHaveBeenCalledWith('instructions_viewer_controls_closed', {
      generation_id: 'nova', source: 'landing', method: 'button',
    });

    await act(async () => toggle.click());
    await act(async () => viewer.querySelector('.instructions-colors-toggle')!.dispatchEvent(new Event('pointerdown', { bubbles: true })));
    expect(help.hidden).toBe(true);
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.restoreAllMocks();
  }
});

it('uses left and right arrows only while landing instructions are visible and focus is outside inputs', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  const press = (key: string, target: EventTarget = document.body) => act(() => {
    target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  });
  const step = () => container.querySelector<HTMLInputElement>('input[aria-label="Instruction step"]')!.value;

  try {
    await act(async () => root.render(<MemoryRouter><LocationProbe /><LandingModelWorkspace model={landingModel('nova')} busy={false}>
      <textarea aria-label="Dialogue" />
    </LandingModelWorkspace></MemoryRouter>));
    const toggle = container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!;
    await act(async () => toggle.click());
    expect(step()).toBe('1');
    press('ArrowLeft');
    expect(step()).toBe('1');
    press('ArrowRight');
    expect(step()).toBe('2');
    expect(container.querySelector('[data-testid="location"]')?.textContent).toContain('instructions=1&step=2');
    press('ArrowRight');
    expect(step()).toBe('2');
    press('ArrowLeft', container.querySelector('input[aria-label="Instruction step"]')!);
    press('ArrowLeft', container.querySelector('textarea')!);
    expect(step()).toBe('2');
    act(() => container.querySelector<HTMLButtonElement>('.instructions-heading-actions button')!.click());
    press('ArrowLeft');
    act(() => container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!.click());
    expect(step()).toBe('2');
    press('ArrowLeft');
    expect(step()).toBe('1');
    expect(container.querySelector('[data-testid="location"]')?.textContent).toContain('instructions=1&step=1');
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});

it.each([[2, 2], [999, 1]])('opens landing instructions directly from step %s and displays step %s', async (linkedStep, expectedStep) => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(landingModel('nova').generation);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(instructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: instructions } as never);
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={[`/?id=nova&exact=1&instructions=1&step=${linkedStep}`]}>
      <LocationProbe /><LandingModelWorkspace model={landingModel('nova')} busy={false}>{null}</LandingModelWorkspace>
    </MemoryRouter>));
    expect(container.querySelector('.landing-model-panel')?.getAttribute('data-expanded')).toBe('true');
    expect(container.querySelector<HTMLInputElement>('input[aria-label="Instruction step"]')?.value).toBe(String(expectedStep));
    expect(container.querySelector('[data-testid="location"]')?.textContent).toBe(`/?id=nova&exact=1&instructions=1&step=${expectedStep}`);
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});


it('shows the step and part count in the mobile heading and keeps both parts controls below navigation', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'chimney', endpoint: 'novaToBricks', status: 'completed' } as never);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(chimneyInstructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: chimneyInstructions } as never);
  const { InstructionsViewer } = await import('../src/pages/InstructionsPage');
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter><InstructionsViewer generationId="chimney" initialStep={2} embedded
      mobileBackButton={<button type="button">Back</button>} /></MemoryRouter>));
    const heading = container.querySelector('.instructions-step-heading')!;
    expect(heading.firstElementChild?.textContent).toBe('Back');
    expect(heading.querySelector('h4')?.textContent?.trim()).toBe('Step 2 * Parts added 2');
    expect(heading.querySelector('.instructions-parts-toggle')).toBeNull();
    expect(heading.textContent).not.toContain('Add 2 parts');
    const actions = container.querySelector('.instructions-parts-actions')!;
    const stepParts = actions.querySelector<HTMLButtonElement>('.instructions-step-parts-toggle')!;
    const partsList = actions.querySelector<HTMLButtonElement>('.instructions-parts-toggle')!;
    expect(actions.previousElementSibling?.classList.contains('instructions-navigation')).toBe(true);
    expect(stepParts.nextElementSibling).toBe(partsList);
    expect(stepParts.textContent).toBe('Show parts this step');
    expect(partsList.textContent).toBe('Parts list');
    await act(async () => stepParts.click());
    await act(async () => partsList.click());
    expect(partsList.textContent).toBe('Step parts');
    expect(container.querySelector('.instructions-parts')?.hasAttribute('data-all-parts')).toBe(true);
    await act(async () => partsList.click());
    expect(actions.querySelector('.instructions-step-parts-toggle')?.textContent).toBe('Hide parts this step');
    const next = [...container.querySelectorAll('button')].find(button => button.textContent === 'Next')!;
    await act(async () => next.click());
    expect(heading.querySelector('h4')?.textContent?.trim()).toBe('Step 3 * Parts added 1');
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.restoreAllMocks();
  }
});

it('toggles mobile step parts while keeping the complete list and step navigation available', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'chimney', endpoint: 'novaToBricks', status: 'completed' } as never);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(chimneyInstructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: chimneyInstructions } as never);
  const { InstructionsViewer } = await import('../src/pages/InstructionsPage');
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  const mobileToggle = () => container.querySelector<HTMLButtonElement>('.instructions-step-parts-toggle')!;
  const fullList = () => container.querySelector<HTMLButtonElement>('.instructions-parts-toggle')!;
  const parts = () => container.querySelector<HTMLElement>('.instructions-parts')!;
  try {
    await act(async () => root.render(<MemoryRouter><InstructionsViewer generationId="chimney" initialStep={2} embedded /></MemoryRouter>));
    expect(mobileToggle().textContent).toBe('Show parts this step');
    expect(mobileToggle().getAttribute('aria-expanded')).toBe('false');
    expect(mobileToggle().getAttribute('aria-controls')).toBe(parts().id);
    expect(parts().hasAttribute('data-step-parts-collapsed')).toBe(true);

    await act(async () => fullList().click());
    expect(parts().hasAttribute('data-step-parts-collapsed')).toBe(false);
    expect(parts().hasAttribute('data-all-parts')).toBe(true);
    expect(mobileToggle()).toBeNull();
    await act(async () => fullList().click());
    expect(parts().hasAttribute('data-step-parts-collapsed')).toBe(true);

    await act(async () => mobileToggle().click());
    expect(mobileToggle().textContent).toBe('Hide parts this step');
    expect(mobileToggle().getAttribute('aria-expanded')).toBe('true');
    expect(parts().hasAttribute('data-step-parts-collapsed')).toBe(false);
    expect(parts().querySelectorAll('li')).toHaveLength(2);
    expect(posthog.capture).toHaveBeenCalledWith('instructions_step_parts_toggled', {
      generation_id: 'chimney', step: 2, expanded: true, source: 'landing',
    });

    const next = [...container.querySelectorAll('button')].find(button => button.textContent === 'Next')!;
    await act(async () => next.click());
    expect(mobileToggle().getAttribute('aria-expanded')).toBe('true');
    expect(parts().querySelectorAll('li')).toHaveLength(1);
    await act(async () => mobileToggle().click());
    expect(parts().hasAttribute('data-step-parts-collapsed')).toBe(true);
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.restoreAllMocks();
  }
});

it('opens the complete parts list from embedded instructions and returns to the same step', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'chimney', endpoint: 'novaToBricks', status: 'completed' } as never);
  vi.spyOn(PipAgentApiService, 'instructions').mockResolvedValue(chimneyInstructions);
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: chimneyInstructions } as never);
  const { InstructionsViewer } = await import('../src/pages/InstructionsPage');
  const posthog = (await import('posthog-js')).default;
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter><InstructionsViewer generationId="chimney" initialStep={2} embedded /></MemoryRouter>));
    const toggle = container.querySelector<HTMLButtonElement>('.instructions-parts-toggle')!;
    expect(toggle.textContent).toBe('Parts list');
    await act(async () => toggle.click());
    const parts = container.querySelector('.instructions-parts')!;
    expect(parts.id).toBe(toggle.getAttribute('aria-controls'));
    expect(toggle.getAttribute('aria-pressed')).toBe('true');
    expect(parts.querySelector('h5')?.textContent).toBe('Parts list · 4 pieces');
    expect(parts.querySelectorAll('li')).toHaveLength(3);
    expect(parts.textContent).toContain('Quantity: 2');
    expect(parts.querySelectorAll('img')).toHaveLength(3);
    expect(container.querySelector('.instructions-assembly-note')).toBeNull();
    expect(posthog.capture).toHaveBeenCalledWith('instructions_parts_list_toggled', { generation_id: 'chimney', show_all_parts: true, source: 'landing' });
    await act(async () => toggle.click());
    expect(parts.querySelectorAll('li')).toHaveLength(2);
    expect(parts.textContent).toContain('Assemble first');
    expect(container.querySelector<HTMLInputElement>('[aria-label="Instruction step"]')?.value).toBe('2');
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});

it('opens a printed local model link at the requested step and asks for the original file on another device', async () => {
  const fixture = instructions;
  let hash = 2166136261;
  for (let i = 0; i < fixture.length; i++) hash = Math.imul(hash ^ fixture.charCodeAt(i), 16777619);
  const path = '/instructions?step=2&local=' + fixture.length + '%3A' + (hash >>> 0);
  const container = document.createElement('div');
  const root = createRoot(container);
  document.body.append(container);
  const render = (key: string) => root.render(<MemoryRouter key={key} initialEntries={[path]}><GeneratedModelRedirect instructions /></MemoryRouter>);
  try {
    localStorage.setItem('lastGenerationId', 'a-different-saved-build');
    localStorage.setItem('lastLdrContent', 'some other model');
    await act(async () => render('new-device'));
    expect(container.textContent).toContain('Choose the original LDraw file to open step 2');
    localStorage.setItem('lastLdrContent', fixture);
    localStorage.setItem('lastMpdContent', fixture);
    await act(async () => render('original-device'));
    expect(container.querySelector('[data-testid=instructions-viewer]')?.textContent).toBe('Step 2');
    expect(container.querySelector('.booklet-export-button')).not.toBeNull();
  } finally { act(() => root.unmount()); container.remove(); localStorage.clear(); }
});

it('reads the selected draft steps for a kit instruction link', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...landingModel('draft').generation, status: 'failed', is_unverified_draft: true, ldr_content: chimneyInstructions,
  });
  const published = vi.spyOn(PipAgentApiService, 'instructions');
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: chimneyInstructions } as never);
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/instructions?id=draft']}><InstructionsPage /></MemoryRouter>));
    expect(published).not.toHaveBeenCalled();
    expect(convert.mock.calls[0][0]).toBe(chimneyInstructions);
    expect(container.querySelector('[data-testid="instructions-viewer"]')).not.toBeNull();
  } finally { act(() => root.unmount()); container.remove(); vi.restoreAllMocks(); }
});

it('keeps the approximate order notice in the screen viewer and out of printed steps', async () => {
  const content = '0 !BRICKBUILDER SUGGESTED_ORDER\r\n' + chimneyInstructions;
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...landingModel('uploaded').generation, endpoint: 'generateInstructions', ldr_content: content,
  });
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: content } as never);
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/instructions?id=uploaded']}><InstructionsPage /></MemoryRouter>));
    const note = container.querySelector('[role=note]');
    expect(note?.textContent).toContain('Check the order');
    expect(note?.classList.contains('print:hidden')).toBe(true);
    expect(container.querySelector('.booklet-export-button')).not.toBeNull();
  } finally { act(() => root.unmount()); vi.restoreAllMocks(); }
});
