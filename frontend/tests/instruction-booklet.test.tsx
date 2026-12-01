import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, expect, it, vi } from 'vitest';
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

it('reports an estimate, prevents duplicate downloads, and re-enables export on success or failure', async () => {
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
    await act(async () => root.render(<BookletExport model={model} content={content} names={new Map()} colors={new Map()} generationId={id} localKey={null} embedded />));
    const button = container.querySelector('button')!;
    await act(async () => { button.click(); button.click(); });
    expect(mocks.create).toHaveBeenCalledTimes(1);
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
    await act(async () => button.click());
    expect(document.body.querySelector('[role=alert]')?.textContent).toContain('Booklet export failed');
    expect(button.disabled).toBe(false);
    expect(JSON.stringify(mocks.capture.mock.calls)).not.toContain('k'.repeat(43));
  } finally { act(() => root.unmount()); container.remove(); }
});
