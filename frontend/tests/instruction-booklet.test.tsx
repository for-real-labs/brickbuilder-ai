import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeAll, expect, it, vi } from 'vitest';
import { BoxGeometry, EdgesGeometry, Group, InstancedMesh, LineSegments, Mesh } from 'three';
import { BookletExport } from '../src/components/BookletExport';
import { createPreviousBricks } from '../src/utils/booklet/previousBricks';
import { LDrawParser } from '../src/utils/ldrawParser';
import type { BookletInput } from '../src/utils/booklet/createBooklet';

const mocks = vi.hoisted(() => ({ create: vi.fn(), capture: vi.fn() }));
vi.mock('posthog-js', () => ({ default: { capture: mocks.capture } }));
vi.mock('../src/utils/booklet/createBooklet', async original => ({
  ...await original<typeof import('../src/utils/booklet/createBooklet')>(), createBooklet: mocks.create,
}));
const { bookletParts } = await import('../src/utils/booklet/createBooklet');
const placement = (color: number) => '1 ' + color + ' 0 0 0 1 0 0 0 1 0 0 0 1 pane_with frame.dat';
const content = [placement(4), placement(4), '0 STEP', placement(1), '0 STEP', placement(4),
  '0 FILE pane_with frame.dat', placement(16)].join('\n');
const model = LDrawParser.parseLDRContent(content, 'House');
beforeAll(() => {
  Object.defineProperties(HTMLDialogElement.prototype, {
    showModal: { configurable: true, value(this: HTMLDialogElement) { this.open = true; } },
    close: { configurable: true, value(this: HTMLDialogElement) { this.open = false; } },
  });
});
afterEach(() => { vi.clearAllMocks(); sessionStorage.clear(); });

it('uses root placements, including an unterminated last step, and caches each distinct colored piece once', () => {
  const { pieces, steps } = bookletParts(model);
  expect(model.parts.length).toBe(4);
  expect(LDrawParser.getPartsListForStep(model.steps[0])[0].filename).toBe('pane_with frame.dat');
  expect(pieces.map(({ filename, colorCode, quantity, index }) => [filename, colorCode, quantity, index])).toEqual([
    ['pane_with frame.dat', 4, 3, 0], ['pane_with frame.dat', 1, 1, 2],
  ]);
  expect(steps.map(items => items.map(item => item.quantity))).toEqual([[2], [1], [1]]);
  expect(steps[0][0].piece).toBe(steps[2][0].piece);
});

it('batches repeated previous bricks with their original placements and only reveals the preceding range', () => {
  const geometry = new BoxGeometry();
  const edges = new EdgesGeometry(geometry);
  const parts = [10, 20, 30].map(x => {
    const part = new Group();
    part.position.x = x;
    part.add(new Mesh(geometry), new LineSegments(edges));
    part.updateMatrixWorld();
    return part;
  });
  const previous = createPreviousBricks(parts);
  const mesh = previous.group.children.find(child => child instanceof InstancedMesh) as InstancedMesh;
  const lines = previous.group.children.find(child => child instanceof LineSegments) as LineSegments;
  try {
    expect(previous.group.children).toHaveLength(2);
    expect(mesh.count).toBe(0);
    previous.includeThrough(1);
    previous.includeThrough(1);
    expect(mesh.count).toBe(1);
    previous.includeThrough(2);
    expect(mesh.count).toBe(2);
    expect(lines.geometry.getAttribute('partMatrix').array[16 + 12]).toBe(20);
    expect(Array.from(mesh.instanceMatrix.array).filter((_, i) => i % 16 === 12)).toEqual([10, 20, 30]);
  } finally { previous.dispose(); geometry.dispose(); edges.dispose(); }
});

