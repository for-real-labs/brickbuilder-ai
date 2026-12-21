import { orderPricing } from './fixtures/orderPricing';
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import OrderKit from '../src/pages/OrderKit';
import { CheckoutPayment } from '../src/components/checkout/CheckoutPayment';
import { getOrderPricing, getShippingContact } from '../src/utils/orderCheckout';
import { CreateCheckoutSessionApiService } from '../src/services/createCheckoutSessionApi';
import { GetPriceApiService } from '../src/services/getPriceApi';
import { GetUserGenerationsApiService } from '../src/services/getUserGenerationsApi';
import { GetGenerationApiService } from '../src/services/getGenerationApi';
import posthog from 'posthog-js';
import shippingCountries from '../src/data/shippingCountries.json';

const mocks = vi.hoisted(() => ({ account: null as string | null, accountOwner: vi.fn(), applyPromotionCode: vi.fn(), removePromotionCode: vi.fn(), confirm: vi.fn(), getSession: vi.fn(), mount: vi.fn(), destroy: vi.fn(), loadActions: vi.fn(), loadStripe: vi.fn(), initCheckoutElementsSdk: vi.fn(), walletUpdate: vi.fn(), walletDestroy: vi.fn(), walletCreate: vi.fn(), walletMount: vi.fn(), walletEvents: {} as Record<string, (event?: unknown) => void>, paymentEvents: {} as Record<string, (event?: unknown) => void> }));
vi.mock('@stripe/stripe-js/pure', () => ({ loadStripe: mocks.loadStripe }));
vi.mock('../src/components/ThreeLDRViewer', () => ({ ThreeLDRViewer: ({ showModelControls }: { showModelControls?: boolean }) => <div data-testid="model-preview" data-controls={String(showModelControls)}>Model preview</div> }));
vi.mock('../src/services/ldrToMpdApi', () => ({ LdrToMpdApiService: { convertLdrToMpd: async () => ({ mpd_content: '0 Frog' }) } }));
vi.mock('../src/components/SEO', () => ({ SEO: () => null }));
vi.mock('../src/components/SiteFooter', () => ({ SiteFooter: () => null }));
vi.mock('../src/services/getGenerationApi', () => ({ GetGenerationApiService: { getGeneration: async () => ({ name: 'Frog', status: 'completed', ldr_content: '0 Frog' }) } }));
vi.mock('../src/contexts/PetContext', () => ({ usePet: () => ({ pet: { id: 'clik' } }) }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => mocks.account ? { user: { id: mocks.account }, session: { access_token: 'auth-token' } } : { user: null, session: null } }));
vi.mock('../src/lib/supabase', () => ({ supabase: { from: () => ({ select: () => ({ eq: () => ({ maybeSingle: mocks.accountOwner }) }) }), auth: { getSession: async () => ({ data: { session: { access_token: 'auth-token' } } }) } } }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
const quote = { total_price: 50, order_pricing: orderPricing(5000), total_weight: 0.1, total_parts: 240 };
const details = { email: 'test@example.com', firstName: 'Test', lastName: 'Builder', line1: '123 Test Street', line2: '', city: 'Chicago', region: 'IL', postalCode: '60601' };
let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
beforeEach(() => {
  mocks.account = null;
  mocks.accountOwner.mockResolvedValue({ data: { user_id: 'account' } });
  vi.spyOn(GetPriceApiService, 'getPrice').mockResolvedValue(quote as never);
  vi.stubEnv('VITE_STRIPE_PUBLISHABLE_KEY', 'pk_test_example');
  mocks.applyPromotionCode.mockReset(); mocks.removePromotionCode.mockReset();
  mocks.confirm.mockReset(); mocks.destroy.mockReset(); mocks.mount.mockReset();
  mocks.getSession.mockReset().mockReturnValue({ email: null });
  mocks.paymentEvents = {}; mocks.walletEvents = {}; mocks.walletUpdate.mockReset(); mocks.walletDestroy.mockReset();
  mocks.mount.mockImplementation(() => mocks.paymentEvents.ready?.());
  mocks.loadActions.mockResolvedValue({ type: 'success', actions: { confirm: mocks.confirm, getSession: mocks.getSession, applyPromotionCode: mocks.applyPromotionCode, removePromotionCode: mocks.removePromotionCode } });
  mocks.initCheckoutElementsSdk.mockReset();
  mocks.walletCreate.mockReset(); mocks.walletMount.mockReset();
  mocks.walletMount.mockImplementation(() => mocks.walletEvents.ready?.({ availablePaymentMethods: { applePay: true, googlePay: true } }));
  mocks.walletCreate.mockImplementation((options) => {
    if (!['buy', 'subscribe'].includes(options.buttonType.applePay)) throw new Error('Unsupported Apple Pay button type');
    if (options.layout?.overflow === 'never' && options.layout?.maxRows > 0) throw new Error('Stripe does not allow maxRows with overflow never');
    return {
      on: (event: string, callback: (event?: unknown) => void) => { mocks.walletEvents[event] = callback; },
      mount: mocks.walletMount, update: mocks.walletUpdate, destroy: mocks.walletDestroy,
    };
  });
  mocks.initCheckoutElementsSdk.mockImplementation(() => ({ loadActions: mocks.loadActions, createPaymentElement: () => ({
    on: (event: string, callback: (event?: unknown) => void) => { mocks.paymentEvents[event] = callback; }, mount: mocks.mount, destroy: mocks.destroy,
  }), createExpressCheckoutElement: mocks.walletCreate }));
  mocks.loadStripe.mockResolvedValue({ initCheckoutElementsSdk: mocks.initCheckoutElementsSdk });
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
});
afterEach(() => { act(() => root.unmount()); container.remove(); vi.unstubAllGlobals(); vi.unstubAllEnvs(); });
const click = async (text: string) => {
  const button = Array.from(container.querySelectorAll('button')).find(button => button.textContent?.includes(text))!;
  await act(async () => button.click());
};
const renderOrder = async (state: object = { generation_id: 'g', priceData: quote }) => act(async () => root.render(<MemoryRouter initialEntries={[{ pathname: '/order', state }]}><OrderKit /></MemoryRouter>));

it('opens the fulfillment postcard model from its link instead of an unrelated cached checkout', async () => {
  localStorage.setItem('orderState', JSON.stringify({ generation_id: 'old-model', name: 'Old model' }));
  const read = vi.spyOn(GetGenerationApiService, 'getGeneration');
  await act(async () => root.render(<MemoryRouter initialEntries={['/order?id=purchased-model']}><OrderKit /></MemoryRouter>));
  expect(read).toHaveBeenCalledWith('purchased-model', expect.any(AbortSignal));
  expect(container.textContent).not.toContain('Old model');
});
const fill = (name: string, value: string) => {
  const input = container.querySelector(`input[name="${name}"]`);
  if (!input && name === 'line2' && !value) return;
  if (!input) throw new Error(`Missing field ${name}`);
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, value);
  input.dispatchEvent(new Event('input', { bubbles: true }));
};
const selectCountry = (value: string) => act(async () => {
  const country = container.querySelector<HTMLSelectElement>('select[name="country"]')!;
  country.value = value;
  country.dispatchEvent(new Event('change', { bubbles: true }));
});
const submitContact = async () => {
  if (!container.querySelector<HTMLSelectElement>('select[name="country"]')!.value) {
    await selectCountry('US');
  }
  await act(async () => container.querySelector('#checkout-step-1 form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
};

it('handles absent, invalid, and valid pricing without displaying a fake total', () => {
  expect(getOrderPricing(null)).toBeNull();
  expect(getOrderPricing({ total_price: NaN, total_weight: 0 })).toBeNull();
  expect(getOrderPricing({ total_price: 20, order_pricing: orderPricing(2000), total_weight: -1 })).toBeNull();
  expect(getOrderPricing(quote)).toMatchObject({ partSubtotalCents: 4420, shippingCents: 580, totalCents: 5000 });
});

it('rejects cached catalog-only quotes and inconsistent server totals', () => {
  expect(getOrderPricing({ total_price: 50, total_weight: .1 })).toBeNull();
  expect(getOrderPricing({ ...quote, order_pricing: { ...orderPricing(), total_cents: 1 } })).toBeNull();
});

it('uses a text-only brand link in the checkout header', async () => {
  await renderOrder();
  expect(container.querySelector('.checkout-pricing-note')).toBeNull();
  expect(container.textContent).not.toContain('Shipping estimated for');
  expect(container.querySelector('[aria-label="About LEGO® compatible bricks"]')).not.toBeNull();
  const brand = container.querySelector('a[aria-label="BrickBuilder AI home"]')!;
  expect(brand.textContent).toBe('BRICKBUILDER AI');
  expect(brand.querySelector('span:last-child')?.textContent).toContain('AI');
  expect(brand.querySelector('svg, img')).toBeNull();
  expect(brand.getAttribute('href')).toBe('/?id=g&exact=1');
});

it.each(['navigation', 'saved order', 'last generation'])(
  'returns from checkout to the landing viewer using the %s model', async source => {
    localStorage.clear();
    localStorage.setItem('lastGenerationId', 'last');
    if (source === 'saved order') localStorage.setItem('orderState', JSON.stringify({ generation_id: 'saved', priceData: quote }));
    const state = source === 'navigation' ? { generation_id: 'ordered & model', priceData: quote } : null;
    function Location() { const location = useLocation(); return <output>{location.pathname}{location.search}</output>; }
    await act(async () => root.render(<MemoryRouter initialEntries={[{ pathname: '/order', state }]}>
      <Routes><Route path="/order" element={<OrderKit />} /><Route path="/" element={<Location />} /></Routes>
    </MemoryRouter>));
    await click('Back to model');
    const id = source === 'navigation' ? 'ordered%20%26%20model' : source === 'saved order' ? 'saved' : 'last';
    expect(container.querySelector('output')?.textContent).toBe(`/?id=${id}&exact=1`);
    localStorage.clear();
  },
);

it('shows full-price line items and total without launch savings', async () => {
  await renderOrder();
  const rows = container.querySelectorAll('.checkout-price-list > div');
  expect(rows[0].querySelector('dd')?.textContent).toBe('$44.20');
  expect(rows[1].querySelector('dd')?.textContent).toBe('$5.80');
  expect(rows).toHaveLength(3);
  expect(container.textContent).not.toContain('BrickBuilder Launch Discount');
  expect(rows[0].querySelector('s')).toBeNull();
  expect(rows[1].querySelector('s')).toBeNull();
  expect(container.querySelector('.checkout-price-list')?.querySelectorAll('s')).toHaveLength(0);
  expect(container.querySelector('.checkout-total s')).toBeNull();
  expect(container.querySelector('.checkout-total')?.textContent).toContain('USD$50.00');
  expect(container.querySelector('.checkout-savings')).toBeNull();
});

it('keeps support and legal links in the compact checkout footer', async () => {
  await renderOrder();
  const footer = container.querySelector('footer')!;
  expect(footer.querySelector('a[href="mailto:support@brickbuilder.ai"]')).not.toBeNull();
  expect(footer.querySelector('a[href="/privacy"]')).not.toBeNull();
  expect(footer.querySelector('a[href="/terms"]')).not.toBeNull();
});

it('starts with contact details, keeps the preview visible, and has no shipping step or provider branding', async () => {
  await renderOrder();
  expect(container.querySelector('#checkout-step-1')!.hasAttribute('hidden')).toBe(false);
  expect(container.querySelector('section[aria-label="Shipping"]')).toBeNull();
  expect(container.querySelector('nav')?.textContent).toContain('Contact & delivery');
  expect(container.querySelector('nav')?.textContent).not.toContain('Shipping');
  expect(container.textContent).not.toContain('Stripe');
  expect(container.textContent).not.toMatch(/regular kit/i);
  expect(container.querySelector('.checkout-summary-model')?.textContent).toContain('240 pieces');
  expect(container.querySelector('.checkout-summary-benefits p[aria-live="polite"]')?.textContent).toBe('Estimated 8-12 days');
  expect(container.querySelector('.checkout-summary-benefits svg[aria-hidden="true"]')).not.toBeNull();
  const preview = container.querySelector('[data-testid="model-preview"]')!;
  expect(preview.getAttribute('data-controls')).toBe('false');
  expect(preview.closest('#checkout-price-breakdown')).toBeNull();
  expect(container.querySelector('.checkout-summary')!.compareDocumentPosition(container.querySelector('.checkout-flow')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  await act(async () => container.querySelector<HTMLButtonElement>('.checkout-summary-toggle')!.click());
  expect(container.querySelector('.checkout-summary-toggle')!.getAttribute('aria-expanded')).toBe('true');
  expect(container.querySelector('[data-testid="model-preview"]')).toBe(preview);
});

it('requires a state or province only for destinations that require it', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession')
    .mockResolvedValue({ session_id: 'cs', client_secret: 'secret' });
  await renderOrder();
  const country = container.querySelector<HTMLSelectElement>('select[name="country"]')!;
  const region = container.querySelector<HTMLInputElement>('input[name="region"]')!;
  expect(country.value).toBe('');
  expect(country.validity.valueMissing).toBe(true);
  for (const code of ['US', 'CA', 'AU', 'JP']) {
    await selectCountry(code);
    expect(region.required, code).toBe(true);
    expect(region.validity.valueMissing).toBe(true);
    expect(region.closest('label')?.textContent).toBe('State/Province');
  }
  act(() => Object.entries({ ...details, region: '   ' }).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create).not.toHaveBeenCalled();
  expect(container.querySelector('.checkout-error')?.textContent).toBe('Enter your state or province.');
  expect(document.activeElement).toBe(region);

  await selectCountry('GB');
  expect(region.required).toBe(false);
  expect(region.closest('label')?.textContent).toBe('State/Province (optional)');
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({
    shippingAddress: getShippingContact({ ...details, region: '' }, 'GB'),
  }), 'auth-token');
});

it('labels default and destination-specific shipping ranges as estimates', async () => {
  await renderOrder();
  const summary = container.querySelector('.checkout-summary-benefits p')!;

  expect(summary.textContent).toBe('Estimated 8-12 days');
  await selectCountry('US');
  expect(summary.textContent).toBe('Estimated 8-15 days');
  await selectCountry('HU');
  expect(summary.textContent).toBe('Estimated 8-12 days');
  await selectCountry('CN');
  expect(summary.textContent).toBe('Estimated 2-5 days');
  await selectCountry('AR');
  expect(summary.textContent).toBe('Estimated 17-25 days');
  await selectCountry('AQ');
  expect(summary.textContent).toBe('Delivery estimate unavailable for this destination');
});

it('retains country and optional apartment details when editing after payment', async () => {
  vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs_test', client_secret: 'secret' });
  await renderOrder();
  act(() => Object.entries({ ...details, line2: 'Suite 2' }).forEach(([name, value]) => fill(name, value)));
  const country = container.querySelector('select[name="country"]')!;
  await act(async () => { country.value = 'CA'; country.dispatchEvent(new Event('change', { bubbles: true })); });
  expect(container.textContent).toContain('State/Province');
  await submitContact();
  await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Back to contact and delivery"]')!.click());
  expect(container.querySelector('select[name="country"]')!.value).toBe('CA');
  expect(container.querySelector<HTMLInputElement>('[name="line2"]')!.value).toBe('Suite 2');
  expect(posthog.capture).toHaveBeenCalledWith('order_shipping_country_changed', expect.objectContaining({ generation_id: 'g', country: 'CA' }));
});

it('shows a useful empty checkout when no model is selected', async () => {
  await renderOrder({});
  expect(container.textContent).toContain('Your kit starts with a model');
  expect(container.querySelector('a.checkout-primary')?.getAttribute('href')).toBe('/');
});

it('recovers a quote when a model is restored without pricing', async () => {
  const fetchPrice = vi.spyOn(GetPriceApiService, 'getPrice').mockResolvedValue(quote as never);
  await renderOrder({ generation_id: 'g' });
  expect(fetchPrice).toHaveBeenCalledWith('g', 'auth-token', 'US', 1);
  expect(container.textContent).toContain('$50.00');
});

it('blocks progression on missing pricing and allows a failed quote to be retried', async () => {
  const fetchPrice = vi.spyOn(GetPriceApiService, 'getPrice').mockRejectedValueOnce(new Error('Unavailable')).mockResolvedValue(quote as never);
  await renderOrder({ generation_id: 'g' });
  expect(container.querySelector<HTMLButtonElement>('button.checkout-primary[type="submit"]')!.disabled).toBe(true);
  await click('Try again');
  expect(fetchPrice).toHaveBeenCalledTimes(2);
  expect(container.querySelector<HTMLButtonElement>('button.checkout-primary[type="submit"]')!.disabled).toBe(false);
});

it('progresses contact → payment, sends auth, retains details when editing, and never caches contact or secrets', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs_test', client_secret: 'secret' });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(mocks.initCheckoutElementsSdk).toHaveBeenCalledWith(expect.objectContaining({ elementsOptions: expect.objectContaining({ appearance: expect.objectContaining({ variables: expect.objectContaining({ colorPrimary: '#f44336' }) }) }) }));
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ name: 'Frog', generationId: 'g', uiMode: 'elements', priceCents: 5000, customerEmail: details.email }), 'auth-token');
  expect(container.querySelector('.checkout-payment-element')).not.toBeNull();
  expect(mocks.mount).toHaveBeenCalled();
  expect(container.textContent).not.toContain('Continue to secure payment');
  expect(container.querySelector('#checkout-step-2')!.hasAttribute('hidden')).toBe(false);
  const storage = localStorage.getItem('orderState')!;
  expect(storage).not.toContain(details.email); expect(storage).not.toContain(details.line1); expect(storage).not.toContain('secret');
  const terms = container.querySelector<HTMLInputElement>('.checkout-consent input')!;
  act(() => terms.click());
  await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Back to contact and delivery"]')!.click());
  expect(container.querySelector<HTMLInputElement>('[name="email"]')!.value).toBe(details.email);
  expect(mocks.destroy).not.toHaveBeenCalled();
  await submitContact();
  expect(create).toHaveBeenCalledTimes(1);
  expect(mocks.mount).toHaveBeenCalledTimes(1);
  expect(container.querySelector('.checkout-consent input')).toBe(terms);
  expect(terms.checked).toBe(true);
  expect(posthog.capture).toHaveBeenCalledWith('order_step_changed', expect.objectContaining({ step: 'Contact & delivery', direction: 'back' }));
});

