import { BillingPaymentNotice } from '../src/components/BillingPaymentNotice';
import React, { act, useEffect } from 'react';
import { readFileSync } from 'node:fs';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { HelmetProvider } from 'react-helmet-async';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import { BillingProvider, useBilling } from '../src/contexts/BillingContext';
import { BillingOverlays, MonthlyCreditUsage, CreditBalance, CreditNudge, PlanGrid, GenerationCreditQuote } from '../src/components/BillingComponents';
import BillingPage from '../src/pages/BillingPage';
import CheckoutPlan from '../src/pages/CheckoutPlan';
import { openGenerationSubscription } from '../src/utils/generationSubscription';
import { PlanPopupRedirect } from '../src/components/PlanPopupRedirect';
import { billingApi, openStripe, type BillingAccount } from '../src/services/billingApi';

const auth = vi.hoisted(() => ({ user: { id: 'builder-1' } as { id: string; email?: string } | null }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => auth }));
vi.mock('../src/contexts/PetContext', () => ({ usePet: () => ({ pet: { name: 'Pip', id: 'pip' } }) }));
vi.mock('../src/components/PetCompanion', () => ({ PetAvatar: ({ id = 'pip' }) => <span data-pet={id} /> }));
vi.mock('../src/components/LoginModal', () => ({ default: ({ open }: { open: boolean }) => open ? <div role="dialog">Sign in to build</div> : null }));
vi.mock('../src/components/checkout/CheckoutPayment', () => ({ CheckoutPayment: () => <div>Embedded payment</div> }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
vi.mock('../src/services/billingApi', async importOriginal => ({ ...await importOriginal<typeof import('../src/services/billingApi')>(),
  billingApi: { failedPayment: vi.fn(), redeemPromo: vi.fn(), creditCheckout: vi.fn(), appleCreditPrepare: vi.fn(), applePrepare: vi.fn(), appleSync: vi.fn(), plans: vi.fn(), account: vi.fn(), checkout: vi.fn(), planCheckout: vi.fn(), portal: vi.fn(), sync: vi.fn() }, openStripe: vi.fn(),
}));

const realtime = vi.hoisted(() => {
  const channel = { on: vi.fn(), subscribe: vi.fn() };
  return { channel: vi.fn(() => channel), removeChannel: vi.fn(), handlers: channel };
});
vi.mock('../src/lib/supabase', () => ({ isSupabaseConfigured: true, supabase: realtime }));

function OpenPlansPopup() {
  const { openUpgrade } = useBilling();
  useEffect(() => { openUpgrade('pricing_button'); }, [openUpgrade]);
  return null;
}

let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let account: BillingAccount;
function CheckoutLocation() { const location = useLocation(); return <output data-checkout-location>{location.pathname}{location.search}</output>; }
const render = async (children: React.ReactNode, path = '/') => act(async () => root.render(<HelmetProvider><MemoryRouter initialEntries={[path]}><BillingProvider>{children}<BillingOverlays /><CheckoutLocation /></BillingProvider></MemoryRouter></HelmetProvider>));
const click = async (text: string) => act(async () => {
  const button = [...container.querySelectorAll('button')].find(b => b.textContent?.includes(text));
  expect(button, text).toBeDefined(); button!.click();
});

const selectPlan = async (name: string) => act(async () => {
  const button = container.querySelector<HTMLButtonElement>(`[aria-label="${name} plan"] .billing-plan-button`);
  expect(button).not.toBeNull();
  expect(button?.textContent).toBe('Select Plan');
  button!.click();
});

beforeEach(async () => {
  vi.clearAllMocks();
  realtime.handlers.on.mockReturnValue(realtime.handlers);
  realtime.handlers.subscribe.mockReturnValue(realtime.handlers);
  delete window.__BRICKBUILDER_NATIVE_APP__;
  delete window.ReactNativeWebView;
  auth.user = { id: 'builder-1' };
  account = { plan_key: 'free', monthly_credits: 300, monthly_remaining: 2, bonus_remaining: 0, credits_remaining: 2,
    period_start: '2026-10-01T00:00:00Z', period_end: '2099-11-01T00:00:00Z', subscription_status: 'none',
    cancel_at_period_end: false, has_subscription: false, enabled: true, history: [] };
  const { INITIAL_PLANS } = await import('../src/services/billingApi');
  vi.mocked(billingApi.plans).mockResolvedValue({ enabled: true, ready: true, plans: INITIAL_PLANS });
  vi.mocked(billingApi.account).mockImplementation(async () => account);
  vi.mocked(billingApi.sync).mockImplementation(async () => account);
  vi.mocked(billingApi.checkout).mockResolvedValue({ url: 'https://checkout.stripe.com/c/pay/test' });
  vi.mocked(billingApi.portal).mockResolvedValue({ url: 'https://billing.stripe.com/p/session/test' });
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value() { this.open = false; } });
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value() { this.open = true; } });
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(() => { delete window.__BRICKBUILDER_NATIVE_APP__; delete window.ReactNativeWebView; act(() => root.unmount()); container.remove(); vi.unstubAllGlobals(); });

it('opens the balance upgrade flow, displays monthly terms, and starts the selected plan', async () => {
  await render(<CreditBalance />);
  expect(container.querySelector('button')?.getAttribute('aria-label')).toContain('2 credits');
  await click('credits');
  expect(container.querySelector('dialog')?.open).toBe(true);
  expect(container.querySelectorAll('.billing-plan:not(.billing-credit-pack)')).toHaveLength(2);
  expect(container.querySelector('.billing-dialog > .billing-fine-print')?.textContent).toBe('Cancel anytime');
  expect(container.textContent).not.toContain('View credit history & manage subscription');
  expect(container.querySelector('.billing-dialog .billing-member-intro')).toBeNull();
  expect(container.querySelector('.billing-dialog .billing-fine-print')?.textContent).not.toContain('Legacy bonuses never expire.');
  await selectPlan('Creator');
  expect(container.querySelector('[data-checkout-location]')?.textContent).toBe('/checkout-plan?plan=creator');
  expect(billingApi.checkout).not.toHaveBeenCalled();
  expect(openStripe).not.toHaveBeenCalled();
  expect(posthog.capture).toHaveBeenCalledWith('billing_plan_selected', { plan_key: 'creator', source: 'credit_balance' });
  await act(async () => container.querySelector('dialog')?.dispatchEvent(new Event('cancel', { cancelable: true })));
  expect(container.querySelector('dialog')).toBeNull();
  expect(document.body.style.overflow).toBe('');
});

