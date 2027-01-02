import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import ReviewImagePage from '../src/pages/ReviewImagePage';

const fetchImage = vi.hoisted(() => vi.fn());
vi.mock('../src/services/apiFetch', () => ({ authenticatedApiFetch: fetchImage }));
vi.mock('../src/services/pipAgentApi', () => ({ BUILDER_API_BASE_URL: 'https://api.example.test' }));
vi.mock('react-router-dom', () => ({ useParams: () => ({ generationId: 'job', image: 'hash.png' }) }));
let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const release = vi.fn();
beforeEach(() => {
  container = document.createElement('div');
  root = createRoot(container);
  vi.stubGlobal('URL', { createObjectURL: () => 'blob:preview', revokeObjectURL: release });
});
afterEach(() => {
  act(() => root.unmount());
  vi.unstubAllGlobals();
});

it('loads a private preview with session credentials and releases it on navigation', async () => {
  fetchImage.mockResolvedValue(new Response('bytes'));
  await act(async () => root.render(<ReviewImagePage />));
  expect(fetchImage).toHaveBeenCalledWith('https://api.example.test/generation/job/review-images/hash.png',
    expect.objectContaining({ cache: 'no-store' }));
  expect(container.querySelector('img')?.getAttribute('src')).toBe('blob:preview');
  await act(async () => root.render(null));
  expect(release).toHaveBeenCalledWith('blob:preview');
});

it('handles an expired session without exposing an image', async () => {
  fetchImage.mockResolvedValue(new Response(null, { status: 404 }));
  await act(async () => root.render(<ReviewImagePage />));
  expect(container.querySelector('img')).toBeNull();
  expect(container.textContent).toContain('Sign in as the model owner');
});

it('requests notes only on opening and fetches only the active version picture', async () => {
  const { BuildDetails } = await import('../src/components/BuildDetails');
  fetchImage.mockReset();
  let resolve!: (response: Response) => void;
  fetchImage.mockReturnValueOnce(new Promise<Response>(done => { resolve = done; }));
  await act(async () => root.render(<BuildDetails id="job" details={{
    has_notes: true, prompt: 'Build', ai_model: null, piece_limit: null,
  }} />));
  expect(fetchImage).not.toHaveBeenCalled();
  const details = container.querySelector('details')!;
  await act(async () => { details.open = true; details.dispatchEvent(new Event('toggle')); });
  expect(fetchImage).toHaveBeenCalledTimes(1);
  expect(fetchImage.mock.calls[0][0]).toBe('https://api.example.test/generation/job/build-notes');
  expect(container.textContent).toContain('Loading build notes');
  fetchImage.mockImplementation(async () => new Response('image'));
  await act(async () => resolve(Response.json({
    versions: [{ id: 'v1', views: { side: '/review-image/job/old.png' } },
      { id: 'v2', selected: true, views: { front: '/review-image/job/new.png' } }],
    history: [{ turn: 2, tool: 'notes', version: 'v2', decision: 'Fit swivel' }],
  })));
  expect(container.textContent).toContain('Fit swivel');
  expect(details.classList.contains('landing-build-details')).toBe(true);
  const history = details.querySelector('ol')!;
  expect(history.classList.contains('overflow-y-auto')).toBe(false);
  expect(history.classList.contains('md:overflow-y-auto')).toBe(true);
  expect(fetchImage.mock.calls.map(call => call[0])).toEqual([
    'https://api.example.test/generation/job/build-notes',
    'https://api.example.test/generation/job/review-images/new.png',
  ]);
  await act(async () => container.querySelector('button')!.click());
  expect(fetchImage.mock.calls[2][0]).toContain('/review-images/old.png');
  await act(async () => { details.open = false; details.dispatchEvent(new Event('toggle')); });
  expect(container.querySelector('img')).toBeNull();
});