it('retains contact data when session creation fails and supports retry', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockRejectedValueOnce(new Error('Unavailable')).mockResolvedValue({ session_id: 'retry', client_secret: 'secret' });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact(); expect(container.querySelector('[role="alert"]')?.textContent).toContain('please try again');
  expect(container.querySelector<HTMLInputElement>('[name="email"]')!.value).toBe(details.email);
  await submitContact(); expect(create).toHaveBeenCalledTimes(2);
});

it('keeps terms and Stripe readiness as payment gates, sends shipping securely, and displays declines', async () => {
  mocks.confirm.mockResolvedValue({ type: 'error', error: { message: 'Your card was declined.', code: 'paymentFailed' } });
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  expect(container.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input[type="checkbox"]')!.click());
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(mocks.confirm).toHaveBeenCalledWith({ email: details.email, shippingAddress: getShippingContact(details, 'US'), redirect: 'if_required' });
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('Your card was declined');
  expect(container.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(false);
});

it('provides recovery when Stripe fails to initialize', async () => {
  mocks.loadStripe.mockRejectedValueOnce(new Error('Offline'));
  const retry = vi.fn();
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="CA" totalCents={2500} onBack={vi.fn()} onRetry={retry} />));
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('Payment could not load');
  await click('Try again'); expect(retry).toHaveBeenCalledOnce();
});

