import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import { PipSuggestions } from '../src/components/PipSuggestions';
import { apiFetch } from '../src/services/apiFetch';
import { streamIdeas, type SuggestionInput } from '../src/services/pipSuggestions';

vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
vi.mock('../src/services/apiFetch', () => ({ apiFetch: vi.fn() }));

const input: SuggestionInput = { prompt: 'A lighthouse', photos: [], inventory: null };
const group = (n: number) => ['Coastal', 'Island', 'Storm'].map(title => ({
  category: 'variation', title: title + n, prompt: `Build a ${title} lighthouse with ${n} windows.`,
}));
const line = (n: number) => JSON.stringify(group(n)) + '\n';
let host: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const choose = vi.fn();
const submit = vi.fn((event: React.FormEvent) => event.preventDefault());
const render = (args = input) => act(() => root.render(<form onSubmit={submit}>
  <PipSuggestions input={args} busy={false} onSelect={choose} />
</form>));
const click = async (selector: string) => act(async () => host.querySelector<HTMLButtonElement>(selector)!.click());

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
});

it('streams complete groups, navigates without refetching and picks an editable brief without submitting', async () => {
  let push!: ReadableStreamDefaultController<Uint8Array>;
  const stream = new ReadableStream<Uint8Array>({ start(controller) { push = controller; } });
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(stream));
  await click('.pip-suggest');
  expect(host.querySelector('dialog')!.open).toBe(true);
  const encoder = new TextEncoder();
  await act(async () => push.enqueue(encoder.encode(line(1).slice(0, 10))));
  expect(host.querySelector('.pip-idea')).toBeNull();
  await act(async () => push.enqueue(encoder.encode(line(1).slice(10))));
  expect(host.querySelectorAll('.pip-idea')).toHaveLength(3);
  await act(async () => { push.enqueue(encoder.encode(line(2) + line(3))); push.close(); });
  await click('footer button:last-child');
  expect(host.querySelector('strong')?.textContent).toBe('Coastal2');
  await click('footer button:first-child');
  await click('.pip-idea');
  expect(choose).toHaveBeenCalledWith(group(1)[0].prompt);
  expect(submit).not.toHaveBeenCalled();
  expect(apiFetch).toHaveBeenCalledOnce();
  expect(host.querySelector('dialog')!.open).toBe(false);
  expect(posthog.capture).toHaveBeenCalledWith('landing_idea_selected', expect.objectContaining({ position: 1 }));
  expect(JSON.stringify(vi.mocked(posthog.capture).mock.calls)).not.toContain('lighthouse');
});

it('sends attached photos and just the current inventory data to the consent-aware transport', async () => {
  const parts = [{ part_id: '3001', color_id: 4, quantity: 8 }];
  const photos = [new File(['test'], 'photo.png', { type: 'image/png' })];
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(line(1)));
  await streamIdeas({ ...input, photos, token: 'token', inventory: { parts, source: 'set', name: 'Box', savedListId: 'private' } },
    ['Castle'], new AbortController().signal, vi.fn());
  const [url, options] = vi.mocked(apiFetch).mock.calls[0];
  expect(url).toMatch(/\/build-buddy\/suggestions$/);
  expect(options?.headers).toMatchObject({ Authorization: 'Bearer token' });
  expect(JSON.parse(options!.body as string)).toEqual({
    prompt: 'A lighthouse', recent: ['Castle'], parts_inventory: { name: 'Box', source: 'set', parts },
    reference_images: [{ image_base64: 'dGVzdA==', image_media_type: 'image/png' }],
  });
});

it('cancels on dismiss and on changes to the source', async () => {
  vi.mocked(apiFetch).mockImplementation(() => new Promise(() => {}));
  await click('.pip-suggest');
  await click('[aria-label="Close ideas"]');
  expect(vi.mocked(apiFetch).mock.calls[0][1]?.signal?.aborted).toBe(true);
  await click('.pip-suggest');
  render({ ...input, prompt: 'A cat' });
  expect(vi.mocked(apiFetch).mock.calls[1][1]?.signal?.aborted).toBe(true);
  expect(host.querySelector('dialog')!.open).toBe(false);
  expect(choose).not.toHaveBeenCalled();
});

it('retries empty responses and handles throttling without starting a build', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response('[]\n')).mockResolvedValueOnce(new Response('', { status: 429 }));
  await click('.pip-suggest');
  expect(host.textContent).toContain('Try again');
  await click('footer button');
  expect(host.textContent).toContain('wait a minute');
  expect(submit).not.toHaveBeenCalled();
});
