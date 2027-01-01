import { afterEach, expect, it, vi } from 'vitest';
import { LDrawParser } from '../src/utils/ldrawParser';
import { createBooklet } from '../src/utils/booklet/createBooklet';

const fixture = vi.hoisted(() => ({
  pages: [] as Array<{ words: string[]; urls: string[] }>,
  save: vi.fn(), cover: vi.fn(), step: vi.fn(), piece: vi.fn(), dispose: vi.fn(),
}));
vi.mock('jspdf', () => ({
  jsPDF: class {
    constructor() { fixture.pages.length = 0; this.addPage(); }
    addPage() { fixture.pages.push({ words: [], urls: [] }); }
    getNumberOfPages() { return fixture.pages.length; }
    text(value: string) { fixture.pages.at(-1)!.words.push(value); }
    link(_x: number, _y: number, _w: number, _h: number, { url }: { url: string }) { fixture.pages.at(-1)!.urls.push(url); }
    setProperties() {} addImage() {} rect() {} line() {}
    setFillColor() { return this; } setDrawColor() { return this; } setLineWidth() { return this; }
    setFont() { return this; } setFontSize() { return this; } setTextColor() { return this; }
    splitTextToSize(text: string) { return [text]; } getTextWidth(text: string) { return text.length; }
    save = fixture.save;
  },
}));
vi.mock('../src/utils/booklet/illustrations', async original => ({
  ...await original<typeof import('../src/utils/booklet/illustrations')>(),
  createBookletIllustrations: async () => fixture,
}));
afterEach(() => { vi.restoreAllMocks(); vi.clearAllMocks(); });

it('prints a cover, illustrated inventory, and two linked building steps per sheet, including the odd final step', async () => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    measureText: () => ({ width: 100 }), fillText: vi.fn(),
  } as unknown as CanvasRenderingContext2D);
  const brick = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 brick.dat';
  const model = LDrawParser.parseLDRContent([brick, '0 STEP', brick, brick, '0 STEP', brick].join('\n'), 'Test model');
  const url = 'https://brickbuilder.ai/?id=abc&instructions=1&exact=1#access=example';
  const progress = vi.fn();
  await createBooklet({ model, content: brick, url, names: new Map(), colors: new Map(), signal: new AbortController().signal, progress });
  expect(fixture.pages).toHaveLength(4);
  expect(fixture.pages[1].words).toContain('Parts inventory');
  expect(fixture.pages.map(page => page.urls.map(link => new URL(link).searchParams.get('step')))).toEqual([['1'], [], ['1', '2'], ['3']]);
  expect(fixture.pages.flatMap(page => page.urls).every(link => new URL(link).hash === '#access=example')).toBe(true);
  for (const angle of ['ASSEMBLY', 'FRONT', 'RIGHT', 'LEFT', 'BACK', 'TOP']) {
    expect(fixture.pages[2].words.filter(word => word === angle)).toHaveLength(2);
  }
  expect(fixture.cover).toHaveBeenCalledOnce();
  expect(fixture.piece).toHaveBeenCalledOnce();
  expect(fixture.step.mock.calls).toEqual([[1], [2], [1]]);
  expect(fixture.save).toHaveBeenCalledWith('Test model - building instructions.pdf', { returnPromise: true });
  expect(fixture.dispose).toHaveBeenCalledOnce();
  const [done, total] = progress.mock.lastCall!;
  expect(done).toBe(total);
});

it('prints the written moves, X-ray detail and matching step links', async () => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    measureText: () => ({ width: 100 }), fillText: vi.fn(),
  } as unknown as CanvasRenderingContext2D);
  const brick = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 brick.dat';
  const content = [brick, '0 STEP', '0 !BRICKBUILDER MOVE', '0 !BRICKBUILDER DIRECTION Hold it.', brick,
    '0 !BRICKBUILDER MOVE', '0 !BRICKBUILDER XRAY', '0 !BRICKBUILDER DIRECTION Insert pin.', brick].join('\n');
  const model = LDrawParser.parseLDRContent(content);
  await createBooklet({ model, content, url: 'https://brickbuilder.ai/?id=test', names: new Map(), colors: new Map(),
    signal: new AbortController().signal, progress: vi.fn() });
  expect(fixture.pages[2].words).toContain('Hold it.');
  expect(fixture.pages[3].words).toEqual(expect.arrayContaining(['X-RAY DETAIL', 'Insert pin.']));
  expect(new URL(fixture.pages[3].urls[0]).searchParams.get('step')).toBe('3');
});
