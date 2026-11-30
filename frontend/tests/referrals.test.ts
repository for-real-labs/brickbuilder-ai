import { beforeEach, expect, it, vi } from 'vitest';
const rpc = vi.hoisted(() => vi.fn());
vi.mock('../src/lib/supabase', () => ({ supabase: { rpc } }));
const referrer = '11111111-1111-4111-8111-111111111111';
const visit = '22222222-2222-4222-8222-222222222222';
beforeEach(() => {
  vi.resetModules(); rpc.mockReset(); localStorage.clear(); window.history.replaceState({}, '', '/');
});
const load = () => import('../src/services/referrals');
it('captures a server receipt once and carries it into account creation after navigation', async () => {
  window.history.replaceState({}, '', `/?ref=${referrer}`);
  rpc.mockResolvedValue({ data: visit, error: null });
  const service = await load();
  await Promise.all([service.captureReferralLink(), service.captureReferralLink()]);
  window.history.replaceState({}, '', '/login');
  expect(await service.referralSignupMetadata()).toEqual({ referral_visit: visit });
  expect(rpc).toHaveBeenCalledExactlyOnceWith('begin_referral_visit', { p_referrer: referrer });
  vi.resetModules();
  expect(await (await load()).referralSignupMetadata()).toEqual({ referral_visit: visit });
});
it('does not create attribution for guest or invalid links', async () => {
  const service = await load();
  expect(await service.referralSignupMetadata()).toEqual({});
  window.history.replaceState({}, '', '/?ref=not-a-user');
  await service.captureReferralLink();
  expect(rpc).not.toHaveBeenCalled();
});
it('retains attribution through a failed OAuth claim and clears it on server completion', async () => {
  localStorage.setItem('brickbuilder:referral-visit', JSON.stringify({ id: visit, expires: Date.now()+10000 }));
  const service = await load();
  rpc.mockResolvedValueOnce({ error: new Error('Network') });
  await service.claimPendingReferral();
  expect(await service.referralSignupMetadata()).toEqual({ referral_visit: visit });
  rpc.mockResolvedValueOnce({ error: null, data: true });
  await service.claimPendingReferral();
  expect(rpc).toHaveBeenLastCalledWith('claim_account_referral', { p_visit: visit });
  expect(await service.referralSignupMetadata()).toEqual({});
});
it('rejects expired or malformed stored receipts and survives network errors', async () => {
  localStorage.setItem('brickbuilder:referral-visit', JSON.stringify({ id: visit, expires: 0 }));
  const service = await load();
  expect(await service.referralSignupMetadata()).toEqual({});
  window.history.replaceState({}, '', `/?ref=${referrer}`);
  rpc.mockRejectedValue(new Error('Offline'));
  expect(await service.referralSignupMetadata()).toEqual({});
  rpc.mockResolvedValue({ data: 'invalid', error: null });
  expect(await service.referralSignupMetadata()).toEqual({});
});
it('preserves first-touch attribution when a second sender link is opened', async () => {
  localStorage.setItem('brickbuilder:referral-visit', JSON.stringify({ id: visit, expires: Date.now()+10000 }));
  window.history.replaceState({}, '', `/?ref=${referrer}`);
  expect(await (await load()).referralSignupMetadata()).toEqual({ referral_visit: visit });
  expect(rpc).not.toHaveBeenCalled();
});

it('saves the sender before the request finishes and retries at signup after a reload without ref', async () => {
  window.history.replaceState({}, '', `/?ref=${referrer}`);
  const service = await load();
  let rejectVisit!: (error: Error) => void;
  rpc.mockReturnValueOnce(new Promise((_, reject) => { rejectVisit = reject; }));
  const capture = service.captureReferralLink();
  const stored = JSON.parse(localStorage.getItem('brickbuilder:referral-visit')!);
  expect(stored).toEqual({ referrer, expires: expect.any(Number) });

  window.history.replaceState({}, '', '/signup');
  rejectVisit(new Error('Offline'));
  await capture;
  vi.resetModules();
  rpc.mockResolvedValueOnce({ data: visit, error: null });
  expect(await (await load()).referralSignupMetadata()).toEqual({ referral_visit: visit });
  expect(rpc).toHaveBeenNthCalledWith(2, 'begin_referral_visit', { p_referrer: referrer });
  expect(JSON.parse(localStorage.getItem('brickbuilder:referral-visit')!)).toEqual({ id: visit, expires: stored.expires });
});

it('retries before creating an account if the in-flight visit failed during navigation', async () => {
  window.history.replaceState({}, '', `/?ref=${referrer}`);
  const service = await load();
  let failVisit!: (value: unknown) => void;
  rpc.mockReturnValueOnce(new Promise(resolve => { failVisit = resolve; }))
    .mockResolvedValueOnce({ data: visit, error: null });

  void service.captureReferralLink();
  window.history.replaceState({}, '', '/signup');
  const metadata = service.referralSignupMetadata();
  failVisit({ data: null, error: new Error('Network') });

  expect(await metadata).toEqual({ referral_visit: visit });
  expect(rpc).toHaveBeenCalledTimes(2);
});

it('discards a sender rejected by the server and accepts a later eligible link', async () => {
  window.history.replaceState({}, '', '/?ref=33333333-3333-4333-8333-333333333333');
  const service = await load();
  rpc.mockResolvedValueOnce({ data: null, error: null });
  expect(await service.referralSignupMetadata()).toEqual({});
  expect(localStorage.getItem('brickbuilder:referral-visit')).toBeNull();

  window.history.replaceState({}, '', `/?ref=${referrer}`);
  rpc.mockResolvedValueOnce({ data: visit, error: null });
  expect(await service.referralSignupMetadata()).toEqual({ referral_visit: visit });
});

it('validates the current link when a saved, unverified sender is rejected', async () => {
  const invalid = '33333333-3333-4333-8333-333333333333';
  localStorage.setItem('brickbuilder:referral-visit', JSON.stringify({ referrer: invalid, expires: Date.now() + 10000 }));
  window.history.replaceState({}, '', `/?ref=${referrer}`);
  rpc.mockResolvedValueOnce({ data: null, error: null }).mockResolvedValueOnce({ data: visit, error: null });
  const service = await load();
  const capture = service.captureReferralLink();
  window.history.replaceState({}, '', '/signup');
  await capture;
  expect(await service.referralSignupMetadata()).toEqual({ referral_visit: visit });
  expect(rpc.mock.calls).toEqual([
    ['begin_referral_visit', { p_referrer: invalid }],
    ['begin_referral_visit', { p_referrer: referrer }],
  ]);
});