it('takes guests to the chosen plan checkout without a separate login popup', async () => {
  auth.user = null;
  await render(<PlanGrid source="pricing_page" />);
  expect(container.querySelector('[aria-label="Free plan"]')).toBeNull();
  await selectPlan('Builder');
  expect(container.querySelector('[data-checkout-location]')?.textContent).toBe('/checkout-plan?plan=builder');
  expect(container.textContent).not.toContain('Sign in to build');
  expect(billingApi.checkout).not.toHaveBeenCalled();
  expect(billingApi.account).not.toHaveBeenCalled();
});

it.each([false, true])('waits for the signed-in billing account before opening checkout (existing subscription: %s)', async hasSubscription => {
  auth.user = null;
  const path = '/checkout-plan?plan=creator';
  await render(<CheckoutPlan />, path);
  let resolveAccount!: (value: BillingAccount) => void;
  vi.mocked(billingApi.account).mockReturnValueOnce(new Promise(resolve => { resolveAccount = resolve; }));
  vi.mocked(billingApi.planCheckout).mockResolvedValue({ session_id: 'cs_plan', client_secret: 'plan_secret' });

  auth.user = { id: 'builder-1', email: 'builder@example.test' };
  await render(<CheckoutPlan />, path);
  expect(container.textContent).toContain('Loading your plan');
  expect(billingApi.planCheckout).not.toHaveBeenCalled();

  await act(async () => resolveAccount({ ...account, has_subscription: hasSubscription }));
  if (hasSubscription) {
    expect(container.textContent).toContain('You already have a subscription');
    expect(billingApi.planCheckout).not.toHaveBeenCalled();
  } else {
    expect(container.textContent).toContain('Embedded payment');
    expect(billingApi.planCheckout).toHaveBeenCalledExactlyOnceWith('creator');
  }
});

it('refreshes an exhausted wallet without competing with the personal-key pet prompt', async () => {
  await render(<CreditNudge />);
  expect(container.textContent).toContain('Pip: 2 credits left.');
  expect(container.querySelector('[data-pet="pip"]')).not.toBeNull();
  await act(async () => window.dispatchEvent(new Event('brickbuilder:credits-required')));
  expect(container.querySelector('dialog')).toBeNull();
  expect(posthog.capture).not.toHaveBeenCalledWith('billing_upgrade_opened', expect.objectContaining({ source: 'credits_exhausted' }));
});

it('advertises the brick discount as a Creator benefit in the plans banner', async () => {
  auth.user = null;
  await render(<CreditNudge />);
  expect(container.textContent).not.toContain('Basic builds');
  expect(container.textContent).toContain('All parts builds use 20 credits.');
  expect(container.querySelector('.credit-nudge')?.textContent).toContain('The Creator plan saves 20% on LEGO® compatible bricks.');
});

it('does not show or report a nudge for a paid account with plenty of credits', async () => {
  account = { ...account, plan_key: 'creator', has_subscription: true, subscription_status: 'active', credits_remaining: 100, monthly_remaining: 100, monthly_credits: 100 };
  await render(<CreditNudge />);
  expect(container.querySelector('.credit-nudge')).toBeNull();
  expect(posthog.capture).not.toHaveBeenCalledWith('billing_nudge_shown', expect.objectContaining({ plan_key: 'creator' }));
});

it('directs an exhausted highest-tier subscriber to additional credit purchases', async () => {
  account = { ...account, plan_key: 'master', has_subscription: true, subscription_status: 'active', credits_remaining: 0, monthly_remaining: 0, monthly_credits: 1000 };
  await render(<CreditNudge />);
  expect(container.textContent).toContain('Buy credits');
  expect(container.textContent).not.toContain('Get more credits');
  await click('Buy credits');
  expect(posthog.capture).toHaveBeenCalledWith('billing_usage_clicked', { source: 'low_credits' });
});

it('offers explicit cancellation and sends it to the authenticated portal', async () => {
  account = { ...account, plan_key: 'builder', has_subscription: true, subscription_status: 'active', monthly_credits: 500 };
  await render(<BillingPage />);
  await click('Cancel subscription');
  expect(billingApi.portal).toHaveBeenCalledWith('cancel');
  expect(openStripe).toHaveBeenCalledWith('https://billing.stripe.com/p/session/test');
  expect(posthog.capture).toHaveBeenCalledWith('billing_cancel_clicked', { source: 'billing' });
});

it('clearly confirms an end-of-period cancellation without offering another cancellation', async () => {
  account = { ...account, plan_key: 'builder', has_subscription: true, subscription_status: 'active', cancel_at_period_end: true };
  await render(<BillingPage />);
  expect(container.textContent).toContain('You won’t be charged again.');
  expect([...container.querySelectorAll('button')].some(b => b.textContent === 'Cancel subscription')).toBe(false);
  expect(container.textContent).toContain('Manage billing & receipts');
});

it('disables paid checkout until billing is enabled', async () => {
  account.enabled = false;
  vi.mocked(billingApi.plans).mockResolvedValueOnce({ enabled: false, ready: true, plans: (await import('../src/services/billingApi')).INITIAL_PLANS });
  await render(<PlanGrid source="pricing_page" />);
  expect(container.textContent).toContain('Coming soon');
  expect([...container.querySelectorAll('button')].filter(b => b.textContent === 'Coming soon').every(b => b.disabled)).toBe(true);
  expect(billingApi.checkout).not.toHaveBeenCalled();
});