it('keeps contact details and fails on the page when payment configuration is missing', async () => {
  vi.spyOn(GetPriceApiService, 'getPrice').mockResolvedValue(quote as never);
  vi.stubEnv('VITE_STRIPE_PUBLISHABLE_KEY', '');
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs', checkout_url: null, client_secret: 'test-secret' });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create).toHaveBeenCalledOnce();
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('We couldn’t start payment');
  expect(container.querySelector<HTMLInputElement>('[name="email"]')?.value).toBe(details.email);
  expect(container.textContent).not.toContain('Continue to secure payment');
  expect(container.querySelector('.checkout-payment-element')).toBeNull();
});

it('uses the Stripe account key returned by the server', async () => {
  vi.spyOn(GetPriceApiService, 'getPrice').mockResolvedValue(quote as never);
  vi.stubEnv('VITE_STRIPE_PUBLISHABLE_KEY', 'pk_test_legacy');
  vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'cs_atlas', checkout_url: null, client_secret: 'atlas-secret', publishable_key: 'pk_live_atlas',
  });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(mocks.loadStripe).toHaveBeenCalledWith('pk_live_atlas', { developerTools: { assistant: { enabled: false } } });
});

it('rejects a hosted session instead of switching to a separate checkout', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs', checkout_url: 'https://checkout.stripe.com/c/pay/cs' });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ uiMode: 'elements' }), 'auth-token');
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('We couldn’t start payment');
  expect(container.querySelector('#checkout-step-2')?.hasAttribute('hidden')).toBe(true);
  expect(mocks.initCheckoutElementsSdk).not.toHaveBeenCalled();
});

