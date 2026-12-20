import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import Success from '../src/pages/Success';
import { authenticatedApiFetch } from '../src/services/apiFetch';

vi.mock('../src/services/pipAgentApi', () => ({ BUILDER_API_BASE_URL: 'https://api.example.test' }));
vi.mock('../src/services/apiFetch', () => ({ authenticatedApiFetch: vi.fn() }));
vi.mock('../src/components/SEO', () => ({ SEO: () => null }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));

let root: ReturnType<typeof createRoot>;
const render = async (path: string) => {
  const container = document.createElement('div');
  container.id = 'root';
  document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}><Routes>
    <Route path="/success" element={<Success />} />
    <Route path="/dashboard" element={<div>My orders</div>} />
  </Routes></MemoryRouter>));
};
afterEach(() => {
  act(() => root.unmount());
  document.getElementById('root')!.remove();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

it('never treats a missing session as a confirmed order', async () => {
  await render('/success');
  expect(document.body.textContent).toContain('confirmation pending');
  expect(authenticatedApiFetch).not.toHaveBeenCalled();
  expect(document.querySelector('.reader-check')).toBeNull();
});

it('checks the kit with buyer credentials, supports retry, and releases the page on Done', async () => {
  vi.mocked(authenticatedApiFetch).mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce(Response.json({ paid: true, amount_total: 3150, currency: 'usd' }));
  await render('/success?session_id=cs_test_abc');
  expect(authenticatedApiFetch).toHaveBeenCalledWith('https://api.example.test/kit/checkout/cs_test_abc', expect.anything());
  expect(document.querySelector('.payment-receipt')).toBeNull();
  await act(async () => document.querySelector<HTMLButtonElement>('.payment-status button')!.click());
  expect(document.querySelector('.payment-receipt')?.textContent).toContain('$31.50');
  expect(document.getElementById('root')!.inert).toBe(true);
  await act(async () => document.querySelector<HTMLButtonElement>('.payment-done')!.click());
  expect(document.getElementById('root')!.inert).toBe(false);
  expect(document.body.textContent).toContain('My orders');
});

it('keeps the separate minifig lookup and waits for paid status', async () => {
  const lookup = vi.fn().mockResolvedValue(Response.json({ paid: false, amount_total: 1900 }));
  vi.stubGlobal('fetch', lookup);
  await render('/success?session_id=cs_test_abc&product=minifig');
  expect(lookup).toHaveBeenCalledWith('https://api.example.test/minifig/checkout/cs_test_abc', expect.anything());
  expect(document.body.textContent).toContain('confirmation pending');
  expect(document.querySelector('.payment-receipt')).toBeNull();
});