it('keeps unavailable billing presentable and refreshes availability when the visitor returns', async () => {
  auth.user = null;
  vi.mocked(billingApi.plans).mockRejectedValueOnce(new Error('Backend rollout pending'));
  await render(<OpenPlansPopup />);
  expect(container.querySelector('[role="status"]')?.textContent).toContain('Subscription checkout is temporarily unavailable');
  expect(container.querySelector('[role="alert"]')).toBeNull();
  await act(async () => window.dispatchEvent(new Event('focus')));
  expect(container.querySelector('[role="status"]')).toBeNull();
  expect(container.querySelector<HTMLButtonElement>('[aria-label="Builder plan"] .billing-plan-button')?.disabled).toBe(false);
});

it('keeps the account page useful while its new API is awaiting deployment', async () => {
  vi.mocked(billingApi.plans).mockRejectedValueOnce(new Error('Not deployed'));
  vi.mocked(billingApi.account).mockRejectedValueOnce(new Error('Not deployed'));
  vi.mocked(billingApi.sync).mockRejectedValueOnce(new Error('Not deployed'));
  await render(<BillingPage />);
  expect(container.textContent).toContain('Subscription checkout is temporarily unavailable');
  expect(container.querySelector('[role="alert"]')).toBeNull();
  expect(container.querySelector('a[href="/"]')).not.toBeNull();
});


it('shows the monthly allowances and generation estimates on every plan', async () => {
  await render(<PlanGrid source="test" />);
  const cards = [...container.querySelectorAll('.billing-plan:not(.billing-credit-pack)')];
  expect(cards.map(card => card.querySelector('.billing-credit-allocation strong')?.textContent)).toEqual(['225', '1,500']);
  expect(cards.map(card => card.querySelector('.billing-price strong')?.textContent)).toEqual(['$2.99', '$19.99']);
  expect(cards.map(card => card.querySelector('.billing-set-estimate')?.textContent)).toEqual(['15 LEGO® generations per month', '100 LEGO® generations per month']);
  expect(cards.map(card => [...card.querySelectorAll('li')].map(item => item.textContent))).toEqual([
    [], ['20% off all brick purchases', '20% off all custom minifigs'],
  ]);
});

it.each([[300, 270, 30], [800, 0, 800], [800, 1000, 0], [0, 0, 0]])('bounds monthly usage for allowance %s and balance %s', async (total, remaining, used) => {
  await render(<MonthlyCreditUsage account={{ monthly_credits: total, monthly_remaining: remaining }} />);
  const progress = container.querySelector('progress')!;
  expect(progress.value).toBe(used);
  expect(progress.max).toBe(Math.max(1, total));
  expect(progress.getAttribute('aria-valuetext')).toBe(`${used} of ${total} monthly credits used`);
});

it('shows monthly usage beneath the popup title without counting bonuses or Apple credits', async () => {
  account = { ...account, plan_key: 'builder', monthly_remaining: 270, bonus_remaining: 5, apple_remaining: 800 };
  await render(<CreditBalance />);
  await click('credits');
  const heading = container.querySelector('.billing-dialog-heading')!;
  expect(heading.textContent).toContain('You’ve used 30 of your 300 monthly credits.');
  expect(heading.textContent).not.toContain('BUILD WITH');
  expect(heading.querySelector('progress')?.value).toBe(30);
});

it.each(['Pricing', 'Explore plans'])('opens the shared credits popup from %s', async label => {
  await render(<BillingPage />);
  expect(container.querySelector('dialog')).toBeNull();
  await click(label);
  expect(container.querySelector('dialog')?.open).toBe(true);
  expect(container.querySelectorAll('.billing-dialog .billing-plan')).toHaveLength(2);
  expect(container.querySelector('.billing-dialog .billing-member-intro')).toBeNull();
  expect(container.querySelector('.billing-dialog h1')?.classList.contains('sr-only')).toBe(true);
  expect(container.textContent).not.toContain('Your next big idea starts here.');
  expect(container.querySelector('a[href="/pricing"]')).toBeNull();
});

it('redirects a saved pricing URL to the landing page with the same popup', async () => {
  await act(async () => root.render(<HelmetProvider><MemoryRouter initialEntries={['/pricing']}><BillingProvider>
    <Routes><Route path="/pricing" element={<PlanPopupRedirect />} /><Route path="/" element={<p>Landing page</p>} /></Routes>
    <BillingOverlays /></BillingProvider></MemoryRouter></HelmetProvider>));
  expect(container.textContent).toContain('Landing page');
  expect(container.querySelector('dialog')?.open).toBe(true);
  expect(posthog.capture).toHaveBeenCalledWith('billing_upgrade_opened', expect.objectContaining({ source: 'pricing_link' }));
});

it.each([
  ['builder', 225, 15, 'Upgrade plan'],
  ['creator', 1500, 100, 'Change plan'], ['master', 1000, 50, 'Change plan'],
] as const)('summarizes %s and opens the right plan action', async (key, credits, generations, label) => {
  account = { ...account, plan_key: key, monthly_credits: credits, has_subscription: true };
  await render(<BillingPage />);
  const section = container.querySelector('.billing-account-plan')!.closest('section')!;
  expect(section.querySelector('.billing-plan-allowance')?.textContent).toBe(`${credits.toLocaleString()} credits each month. ${generations} LEGO® generations per month.`);
  expect(section.textContent).not.toContain('No payment method needed');
  expect(section.querySelector('.billing-plan-benefit')).toBeNull();
  await click(label);
  expect(container.querySelector('dialog')?.open).toBe(true);
  expect(posthog.capture).toHaveBeenCalledWith('billing_plan_action_clicked', { plan_key: key, action: label === 'Change plan' ? 'change' : 'upgrade' });
});

it('uses the Apple subscription allowance instead of the separate free wallet', async () => {
  account = { ...account, subscription_provider: 'apple', apple_plan: 'creator', apple_expires_at: '2099-11-01T00:00:00Z', has_subscription: true, monthly_credits: 75 };
  await render(<BillingPage />);
  expect(container.querySelector('.billing-plan-allowance')?.textContent).toBe('1,500 credits each month. 100 LEGO® generations per month.');
  expect(container.querySelector('.billing-plan-actions')?.textContent).toContain('Change plan');
});

