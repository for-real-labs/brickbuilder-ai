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