it('locks completed steps during confirmation and releases them after a recoverable error', async () => {
  vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs_test', client_secret: 'secret' });
  let finish!: (value: unknown) => void;
  mocks.confirm.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input[type="checkbox"]')!.click());
  act(() => container.querySelector('#checkout-step-2 form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  const contactEdit = container.querySelector<HTMLButtonElement>('.checkout-step-bar.is-complete')!;
  expect(contactEdit.disabled).toBe(true);
  expect(document.querySelector('.payment-status')?.textContent).toContain('Processing your payment');
  await act(async () => finish({ type: 'error', error: { message: 'Please try another card.', code: 'paymentFailed' } }));
  expect(contactEdit.disabled).toBe(false);
  expect(document.querySelector('.payment-status')).toBeNull();
});

it('bounds a stalled payment load and provides a retry', async () => {
  vi.useFakeTimers(); mocks.loadStripe.mockReturnValue(new Promise(() => {}));
  try {
    await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
    expect(container.querySelector('[role="status"]')?.textContent).toContain('Loading secure payment');
    await act(async () => vi.advanceTimersByTime(20000));
    expect(container.querySelector('[role="alert"]')?.textContent).toContain('Payment could not load');
    expect(container.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(true);
  } finally { vi.useRealTimers(); }
});

it('restores the selected model and price when returning from hosted checkout', async () => {
  localStorage.setItem('orderState', JSON.stringify({ generation_id: 'g', priceData: quote }));
  await act(async () => root.render(<MemoryRouter initialEntries={['/order']}><OrderKit /></MemoryRouter>));
  expect(container.textContent).toContain('$50.00');
  expect(container.querySelector<HTMLButtonElement>('button.checkout-primary[type="submit"]')!.disabled).toBe(false);
});

it('updates the displayed total from the authoritative checkout quote', async () => {
  vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs_test', client_secret: 'secret', price_data: { ...quote, total_price: 60, order_pricing: orderPricing(6000) } });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(container.querySelector('#checkout-step-2 button[type="submit"]')?.textContent).toBe('Pay $60.00');
  expect(container.querySelector('.checkout-total')?.textContent).toContain('$60.00');
});


it('offers working wallet choices with a valid Stripe layout and omits unconfigured PayPal', async () => {
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  const options = Array.from(container.querySelectorAll<HTMLButtonElement>('[role="radio"]'));
  ['Card payment', 'Apple Pay', 'Google Pay'].forEach((name, index) => expect(options[index].textContent).toContain(name));
  expect(container.querySelector('.checkout-wallet-payment')!.hasAttribute('hidden')).toBe(false);
  expect(container.querySelector('.checkout-wallet-payment > div')!.hasAttribute('hidden')).toBe(false);
  expect(options[1].disabled).toBe(false); expect(options[2].disabled).toBe(false);
  expect(mocks.walletCreate).toHaveBeenCalledWith(expect.objectContaining({ buttonType: { applePay: 'buy', googlePay: 'pay' } }));
  expect(container.textContent).not.toContain('PayPal');
  expect(container.querySelector('[aria-label="Back to contact and delivery"]')).not.toBeNull();
  await click('Apple Pay');
  expect(options[1].getAttribute('aria-checked')).toBe('true');
  expect(mocks.walletCreate).toHaveBeenCalledWith(expect.objectContaining({ paymentMethods: expect.objectContaining({ applePay: 'always', googlePay: 'never' }) }));
  expect(container.querySelector<HTMLButtonElement>('button[type="submit"]')!.hidden).toBe(true);
  expect(container.querySelector('.checkout-payment-element')!.hasAttribute('hidden')).toBe(true);
});

it('keeps unavailable wallets disabled without blocking card payment', async () => {
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  act(() => mocks.walletEvents.loaderror?.());
  const options = Array.from(container.querySelectorAll<HTMLButtonElement>('[role="radio"]'));
  expect(options[1].disabled).toBe(true); expect(options[2].disabled).toBe(true);
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input[type="checkbox"]')!.click());
  expect(container.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(false);
  expect(container.textContent).toContain('Wallet payment could not load.');
});

it('updates delayed wallet availability and preserves the other wallet when switching methods', async () => {
  mocks.walletMount.mockImplementation(() => {});
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  expect(container.textContent).toContain('Checking wallet availability…');
  act(() => mocks.walletEvents.ready?.({}));
  act(() => mocks.walletEvents.availablepaymentmethodschange?.({ paymentMethods: { applePay: { available: true }, googlePay: { available: true } } }));
  const options = Array.from(container.querySelectorAll<HTMLButtonElement>('[role="radio"]'));
  expect(options[1].disabled).toBe(false); expect(options[2].disabled).toBe(false);
  // A late legacy ready event must not overwrite the current eligibility result.
  act(() => mocks.walletEvents.ready?.({}));
  expect(options[1].disabled).toBe(false);
  const oldAvailability = mocks.walletEvents.availablepaymentmethodschange;
  await click('Apple Pay');
  expect(mocks.walletDestroy).toHaveBeenCalledOnce();
  act(() => oldAvailability?.({ paymentMethods: undefined }));
  expect(options[1].disabled).toBe(false); expect(options[2].disabled).toBe(false);
  act(() => mocks.walletEvents.availablepaymentmethodschange?.({ paymentMethods: { applePay: { available: true }, googlePay: { available: false } } }));
  expect(options[2].disabled).toBe(false);
  await click('Google Pay');
  act(() => mocks.walletEvents.availablepaymentmethodschange?.({ paymentMethods: undefined }));
  expect(options[1].disabled).toBe(false); expect(options[2].disabled).toBe(false);
  act(() => mocks.walletEvents.availablepaymentmethodschange?.({ paymentMethods: { applePay: { available: false }, googlePay: { available: true } } }));
  expect(options[1].disabled).toBe(false);
  await click('Card payment');
  expect(mocks.walletCreate).toHaveBeenLastCalledWith(expect.objectContaining({ paymentMethods: expect.objectContaining({ applePay: 'always', googlePay: 'always' }) }));
  act(() => mocks.walletEvents.availablepaymentmethodschange?.({ paymentMethods: undefined }));
  expect(options[1].disabled).toBe(true); expect(options[2].disabled).toBe(true);
});

it('keeps card checkout usable when wallet initialization throws', async () => {
  mocks.walletCreate.mockImplementation(() => { throw new Error('Wallet initialization failed'); });
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  expect(container.textContent).toContain('Wallet payment could not load.');
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input[type="checkbox"]')!.click());
  expect(container.querySelector<HTMLButtonElement>('button[type="submit"]')!.disabled).toBe(false);
  expect(posthog.capture).toHaveBeenCalledWith('order_checkout_error', expect.objectContaining({ stage: 'wallet_load' }));
});

it.each([
  { method: 'Google Pay', expressPaymentType: 'google_pay', redirect: 'if_required' },
  { method: 'Apple Pay', expressPaymentType: 'apple_pay', redirect: 'always' },
])('confirms $method with the same checkout session, shipping and terms gate', async ({ method, expressPaymentType, redirect }) => {
  mocks.confirm.mockResolvedValue({ type: 'error', error: { message: 'Please retry.', code: 'paymentFailed' } });
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="CA" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  await click(method);
  const walletMount = container.querySelector<HTMLElement>('.checkout-wallet-payment > div')!;
  expect(walletMount.inert).toBe(true);
  expect(walletMount.classList.contains('is-inactive')).toBe(false);
  expect(walletMount.classList.contains('checkout-wallet-disabled')).toBe(true);
  const resolve = vi.fn();
  act(() => mocks.walletEvents.click?.({ resolve }));
  expect(resolve).not.toHaveBeenCalled();
  const walletEvent = { expressPaymentType };
  await act(async () => mocks.walletEvents.confirm?.(walletEvent));
  expect(mocks.confirm).not.toHaveBeenCalled();
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input[type="checkbox"]')!.click());
  expect(walletMount.inert).toBe(false);
  expect(walletMount.classList.contains('checkout-wallet-disabled')).toBe(false);
  act(() => mocks.walletEvents.click?.({ resolve })); expect(resolve).toHaveBeenCalledOnce();
  await act(async () => mocks.walletEvents.confirm?.(walletEvent));
  expect(mocks.confirm).toHaveBeenCalledWith({ email: details.email, shippingAddress: getShippingContact(details, 'CA'), redirect, expressCheckoutConfirmEvent: walletEvent });
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('Please retry.');
  expect(walletMount.inert).toBe(false);
});

it.each(['paid', 'unpaid'])('leaves Apple Pay navigation to Stripe while checkout stays locked (%s)', async paymentStatus => {
  const onBusyChange = vi.fn();
  let finish!: (result: unknown) => void;
  mocks.confirm.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  mocks.walletMount.mockImplementation((target: HTMLElement) => {
    target.replaceChildren(document.createElement('iframe'));
    mocks.walletEvents.ready?.({ availablePaymentMethods: { applePay: true } });
  });
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs_apple', client_secret: 'secret' }} publishableKey="pk_test_example"
    details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} onBusyChange={onBusyChange} />));
  await click('Apple Pay');
  await act(async () => container.querySelector<HTMLInputElement>('input[type="checkbox"]')!.click());
  const walletFrame = container.querySelector('iframe');
  const walletEvent = { expressPaymentType: 'apple_pay' };
  container.id = 'root';
  const assign = vi.fn();
  vi.stubGlobal('location', { ...window.location, assign });
  const locationBeforePayment = window.location.href;
  await act(async () => mocks.walletEvents.confirm(walletEvent));
  expect(mocks.confirm).toHaveBeenCalledWith(expect.objectContaining({ redirect: 'always', expressCheckoutConfirmEvent: walletEvent }));
  expect(container.textContent).toContain('Processing…');

  await act(async () => finish({ type: 'success', session: { status: { type: 'complete', paymentStatus } } }));

  expect(container.querySelector('[role="status"]')?.textContent).toContain('Processing…');
  expect(container.querySelector('iframe')).toBe(walletFrame);
  expect(walletFrame?.isConnected).toBe(true);
  expect(window.location.href).toBe(locationBeforePayment);
  expect(assign).not.toHaveBeenCalled();
  expect(document.querySelector('.payment-status')?.getAttribute('role')).toBe('status');
  expect(container.inert).toBeFalsy();
  expect(document.querySelector('.payment-receipt')).toBeNull();
  expect(container.querySelector('a.checkout-primary')).toBeNull();
  expect(onBusyChange.mock.calls).toEqual([[true]]);
  await act(async () => mocks.walletEvents.confirm(walletEvent));
  expect(mocks.confirm).toHaveBeenCalledOnce();
});


it('matches Brickwith address order and optional fields without collecting a phone number', async () => {
  await renderOrder();
  const form = container.querySelector('#checkout-step-1 form')!;
  expect(Array.from(form.querySelectorAll('input, select')).map(input => input.getAttribute('name'))).toEqual([
    'email', 'firstName', 'lastName', 'country', 'line1', 'line2', 'region', 'city', 'postalCode', 'shipInstructionsPostcard',
  ]);
  expect(container.querySelector<HTMLInputElement>('[name="line2"]')!.required).toBe(false);
  expect(container.querySelector<HTMLInputElement>('[name="region"]')!.required).toBe(false);
  expect(container.querySelector('input[type="tel"], input[name="phone"]')).toBeNull();
  expect(form.textContent).not.toMatch(/phone/i);
});

it('joins and trims recipient names and sends international addresses without a phone property', () => {
  expect(getShippingContact({ ...details, firstName: '  Test ', lastName: ' Builder  ', region: '', line2: ' Suite 2 ' }, 'GB')).toEqual({
    name: 'Test Builder', address: { line1: '123 Test Street', line2: 'Suite 2', city: 'Chicago', state: '', postal_code: '60601', country: 'GB' },
  });
});


it('tracks address field interactions without contact values', async () => {
  await renderOrder();
  act(() => fill('firstName', 'Private Name'));
  await act(async () => container.querySelector('[name="firstName"]')!.dispatchEvent(new FocusEvent('focusout', { bubbles: true })));
  expect(posthog.capture).toHaveBeenCalledWith('order_delivery_field_completed', { generation_id: 'g', field: 'firstName', filled: true });
  expect(JSON.stringify(vi.mocked(posthog.capture).mock.calls)).not.toContain('Private Name');
});


it('refreshes a stale postcard quote and waits for review without losing delivery details', async () => {
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValue({ ...quote, postcard_cents: 399 } as never);
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession')
    .mockRejectedValueOnce(Object.assign(new Error('Quote changed'), { status: 409 }))
    .mockResolvedValueOnce({ session_id: 'updated', client_secret: 'secret' });
  await renderOrder();
  const postcard = container.querySelector<HTMLInputElement>('[name="shipInstructionsPostcard"]')!;
  act(() => { postcard.click(); Object.entries(details).forEach(([name, value]) => fill(name, value)); });
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValue({ ...quote, postcard_cents: 499 } as never);
  await submitContact();
  expect(create).toHaveBeenCalledTimes(1);
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ priceCents: 5399, postcardPriceCents: 399 }), 'auth-token');
  expect(postcard.checked).toBe(true);
  expect(postcard.labels?.[0].textContent).toContain('+ $4.99');
  expect(container.querySelector('.checkout-error')?.textContent).toContain('$54.99');
  expect(container.querySelector('.checkout-total dd')?.textContent).toBe('USD$54.99');
  expect(mocks.initCheckoutElementsSdk).not.toHaveBeenCalled();
  await submitContact();
  expect(create).toHaveBeenLastCalledWith(expect.objectContaining({
    customerEmail: details.email, priceCents: 5499, postcardPriceCents: 499,
  }), 'auth-token');
  expect(container.querySelector('#checkout-step-2 button[type="submit"]')?.textContent).toBe('Pay $54.99');
});


