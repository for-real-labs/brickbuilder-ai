import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, useSearchParams } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { DashboardOrderDetails } from '../src/components/DashboardOrderDetails';
import { GenerationCard, OrderCard } from '../src/pages/UserDashboard';
import { downloadOriginalModel, getOrderReceipt, type GenerationWithOrder, type OrderReceipt } from '../src/services/getUserGenerationsApi';

vi.mock('../src/services/getUserGenerationsApi', async importOriginal => ({
  ...await importOriginal<typeof import('../src/services/getUserGenerationsApi')>(), getOrderReceipt: vi.fn(), downloadOriginalModel: vi.fn(),
}));
const model = { id: 'bricks', created_at: '2026-11-01', order: { id: 42, name: 'Lighthouse',
  generation_id: 'bricks', preview_image_url: '/model.png', amount_paid: '42.60' } } as GenerationWithOrder;
const receipt: OrderReceipt = { amount_paid: '42.60', quantity: 2, payment_method: 'Visa ending in 4242',
  recipient: 'Example Buyer', address: { line1: '12 Example St', line2: 'Unit 2', city: 'Boston', state: 'MA', postal_code: '02110' },
  postcard_included: true, postcard_cents: 300, payment_lookup_failed: false };

const host = document.createElement('div');
let root: ReturnType<typeof createRoot>;
function Flow() {
  const [params] = useSearchParams();
  return params.has('order') ? <DashboardOrderDetails orderId={42} model={model} /> : <OrderCard g={model} onView={() => {}} />;
}
async function render(path: string) {
  root = createRoot(host);
  await act(async () => root.render(<MemoryRouter initialEntries={[path]}><Flow /></MemoryRouter>));
}
afterEach(() => { act(() => root.unmount()); vi.clearAllMocks(); });

it('opens a receipt from the card and goes back to orders', async () => {
  vi.mocked(getOrderReceipt).mockResolvedValue(receipt);
  await render('/dashboard?tab=orders');
  await act(async () => host.querySelector<HTMLAnchorElement>('[aria-label="Order details for order #42"]')!.click());
  expect(host.querySelector('h1')?.textContent).toBe('Order #42');
  expect(host.querySelector('img')?.src).toContain('/model.png');
  for (const text of ['$42.60', '$3.00', 'Visa ending in 4242', 'Unit 2', 'Example Buyer', 'Boston, MA 02110']) {
    expect(host.textContent).toContain(text);
  }
  expect(host.querySelector('footer a')?.getAttribute('href')).toBe('mailto:support@brickbuilder.ai');
  await act(async () => host.querySelector('button')!.click());
  expect(host.querySelector('h3')?.textContent).toBe('Lighthouse');
});

it('allows a direct link and retries missing Stripe details', async () => {
  vi.mocked(getOrderReceipt).mockResolvedValueOnce({ ...receipt, postcard_cents: null, payment_lookup_failed: true })
    .mockResolvedValueOnce({ ...receipt, postcard_included: false, postcard_cents: 0 });
  await render('/dashboard?tab=orders&order=42');
  expect(host.textContent).toContain('Purchased · price unavailable');
  await act(async () => host.querySelector<HTMLButtonElement>('[role="alert"] button')!.click());
  expect(host.textContent).toContain('Not purchased');
  expect(host.querySelector('[role="alert"]')).toBeNull();
  await act(async () => host.querySelector('button')!.click());
  expect(host.querySelector('h3')?.textContent).toBe('Lighthouse');
});

it('shows the failure reason and original download for a failed instruction generation', async () => {
  root = createRoot(host);
  const job = { ...model, status: 'failed', endpoint: 'generateInstructions',
    uploaded_filename: 'House.io', error_message: 'Unrecognized part 18822' };
  vi.mocked(downloadOriginalModel).mockRejectedValueOnce(new Error('Offline'));
  await act(async () => root.render(<MemoryRouter><GenerationCard g={job} onView={() => {}} /></MemoryRouter>));
  expect(host.textContent).toContain('House.io');
  expect(host.textContent).toContain('Unrecognized part 18822');
  const download = [...host.querySelectorAll('button')].find(button => button.textContent === 'Download original');
  await act(async () => download!.click());
  expect(downloadOriginalModel).toHaveBeenCalledWith(job.id);
  expect(host.querySelector('[role="alert"]')?.textContent).toContain('Please try again');
});
