import React, { act, createRef } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import { PipSuggestions, type PipOffer } from '../src/components/PipSuggestions';
import { apiFetch } from '../src/services/apiFetch';
import { getIdeas, type SuggestionInput } from '../src/services/pipSuggestions';
import { LdrToMpdApiService } from '../src/services/ldrToMpdApi';

vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
vi.mock('../src/services/apiFetch', () => ({ apiFetch: vi.fn() }));
vi.mock('../src/components/ThreeLDRViewer', () => ({
  ThreeLDRViewer: ({ modelContent }: { modelContent: string }) => <div data-viewer>{modelContent}</div>,
}));

const input: SuggestionInput = { prompt: 'A lighthouse', photos: [], inventory: null };
const parts = [{ part_id: '3001', color_id: 4, quantity: 8 }];
const stock: SuggestionInput = { ...input, inventory: { parts, source: 'set', name: 'Box', savedListId: 'private' } };
const ideas = (n: number) => Array.from({ length: n }, (_, i) => ({
  category: n === 9 ? ['building','vehicle','animal'][i%3] : 'variation', title: 'Idea ' + i,
  prompt: 'Build a lighthouse with ' + i + ' windows.', png: 'AAAA', ldr: 'Model ' + i,
}));
const reply = (n: number) => new Response(JSON.stringify({ ideas: ideas(n), credits: n === 9 ? 10 : 5 }));
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const ref = createRef<PipOffer>();
const choose = vi.fn();
const build = vi.fn();
const submit = vi.fn((event: React.FormEvent) => event.preventDefault());
const render = (args = input) => act(() => root.render(<form onSubmit={submit}>
  <PipSuggestions ref={ref} input={args} busy={false} onSelect={choose} onBuild={build} />
</form>));
const click = async (selector: string) => act(async () => host.querySelector<HTMLButtonElement>(selector)!.click());
const request = (index: number) => JSON.parse(vi.mocked(apiFetch).mock.calls[index][1]!.body as string);

beforeEach(() => {
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  vi.clearAllMocks();
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: 'packed', message: '' });
  host = document.createElement('div');
  document.body.append(host);
  root = createRoot(host);
  render();
  const dialog = host.querySelector('dialog')!;
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
});
afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('asks before charging and allows direct generation without paying for previews', async () => {
  act(() => { ref.current!.open(); });
  expect(host.textContent).toContain('See previews first?');
  expect(host.textContent).toContain('5 credits');
  expect(host.textContent).toContain('Full price if at least one preview is ready.');
  await click('.pip-idea-actions button:first-child');
  expect(build).toHaveBeenCalledOnce();
  expect(apiFetch).not.toHaveBeenCalled();
  expect(submit).not.toHaveBeenCalled();
});

it('opens a matching 3D sketch and returns or chooses it without another purchase', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(reply(3));
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: 'packed', message: '' });
  await click('.pip-suggest');
  expect(apiFetch).not.toHaveBeenCalled();
  await click('.pip-primary');
  expect(request(0).credits).toBe(5);
  expect(host.querySelectorAll('.pip-idea-thumb img')).toHaveLength(3);
  await click('[data-preview="1"]');
  expect(convert).toHaveBeenCalledWith('Model 1', 'Pip concept', undefined, expect.any(AbortSignal));
  await click('.pip-idea-actions button:first-child');
  expect(choose).not.toHaveBeenCalled();
  await click('[data-preview="1"]');
  await click('.pip-primary');
  expect(choose).toHaveBeenCalledWith(ideas(3)[1].prompt, []);
  render({ ...input, prompt: ideas(3)[1].prompt });
  await click('.pip-suggest');
  expect(host.querySelectorAll('.pip-idea')).toHaveLength(3);
  expect(submit).not.toHaveBeenCalled();
  expect(apiFetch).toHaveBeenCalledOnce();
  expect(convert).toHaveBeenCalledOnce();
  expect(JSON.stringify(vi.mocked(posthog.capture).mock.calls)).not.toContain('lighthouse');
});

function swipe(start: number, end: number, dy = 0) {
  const list = host.querySelector('.pip-ideas-list')!;
  for (const [type, touches, changedTouches] of [
    ['touchstart', [{ clientX: start, clientY: 0 }], []],
    ['touchend', [], [{ clientX: end, clientY: dy }]],
  ] as const) {
    const event = Object.assign(new Event(type, { bubbles: true }), { touches, changedTouches });
    act(() => { list.dispatchEvent(event); });
  }
}