it.each([false, true])('explains that guests need a subscription (All parts: %s)', async allParts => {
  auth.user = null;
  await render(<GenerationCreditQuote allParts={allParts} />);
  expect(container.textContent).toContain(allParts ? '20 credits' : '2 credits');
  expect(container.textContent).toContain('Subscription required');
  expect(container.textContent).not.toContain('guest credits');
});

it('opens the existing plans popup with all three model links when generation requires a subscription', async () => {
  auth.user = null;
  await render(<GenerationCreditQuote allParts />);
  await act(async () => openGenerationSubscription());
  const dialog = container.querySelector('dialog')!;
  expect(dialog.open).toBe(true);
  expect(dialog.querySelector('h1')?.textContent).toBe('Subscribe to generate models');
  expect(dialog.querySelectorAll('.billing-plan')).toHaveLength(2);
  const examples = [...dialog.querySelectorAll<HTMLAnchorElement>('a[aria-label^="View model:"]')];
  expect(examples.map(link => link.getAttribute('href'))).toEqual([
    '/?id=ae910b6e-6854-49a8-978b-1a50ec737eff',
    '/?id=84167665-0dc7-4088-a76f-96007dc98373',
    '/?id=126a7995-3bfe-4744-8008-c9eb39d386f5',
  ]);
  expect(examples.every(link => link.querySelector('video')?.loop && link.querySelector('video')?.muted && link.querySelector('video')?.playsInline)).toBe(true);
  const details = [
    ['Lakehouse', 'lakehouse', '478', '32.6 × 24.6 × 15.8 cm', '$73.69'],
    ['Red Mustang', 'red-mustang', '1,326', '14.4 × 34.7 × 10.3 cm', '$112.10'],
    ['Tiger', 'tiger', '1,989', '20 × 48 × 14.4 cm', '$188.03'],
  ];
  examples.forEach((link, index) => {
    const [name, asset, pieces, dimensions, price] = details[index];
    expect(link.querySelector('h3')?.textContent).toBe(name);
    expect(link.textContent).toContain(`${pieces} pieces`);
    expect(link.textContent).toContain(dimensions);
    expect(link.textContent).toContain(`${price} before shipping`);
    expect(link.querySelector('img')?.getAttribute('src')).toBe(`/examples/${asset}.jpg`);
    expect(link.querySelector('video')?.getAttribute('src')).toBe(`/examples/${asset}.mp4`);
    expect(link.querySelector('video')?.getAttribute('poster')).toBe(`/examples/${asset}.jpg`);
    expect(link.querySelector('button')).toBeNull();
  });
  await act(async () => (examples[0].querySelector('h3') as HTMLElement).click());
  expect(container.querySelector('dialog')).toBeNull();
  expect(posthog.capture).toHaveBeenCalledWith('generation_subscription_example_clicked', { generation_id: 'ae910b6e-6854-49a8-978b-1a50ec737eff' });
});

it('shows no active plan instead of a Free plan for an unsubscribed account', async () => {
  await render(<BillingPage />);
  expect(container.querySelector('.billing-account-plan')?.textContent).toBe('No active plan');
  expect(container.querySelector('.billing-plan-allowance')?.textContent).toContain('Subscribe');
  await click('Explore plans');
  expect(container.querySelector('dialog')?.open).toBe(true);
});

it('pushes the verified subscription transaction to GTM even when confirmation arrives on retry', async () => {
  const dataLayer: unknown[] = [];
  vi.stubGlobal('dataLayer', dataLayer);
  const active = { ...account, plan_key: 'builder' as const, has_subscription: true, subscription_status: 'active' };
  vi.mocked(billingApi.sync)
    .mockResolvedValueOnce({ ...active, subscription_checkout_confirmed: false })
    .mockResolvedValueOnce({ ...active, subscription_checkout_confirmed: true, subscription_transaction_id: 'in_first' });
  await render(<BillingPage />, '/billing?checkout=success&session_id=cs_test');
  expect(dataLayer).toEqual([]);
  expect(container.querySelector('[data-checkout-location]')?.textContent).toContain('session_id=cs_test');

  await click('Check again');
  expect(dataLayer).toEqual([{ event: 'subscription_confirmed', transaction_id: 'in_first' }]);
  expect(container.querySelector('[data-checkout-location]')?.textContent).toBe('/billing');
});

it.each([
  { purchase_confirmed: true },
  { subscription_checkout_confirmed: true },
])('keeps checkout confirmations without a verified initial invoice out of GTM (%j)', async confirmation => {
  const dataLayer: unknown[] = [];
  vi.stubGlobal('dataLayer', dataLayer);
  vi.mocked(billingApi.sync).mockResolvedValueOnce({ ...account, ...confirmation });
  await render(<BillingPage />, '/billing?checkout=success&session_id=cs_test');
  expect(container.querySelector('.billing-confirmation')).not.toBeNull();
  expect(dataLayer).toEqual([]);
});

it('pushes the verified transaction on the first billing sync and clears the checkout URL', async () => {
  const dataLayer: unknown[] = [];
  vi.stubGlobal('dataLayer', dataLayer);
  vi.mocked(billingApi.sync).mockResolvedValueOnce({ ...account, subscription_checkout_confirmed: true, subscription_transaction_id: 'in_first' });
  await render(<BillingPage />, '/billing?checkout=success&session_id=cs_test');
  expect(dataLayer).toEqual([{ event: 'subscription_confirmed', transaction_id: 'in_first' }]);
  expect(container.querySelector('[data-checkout-location]')?.textContent).toBe('/billing');
});

it('pauses new sales at capacity while keeping cancellation accessible', async () => {
  account = { ...account, plan_key: 'builder', has_subscription: true, subscription_status: 'active', checkout_available: false };
  vi.mocked(billingApi.plans).mockResolvedValue({ enabled: true, ready: true, checkout_available: false, plans: (await import('../src/services/billingApi')).INITIAL_PLANS });
  await render(<><PlanGrid source="pricing_page" /><BillingPage /></>);
  expect([...container.querySelectorAll('button')].filter(b => b.textContent === 'At capacity').every(b => b.disabled)).toBe(true);
  await click('Cancel subscription');
  expect(billingApi.portal).toHaveBeenCalledWith('cancel');
});