it('labels the postcard price and updates the summary and payment when the selection changes', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession')
    .mockResolvedValueOnce({ session_id: 'with-postcard', client_secret: 'secret' })
    .mockResolvedValueOnce({ session_id: 'without-postcard', client_secret: 'secret' });
  await renderOrder();
  const postcard = container.querySelector<HTMLInputElement>('[name="shipInstructionsPostcard"]')!;
  const summary = container.querySelector('[aria-label="Order summary"]')!;
  const summaryTotal = summary.querySelector('.checkout-total dd')!;
  expect(postcard.labels?.[0].textContent).toContain('+ $4.00');
  expect(postcard.checked).toBe(false);
  expect(summaryTotal.textContent).toBe('USD$50.00');
  act(() => { postcard.click(); Object.entries(details).forEach(([name, value]) => fill(name, value)); });
  expect(summary.textContent).toContain('Instructions postcard$4.00');
  expect(summaryTotal.textContent).toBe('USD$54.00');
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ shipInstructionsPostcard: true, priceCents: 5400, petId: 'clik' }), 'auth-token');
  expect(container.querySelector('#checkout-step-2 button[type="submit"]')?.textContent).toBe('Pay $54.00');
  await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Back to contact and delivery"]')!.click());
  expect(container.querySelector<HTMLInputElement>('[name="shipInstructionsPostcard"]')!.checked).toBe(true);
  act(() => container.querySelector<HTMLInputElement>('[name="shipInstructionsPostcard"]')!.click());
  expect(summary.textContent).not.toContain('Instructions postcard');
  expect(summaryTotal.textContent).toBe('USD$50.00');
  await submitContact();
  expect(create).toHaveBeenLastCalledWith(expect.objectContaining({ shipInstructionsPostcard: false, priceCents: 5000 }), 'auth-token');
  expect(container.querySelector('#checkout-step-2 button[type="submit"]')?.textContent).toBe('Pay $50.00');
});


it('uses the restored generation’s name and render in the postcard rather than an outdated navigation screenshot', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    generation_id: 'g', name: 'Garden Cottage', status: 'completed', preview_image_url: 'https://example.com/cottage.png', ldr_content: '0 Cottage',
  } as never);
  await renderOrder({ generation_id: 'g', priceData: quote, name: 'Outdated model', screenshots: { angle1: 'https://example.com/outdated.png' } });
  expect(container.querySelector('.checkout-postcard-wordmark')?.textContent).toBe('BRICKBUILDER AI');
  expect(container.querySelector('.checkout-postcard h3')?.textContent).toBe('Garden Cottage');
  expect(container.querySelector('.checkout-postcard img')?.getAttribute('src')).toBe('https://example.com/cottage.png');
});


it('requires a UAE delivery phone and includes it in the checkout request only for that destination', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'cs-uae', client_secret: 'secret', shipping_address_provided: true,
  });
  await renderOrder();
  expect(container.querySelector('[name="deliveryPhone"]')).toBeNull();
  await selectCountry('AE');
  const phone = container.querySelector<HTMLInputElement>('[name="deliveryPhone"]')!;
  expect(phone.required).toBe(true);
  expect(phone.type).toBe('tel');
  expect(phone.classList.contains('ph-no-capture')).toBe(true);
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create).not.toHaveBeenCalled();
  act(() => fill('deliveryPhone', '000000000'));
  await submitContact();
  expect(container.querySelector('[role="alert"]')?.textContent).toContain('Enter a UAE phone number');
  expect(create).not.toHaveBeenCalled();
  act(() => fill('deliveryPhone', '+971 (50) 123-4567'));
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ deliveryPhone: '+971501234567' }), 'auth-token');
  expect(localStorage.getItem('orderState')).not.toContain('1234567');
  expect(JSON.stringify(vi.mocked(posthog.capture).mock.calls)).not.toContain('1234567');
});

it('requires the recipient customs ID only for Argentina and links to the official lookup', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'cs-argentina', client_secret: 'secret', shipping_address_provided: true, argentina_tax_id_saved: true,
  });
  await renderOrder();
  const select = container.querySelector<HTMLSelectElement>('[name="country"]')!;
  const changeCountry = (country: string) => act(async () => {
    select.value = country;
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(container.querySelector('[name="argentinaTaxId"]')).toBeNull();
  await changeCountry('AR');
  const input = container.querySelector<HTMLInputElement>('[name="argentinaTaxId"]')!;
  expect(input.required).toBe(true);
  expect(input.classList.contains('ph-no-capture')).toBe(true);
  const info = container.querySelector<HTMLButtonElement>('[aria-controls="checkout-tax-id-help"]')!;
  await act(async () => info.click());
  expect(info.getAttribute('aria-expanded')).toBe('true');
  expect(container.querySelector('#checkout-tax-id-help a')?.getAttribute('href')).toBe('https://www.argentina.gob.ar/descarga-constancia-cuil');
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create).not.toHaveBeenCalled();
  act(() => fill('argentinaTaxId', '20-12345678-6'));
  expect(input.checkValidity()).toBe(true);
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({
    shippingAddress: getShippingContact(details, 'AR'), argentinaTaxId: '20123456786',
  }), 'auth-token');
  expect(localStorage.getItem('orderState')).not.toContain('12345678');
  expect(JSON.stringify(vi.mocked(posthog.capture).mock.calls)).not.toContain('12345678');
});

it('confirms a kit order without resubmitting the email already set on the Stripe session', async () => {
  mocks.getSession.mockReturnValue({ email: details.email });
  mocks.confirm.mockResolvedValue({ type: 'error', error: { message: 'Your card was declined.' } });
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'cs', client_secret: 'secret', shipping_address_provided: true,
  });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ customerEmail: details.email }), 'auth-token');

  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input')!.click());
  await act(async () => container.querySelector('#checkout-step-2 form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));

  expect(mocks.confirm).toHaveBeenCalledWith({ redirect: 'if_required' });
  expect(container.textContent).toContain('Your card was declined.');
});

it('offers every verified Brickwith country and sends the selected address to checkout', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs', client_secret: 'secret', shipping_address_provided: true });
  await renderOrder();
  const select = container.querySelector<HTMLSelectElement>('[name="country"]')!;
  expect(Array.from(select.options).slice(1).map(option => ({ code: option.value, name: option.textContent })))
    .toEqual(shippingCountries.map(({ code, name }) => ({ code, name })));
  await act(async () => { select.value = 'CX'; select.dispatchEvent(new Event('change', { bubbles: true })); });
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ shippingAddress: getShippingContact(details, 'CX') }), 'auth-token');
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input')!.click());
  await act(async () => container.querySelector('#checkout-step-2 form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(mocks.confirm).toHaveBeenCalledWith({ email: details.email, redirect: 'if_required' });
});

