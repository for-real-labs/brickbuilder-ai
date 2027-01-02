import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, it, vi } from 'vitest';
import { ReferenceReview } from '../src/components/ReferenceReview';
import { authenticatedApiFetch } from '../src/services/apiFetch';

vi.mock('../src/services/apiFetch', () => ({ authenticatedApiFetch: vi.fn() }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));

it('keeps section choices across a second search and allows declining everything', async () => {
  const original = HTMLDialogElement.prototype.showModal;
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  const host = document.createElement('div');
  document.body.append(host);
  const root = createRoot(host);
  const api = vi.mocked(authenticatedApiFetch);
  const cards = [{ id: 'frame', kind: 'model', title: 'Human Frame' }, { id: 'arm', kind: 'section', title: 'Elbow' }];
  const reply = (data: object) => new Response(JSON.stringify({ expires: Date.now() / 1000 + 900, ...data }));
  api.mockResolvedValueOnce(reply({ review_id: 'first', selected: ['frame', 'arm'], cards }))
    .mockResolvedValueOnce(reply({ accepted: true }))
    .mockResolvedValueOnce(reply({ review_id: 'second', selected: ['arm'], cards: [
      ...cards, { id: 'second', kind: 'model', title: 'Fisherman' },
    ] }))
    .mockResolvedValueOnce(reply({ accepted: true }));
  const button = (label: string) => Array.from(host.querySelectorAll('button')).find(b => b.textContent?.includes(label))!;
  try {
    await act(async () => root.render(<ReferenceReview generationId="job" />));
    expect(host.querySelector('dialog')?.open).toBe(true);
    act(() => button('Human Frame').click());
    await act(async () => button('Find more').click());
    expect(JSON.parse(String(api.mock.calls[1][1]?.body))).toEqual({ action: 'more', review_id: 'first', selected: ['arm'] });
    expect(button('Fisherman').getAttribute('aria-pressed')).toBe('false');
    expect(button('Elbow').getAttribute('aria-pressed')).toBe('true');
    act(() => button('Elbow').click());
    await act(async () => button('Build without examples').click());
    expect(JSON.parse(String(api.mock.calls[3][1]?.body))).toEqual({ action: 'build', review_id: 'second', selected: [] });
    expect(host.querySelector('dialog')).toBeNull();
  } finally {
    act(() => root.unmount());
    host.remove();
    HTMLDialogElement.prototype.showModal = original;
  }
});