it('shows the total and monthly balances without separate purchased or legacy rows', async () => {
  account = { ...account, plan_key: 'builder', bonus_remaining: 100, bonus_available: 3, credits_remaining: 5 };
  await render(<BillingPage />);
  expect(container.textContent).not.toContain('Legacy bonus balance');
  expect(container.querySelector('.billing-big-balance')?.textContent).toBe('5');
  expect(container.textContent).not.toContain('ready for your next idea');
  expect(container.querySelector('.billing-account-title')?.textContent).not.toContain('More ideas ahead. Here’s where you stand.');
  expect(container.querySelector('.billing-account-title')?.textContent).toBe('Credits & billing');
  expect([...container.querySelectorAll('.billing-balance-row')].map(row => row.textContent)).toEqual(['Monthly credits2 / 300']);
  expect(container.textContent).not.toContain('bonus credits available for Basic builds this month');
  expect(container.textContent).not.toContain('Maximum 5 per month.');
});


it('does not imply that legacy bonuses can fund an All parts build', async () => {
  account = { ...account, plan_key: 'builder', has_subscription: true, paid_features: true, subscription_status: 'active',
    monthly_credits: 500, monthly_remaining: 10, bonus_remaining: 100, bonus_available: 5, credits_remaining: 15 };
  await render(<><GenerationCreditQuote allParts /><CreditNudge /></>);
  expect(container.textContent).toContain('10 monthly credits available. Legacy bonuses cannot be used for this build.');
  expect(container.querySelector('.credit-nudge--low')).not.toBeNull();
});


it('uses localized Apple prices and native purchases without Stripe checkout', async () => {
  window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version: '0.2.0', applePurchases: true };
  const sent: Record<string, string>[] = [];
  window.ReactNativeWebView = { postMessage: raw => {
    const message = JSON.parse(raw); sent.push(message);
    const result = message.action === 'products' ? [{ id: 'ai.brickbuilder.app.builder.monthly', displayPrice: '€9.99' }]
      : message.action === 'pending' || message.action === 'restore' ? [] : null;
    queueMicrotask(() => window.dispatchEvent(new CustomEvent('brickbuilder:apple-purchases', { detail: { id: message.id, result } })));
  } };
  const { INITIAL_PLANS } = await import('../src/services/billingApi');
  vi.mocked(billingApi.plans).mockResolvedValue({ enabled: true, ready: true, apple_ready: true, plans: INITIAL_PLANS });
  vi.mocked(billingApi.applePrepare).mockResolvedValue({ app_account_token: '00000000-0000-4000-8000-000000000001' });
  await render(<PlanGrid source="pricing_page" />);
  expect(container.textContent).toContain('€9.99');
  expect(container.textContent).toContain('Restore purchases');
  expect(container.textContent).toContain('never expire');
  expect(container.textContent).not.toContain('$9');
  await selectPlan('Builder');
  expect(sent).toContainEqual(expect.objectContaining({ action: 'buy', product: 'ai.brickbuilder.app.builder.monthly' }));
  expect(billingApi.checkout).not.toHaveBeenCalled();
  expect(openStripe).not.toHaveBeenCalled();
});

it('keeps old iOS shells off web checkout and explains the required update', async () => {
  window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version: '0.1.0' };
  await render(<PlanGrid source="pricing_page" />);
  expect(container.textContent).toContain('Update BrickBuilder');
  expect([...container.querySelectorAll('.billing-plan-button')].every(b => (b as HTMLButtonElement).disabled)).toBe(true);
  expect(billingApi.checkout).not.toHaveBeenCalled();
});

it('restores through the server before finishing the Apple transaction', async () => {
  window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version: '0.2.0', applePurchases: true };
  const actions: string[] = [];
  window.ReactNativeWebView = { postMessage: raw => {
    const message = JSON.parse(raw); actions.push(message.action);
    if (message.action === 'finish') expect(billingApi.appleSync).toHaveBeenCalledWith('123');
    queueMicrotask(() => window.dispatchEvent(new CustomEvent('brickbuilder:apple-purchases', { detail: {
      id: message.id, result: message.action === 'restore' ? ['123'] : [],
    } })));
  } };
  vi.mocked(billingApi.appleSync).mockResolvedValue(account);
  await render(<PlanGrid source="pricing_page" />);
  await click('Restore purchases');
  expect(actions).toContain('finish');
  expect(billingApi.appleSync).toHaveBeenCalledWith('123');
});

it.each([false, true])('only reports restore failure when server verification fails (%s)', async syncFails => {
  window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version: '1.0.4', applePurchases: true };
  const actions: string[] = [];
  window.ReactNativeWebView = { postMessage: raw => {
    const message = JSON.parse(raw); actions.push(message.action);
    queueMicrotask(() => window.dispatchEvent(new CustomEvent('brickbuilder:apple-purchases', { detail: {
      id: message.id,
      ...(message.action === 'finish' ? { error: 'Native acknowledgement failed' }
        : { result: message.action === 'restore' ? ['123'] : [] }),
    } })));
  } };
  if (syncFails) vi.mocked(billingApi.appleSync).mockRejectedValueOnce(new Error('Server verification failed'));
  else vi.mocked(billingApi.appleSync).mockResolvedValue(account);
  await render(<OpenPlansPopup />);
  const initialRefreshes = vi.mocked(billingApi.account).mock.calls.length;
  await click('Restore purchases');
  expect(container.textContent).not.toContain('Native acknowledgement failed');
  if (syncFails) {
    expect(container.textContent).toContain('Server verification failed');
    expect(actions).not.toContain('finish');
    expect(posthog.capture).not.toHaveBeenCalledWith('billing_subscription_confirmed', expect.anything());
  } else {
    expect(actions).toContain('finish');
    expect(vi.mocked(billingApi.account).mock.calls.length).toBeGreaterThan(initialRefreshes);
    expect(posthog.capture).toHaveBeenCalledWith('billing_apple_finish_deferred', { provider: 'apple' });
    expect(posthog.capture).toHaveBeenCalledWith('billing_subscription_confirmed', { provider: 'apple' });
  }
});

