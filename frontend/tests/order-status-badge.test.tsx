import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, it } from 'vitest';
import { OrderStatusBadge } from '../src/components/OrderStatusBadge';
import { OrderCard } from '../src/pages/UserDashboard';
import { MemoryRouter } from 'react-router-dom';
import type { GenerationWithOrder, OrderInfo } from '../src/services/getUserGenerationsApi';

it.each([
  [{}, 'Processing', 'bg-yellow-100'],
  [{ fulfilled: false, cancelled: false }, 'Processing', 'bg-yellow-100'],
  [{ fulfilled: true, cancelled: false }, 'Fulfilled', 'bg-green-100'],
  [{ fulfilled: false, cancelled: true }, 'Cancelled', 'bg-slate-100'],
  [{ shipping_status: 'tracking_available' }, 'Preparing to ship', 'bg-blue-100'],
  [{ shipping_status: 'shipped', fulfilled: true }, 'Shipped', 'bg-blue-100'],
  [{ shipping_status: 'out_for_delivery' }, 'Out for delivery', 'bg-blue-100'],
  [{ shipping_status: 'delivered' }, 'Delivered', 'bg-green-100'],
  [{ shipping_status: 'delivered', cancelled: true }, 'Cancelled', 'bg-slate-100'],
  // Cancellation wins if stale data contains both flags.
  [{ fulfilled: true, cancelled: true }, 'Cancelled', 'bg-slate-100'],
])('renders order status %j as %s', (order, label, color) => {
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    act(() => root.render(<OrderStatusBadge order={order as Partial<OrderInfo>} />));
    expect(container.textContent?.trim()).toBe(label);
    expect(container.querySelector('span')?.classList.contains(color)).toBe(true);
    expect(container.querySelector('svg')?.getAttribute('aria-hidden')).toBe('true');
  } finally { act(() => root.unmount()); }
});

it('shows the cancelled state on an actual order card while retaining paid history and model links', () => {
  const container = document.createElement('div');
  const root = createRoot(container);
  const generation = {
    id: 'original-cat', prompt: 'Tabby Cat', created_at: '2026-10-01',
    order: { id: 94, generation_id: 'original-cat', amount_paid: '171.60', fulfilled: false, cancelled: true },
  } as GenerationWithOrder;
  try {
    act(() => root.render(<MemoryRouter><OrderCard g={generation} onView={() => {}} /></MemoryRouter>));
    expect(container.textContent).toContain('Cancelled');
    expect(container.textContent).not.toContain('Processing');
    expect(container.textContent).not.toContain('Tracking link coming soon');
    expect(container.textContent).toContain('#94');
    expect(container.textContent).toContain('$171.60');
    expect(container.querySelector('a')?.getAttribute('href')).toBe('/instructions?id=original-cat');
  } finally { act(() => root.unmount()); }
});

it('shows the ordered edit name and its saved render without a matching generation card', () => {
  const container = document.createElement('div');
  const root = createRoot(container);
  const order = { id: 129, generation_id: 'ordered-edit', prompt: 'Remove the furniture',
    name: 'Lakehouse', preview_image_url: '/ordered-edit.png', image_url: '/reference.png' };
  const generation = { id: order.generation_id, created_at: '2026-11-19', order } as GenerationWithOrder;
  try {
    act(() => root.render(<MemoryRouter><OrderCard g={generation} onView={() => {}} /></MemoryRouter>));
    expect(container.querySelector('h3')?.textContent).toBe('Lakehouse');
    expect(container.querySelector('img')?.getAttribute('src')).toBe('/ordered-edit.png');
    expect(container.querySelector('img')?.getAttribute('alt')).toBe('Lakehouse');
    expect(container.textContent).toContain('Tracking link coming soon. We’ll email it to you when it’s available.');
    expect(container.querySelector('a')?.getAttribute('href')).toBe('/instructions?id=ordered-edit');
  } finally { act(() => root.unmount()); }
});

it('shows the verified tracking link and shipping status beside the ordered model', () => {
  const container = document.createElement('div');
  const root = createRoot(container);
  const trackingUrl = 'https://t.17track.net/en#nums=YT2634601001266753';
  const generation = {
    id: 'model', created_at: '2026-12-15',
    order: { id: 145, generation_id: 'model', name: 'Ordered model', preview_image_url: '/model.png',
      shipping_status: 'out_for_delivery', tracking_url: trackingUrl },
  } as GenerationWithOrder;
  try {
    act(() => root.render(<MemoryRouter><OrderCard g={generation} onView={() => {}} /></MemoryRouter>));
    expect(container.querySelector('img')?.getAttribute('alt')).toBe('Ordered model');
    expect(container.textContent).toContain('Out for delivery');
    expect(container.textContent).not.toContain('Tracking link coming soon');
    const link = [...container.querySelectorAll('a')].find(a => a.textContent?.trim() === 'Track package');
    expect(link?.getAttribute('href')).toBe(trackingUrl);
    expect(link?.getAttribute('target')).toBe('_blank');
    expect(link?.getAttribute('rel')).toContain('noopener');
  } finally { act(() => root.unmount()); }
});