const renderPromoCheckout = async () => {
  const onTotalChange = vi.fn();
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} onTotalChange={onTotalChange} />));
  act(() => {
    const input = container.querySelector('#order-promo')!;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, ' LINKEDIN ');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  return onTotalChange;
};
it('applies and removes a Stripe-validated promo and updates the displayed total', async () => {
  mocks.applyPromotionCode.mockResolvedValue({ type: 'success', session: { total: { total: { minorUnitsAmount: 2000 } } } });
  mocks.removePromotionCode.mockResolvedValue({ type: 'success', session: { total: { total: { minorUnitsAmount: 2500 } } } });
  const onTotalChange = await renderPromoCheckout();
  await click('Apply');
  expect(mocks.applyPromotionCode).toHaveBeenCalledWith('LINKEDIN');
  expect(container.textContent).toContain('Pay $20.00');
  expect(onTotalChange).toHaveBeenLastCalledWith(2000);
  expect(posthog.capture).toHaveBeenCalledWith('order_promo_applied', expect.objectContaining({ total_cents: 2000 }));
  await click('Remove');
  expect(mocks.removePromotionCode).toHaveBeenCalledOnce();
  expect(container.textContent).toContain('Pay $25.00');
  expect(onTotalChange).toHaveBeenLastCalledWith(2500);
});
it.each(['invalid', 'network'])('preserves the total and allows retry after a %s promo error', async failure => {
  if (failure === 'network') mocks.applyPromotionCode.mockRejectedValue(new Error('offline'));
  else mocks.applyPromotionCode.mockResolvedValue({ type: 'error', error: { message: 'Invalid promotion code.' } });
  await renderPromoCheckout();
  await click('Apply');
  expect(container.querySelector('[role="alert"]')).not.toBeNull();
  expect(container.textContent).toContain('Pay $25.00');
  expect((container.querySelector('#order-promo') as HTMLInputElement).disabled).toBe(false);
});
it('blocks card and wallet confirmation while a promotion is changing', async () => {
  let finish: (value: unknown) => void = () => {};
  mocks.applyPromotionCode.mockReturnValue(new Promise(resolve => { finish = resolve; }));
  await renderPromoCheckout();
  act(() => (container.querySelector('input[type="checkbox"]') as HTMLInputElement).click());
  await click('Apply');
  await act(async () => {
    container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    await mocks.walletEvents.confirm?.({ expressPaymentType: 'google_pay' });
  });
  expect(mocks.confirm).not.toHaveBeenCalled();
  await act(async () => finish({ type: 'success', session: { total: { total: { minorUnitsAmount: 2000 } } } }));
});

it.each([10,20])('keeps the server-quoted %s percent savings when a promo is applied and removed', async percent => {
  const memberQuote = { ...quote, order_pricing: orderPricing(4600, 600, 1000, 'US', percent) };
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValue(memberQuote as never);
  vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'cs_member', client_secret: 'secret', price_data: memberQuote,
  });
  mocks.applyPromotionCode.mockResolvedValue({ type: 'success', session: { total: { total: { minorUnitsAmount: 3800 } } } });
  mocks.removePromotionCode.mockResolvedValue({ type: 'success', session: { total: { total: { minorUnitsAmount: 4600 } } } });
  await renderOrder();
  expect(container.querySelector('.checkout-total del')?.textContent).toBe('$56.00');
  expect(container.querySelector('.checkout-member-badge')).toBeNull();
  expect(container.querySelector('.checkout-member-discount dt')?.textContent).toBe(`${percent}% subscriber discount`);
  expect(container.querySelector('.checkout-member-discount dd')?.textContent).toBe('−$10.00');
  expect(container.querySelector('.checkout-member-discount')?.previousElementSibling?.textContent).toContain('LEGO® compatible bricks');
  expect(container.querySelector('#checkout-price-breakdown .checkout-member-badge')).toBeNull();
  expect(container.querySelector('.checkout-member-discount')?.textContent).toContain('−$10.00');
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  act(() => {
    const input = container.querySelector('#order-promo')!;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'LINKEDIN');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await click('Apply');
  expect(container.querySelector('.checkout-total')?.textContent).toContain('$38.00');
  expect(container.textContent).toContain('Promo discount−$8.00');
  expect(container.querySelector('.checkout-member-discount')?.textContent).toContain('−$10.00');
  await click('Remove');
  expect(container.querySelector('.checkout-total')?.textContent).toContain('$46.00');
  expect(container.querySelector('.checkout-total del')?.textContent).toBe('$56.00');
  expect(container.querySelector('.checkout-member-discount')?.textContent).toContain('−$10.00');
});

it('refreshes country shipping and ignores an older request that finishes later', async () => {
  let finishOlder: (value: unknown) => void = () => {};
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValueOnce(quote as never)
    .mockImplementationOnce(() => new Promise(resolve => { finishOlder = resolve; }) as never)
    .mockResolvedValueOnce({ ...quote, order_pricing: orderPricing(5500, 1080, 0, 'PL') } as never);
  await renderOrder();
  const country = container.querySelector('select[name="country"]') as HTMLSelectElement;
  await act(async () => { country.value = 'GB'; country.dispatchEvent(new Event('change', { bubbles: true })); });
  expect(container.querySelector<HTMLButtonElement>('#checkout-step-1 button[type="submit"]')?.disabled).toBe(true);
  await act(async () => { country.value = 'PL'; country.dispatchEvent(new Event('change', { bubbles: true })); });
  expect(GetPriceApiService.getPrice).toHaveBeenLastCalledWith('g', 'auth-token', 'PL', 1);
  await act(async () => finishOlder({ ...quote, order_pricing: orderPricing(4900, 480, 0, 'GB') }));
  expect(container.querySelector('.checkout-total')?.textContent).toContain('$55.00');
  expect(country.value).toBe('PL');
});

it.each([['builder', 299, '2.99'], ['creator', 1999, '19.99']] as const)('confirms %s using the session customer email, without shipping or a promo form', async (plan, cents, price) => {
  mocks.confirm.mockResolvedValue({ type: 'error', error: { message: 'Your card was declined.', code: 'paymentFailed' } });
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs_plan', client_secret: 'secret' }} publishableKey="pk_test_example"
    subscriptionPlan={plan} email="builder@example.test" totalCents={cents} onBack={vi.fn()} onRetry={vi.fn()} />));
  expect(container.textContent).toContain(`Subscribe · $${price} / month`);
  expect(container.textContent).not.toContain('Renews monthly until canceled');
  expect(container.querySelector('#order-promo')).toBeNull();
  expect(container.querySelector('.checkout-back')).toBeNull();
  expect(mocks.walletCreate).toHaveBeenCalledWith(expect.objectContaining({ buttonType: { applePay: 'subscribe', googlePay: 'subscribe' } }));
  await act(async () => container.querySelector<HTMLInputElement>('input[type="checkbox"]')!.click());
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(mocks.confirm).toHaveBeenCalledWith({ redirect: 'if_required' });
  const walletEvent = { paymentFailed: vi.fn() };
  await act(async () => mocks.walletEvents.confirm(walletEvent));
  expect(mocks.confirm).toHaveBeenLastCalledWith({ redirect: 'if_required', expressCheckoutConfirmEvent: walletEvent });
  expect(container.textContent).toContain('Your card was declined.');
  expect(posthog.capture).toHaveBeenCalledWith('plan_checkout_clicked', expect.objectContaining({ plan_key: plan, total_cents: cents }));
});

it('requotes quantities, retains delivery, and sends the selected number to payment', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({ session_id: 'cs', client_secret: 'secret' });
  await renderOrder();
  act(() => Object.entries({ ...details, firstName: 'Jake' }).forEach(([name, value]) => fill(name, value)));
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValue({ ...quote, total_parts: 720, order_pricing: orderPricing(14000) } as never);
  await act(async () => {
    const select = container.querySelector('[aria-label="Model quantity"]') as HTMLSelectElement;
    select.value = '3';
    select.dispatchEvent(new Event('change', { bubbles: true }));
  });
  expect(GetPriceApiService.getPrice).toHaveBeenLastCalledWith('g', 'auth-token', 'US', 3);
  expect(container.querySelector<HTMLInputElement>('[name="firstName"]')?.value).toBe('Jake');
  expect(container.querySelector('.checkout-summary-model')?.textContent).toContain('720 pieces');
  expect(container.querySelector('.checkout-total')?.textContent).toContain('$140.00');
  expect(JSON.parse(localStorage.getItem('orderState')!).quantity).toBe(3);
  expect(posthog.capture).toHaveBeenCalledWith('order_quantity_changed', { generation_id: 'g', quantity: 3 });
  await submitContact();
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ quantity: 3, priceCents: 14000 }), 'auth-token');
  expect(container.querySelector<HTMLSelectElement>('[aria-label="Model quantity"]')?.disabled).toBe(true);
});

it('restores the selected quantity when reloading a model link', async () => {
  localStorage.setItem('orderState', JSON.stringify({ generation_id: 'saved-model', quantity: 4 }));
  await act(async () => root.render(<MemoryRouter initialEntries={['/order?id=saved-model']}><OrderKit /></MemoryRouter>));
  expect(container.querySelector<HTMLSelectElement>('[aria-label="Model quantity"]')?.value).toBe('4');
  expect(GetPriceApiService.getPrice).toHaveBeenLastCalledWith('saved-model', 'auth-token', 'US', 4);
});