it.each([2, 300])('dismisses the plans banner with %s credits and keeps it hidden on rerender', async credits => {
  account = { ...account, credits_remaining: credits, monthly_remaining: credits };
  await render(<CreditNudge />);
  expect(container.querySelector('.credit-nudge')).not.toBeNull();
  await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Dismiss plans banner"]')!.click());
  expect(container.querySelector('.credit-nudge')).toBeNull();
  expect(posthog.capture).toHaveBeenCalledWith('billing_nudge_dismissed', { source: credits === 2 ? 'low_credits' : 'creation_banner', plan_key: 'free' });
  await render(<CreditNudge />);
  expect(container.querySelector('.credit-nudge')).toBeNull();
});

it('updates the same numeric element when the balance loads', async () => {
  let resolveAccount!: (value: BillingAccount) => void;
  vi.mocked(billingApi.account).mockReturnValue(new Promise(resolve => { resolveAccount = resolve; }));
  await render(<CreditBalance />);
  const count = container.querySelector('.credit-count');
  expect(count?.textContent).toBe('…');
  await act(async () => resolveAccount({ ...account, credits_remaining: 12345 }));
  expect(container.querySelector('.credit-count')).toBe(count);
  expect(count?.textContent).toBe('12,345');
});


it.each([0, 2, 12345])('lets the header balance fit %s credits without reserving empty digit space', async credits => {
  account.credits_remaining = credits;
  const style = document.createElement('style');
  style.textContent = readFileSync('src/components/billing.css', 'utf8')
    + readFileSync('src/pages/LandingPage.css', 'utf8');
  document.head.append(style);
  try {
    await render(<header className="landing-header"><CreditBalance /></header>);
    const count = container.querySelector('.credit-count')!;
    expect(count.textContent).toBe(credits.toLocaleString());
    expect(getComputedStyle(count).minWidth).toBe('0');
    expect(getComputedStyle(count).fontVariantNumeric).toBe('tabular-nums');
  } finally { style.remove(); }
});