it('swipes through three mixed pages, ignores vertical drags and never auto-purchases the next set', async () => {
  render(stock);
  vi.mocked(apiFetch).mockResolvedValueOnce(reply(9));
  await click('.pip-suggest');
  expect(host.textContent).toContain('10 credits');
  await click('.pip-primary');
  swipe(200, 80, 220);
  expect(host.querySelector('strong')?.textContent).toBe('Idea 0');
  swipe(200, 80);
  expect(host.querySelector('strong')?.textContent).toBe('Idea 3');
  swipe(200, 80);
  swipe(200, 80);
  expect(host.querySelector('strong')?.textContent).toBe('Idea 6');
  await click('footer button:last-child');
  expect(host.textContent).toContain('10 credits');
  await click('.pip-idea-actions button:first-child');
  swipe(80, 200);
  await click('.pip-idea');
  await click('.pip-primary');
  expect(choose).toHaveBeenCalledWith(ideas(9)[3].prompt, []);
  expect(apiFetch).toHaveBeenCalledOnce();
});

it('sends exact stock and references without saved identifiers and refreshes the wallet', async () => {
  const photos = [new File(['test'], 'photo.png', { type: 'image/png' })];
  const refresh = vi.fn();
  window.addEventListener('brickbuilder:credits-changed', refresh, { once: true });
  vi.mocked(apiFetch).mockResolvedValueOnce(reply(9));
  await getIdeas({ ...stock, photos, token: 'token' }, ['Castle'], 'request', new AbortController().signal);
  const [url, options] = vi.mocked(apiFetch).mock.calls[0];
  expect(url).toMatch(/\/build-buddy\/suggestions$/);
  expect(options?.headers).toMatchObject({ Authorization: 'Bearer token' });
  expect(request(0)).toEqual({
    request_id: 'request', credits: 10, accept_partial: true, prompt: 'A lighthouse', recent: ['Castle'],
    parts_inventory: { name: 'Box', source: 'set', parts },
    reference_images: [{ image_base64: 'dGVzdA==', image_media_type: 'image/png' }],
  });
  expect(refresh).toHaveBeenCalledOnce();
});

it('shows one paid preview with no empty pages and lets you choose it', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(reply(1));
  await click('.pip-suggest');
  await click('.pip-primary');
  expect(host.textContent).toContain('1 of 3 previews ready');
  expect(host.querySelectorAll('.pip-idea')).toHaveLength(1);
  expect(host.querySelector('footer span')).toBeNull();
  await click('.pip-idea');
  await click('.pip-primary');
  expect(choose).toHaveBeenCalledWith(ideas(1)[0].prompt, []);
  expect(apiFetch).toHaveBeenCalledOnce();
});

it('swipes through only the pages that have successful restricted previews', async () => {
  render(stock);
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(JSON.stringify({ ideas: ideas(9).slice(0, 4), credits: 10 })));
  await click('.pip-suggest');
  await click('.pip-primary');
  expect(host.textContent).toContain('4 of 9 previews ready');
  expect(host.querySelectorAll('footer i')).toHaveLength(2);
  swipe(200, 80);
  swipe(200, 80);
  expect(host.querySelector('footer span')?.getAttribute('aria-label')).toBe('Page 2 of 2');
  expect(host.querySelectorAll('.pip-idea')).toHaveLength(1);
  expect(host.querySelector('strong')?.textContent).toBe('Idea 3');
  expect(apiFetch).toHaveBeenCalledOnce();
});

it('keeps failed prompts selectable for free without requesting missing geometry', async () => {
  const failed = ideas(3).map(({ title, category, prompt }) => ({ title, category, prompt, preview_failed: true }));
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(JSON.stringify({ ideas: failed, credits: 0 })));
  await click('.pip-suggest');
  await click('.pip-primary');
  expect(host.textContent).toContain('No credits charged');
  expect(host.querySelectorAll('.pip-warning-icon')).toHaveLength(3);
  expect(host.querySelector('img')).toBeNull();
  await click('[data-preview="1"]');
  expect(host.querySelector('.pip-idea-warning')?.textContent).toContain('full build');
  expect(LdrToMpdApiService.convertLdrToMpd).not.toHaveBeenCalled();
  await click('.pip-primary');
  expect(choose).toHaveBeenCalledWith(failed[1].prompt, []);
});

it('shows successful variations first even when an incomplete preview has an image', async () => {
  const [first, second, third] = ideas(3);
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(JSON.stringify({ credits: 5, ideas: [
    { ...first, preview_failed: true }, second, third,
  ] })));
  await click('.pip-suggest');
  await click('.pip-primary');
  expect(Array.from(host.querySelectorAll('.pip-idea strong'), el => el.textContent))
    .toEqual([second.title, third.title, first.title]);
  expect(host.querySelector('[data-preview="2"] .pip-warning-icon')).toBeTruthy();
});