it.each([
  { sessionEmail: 'prefilled@example.test', confirmation: { redirect: 'if_required' } },
  { sessionEmail: null, confirmation: { email: 'buyer@example.test', redirect: 'if_required' } },
])('confirms one-time credits inline with session email $sessionEmail', async ({ sessionEmail, confirmation }) => {
  function ReturnLocation() {
    const location = useLocation();
    return <span>{location.pathname + location.search}</span>;
  }
  mocks.getSession.mockReturnValue({ email: sessionEmail });
  mocks.confirm.mockResolvedValue({ type: 'success' });
  await act(async () => root.render(<MemoryRouter><Routes>
    <Route path="/billing" element={<ReturnLocation />} />
    <Route path="/" element={<CheckoutPayment session={{ session_id: 'cs_credit', client_secret: 'secret' }} publishableKey="pk_test_example"
    creditPurchase email="buyer@example.test" totalCents={1000} onBack={vi.fn()} onRetry={vi.fn()} />} /></Routes></MemoryRouter>));
  expect(container.textContent).toContain('Pay $10.00');
  expect(container.querySelector('#order-promo')).toBeNull();
  expect(container.querySelector('.checkout-back')).toBeNull();
  expect(mocks.walletCreate).toHaveBeenCalledWith(expect.objectContaining({ buttonType: { applePay: 'buy', googlePay: 'pay' } }));
  await act(async () => container.querySelector<HTMLInputElement>('input[type="checkbox"]')!.click());
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(mocks.confirm).toHaveBeenCalledWith(confirmation);
  expect(container.textContent).toBe('/billing?checkout=success&session_id=cs_credit');
});


it('replaces the payment session only when delivery changes and explains the reset', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession')
    .mockResolvedValueOnce({ session_id: 'old', client_secret: 'old-secret' })
    .mockResolvedValueOnce({ session_id: 'new', client_secret: 'new-secret' });
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Back to contact and delivery"]')!.click());
  act(() => fill('line1', '456 New Street'));
  await submitContact();
  expect(create).toHaveBeenCalledTimes(2);
  expect(create.mock.lastCall![0].shippingAddress?.address.line1).toBe('456 New Street');
  expect(mocks.destroy).toHaveBeenCalledTimes(1);
  expect(container.textContent).toContain('Your order or delivery details changed');
});

it.each(['order', 'plan', 'credit'])('records sanitized %s confirmation exceptions with session context', async (kind) => {
  mocks.confirm.mockRejectedValueOnce(new Error('Network request failed for test@example.com cs_live_private_secret_123'));
  const customer = kind === 'plan' ? { subscriptionPlan: 'builder' as const, email: details.email }
    : kind === 'credit' ? { creditPurchase: true as const, email: details.email } : { details, country: 'US' };
  await act(async () => root.render(<CheckoutPayment {...customer} session={{ session_id: 'cs_session', client_secret: 'cs_live_private_secret_123' }} publishableKey="pk_test_example" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input')!.click());
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(posthog.capture).toHaveBeenCalledWith(`${kind}_checkout_error`, expect.objectContaining({
    stage: 'confirm', error_type: 'Error', error_message: 'Network request failed for [redacted] [redacted]',
    checkout_session_id: 'cs_session', payment_complete: false,
  }));
});

it('records Stripe validation errors even when Stripe provides no code', async () => {
  mocks.confirm.mockResolvedValue({ type: 'error', error: { type: 'validation_error', message: 'Your card number is incomplete.' } });
  await act(async () => root.render(<CheckoutPayment session={{ session_id: 'cs', client_secret: 'secret' }} publishableKey="pk_test_example" details={details} country="US" totalCents={2500} onBack={vi.fn()} onRetry={vi.fn()} />));
  act(() => container.querySelector<HTMLInputElement>('.checkout-consent input')!.click());
  await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(posthog.capture).toHaveBeenCalledWith('order_checkout_error', expect.objectContaining({
    stage: 'confirm', error_message: 'Your card number is incomplete.', error_type: 'validation_error', checkout_session_id: 'cs',
  }));
});


it('retries a broken payment session even when delivery is unchanged', async () => {
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession')
    .mockResolvedValueOnce({ session_id: 'old', client_secret: 'old-secret' })
    .mockResolvedValueOnce({ session_id: 'retry', client_secret: 'retry-secret' });
  mocks.loadStripe.mockRejectedValueOnce(new Error('Offline'));
  await renderOrder();
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  await click('Try again');
  expect(create).toHaveBeenCalledTimes(2);
  expect(container.textContent).toContain('Payment has been restarted');
});


it('lets the buyer select missing pieces and uses the matching total at checkout', async () => {
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValue({ ...quote, missing_parts: {
    orders: [{ id: 9 }], owned_count: 200, missing_count: 40, parts_cents: 420, total_cents: 1000, order_pricing: orderPricing(1000),
  } } as never);
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'test', client_secret: 'secret',
  });
  await renderOrder();
  const radios = container.querySelectorAll<HTMLInputElement>('input[name="kit-parts"]');
  expect(radios[0].closest('label')?.nextElementSibling?.textContent).toBe('or');
  expect(radios[1].closest('label')?.textContent).toContain('Buy unowned parts only');
  expect(radios[0].checked).toBe(true);
  await act(async () => radios[1].click());
  expect(container.querySelector('.checkout-summary-model')?.textContent).toContain('40 pieces');
  expect(container.querySelector('.checkout-total')?.textContent).toContain('$10.00');
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create.mock.calls.at(-1)?.[0]).toMatchObject({ missingPartsOnly: true, priceCents: 1000 });
});

it('shows zero cost and removes payment when the buyer already owns the full kit', async () => {
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValue({ ...quote, missing_parts: {
    orders: [{ id: 9 }], owned_count: 240, missing_count: 0, parts_cents: 0, total_cents: 0,
  } } as never);
  await renderOrder();
  await act(async () => container.querySelectorAll<HTMLInputElement>('input[name="kit-parts"]')[1].click());
  expect(container.textContent).toContain('You have every piece');
  expect(container.textContent).not.toContain('Continue to payment');
});

it('shows purchased orders only for missing parts and sends the selection through checkout', async () => {
  const price = vi.mocked(GetPriceApiService.getPrice).mockImplementation(async (...args) => ({
    ...quote, missing_parts: { orders: [{ id: 9, name: 'Frog' }, { id: 8, name: 'Duck' }],
      owned_count: 10, missing_count: 230, parts_cents: 400,
      order_pricing: orderPricing(args[4]?.length === 1 ? 1200 : 1000) },
  }) as never);
  const create = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'test', client_secret: 'secret',
  });
  await renderOrder();
  expect(container.querySelector('.checkout-owned-orders')).toBeNull();
  await act(async () => container.querySelectorAll<HTMLInputElement>('input[name="kit-parts"]')[1].click());
  const boxes = container.querySelectorAll<HTMLInputElement>('.checkout-owned-orders input');
  expect(Array.from(boxes, box => box.checked)).toEqual([true, true]);
  await act(async () => boxes[0].click());
  expect(price.mock.lastCall?.[4]).toEqual([8]);
  expect(container.querySelector('.checkout-total')?.textContent).toContain('$12.00');
  act(() => Object.entries(details).forEach(([name, value]) => fill(name, value)));
  await submitContact();
  expect(create.mock.lastCall?.[0]).toMatchObject({ selectedOrderIds: [8], missingPartsOnly: true, priceCents: 1200 });
});

it('offers checkout for the exact unverified parts and identifies them as-is', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    generation_id: 'g', status: 'failed', is_unverified_draft: true, ldr_content: '0 Draft',
  } as never);
  await renderOrder();
  expect(container.querySelector('[aria-label="Order summary"]')?.textContent).toContain('ordering the parts as-is');
  expect(container.querySelector<HTMLInputElement>('[name="firstName"]')?.disabled).toBe(false);
});

it('shows Parts to order only when the server returns owned purchases', async () => {
  vi.mocked(GetPriceApiService.getPrice).mockResolvedValue({ ...quote, missing_parts: {
    orders: [], owned_count: 0, missing_count: 240, parts_cents: 4420, total_cents: 5000,
  } } as never);
  await renderOrder();
  expect(container.textContent).not.toContain('Parts to order');
});