it.each(['builder', 'creator'] as const)('shows the same two fixed credit packs for %s', async plan => {
  account = { ...account, plan_key: plan, has_subscription: true, paid_features: true, subscription_status: 'active' };
  await render(<OpenPlansPopup />);
  const select = container.querySelector<HTMLSelectElement>('#credit-packs select')!;
  expect(Array.from(select.options).map(option => option.textContent)).toEqual([
    '100 credits · $1.99',
    '600 credits · $9.99 · 16% off',
  ]);
  await act(async () => {
    select.value = '600';
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(container.querySelector('#credit-packs output')?.textContent).toBe('16% less per credit than the 100-credit pack');
  await click('Buy credits');
  expect(container.querySelector('[data-checkout-location]')?.textContent).toBe('/checkout-credits?pack=600');
  expect(billingApi.creditCheckout).not.toHaveBeenCalled();
  expect(billingApi.checkout).not.toHaveBeenCalled();
  expect(openStripe).not.toHaveBeenCalled();
});

it.each([
  { version: '1.0.6', packs: [{ credits: 100, displayPrice: '€1.99', price: 1.99 },
    { credits: 600, displayPrice: '€7.99', price: 7.99 }], selected: '600', label: '600 credits · €7.99 · 33% off' },
  { version: '1.0.5', packs: [{ credits: 800, displayPrice: '€10.99' }], selected: '800', label: '800 credits · €10.99' },
])('uses available StoreKit packs and prices on iOS $version', async ({ version, packs, selected, label }) => {
  window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version, applePurchases: true };
  account = { ...account, plan_key: 'builder', has_subscription: true, paid_features: true };
  const sent: Record<string, string>[] = [];
  window.ReactNativeWebView = { postMessage: raw => {
    const message = JSON.parse(raw);
    sent.push(message);
    const result = message.action === 'products'
      ? packs.map(pack => ({ ...pack, id: `ai.brickbuilder.app.credits.${pack.credits}` })) : [];
    queueMicrotask(() => window.dispatchEvent(new CustomEvent('brickbuilder:apple-purchases', { detail: { id: message.id, result } })));
  } };
  const { INITIAL_PLANS } = await import('../src/services/billingApi');
  vi.mocked(billingApi.plans).mockResolvedValue({ enabled: true, ready: true, apple_ready: true, plans: INITIAL_PLANS });
  vi.mocked(billingApi.appleCreditPrepare).mockResolvedValue({ app_account_token: '00000000-0000-4000-8000-000000000001' });
  await render(<OpenPlansPopup />);
  const select = container.querySelector<HTMLSelectElement>('#credit-packs select')!;
  expect(select.querySelector(`[value="${selected}"]`)?.textContent).toBe(label);
  await act(async () => {
    select.value = selected;
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  await click('Buy credits');
  expect(sent).toContainEqual(expect.objectContaining({ action: 'buy', product: `ai.brickbuilder.app.credits.${selected}` }));
  expect(billingApi.creditCheckout).not.toHaveBeenCalled();
});

it.each([true, false])('requires a paid monthly plan before buying credits (signed in: %s)', async signedIn => {
  if (!signedIn) auth.user = null;
  await render(<OpenPlansPopup />);
  expect(container.querySelector('#credit-packs h2')?.textContent).toBe('Buy credits');
  expect(container.querySelector('.billing-plan-grid')?.compareDocumentPosition(container.querySelector('#credit-packs')!)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  await click('Buy credits');
  const dialog = container.querySelector('#credit-packs dialog')!;
  expect(dialog.textContent).toContain('You must be subscribed to a paid monthly plan to buy credits.');
  expect(dialog.getAttribute('open')).not.toBeNull();
  expect(billingApi.creditCheckout).not.toHaveBeenCalled();
  expect(posthog.capture).toHaveBeenCalledWith('billing_credit_subscription_required', { source: 'pricing_button' });
});

it('shows earned referral credits with their own history label', async () => {
  account = { ...account, apple_remaining: 300, credits_remaining: 302,
    history: [{ id: 1, kind: 'referral', amount: 300, bucket: 'apple', created_at: '2026-10-29T12:00:00Z' }] };
  await render(<BillingPage />);
  expect(container.textContent).not.toContain('Purchased & earned credits · never expire');
  expect(container.querySelector('.billing-big-balance')?.textContent).toContain('302');
  const row = container.querySelector('tbody tr')!;
  expect(row.textContent).toContain('Account referral reward');
  expect(row.textContent).toContain('Referral credits');
  expect(row.textContent).toContain('+300');
  expect(row.textContent).not.toContain('Purchased credits');
});

it('highlights the Creator discount without restoring instructions or exports', async () => {
  await render(<PlanGrid source="pricing_page" />);
  for (const name of ['Builder', 'Creator']) {
    const plan = container.querySelector(`[aria-label="${name} plan"]`)!;
    if (name === 'Creator') {
      const benefit = plan.querySelector('.billing-feature-saving');
      expect(benefit?.textContent).toBe('20% off all brick purchases');
      expect(benefit?.querySelector('[aria-label="Included"]')).not.toBeNull();
    } else {
      expect(plan.querySelector('.billing-features')).toBeNull();
    }
    expect(plan.textContent).not.toContain('Building instructions');
    expect(plan.lastElementChild?.classList.contains('billing-plan-button')).toBe(true);
  }
  expect(container.querySelector('[aria-label="Free plan"]')).toBeNull();
});

it('shows plan choices without the discount notice at the top of the shared popup', async () => {
  await render(<OpenPlansPopup />);
  expect(container.querySelector('.billing-member-intro')).toBeNull();
  expect(container.querySelector('.billing-dialog')?.textContent).not.toContain('Every paid plan includes a discount');
  expect(container.querySelector('.billing-dialog')?.textContent).not.toContain('Physical model bricks · promo codes stack');
  expect(container.querySelector('.billing-dialog')?.textContent).not.toMatch(/models?/i);
  expect(container.querySelectorAll('.billing-dialog .billing-plan-description, .billing-dialog .billing-renewal')).toHaveLength(0);
  expect([...container.querySelectorAll('.billing-dialog .billing-plan-button')].map(button => button.textContent)).toEqual(['Select Plan', 'Select Plan']);
});

it('uses model posters when reduced motion is preferred or a video fails', async () => {
  const { GenerationExamples } = await import('../src/components/GenerationExamples');
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  await render(<GenerationExamples onView={vi.fn()} />);
  expect(container.querySelectorAll('.generation-example-card video')).toHaveLength(0);
  expect(container.querySelectorAll('.generation-example-poster')).toHaveLength(3);
  await act(async () => root.unmount());
  root = createRoot(container);
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  await render(<GenerationExamples onView={vi.fn()} />);
  const first = container.querySelector('.generation-example-card')!;
  await act(async () => first.querySelector('video')!.dispatchEvent(new Event('error')));
  expect(first.querySelector('video')).toBeNull();
  expect(first.querySelector('.generation-example-poster')).not.toBeNull();
});

it('shows comped Builder access without a renewal charge or billing controls', async () => {
  account = { ...account, subscription_provider: 'external_tester', plan_key: 'builder',
    monthly_credits: 225, monthly_remaining: 225, has_subscription: true, paid_features: true };
  await render(<BillingPage />);
  expect(container.textContent).toContain('Included with tester access');
  expect(container.textContent).toContain('225 / 225');
  expect(container.textContent).toContain('No payment is required');
  expect(container.textContent).not.toMatch(/Next billing date|Manage billing|Cancel subscription/);
});


it('lets a subscriber select the same plan again after scheduling cancellation', async () => {
  account = { ...account, plan_key: 'builder', subscription_provider: 'stripe', has_subscription: true,
    subscription_status: 'active', cancel_at_period_end: true };
  await render(<PlanGrid source="pricing_page" />);
  const button = container.querySelector<HTMLButtonElement>('[aria-label="Builder plan"] .billing-plan-button');
  expect(button?.disabled).toBe(false);
  await selectPlan('Builder');
  expect(container.querySelector('[data-checkout-location]')?.textContent).toBe('/checkout-plan?plan=builder');
});


async function enterPromo(code: string) {
  await act(async () => {
    const input = container.querySelector<HTMLInputElement>('#billing-promo-code')!;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, code);
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => container.querySelector('.billing-promo-dialog form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
}

it('redeems promos below cancel anytime and refreshes Builder access without tracking codes', async () => {
  vi.mocked(billingApi.redeemPromo).mockResolvedValue({ type: 'builder', account: { ...account, plan_key: 'builder', has_subscription: true, paid_features: true, subscription_provider: 'external_tester', trial_expires_at: '2099-12-13T12:00:00Z', monthly_credits: 225, monthly_remaining: 225, credits_remaining: 225 } });
  await render(<><OpenPlansPopup /><CreditBalance /><FeatureStatus /></>);
  expect(container.querySelector('.billing-fine-print + .billing-promo > button')?.textContent).toBe('promo');
  await click('promo');
  expect(container.querySelector<HTMLDialogElement>('.billing-promo-dialog')?.open).toBe(true);
  const calls = vi.mocked(billingApi.account).mock.calls.length;
  await enterPromo('friday13');
  expect(billingApi.redeemPromo).toHaveBeenCalledWith('friday13');
  expect(vi.mocked(billingApi.account).mock.calls.length).toBe(calls);
  expect(container.querySelector('.billing-promo-dialog [role="status"]')?.textContent).toBe("You've activated your free Builder plan trial account!");
  expect(container.querySelector('#billing-promo-code')).toBeNull();
  expect(container.querySelector('.promo-confetti')).not.toBeNull();
  expect(container.querySelector('.credit-count')?.textContent).toBe('225');
  expect(container.querySelector('[data-feature-status]')?.textContent).toBe('allowed');
  expect(JSON.stringify(vi.mocked(posthog.capture).mock.calls)).not.toContain('friday13');
});

it('keeps invalid promos editable and supports closing with Escape', async () => {
  vi.mocked(billingApi.redeemPromo).mockRejectedValue(new Error('That promo code is not valid.'));
  await render(<OpenPlansPopup />);
  await click('promo');
  await enterPromo('wrong');
  expect(container.querySelector('.billing-promo-dialog [role="alert"]')?.textContent).toContain('not valid');
  expect(container.querySelector<HTMLInputElement>('#billing-promo-code')?.disabled).toBe(false);
  await act(async () => container.querySelector('.billing-promo-dialog')!.dispatchEvent(new Event('cancel', { cancelable: true })));
  expect(container.querySelector('.billing-promo-dialog')).toBeNull();
  expect(container.querySelector('dialog')).not.toBeNull();
});

it('requires sign in before entering a promo', async () => {
  auth.user = null;
  await render(<OpenPlansPopup />);
  await click('promo');
  expect(container.querySelector('#billing-promo-code')).toBeNull();
  await click('Sign in');
  expect(container.textContent).toContain('Sign in to build');
  expect(billingApi.redeemPromo).not.toHaveBeenCalled();
});


function FeatureStatus() { const { featureAccess } = useBilling(); return <output data-feature-status>{featureAccess}</output>; }

it('shows the trial end date and lets trial users continue with Builder', async () => {
  account = { ...account, plan_key: 'builder', has_subscription: true, paid_features: true, subscription_provider: 'external_tester', trial_expires_at: '2099-12-13T12:00:00Z' };
  await render(<BillingPage />);
  expect(container.textContent).toContain('Your trial ends on Dec 13, 2099');
  expect(container.textContent).not.toContain('Subscription canceled');
  await click('Continue plan');
  expect(container.querySelector('.billing-trial-notice')?.textContent).toContain('Your trial ends on Dec 13, 2099');
  const button = container.querySelector<HTMLButtonElement>('[aria-label="Builder plan"] .billing-plan-button')!;
  expect(button.disabled).toBe(false);
  expect(button.textContent).toBe('Continue plan');
  await act(async () => button.click());
  expect(container.querySelector('[data-checkout-location]')?.textContent).toBe('/checkout-plan?plan=builder');
});

it('keeps billing focused on one Explore plans action without extra promo copy', async () => {
  await render(<BillingPage />);
  expect(container.querySelector('.billing-explore-plans')).toBeNull();
  expect(container.querySelector('.billing-plan-actions button')?.textContent).toBe('Explore plans');
  expect(container.querySelector('.billing-plan-actions svg')).toBeNull();
  expect(container.textContent).not.toContain('Your saved LEGO® sets');
  expect(container.textContent).not.toContain('Compare all plans & credit details');
  expect(container.querySelector('.billing-plan-benefit')).toBeNull();
});

it('pushes a failed renewal into the open page and clears it after payment', async () => {
  account = { ...account, subscription_provider: 'stripe', subscription_status: 'active' };
  vi.mocked(billingApi.failedPayment).mockResolvedValue({ amount_due_cents: 1999, card_declined: true });
  await render(<BillingPaymentNotice />);
  expect(container.querySelector('[role="alert"]')).toBeNull();
  expect(realtime.handlers.on).toHaveBeenCalledWith('postgres_changes', { schema: 'public', table: 'billing_status_updates', filter: 'user_id=eq.builder-1', event: 'INSERT' }, expect.any(Function));
  const notify = realtime.handlers.on.mock.calls[0][2];
  account = { ...account, subscription_status: 'past_due' };
  await act(async () => notify());
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('Your $19.99 subscription payment failed. Your card was declined.');
  const link = container.querySelector<HTMLAnchorElement>('a')!;
  expect(link.getAttribute('href')).toBe('/billing');
  await act(async () => link.click());
  expect(posthog.capture).toHaveBeenCalledWith('billing_payment_notice_clicked', { source: '/' });
  account = { ...account, subscription_status: 'active' };
  await act(async () => notify());
  expect(container.querySelector('[role="alert"]')).toBeNull();
});

it('shows the outstanding payment on return when Stripe details are unavailable, and hides it on sign-out', async () => {
  account = { ...account, subscription_provider: 'stripe', subscription_status: 'unpaid' };
  vi.mocked(billingApi.failedPayment).mockRejectedValue(new Error('Offline'));
  await render(<BillingPaymentNotice />);
  expect(container.querySelector('[role="alert"]')?.textContent).toBe('Your subscription payment failed. Check your payment method in billing.');
  auth.user = null;
  await render(<BillingPaymentNotice />);
  expect(container.querySelector('[role="alert"]')).toBeNull();
  expect(realtime.removeChannel).toHaveBeenCalled();
});

it('requires confirmation of this purchase even when the account already has a subscription', async () => {
  vi.mocked(billingApi.sync)
    .mockResolvedValueOnce({ ...account, has_subscription: true, subscription_status: 'active' })
    .mockResolvedValueOnce({ ...account, purchase_confirmed: true, checkout_credits: 600, checkout_total: 999, checkout_currency: 'usd' });
  await render(<BillingPage />, '/billing?checkout=success&session_id=cs_test');
  expect(document.querySelector('.payment-receipt')).toBeNull();
  await click('Check again');
  expect(document.querySelector('.payment-wordmark')?.textContent).toBe('BRICKBUILDER AI');
  expect(document.querySelector('#payment-status-title')?.textContent).toBe('Credits added!');
  expect(document.querySelector('.payment-receipt')?.textContent).toContain('600 credits');
  expect(document.querySelector('.payment-receipt')?.textContent).toContain('$9.99');
  await act(async () => document.querySelector<HTMLButtonElement>('.payment-done')!.click());
  expect(document.querySelector('.payment-status')).toBeNull();
  expect(posthog.capture).toHaveBeenCalledWith('credit_confirmation_done_clicked', { confirmed: true });
  expect(billingApi.sync).toHaveBeenCalledTimes(2);
});
