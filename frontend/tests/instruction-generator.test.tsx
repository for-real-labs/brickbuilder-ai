import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Routes, Route, useLocation } from 'react-router-dom';
import { HelmetProvider } from 'react-helmet-async';
import { expect, it, vi } from 'vitest';
import LegoInstructionGeneratorPage from '../src/pages/LegoInstructionGeneratorPage';
import { UploadLdrawApiService } from '../src/services/uploadLdrawApi';
import { LDrawParser } from '../src/utils/ldrawParser';

vi.mock('../src/components/ProfileMenu', () => ({ ProfileMenu: () => null }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => ({ user: { id: 'u' }, session: { access_token: 'token' } }) }));
vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => ({
  account: { enabled: true, has_subscription: true, monthly_remaining: 20 }, featureAccess: 'allowed',
}) }));
function Destination() { return <p>{useLocation().search}</p>; }

it('requires an explicit 20-credit submission and opens the returned instruction job', async () => {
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
    const input = host.querySelector('input[type=file]')!;
    Object.defineProperty(input, 'files', { value: [file] });
    act(() => input.dispatchEvent(new Event('change', { bubbles: true })));
    expect(submit).not.toHaveBeenCalled();
    await act(async () => button.click());
    expect(submit).toHaveBeenCalledWith(file, expect.any(String), 'token', expect.any(AbortSignal));
    expect(host.textContent).toContain('?id=job&instructions=1&exact=1');
  } finally { act(() => root.unmount()); vi.restoreAllMocks(); }
});

it('associates each direction only with its own step, including the last step', () => {
  const part = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat';
  const model = LDrawParser.parseLDRContent([part, '0 !BRICKBUILDER DIRECTION Start here.', '0 STEP', part,
    '0 STEP', part, '0 !BRICKBUILDER DIRECTION Add the roof.'].join('\n'));
  expect(model.steps.map(step => step.direction)).toEqual(['Start here.', undefined, 'Add the roof.']);
});