it('adds and removes sets across five-item pages and restores the selected quantities after reload', async () => {
  mocks.account = 'account';
  const stored = 'brickbuilder-order-cart:account';
  localStorage.removeItem(stored);
  const nativeShowModal = HTMLDialogElement.prototype.showModal;
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); };
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({
    name: id === 'g' ? 'Frog' : 'Set 6', status: 'completed', ldr_content: '0 Model',
  }) as never);
  const generations = vi.spyOn(GetUserGenerationsApiService, 'getUserGenerations').mockImplementation(async (_, limit = 5, offset = 0) => ({
    has_more: offset === 0,
    generations: Array.from({ length: offset ? 1 : limit }, (_, index) => ({
      id: offset + index === 0 ? 'g' : `model-${offset + index + 1}`,
      name: `Set ${offset + index + 1}`, preview_image_url: 'https://example.com/model.png', status: 'completed',
    })),
  }) as never);
  const price = vi.mocked(GetPriceApiService.getPrice).mockImplementation(async (id, _, _country, quantity, _orders, additional) => ({
    ...quote,
    ...(additional?.length && { order_pricing: { ...quote.order_pricing, shipping_options: { standard: 580, fast: 1090 } }, cart_kits: [
      { generation_id: id, quantity, total_parts: 240 },
      ...additional.map(model => ({ ...model, total_parts: 100 * model.quantity })),
    ] }),
  }) as never);
  const checkout = vi.spyOn(CreateCheckoutSessionApiService, 'createCheckoutSession').mockResolvedValue({
    session_id: 'cart-session', client_secret: 'secret',
    price_data: { ...quote, cart_kits: [
      { generation_id: 'g', quantity: 1, total_parts: 240 },
      { generation_id: 'model-6', quantity: 2, total_parts: 200 },
    ] },
  });
  try {
    await renderOrder();
    await click('Add another set');
    expect(container.querySelectorAll('.checkout-picker-model')).toHaveLength(5);
    expect(container.querySelectorAll('.checkout-picker-thumbnail img')).toHaveLength(5);
    expect(container.querySelector<HTMLInputElement>('.checkout-picker-model input')?.checked).toBe(true);
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Next page"]')!.click());
    expect(generations).toHaveBeenLastCalledWith('auth-token', 5, 5, false, expect.any(AbortSignal), false);
    await act(async () => container.querySelector<HTMLInputElement>('.checkout-picker-model input')!.click());
    expect(container.querySelectorAll('[data-testid="model-preview"]')).toHaveLength(2);
    expect(container.querySelector('a[aria-label="Go to model: Set 6"]')?.getAttribute('href')).toBe('/?id=model-6&exact=1');
    const select = container.querySelector<HTMLSelectElement>('[aria-label="Quantity for Set 6"]')!;
    await act(async () => {
      select.value = '2';
      select.dispatchEvent(new Event('change', { bubbles: true }));
    });
    expect(price).toHaveBeenLastCalledWith('g', 'auth-token', 'US', 1, undefined, [{ generation_id: 'model-6', quantity: 2 }]);
    expect(JSON.parse(localStorage.getItem(stored)!).models).toMatchObject([
      { generation_id: 'g', quantity: 1 }, { generation_id: 'model-6', quantity: 2 },
    ]);

    await act(async () => root.render(null));
    await act(async () => root.render(<MemoryRouter initialEntries={['/order']}><OrderKit /></MemoryRouter>));
    expect(container.querySelector<HTMLSelectElement>('[aria-label="Quantity for Set 6"]')?.value).toBe('2');
    act(() => Object.entries(details).forEach(([key, value]) => fill(key, value)));
    await selectCountry('US');
    await act(async () => container.querySelector<HTMLInputElement>('input[value="fast"]')!.click());
    expect(container.querySelector('.checkout-price-list')?.textContent).toContain('Fast shipping$10.90');
    expect(container.querySelector('.checkout-total')?.textContent).toContain('$55.10');
    expect(container.querySelector('.checkout-summary-benefits')?.textContent).toContain('7-10 days');
    await submitContact();
    expect(checkout.mock.lastCall?.[0]).toMatchObject({ generationId: 'g', quantity: 1, shippingMethod: 'fast', priceCents: 5510,
      additionalKits: [{ generation_id: 'model-6', quantity: 2 }] });
    expect(container.querySelector('#checkout-step-2')?.hasAttribute('hidden')).toBe(false);
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Back to contact and delivery"]')!.click());
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Remove Frog"]')!.click());
    expect(JSON.parse(localStorage.getItem(stored)!).models).toMatchObject([{ generation_id: 'model-6', quantity: 2 }]);
    await click('Add another set');
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Next page"]')!.click());
    await act(async () => container.querySelector<HTMLInputElement>('.checkout-picker-model input')!.click());
    expect(JSON.parse(localStorage.getItem(stored)!).models).toEqual([]);
    expect(container.querySelector('dialog')?.open).toBe(true);
  } finally {
    localStorage.removeItem(stored);
    HTMLDialogElement.prototype.showModal = nativeShowModal;
  }
});

it('blocks payment when an older server returns a quote for just the first set', async () => {
  mocks.account = 'account';
  const key = 'brickbuilder-order-cart:account';
  localStorage.setItem(key, JSON.stringify({ models: [
    { generation_id: 'g', quantity: 1 }, { generation_id: 'model-2', quantity: 2 },
  ] }));
  try {
    await act(async () => root.render(<MemoryRouter initialEntries={['/order']}><OrderKit /></MemoryRouter>));
    expect(container.querySelector('button.checkout-primary[type="submit"]')?.hasAttribute('disabled')).toBe(true);
    expect(container.querySelector('[role="alert"]')?.textContent).toContain('couldn’t load your kit price');
  } finally {
    localStorage.removeItem(key);
  }
});

it('clears Fast on destination changes and shows only supported choices', async () => {
  vi.mocked(GetPriceApiService.getPrice).mockImplementation(async (_, __, country = 'US') => ({
    ...quote, order_pricing: { ...orderPricing(5000, 580, 0, country),
      shipping_method: country === 'HK' ? 'fast' : 'standard',
      shipping_options: country === 'HK' ? { fast: 580 } : country === 'US' ? { standard: 580, fast: 900 } : { standard: 580 } },
  }) as never);
  await renderOrder();
  const selected = () => container.querySelector<HTMLInputElement>('input[name="shippingMethod"]:checked')?.value;
  await selectCountry('US');
  expect(selected()).toBe('standard');
  await act(async () => container.querySelector<HTMLInputElement>('input[value="fast"]')!.click());
  expect(selected()).toBe('fast');
  expect(posthog.capture).toHaveBeenCalledWith('order_shipping_method_changed', expect.objectContaining({ shipping_cents: 900 }));
  await selectCountry('AE');
  expect(container.querySelector('input[value="fast"]')).toBeNull();
  expect(selected()).toBe('standard');
  await selectCountry('HK');
  expect(container.querySelector('input[value="standard"]')).toBeNull();
  expect(selected()).toBe('fast');
  await selectCountry('US');
  expect(selected()).toBe('standard');
});

it.each(['order', 'plan', 'credit'])('keeps Google Pay mounted and locked through the %s return', async kind => {
  const assign = vi.fn();
  vi.stubGlobal('location', { ...window.location, assign });
  container.id = 'root';
  let finish!: (result: unknown) => void;
  mocks.confirm.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  mocks.walletMount.mockImplementation((target: HTMLElement) => {
    target.replaceChildren(document.createElement('iframe'));
    mocks.walletEvents.ready?.({ availablePaymentMethods: { googlePay: true } });
  });
  const customer = kind === 'plan' ? { subscriptionPlan: 'builder' as const, email: details.email }
    : kind === 'credit' ? { creditPurchase: true as const, email: details.email } : { details, country: 'US' };
  const busy = vi.fn();
  await act(async () => root.render(<CheckoutPayment {...customer} session={{ session_id: 'cs_google', client_secret: 'secret' }}
    publishableKey="pk_test_example" totalCents={199} onBack={vi.fn()} onRetry={vi.fn()} onBusyChange={busy} />));
  await click('Google Pay');
  await act(async () => container.querySelector<HTMLInputElement>('.checkout-consent input')!.click());
  const frame = container.querySelector('iframe')!;
  const event = { expressPaymentType: 'google_pay' };
  await act(async () => mocks.walletEvents.confirm(event));
  expect(mocks.confirm).toHaveBeenCalledWith(expect.objectContaining({ redirect: 'if_required', expressCheckoutConfirmEvent: event }));
  expect(document.querySelector('.payment-status')?.getAttribute('role')).toBe('status');
  expect(container.inert).toBeFalsy();
  expect(document.activeElement).not.toBe(document.querySelector('.payment-status'));
  expect(assign).not.toHaveBeenCalled();
  await act(async () => finish({ type: 'success' }));
  await act(async () => mocks.walletEvents.confirm(event));
  expect(mocks.confirm).toHaveBeenCalledOnce();
  expect(frame.isConnected).toBe(true);
  expect(busy.mock.calls).toEqual([[true]]);
  expect(assign).toHaveBeenCalledOnce();
  expect(assign).toHaveBeenCalledWith(kind === 'order' ? '/success?session_id=cs_google' : '/billing?checkout=success&session_id=cs_google');
});
