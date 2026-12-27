import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Routes, Route, useLocation } from 'react-router-dom';
import { HelmetProvider } from 'react-helmet-async';
import { beforeEach, expect, it, vi } from 'vitest';
import LegoInstructionGeneratorPage from '../src/pages/LegoInstructionGeneratorPage';
import { UploadLdrawApiService } from '../src/services/uploadLdrawApi';
import { LDrawParser } from '../src/utils/ldrawParser';

vi.mock('../src/components/ProfileMenu', () => ({ ProfileMenu: () => null }));
const access = vi.hoisted(() => ({ signedIn: true, subscribed: true, credits: 20, purchased: 0 }));
beforeEach(() => Object.assign(access, { signedIn: true, subscribed: true, credits: 20, purchased: 0 }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => ({
  user: access.signedIn ? { id: 'u' } : null, session: access.signedIn ? { access_token: 'token' } : null,
}) }));
vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => ({
  account: access.signedIn ? { enabled: true, has_subscription: access.subscribed, monthly_remaining: access.credits, apple_remaining: access.purchased } : null,
  featureAccess: access.signedIn && access.subscribed ? 'allowed' : 'locked',
}) }));
function Destination() { return <p>{useLocation().search}</p>; }

it.each([false, true])('submits only after confirmation with approximate steps set to %s', async allowApproximate => {
  Object.assign(access, { credits: 19, purchased: 1 });
  const submit = vi.spyOn(UploadLdrawApiService, 'generateInstructions').mockResolvedValue({ generation_id: 'job' });
  const host = document.createElement('div');
  const root = createRoot(host);
  try {
    act(() => root.render(<HelmetProvider><MemoryRouter initialEntries={['/lego-instruction-generator']}><Routes>
      <Route path="/lego-instruction-generator" element={<LegoInstructionGeneratorPage />} />
      <Route path="/" element={<Destination />} /></Routes></MemoryRouter></HelmetProvider>));
    const button = [...host.querySelectorAll('button')].find(node => node.textContent?.startsWith('Generate instructions'))!;
    expect(button.disabled).toBe(true);
    const file = new File(['geometry'], 'model.MPD');
    expect(host.textContent).toContain('5,000 standard parts');
    const input = host.querySelector('input[type=file]')!;
    Object.defineProperty(input, 'files', { value: [file] });
    act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
    expect(button.disabled).toBe(true);
    expect(host.querySelector('input[type=radio]:checked')).toBeNull();
    const choice = host.querySelector<HTMLInputElement>(`input[type=radio][value="${allowApproximate}"]`)!;
    act(() => choice.click());
    expect(button.disabled).toBe(false);
    act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
    expect(button.disabled).toBe(true);
    act(() => choice.click());
    expect(submit).not.toHaveBeenCalled();
    await act(async () => button.click());
    expect(submit).toHaveBeenCalledWith(file, expect.any(String), 'token', expect.any(AbortSignal), allowApproximate);
    expect(host.textContent).toContain('?id=job&instructions=1&exact=1');
  } finally { act(() => root.unmount()); vi.restoreAllMocks(); }
});

it.each([
  { signedIn: false, subscribed: false, credits: 0, event: 'brickbuilder:generation-subscription-required' },
  { signedIn: true, subscribed: false, credits: 20, event: 'brickbuilder:generation-subscription-required' },
  { signedIn: true, subscribed: true, credits: 19, event: 'brickbuilder:credits-required' },
])('opens $event without submitting or losing the file (signed in: $signedIn)', async scenario => {
  Object.assign(access, scenario);
  const prompt = vi.fn();
  window.addEventListener(scenario.event, prompt);
  const submit = vi.spyOn(UploadLdrawApiService, 'generateInstructions');
  const host = document.createElement('div');
  const root = createRoot(host);
  try {
    act(() => root.render(<HelmetProvider><MemoryRouter><LegoInstructionGeneratorPage /></MemoryRouter></HelmetProvider>));
    const input = host.querySelector('input[type=file]')!;
    Object.defineProperty(input, 'files', { value: [new File(['geometry'], 'tower.ldr')] });
    act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
    const button = [...host.querySelectorAll('button')].find(node => node.textContent?.startsWith('Generate instructions'))!;
    await act(async () => button.click());
    expect(prompt).toHaveBeenCalledOnce();
    expect(submit).not.toHaveBeenCalled();
    expect(host.textContent).toContain('tower.ldr');
  } finally {
    window.removeEventListener(scenario.event, prompt);
    act(() => root.unmount());
    vi.restoreAllMocks();
  }
});

it('associates each direction only with its own step, including the last step', () => {
  const part = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat';
  const model = LDrawParser.parseLDRContent([part, '0 !BRICKBUILDER DIRECTION Start here.', '0 STEP', part,
    '0 STEP', part, '0 !BRICKBUILDER DIRECTION Add the roof.'].join('\n'));
  expect(model.steps.map(step => step.direction)).toEqual(['Start here.', undefined, 'Add the roof.']);
});
