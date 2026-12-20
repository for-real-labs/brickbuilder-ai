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
  expect(choose).toHaveBeenCalledWith(ideas(3)[1].prompt);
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
  expect(choose).toHaveBeenCalledWith(ideas(9)[3].prompt);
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
    request_id: 'request', credits: 10, prompt: 'A lighthouse', recent: ['Castle'],
    parts_inventory: { name: 'Box', source: 'set', parts },
    reference_images: [{ image_base64: 'dGVzdA==', image_media_type: 'image/png' }],
  });
  expect(refresh).toHaveBeenCalledOnce();
});

it('retains the receipt ID on retry and clears stale requests when input changes', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(reply(1)).mockImplementationOnce(() => new Promise(() => {}));
  await click('.pip-suggest');
  await click('.pip-primary');
  expect(host.textContent).toContain('Try again');
  await click('.pip-primary');
  expect(request(0).request_id).toBe(request(1).request_id);
  render({ ...input, prompt: 'A cat' });
  expect(vi.mocked(apiFetch).mock.calls[1][1]?.signal?.aborted).toBe(true);
  expect(host.querySelector('dialog')!.open).toBe(false);
});