it('keeps partial 3D models last across pages and preserves photos while editing', async () => {
  class PhotoURL extends URL {}
  Object.defineProperties(PhotoURL, { createObjectURL: { value: (file: File) => 'blob:' + file.name },
    revokeObjectURL: { value: vi.fn() } });
  vi.stubGlobal('URL', PhotoURL);
  const photo = (name: string) => new File([name], name + '.png', { type: 'image/png' });
  const original = photo('original');
  render({ ...stock, photos: [original] });
  const mixed = ideas(9);
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(JSON.stringify({ credits: 10, ideas: [
    { ...mixed[0], png: undefined, preview_failed: true }, ...mixed.slice(1, 4),
    { ...mixed[4], preview_failed: true }, ...mixed.slice(5),
  ] })));
  await click('.pip-suggest');
  await click('.pip-primary');
  await act(async () => { await vi.waitFor(() => expect(apiFetch).toHaveBeenCalledOnce()); });
  expect(host.textContent).toContain('7 of 9 previews ready');
  const titles = () => Array.from(host.querySelectorAll('.pip-idea strong'), el => el.textContent);
  expect(titles()).toEqual(['Idea 1', 'Idea 2', 'Idea 3']);
  swipe(200, 80);
  expect(titles()).toEqual(['Idea 5', 'Idea 6', 'Idea 7']);
  swipe(200, 80);
  expect(titles()).toEqual(['Idea 8', 'Idea 0', 'Idea 4']);
  await click('[data-preview="7"]');
  expect(host.querySelector('.pip-idea-warning')?.textContent).toContain('incomplete');
  expect(host.querySelector('[data-viewer]')?.textContent).toBe('packed');
  await click('.pip-idea-photo');
  await click('.pip-idea-actions button:first-child');
  expect(choose).not.toHaveBeenCalled();
  await click('[data-preview="7"]');
  expect(host.querySelectorAll('.pip-idea-photo')).toHaveLength(1);
  const extra = ['a','b','c','d'].map(photo);
  const picker = host.querySelector<HTMLInputElement>('input[type=file]')!;
  Object.defineProperty(picker, 'files', { value: extra });
  await act(async () => picker.dispatchEvent(new Event('change', { bubbles: true })));
  expect(host.querySelectorAll('.pip-idea-photo')).toHaveLength(4);
  expect(host.querySelector('.pip-idea-add')).toBeNull();
  const text = host.querySelector('textarea')!;
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(text, 'A red tower');
    text.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await click('.pip-primary');
  expect(choose).toHaveBeenCalledWith('A red tower', [original, ...extra.slice(0, 3)]);
  expect(apiFetch).toHaveBeenCalledOnce();
  expect(JSON.stringify(vi.mocked(posthog.capture).mock.calls)).not.toContain('red tower');
});

it('retains the receipt ID on retry and clears stale requests when input changes', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(reply(0)).mockImplementationOnce(() => new Promise(() => {}));
  await click('.pip-suggest');
  await click('.pip-primary');
  expect(host.textContent).toContain('Try again');
  await click('.pip-primary');
  expect(request(0).request_id).toBe(request(1).request_id);
  render({ ...input, prompt: 'A cat' });
  expect(vi.mocked(apiFetch).mock.calls[1][1]?.signal?.aborted).toBe(true);
  expect(host.querySelector('dialog')!.open).toBe(false);
});

it.each([input, stock])('confirms a fresh purchase before replacing the current ideas', async args => {
  render(args);
  const count = args.inventory ? 9 : 3;
  vi.mocked(apiFetch).mockResolvedValueOnce(reply(count)).mockResolvedValueOnce(reply(count));
  await click('.pip-suggest');
  await click('.pip-primary');
  if (args.inventory) { swipe(240, 80); swipe(240, 80); }
  await click('footer button:last-child');
  expect(host.textContent).toContain(args.inventory ? '10 credits' : '5 credits');
  await click('.pip-idea-actions button:first-child');
  expect(host.querySelector('strong')?.textContent).toBe(args.inventory ? 'Idea 6' : 'Idea 0');
  await click('footer button:last-child');
  expect(apiFetch).toHaveBeenCalledOnce();
  await click('.pip-primary');
  expect(request(1).request_id).not.toBe(request(0).request_id);
  expect(request(1).recent).toEqual(ideas(count).map(idea => idea.title));
  expect(request(1).prompt).toBe(request(0).prompt);
  expect(request(1).parts_inventory).toEqual(request(0).parts_inventory);
});