it.each([
  [content, false],
  ['0 Pip Premium\n' + content, true],
  ['0 FILE premium.ldr\r\n0 Pip Premium\r\n' + content, true],
] as const)('selects the correct booklet, reports progress, and prevents duplicate downloads (case %#)', async (source, premium) => {
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  const id = '00000000-0000-4000-8000-000000000001';
  sessionStorage.setItem('brickbuilder:instruction-key:' + id, 'k'.repeat(43));
  let finish!: () => void;
  mocks.create.mockImplementationOnce(async ({ progress }: BookletInput) => {
    progress(1, 3);
    await new Promise<void>(resolve => { finish = resolve; });
  });
  try {
    await act(async () => root.render(<BookletExport model={model} content={content} ldrContent={source} names={new Map()} colors={new Map()} generationId={id} localKey={null} embedded />));
    const button = container.querySelector('button')!;
    const pdf = Array.from(container.querySelectorAll('dialog button')).find(button => button.textContent?.includes('PDF booklet'))!;
    await act(async () => button.click());
    expect(container.querySelector('dialog')?.open).toBe(true);
    expect(mocks.create).not.toHaveBeenCalled();
    await act(async () => { pdf.click(); pdf.click(); });
    expect(mocks.create).toHaveBeenCalledTimes(1);
    expect(mocks.create.mock.calls[0][0].premium).toBe(premium);
    const url = new URL(mocks.create.mock.calls[0][0].url);
    expect(url.searchParams.get('id')).toBe(id);
    expect(url.searchParams.get('exact')).toBe('1');
    expect(url.hash).toBe('#access=' + 'k'.repeat(43));
    expect(button.disabled).toBe(true);
    expect(document.body.querySelector('[role=status]')?.textContent).toMatch(/Creating booklet.*remaining.*keep your browser open/);
    await act(async () => finish());
    expect(button.disabled).toBe(false);
    expect(document.body.textContent).toContain('Download complete');
    mocks.create.mockRejectedValueOnce(new Error('WebGL unavailable'));
    await act(async () => { button.click(); pdf.click(); });
    expect(document.body.querySelector('[role=alert]')?.textContent).toContain('Booklet export failed');
    expect(button.disabled).toBe(false);
    expect(JSON.stringify(mocks.capture.mock.calls)).not.toContain('k'.repeat(43));
  } finally { act(() => root.unmount()); container.remove(); }
});

it('downloads the editable instruction source with step boundaries and original embedded definitions', async () => {
  const container = document.createElement('div');
  const root = createRoot(container);
  const source = '0 !BRICKBUILDER DIRECTION Add the windows.\n' + content;
  const createUrl = vi.fn((_blob: Blob) => 'blob:instructions');
  vi.stubGlobal('URL', class extends URL { static createObjectURL = createUrl; static revokeObjectURL = vi.fn(); });
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function(this: HTMLAnchorElement) {
    expect(this.download).toBe('House.ldr');
  });
  try {
    await act(async () => root.render(<BookletExport model={model} content="packed preview" ldrContent={source}
      names={new Map()} colors={new Map()} generationId={null} localKey={null} embedded={false} />));
    await act(async () => container.querySelector('button')!.click());
    const editable = Array.from(container.querySelectorAll('dialog button')).find(button => button.textContent?.includes('Editable steps'))!;
    vi.useFakeTimers({ toFake: ['setTimeout'] });
    await act(async () => editable.click());
    vi.advanceTimersByTime(1000);
    vi.useRealTimers();
    expect(click).toHaveBeenCalledOnce();
    expect(container.querySelector('dialog')?.open).toBe(false);
    const [blob] = createUrl.mock.calls[0];
    const exported = await new Promise<string>(resolve => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.readAsText(blob);
    });
    expect(exported).toContain(source);
    expect(LDrawParser.parseLDRContent(exported).steps.map(step => step.parts.length)).toEqual([2, 1, 1]);
    expect(mocks.create).not.toHaveBeenCalled();
  } finally {
    act(() => root.unmount());
    vi.useRealTimers();
    click.mockRestore();
    vi.unstubAllGlobals();
  }
});
