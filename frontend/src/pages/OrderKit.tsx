import { BrickBuilderWordmark } from '../components/BrickBuilderWordmark';
import { CompatibleBricks } from '../components/CompatibleBricks';
import { ImportedStudioOrder } from "../components/ImportedStudioOrder";
import React from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, Check, ChevronDown, Info, LockKeyhole, Package, Truck } from "lucide-react";
import posthog from "posthog-js";
import { paymentDiagnostics } from "../utils/paymentDiagnostics";
import { CreateCheckoutSessionApiService, type CreateCheckoutSessionResponse } from "../services/createCheckoutSessionApi";
import { GetPriceApiService, type ShippingMethod } from "../services/getPriceApi";
import { AdditionalOrderCartModel, OrderCartModel, useOrderModel } from "../components/checkout/OrderCartModel";
import { OrderModelPicker } from "../components/checkout/OrderModelPicker";
import { matchesQuotedCart, MAX_CART_KITS, readOrderCart, validKitQuantity, type CartKit, type CartModel } from "../utils/orderCart";
import { SEO } from "../components/SEO";
import { CheckoutStep } from "../components/checkout/CheckoutStep";
import { InstructionsPostcard } from "../components/checkout/InstructionsPostcard";
import { CheckoutPayment } from "../components/checkout/CheckoutPayment";
import { supabase } from "../lib/supabase";
import { usePet } from "../contexts/PetContext";
import { useAuth } from "../contexts/AuthContext";
import { getOrderReturnModelPath } from "../utils/generationRoutes";
import { getOrderPricing, formatOrderPrice, getShippingContact, LEGACY_POSTCARD_CENTS, type DeliveryDetails, type OrderQuote } from "../utils/orderCheckout";
import { getShippingDays } from "../utils/orderDelivery";
import shippingCountries from "../data/shippingCountries.json";
import "./OrderKit.css";

type LocationState = {
  name?: string;
  quantity?: number;
  parts_list?: { quantity: number }[];
  screenshots?: { angle1: string; angle2?: string };
  generation_id?: string;
  cart_id?: string;
  orderNameOverride?: string;
  priceData?: OrderQuote;
};

function restoreOrderState(navigationState: LocationState | null): LocationState {
  if (navigationState) return navigationState;
  try {
    const saved = JSON.parse(localStorage.getItem('orderState') || '{}');
    return saved && typeof saved === 'object' && !Array.isArray(saved) ? saved : {};
  }
  catch { return {}; }
}

const emptyDelivery: DeliveryDetails = { email: '', firstName: '', lastName: '', line1: '', line2: '', city: '', region: '', postalCode: '' };
const stepNames = ['Contact & delivery', 'Payment'];
const argentinaTaxIdPattern = '[0-9]{11}|[0-9]{2}-[0-9]{8}-[0-9]';
const uaePhoneFormat = /^(?:\+971|00971|0)?(?:5[0-9]{8}|[234679][0-9]{7})$/;
const argentinaTaxIdFormat = new RegExp(`^(?:${argentinaTaxIdPattern})$`);

export default function OrderKit() {
  const location = useLocation();
  const { user, loading } = useAuth();
  const id = new URLSearchParams(location.search).get('imported');
  if (id && /^[a-f0-9-]{36}$/i.test(id)) return <ImportedStudioOrder id={id} />;
  if (loading) return <main className="checkout-empty" role="status">Loading checkout…</main>;
  return <OrderCheckout key={`${user?.id || 'guest'}:${location.key}`} />;
}
function OrderCheckout() {
  const { user, session: authSession } = useAuth();
  const { pet } = usePet();
  const location = useLocation();
  const navigate = useNavigate();
  const linkedId = new URLSearchParams(location.search).get('id');
  const navigationState = location.state as LocationState | null;
  const state = React.useMemo(() => {
    if (linkedId) {
      const saved = user ? {} : restoreOrderState(null);
      return { generation_id: linkedId, quantity: saved.generation_id === linkedId ? saved.quantity : undefined };
    }
    return user ? navigationState || {} : restoreOrderState(navigationState);
  }, [linkedId, navigationState, user?.id]);
  const lastGenerationId = user ? null : localStorage.getItem('lastGenerationId');
  const entryKey = linkedId ? `${location.key}:${linkedId}` : location.key;
  const cartKey = user ? `brickbuilder-order-cart:${user.id}` : null;
  const [cart, setCart] = React.useState<CartModel[]>(() => {
    const saved = cartKey ? readOrderCart(cartKey) : null;
    const id = state.generation_id || lastGenerationId;
    const explicitEntry = Boolean(linkedId || navigationState?.generation_id);
    if (saved && (!explicitEntry || saved.entryKey === entryKey)) return saved.models;
    if (!id) return saved?.models || [];
    const existing = saved?.models.find(model => model.generation_id === id);
    const entry = {
      generation_id: id,
      quantity: validKitQuantity(existing?.quantity ?? state.quantity),
      name: state.name || existing?.name,
      image: state.screenshots?.angle1 || existing?.image,
      orderNameOverride: existing?.orderNameOverride || state.orderNameOverride,
    };
    return [entry, ...(saved?.models.filter(model => model.generation_id !== id) || [])].slice(0, MAX_CART_KITS);
  });
  const primary = cart[0];
  const generationId = primary?.generation_id;
  const quantity = primary?.quantity ?? 1;
  const additionalKitKey = JSON.stringify(cart.slice(1).map(({ generation_id, quantity }) => ({ generation_id, quantity })));
  const additionalKits = React.useMemo<CartKit[]>(() => JSON.parse(additionalKitKey), [additionalKitKey]);
  const [owner, setOwner] = React.useState<{ generationId: string; userId: string | null } | null>(null);
  const preview = useOrderModel(generationId, authSession?.access_token);
  const [capturedImage, setCapturedImage] = React.useState<{ id: string; image: string }>();
  const modelImage = capturedImage?.id === generationId ? capturedImage?.image : preview?.image || primary?.image;
  const capturePrimaryPreview = React.useCallback((image: string) => {
    if (generationId) setCapturedImage({ id: generationId, image });
  }, [generationId]);
  const [shipInstructionsPostcard, setShipInstructionsPostcard] = React.useState(false);
  const [renamedTitles, setRenamedTitles] = React.useState<Record<string, string>>({});
  const name = primary?.orderNameOverride || (generationId && renamedTitles[generationId]) || preview?.name || primary?.name || 'Your Model';
  const canRename = Boolean(generationId && user?.id && authSession?.access_token && owner?.generationId === generationId && owner.userId === user.id);
  const [quote, setQuote] = React.useState<OrderQuote | null>(cart.length === 1 && generationId === state.generation_id ? state.priceData || null : null);
  const [quoteLoading, setQuoteLoading] = React.useState(false);
  const [quoteError, setQuoteError] = React.useState(false);
  const [quoteAttempt, setQuoteAttempt] = React.useState(0);
  const [missingOnly, setMissingOnly] = React.useState(false);
  const [selectedOrderIds, setSelectedOrderIds] = React.useState<number[]>();
  const quotedOrderIds = missingOnly ? selectedOrderIds : undefined;
  const offer = quote?.missing_parts?.orders?.length ? quote.missing_parts : null;
  const chosenOrders = selectedOrderIds ?? offer?.orders?.map(order => order.id) ?? [];
  const useMissing = Boolean(missingOnly && offer);
  const allOwned = useMissing && offer?.missing_count === 0;
  const [shippingPreference, setShippingPreference] = React.useState<ShippingMethod>('standard');
  const pricing = getOrderPricing(useMissing && offer?.order_pricing && quote
    ? { ...quote, order_pricing: offer.order_pricing } : allOwned ? null : quote, shippingPreference);
  const postcardPrice = quote?.postcard_cents ?? LEGACY_POSTCARD_CENTS;
  const postcardCents = shipInstructionsPostcard ? postcardPrice : 0;
  const totalCents = (pricing?.totalCents ?? 0) + postcardCents;
  const fullTotalCents = (pricing?.fullTotalCents ?? 0) + postcardCents;
  const [step, setStep] = React.useState(0);
  const [country, setCountry] = React.useState('');
  const quoteCountry = country || 'US';
  const regionRequired = shippingCountries.find(destination => destination.code === country)?.requiresRegion === true;
  const shippingDays = getShippingDays(country, pricing?.shippingCountry === country ? pricing.shippingMethod : undefined);
  const [argentinaTaxId, setArgentinaTaxId] = React.useState('');
  const [deliveryPhone, setDeliveryPhone] = React.useState('');
  const [taxIdHelpOpen, setTaxIdHelpOpen] = React.useState(false);
  const [delivery, setDelivery] = React.useState<DeliveryDetails>(emptyDelivery);
  const [session, setSession] = React.useState<CreateCheckoutSessionResponse | null>(null);
  const sessionInputRef = React.useRef<string | null>(null);
  const [paymentNotice, setPaymentNotice] = React.useState<string | null>(null);
  const [promotion, setPromotion] = React.useState<{ totalCents: number; shipInstructionsPostcard: boolean } | null>(null);
  const discountedTotal = promotion?.shipInstructionsPostcard === shipInstructionsPostcard ? promotion.totalCents : null;
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [summaryExpanded, setSummaryExpanded] = React.useState(false);
  const stepFocusRef = React.useRef<HTMLDivElement>(null);
  const publishableKey = import.meta.env.VITE_STRIPE_PUBLISHABLE_KEY || '';
  const partsCount = cart.length > 1 ? quote?.cart_kits?.[0]?.total_parts : useMissing ? offer?.missing_count : quote?.total_parts ?? (generationId === state.generation_id && Array.isArray(state.parts_list) ? state.parts_list.reduce((sum, part) => sum + (Number.isFinite(part.quantity) ? part.quantity : 0), 0) : undefined);

  React.useEffect(() => { setMissingOnly(false); setSelectedOrderIds(undefined); setShipInstructionsPostcard(false); }, [generationId]);

  React.useEffect(() => {
    // Only model selections and quantities are saved on this device.
    try {
      if (cartKey) localStorage.setItem(cartKey, JSON.stringify({ models: cart, entryKey }));
      else if (primary) localStorage.setItem('orderState', JSON.stringify({
        generation_id: generationId, name, quantity, orderNameOverride: primary.orderNameOverride,
        screenshots: primary.image ? { angle1: primary.image } : undefined,
        cart_id: state.cart_id,
      }));
    } catch { /* Checkout still works without storage. */ }
  }, [cartKey, cart, entryKey, primary, generationId, name, quantity, state.cart_id]);

  React.useEffect(() => {
    if (!generationId || !user?.id) { setOwner(null); return; }
    let cancelled = false;
    setOwner(null);
    void supabase.from('generations').select('user_id').eq('id', generationId).maybeSingle()
      .then(({ data, error }) => {
        if (!cancelled) setOwner(error ? null : { generationId, userId: data?.user_id ?? null });
      })
      .catch(() => { if (!cancelled) setOwner(null); });
    return () => { cancelled = true; };
  }, [generationId, user?.id]);

  React.useEffect(() => {
    if (!generationId) return;
    let disposed = false;
    setSession(null); setPromotion(null); setStep(0);
    setQuoteLoading(true); setQuoteError(false);
    void (async () => {
      try {
        const token = (await supabase.auth.getSession()).data.session?.access_token;
        const data = additionalKits.length
          ? await GetPriceApiService.getPrice(generationId, token, quoteCountry, quantity, quotedOrderIds, additionalKits)
          : await GetPriceApiService.getPrice(generationId, token, quoteCountry, quantity, ...(quotedOrderIds ? [quotedOrderIds] : []));
        if (!getOrderPricing(data) || !matchesQuotedCart([{ generation_id: generationId, quantity }, ...additionalKits], data.cart_kits)) {
          throw new Error('No valid quote for the selected sets');
        }
        if (!disposed) setQuote(data);
      } catch {
        if (!disposed) { setQuote(null); setQuoteError(true); posthog.capture('order_checkout_error', { generation_id: generationId, stage: 'pricing' }); }
      } finally { if (!disposed) setQuoteLoading(false); }
    })();
    return () => { disposed = true; };
  }, [generationId, quoteCountry, authSession?.access_token, quoteAttempt, quantity, quotedOrderIds, additionalKits]);

  React.useEffect(() => {
    if (step > 0) {
      stepFocusRef.current?.focus({ preventScroll: true });
      stepFocusRef.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' });
    }
  }, [step]);

  const changeCart = (next: CartModel[]) => {
    setQuote(null);
    setQuoteLoading(next.length > 0);
    setSession(null);
    setPromotion(null);
    setError(null);
    setCart(next);
  };

  const toggleModel = (model: CartModel) => {
    const selected = cart.some(item => item.generation_id === model.generation_id);
    if (!selected && cart.length >= MAX_CART_KITS) return;
    changeCart(selected ? cart.filter(item => item.generation_id !== model.generation_id) : [...cart, model]);
    posthog.capture('order_cart_model_selection_changed', { generation_id: model.generation_id, selected: !selected });
  };

  const goToStep = (next: number) => {
    if (loading) return;
    setError(null); setStep(next);
    posthog.capture('order_step_changed', { generation_id: generationId, step: stepNames[next], direction: next > step ? 'forward' : 'back' });
  };

  const startPayment = async (event?: React.FormEvent, forceNew = false) => {
    event?.preventDefault();
    if (loading || quoteLoading || (missingOnly && !offer) || !pricing || !generationId || !country) return;
    if (country === 'AR' && !argentinaTaxIdFormat.test(argentinaTaxId)) {
      setError('Enter the recipient’s 11-digit CUIT or CUIL.');
      document.getElementById('checkout-argentina-tax-id')?.focus();
      return;
    }
    const compactPhone = deliveryPhone.replace(/[\s()-]/g, '');
    if (country === 'AE' && !uaePhoneFormat.test(compactPhone)) {
      setError('Enter a UAE phone number for delivery.');
      document.getElementById('checkout-delivery-phone')?.focus();
      return;
    }
    const shippingAddress = getShippingContact(delivery, country);
    if (regionRequired && !shippingAddress.address.state) {
      setError('Enter your state or province.');
      stepFocusRef.current?.querySelector<HTMLInputElement>('input[name="region"]')?.focus();
      return;
    }
    setLoading(true); setError(null);
    posthog.capture('order_delivery_completed', { generation_id: generationId, country });
    try {
      const identity = (await supabase.auth.getSession()).data.session;
      const token = identity?.access_token;
      const request = {
        name, priceCents: totalCents, quantity, ...(useMissing && { missingPartsOnly: true, selectedOrderIds: offer?.orders ? chosenOrders : undefined }),
        generationId, ...(additionalKits.length ? { additionalKits } : {
          brickowlCartId: (generationId === state.generation_id ? state.cart_id : undefined) || localStorage.getItem('current_cart_id') || undefined,
        }),
        uiMode: 'elements' as const, shipInstructionsPostcard, petId: pet.id,
        shippingAddress, shippingMethod: pricing.shippingMethod, customerEmail: delivery.email.trim(),
        ...(shipInstructionsPostcard && { postcardPriceCents: postcardPrice }),
        ...(country === 'AR' ? { argentinaTaxId: argentinaTaxId.replaceAll('-', '') } : {}),
        ...(country === 'AE' ? { deliveryPhone: compactPhone } : {}),
      };
      // Keep both the session and its mounted Stripe fields when merely reviewing delivery.
      // This fingerprint stays in memory and is never logged or persisted.
      const input = JSON.stringify({ request, account: identity?.user?.id || null });
      if (!forceNew && session && sessionInputRef.current === input) {
        setStep(1);
        posthog.capture('order_step_changed', { generation_id: generationId, step: 'Payment', direction: 'forward', session_reused: true });
        return;
      }
      const data = await CreateCheckoutSessionApiService.createCheckoutSession(request, token);
      if (!data.client_secret || !(data.publishable_key || publishableKey) || !matchesQuotedCart(cart, data.price_data?.cart_kits)) {
        throw new Error('Embedded payment unavailable for the selected sets');
      }
      if (country === 'AR' && !data.argentina_tax_id_saved) throw new Error('Customs information could not be saved');
      if (data.price_data && !useMissing) setQuote(data.price_data);
      setPaymentNotice(session ? (forceNew ? 'Payment has been restarted. Please enter your payment details again.' : 'Your order or delivery details changed, so please enter your payment details again.') : null);
      sessionInputRef.current = input;
      setSession(data); setPromotion(null); setStep(1);
      posthog.capture('order_step_changed', { generation_id: generationId, step: 'Payment', direction: 'forward' });
    } catch (cause) {
      if ((cause as { status?: number })?.status === 409) {
        setQuoteLoading(true);
        setQuoteAttempt(value => value + 1);
        setError('quote_changed');
        posthog.capture('order_checkout_error', { generation_id: generationId, stage: 'quote_conflict', postcard: shipInstructionsPostcard });
        return;
      }
      setError('We couldn’t start payment. Your details are still here — please try again.');
      posthog.capture('order_checkout_error', { generation_id: generationId, stage: 'session',
        ...paymentDiagnostics(cause, [...Object.values(delivery), argentinaTaxId, argentinaTaxId.replaceAll('-', ''), deliveryPhone, compactPhone]) });
    } finally { setLoading(false); }
  };

  const field = (key: keyof DeliveryDetails, label: string, autoComplete: string, optional = false) =>
    <label className={`checkout-field ${['firstName', 'lastName'].includes(key) ? '' : 'checkout-field-full'}`}>
      <span>{label}{optional && <span className="checkout-optional"> (optional)</span>}</span>
      <input name={key} type={key === 'email' ? 'email' : 'text'} autoComplete={autoComplete}
        required={!optional} maxLength={key === 'email' ? 254 : 200} disabled={loading}
        value={delivery[key]} onChange={event => setDelivery(current => ({ ...current, [key]: event.target.value }))}
        onBlur={event => {
          const value = event.target.value.trim();
          setDelivery(current => ({ ...current, [key]: value }));
          posthog.capture('order_delivery_field_completed', { generation_id: generationId, field: key, filled: Boolean(value) });
        }} />
    </label>;

  return <div className="order-checkout">
    <SEO title={`Order Kit — ${name}`} description="Review and order your custom brick kit." url="https://brickbuilder.ai/order" noIndex />
    <header className="checkout-header"><div className="checkout-header-inner">
      <Link to={getOrderReturnModelPath(generationId, lastGenerationId)} aria-label="BrickBuilder AI home" className="checkout-brand"><BrickBuilderWordmark /></Link>
      <span className="checkout-header-secure"><LockKeyhole size={16} />Secure checkout</span>
    </div></header>
    <main className="checkout-main">
      <button type="button" className="checkout-model-back" onClick={() => {
        posthog.capture('order_back_to_model_clicked', { generation_id: generationId });
        navigate(getOrderReturnModelPath(generationId, lastGenerationId));
      }}><ArrowLeft size={16} />Back to model</button>
      <div className="checkout-intro"><div><h1>Checkout</h1></div>
        <nav className="checkout-progress" aria-label="Checkout progress">{stepNames.map((title, index) =>
          <span key={title} className={index <= step ? 'is-current' : ''} aria-current={index === step ? 'step' : undefined}>
            <i>{index < step ? <Check size={12} /> : index + 1}</i>{title}
          </span>)}</nav>
      </div>
      {!generationId && !(authSession?.access_token && user) ? <section className="checkout-empty"><Package size={40} /><h2>Your kit starts with a model</h2>
        <p>Choose or create a model to see your kit price and check out.</p>
        <Link to="/" className="checkout-primary">Create a model<ArrowRight size={18} /></Link>
      </section> :
      <div className={generationId ? "checkout-layout" : "checkout-cart-empty"}>
        <aside className={`checkout-summary${cart.length > 1 ? ' checkout-summary-multiple' : ''}`} aria-label="Order summary">
          <div className="checkout-summary-body">
            {generationId ? <p className="checkout-kit-eyebrow">{cart.length > 1 ? 'YOUR CUSTOM KITS' : 'YOUR CUSTOM KIT'}</p>
              : <h2 className="checkout-summary-heading">Your cart is empty</h2>}
            {cart.map((model, index) => {
              const id = model.generation_id;
              const canEditTitle = index === 0 ? canRename : Boolean(user);
              const common = {
                model, disabled: loading || step > 0, accessToken: authSession?.access_token,
                canRename: canEditTitle, renamedTitle: renamedTitles[id],
                onRename: (savedName: string) => {
                  if (canEditTitle) setRenamedTitles(current => ({ ...current, [id]: savedName }));
                  setCart(current => current.map(item => item.generation_id !== id ? item : canEditTitle
                    ? { ...item, name: savedName, orderNameOverride: undefined }
                    : { ...item, orderNameOverride: savedName }));
                },
                onQuantity: (next: number) => {
                  changeCart(cart.map(item => item.generation_id === id ? { ...item, quantity: next } : item));
                  posthog.capture('order_quantity_changed', { generation_id: id, quantity: next });
                },
                onRemove: user ? () => toggleModel(model) : undefined,
              };
              return index === 0
                ? <OrderCartModel key={id} {...common} primary preview={preview}
                    partsCount={partsCount || undefined}
                    onPreviewCaptured={capturePrimaryPreview} />
                : <AdditionalOrderCartModel key={id} {...common}
                    partsCount={quote?.cart_kits?.[index]?.total_parts} />;
            })}
            {authSession?.access_token && user && <OrderModelPicker token={authSession.access_token}
              models={cart} onToggle={toggleModel} disabled={loading || step > 0} />}
            {generationId && <>
            {offer && <fieldset className="checkout-parts-choice" disabled={loading || step > 0}>
              <legend>Parts to order</legend>
              {([false, true] as const).map(partial => <React.Fragment key={String(partial)}>
                {partial && <small className="checkout-parts-or">or</small>}
                <label>
                  <input type="radio" name="kit-parts" checked={missingOnly === partial} onChange={() => {
                    setMissingOnly(partial); setSession(null); setPromotion(null); setError(null);
                    posthog.capture('order_parts_selection_changed', { generation_id: generationId, missing_only: partial });
                  }} />
                  <span>{partial ? 'Buy unowned parts only' : 'Full kit'}</span>
                  <strong>{formatOrderPrice(partial ? offer.parts_cents : quote?.order_pricing?.parts_cents ?? 0)}</strong>
                </label>
              </React.Fragment>)}
              {missingOnly && Boolean(offer.orders?.length) && <fieldset className="checkout-owned-orders">
                <legend>Use parts from these orders</legend>
                <div className="checkout-order-scroll">{offer.orders?.map(order => {
                  const selected = chosenOrders;
                  return <label key={order.id}>
                    <input type="checkbox" checked={selected.includes(order.id)} onChange={event => {
                      const checked = event.target.checked;
                      setSelectedOrderIds(checked ? [...selected, order.id] : selected.filter(id => id !== order.id));
                      setQuoteLoading(true); setSession(null); setPromotion(null);
                      posthog.capture('order_inventory_source_toggled', { generation_id: generationId, selected: checked });
                    }} />
                    <span>{order.name || 'Brick kit'} <small>Order #{order.id}</small></span>
                  </label>;
                })}</div>
              </fieldset>}
              <small aria-live="polite">{quoteLoading ? 'Updating price… ' : ''}{offer.owned_count.toLocaleString()} matching pieces from your previous orders. Prices before shipping.</small>
            </fieldset>}
            {quote?.ownership_unavailable && <p className="checkout-section-note">Your purchased parts could not be loaded. <button type="button" onClick={() => {
              posthog.capture('order_owned_parts_retry_clicked'); setQuoteAttempt(value => value + 1);
            }}>Try again</button></p>}
            {missingOnly && !offer && !quoteLoading && <button type="button" onClick={() => {
              setMissingOnly(false); setSelectedOrderIds(undefined); setQuoteAttempt(value => value + 1);
              posthog.capture('order_parts_selection_changed', { generation_id: generationId, missing_only: false });
            }}>Use the full kit instead</button>}
            <button type="button" className="checkout-summary-toggle" aria-expanded={summaryExpanded} aria-controls="checkout-price-breakdown" onClick={() => {
              setSummaryExpanded(value => !value); posthog.capture('order_summary_toggled', { generation_id: generationId, expanded: !summaryExpanded });
            }}><span>Order summary<ChevronDown size={16} /></span><strong>{allOwned ? '$0.00' : pricing ? <>{pricing.memberDiscountCents > 0 && <del>{formatOrderPrice(fullTotalCents)}</del>}{formatOrderPrice(discountedTotal ?? totalCents)}</> : '—'}</strong></button>
            <div id="checkout-price-breakdown" className={`checkout-price-breakdown ${summaryExpanded ? 'is-expanded' : ''}`}>
            {pricing ? <>
              <dl className="checkout-price-list">
                <div><dt><CompatibleBricks source="order_summary" /></dt><dd>{formatOrderPrice(pricing.fullPartSubtotalCents)}</dd></div>
                {pricing.memberDiscountCents > 0 && <div className="checkout-member-discount"><dt>{pricing.memberDiscountPercent}% subscriber discount</dt><dd>−{formatOrderPrice(pricing.memberDiscountCents)}</dd></div>}
                <div><dt>{pricing.shippingMethod === 'fast' ? 'Fast' : 'Standard'} shipping</dt><dd>{formatOrderPrice(pricing.shippingCents)}</dd></div>
                {shipInstructionsPostcard && <div><dt>Instructions postcard</dt><dd>{formatOrderPrice(postcardCents)}</dd></div>}
                {discountedTotal !== null && discountedTotal < totalCents && <div><dt>Promo discount</dt><dd>−{formatOrderPrice(totalCents - discountedTotal)}</dd></div>}
                <div className="checkout-total"><dt>Total</dt><dd><span>USD</span>{pricing.memberDiscountCents > 0 && <del>{formatOrderPrice(fullTotalCents)}</del>}{formatOrderPrice(discountedTotal ?? totalCents)}</dd></div>
              </dl>
            </> : <p className="checkout-section-note">{allOwned ? 'You already own every piece for this build.' : quoteLoading ? 'Calculating your kit price…' : 'Kit price unavailable'}</p>}
            </div>
            <div className="checkout-summary-benefits">
              <p aria-live="polite"><Truck size={16} aria-hidden="true" />
                {shippingDays ? `Estimated ${shippingDays}` : 'Delivery estimate unavailable for this destination'}
              </p>
            </div>
            </>}
          </div>
        </aside>
        {generationId && <div className="checkout-flow" ref={stepFocusRef} tabIndex={-1}>
          {quoteError && <div className="checkout-error" role="alert">We couldn’t load your kit price.<button type="button" onClick={() => { posthog.capture('order_price_retry_clicked', { generation_id: generationId }); setQuoteAttempt(value => value + 1); }}>Try again</button></div>}
          {allOwned ? <section className="checkout-step is-active" role="status"><h2 className="checkout-step-title">You have every piece</h2>
            <p className="checkout-section-note">No purchase is needed for this build.</p></section> : <>
          <CheckoutStep title="Contact & delivery" number={1} active={step === 0} complete={step > 0} disabled={loading} onEdit={() => goToStep(0)}>
            <form onSubmit={startPayment}>
              <p className="checkout-section-note">Your kit is almost yours. Where should we send it?</p>
              <div className="checkout-field-grid">
                {field('email', 'Email address', 'email')}
                {field('firstName', 'First Name', 'shipping given-name')}
                {field('lastName', 'Last Name', 'shipping family-name')}
                <label className="checkout-field checkout-field-full"><span>Country/Region</span><select name="country" value={country} autoComplete="shipping country" required disabled={loading} onChange={event => {
                  setCountry(event.target.value);
                  setShippingPreference('standard');
                  setPromotion(null);
                  setArgentinaTaxId('');
                  setDeliveryPhone('');
                  setTaxIdHelpOpen(false);
                  setError(null);
                  posthog.capture('order_shipping_country_changed', { generation_id: generationId, country: event.target.value });
                }}>
                  <option value="" disabled>Select a country or region</option>
                  {shippingCountries.map(destination => <option key={destination.code} value={destination.code}>{destination.name}</option>)}
                </select></label>
                {country === 'AE' && <label className="checkout-field checkout-field-full" htmlFor="checkout-delivery-phone">
                  <span>UAE delivery phone number</span>
                  <input id="checkout-delivery-phone" name="deliveryPhone" className="ph-no-capture"
                    type="tel" autoComplete="shipping tel" maxLength={32} required disabled={loading}
                    value={deliveryPhone} onChange={event => setDeliveryPhone(event.target.value)}
                    onBlur={() => posthog.capture('order_delivery_field_completed', {
                      generation_id: generationId, field: 'deliveryPhone', filled: Boolean(deliveryPhone.trim()),
                    })} />
                </label>}
                {country === 'AR' && <div className="checkout-field checkout-field-full">
                  <div className="checkout-field-label">
                    <label htmlFor="checkout-argentina-tax-id">Recipient’s CUIT or CUIL</label>
                    <button type="button" className="checkout-field-info" aria-label="About the CUIT or CUIL requirement"
                      aria-expanded={taxIdHelpOpen} aria-controls="checkout-tax-id-help" onClick={() => {
                        setTaxIdHelpOpen(!taxIdHelpOpen);
                        posthog.capture('order_customs_id_help_toggled', { expanded: !taxIdHelpOpen, country });
                      }}><Info size={17} aria-hidden="true" /></button>
                  </div>
                  <div id="checkout-tax-id-help" className="checkout-field-help" hidden={!taxIdHelpOpen}>
                    Argentine customs requires the recipient’s 11-digit CUIT or CUIL to clear the shipment.
                    {' '}<a href="https://www.argentina.gob.ar/descarga-constancia-cuil" target="_blank" rel="noopener noreferrer"
                      onClick={() => posthog.capture('order_customs_id_lookup_clicked', { country })}>Look up your CUIL</a>.
                  </div>
                  <input id="checkout-argentina-tax-id" name="argentinaTaxId" className="ph-no-capture"
                    type="text" inputMode="numeric" autoComplete="off" spellCheck={false} required
                    pattern={argentinaTaxIdPattern} title="Enter 11 digits, with or without hyphens." maxLength={13}
                    aria-describedby={taxIdHelpOpen ? 'checkout-tax-id-help' : undefined}
                    disabled={loading} value={argentinaTaxId}
                    onChange={event => setArgentinaTaxId(event.target.value.trim())}
                    onBlur={() => posthog.capture('order_delivery_field_completed', {
                      generation_id: generationId, field: 'argentinaTaxId', filled: Boolean(argentinaTaxId),
                    })} />
                </div>}
                {field('line1', 'Address line 1', 'shipping address-line1')}
                {field('line2', 'Address line 2', 'shipping address-line2', true)}
                {field('region', 'State/Province', 'shipping address-level1', !regionRequired)}
                {field('city', 'City', 'shipping address-level2')}
                {field('postalCode', 'Postal Code', 'shipping postal-code')}
              </div>
              {country && !quoteLoading && pricing?.shippingCountry === country && (
                <fieldset className="checkout-shipping" disabled={loading}>
                  <legend>Shipping method</legend>
                  {(['standard', 'fast'] as const).map(method => {
                    const cents = pricing.shippingOptions[method];
                    if (cents === undefined) return null;
                    const days = getShippingDays(country, method);
                    return <label key={method}>
                      <input type="radio" name="shippingMethod" value={method} checked={pricing.shippingMethod === method}
                        onChange={() => {
                          setShippingPreference(method);
                          setSession(null);
                          setPromotion(null);
                          setError(null);
                          posthog.capture('order_shipping_method_changed', {
                            generation_id: generationId, country, shipping_method: method, shipping_cents: cents,
                          });
                        }} />
                      <span>{method === 'fast' ? 'Fast' : 'Standard'}{days && <small>Estimated {days}</small>}</span>
                      <strong>{formatOrderPrice(cents)}</strong>
                    </label>;
                  })}
                </fieldset>
              )}
              <InstructionsPostcard priceCents={postcardPrice} key={generationId} modelContent={preview?.mpd || null} selected={shipInstructionsPostcard} onChange={setShipInstructionsPostcard} disabled={loading} modelName={name} modelImage={modelImage || null} generationId={generationId} />
              {cart.length > 1 && <p className="checkout-section-note">The optional postcard is for {name}. Digital instructions are included for every set.</p>}
              {error === 'quote_changed' ? !quoteError && <p className="checkout-error" role="alert">
                {quoteLoading ? 'Updating your order…' : pricing && `Your order changed. Review the new total of ${formatOrderPrice(totalCents)} before continuing.`}
              </p> : error && <p className="checkout-error" role="alert">{error}</p>}
              <div className="checkout-actions"><button type="submit" className="checkout-primary" disabled={loading || !pricing || quoteLoading || (missingOnly && !offer)}>{loading ? 'Preparing payment…' : 'Continue to payment'}{loading ? <span className="checkout-spinner" /> : <ArrowRight size={19} />}</button></div>
            </form>
          </CheckoutStep>
          <CheckoutStep title="Payment" number={2} active={step === 1} complete={false} disabled={loading} onEdit={() => {}}>
            {paymentNotice && <p role="status">{paymentNotice}</p>}
            {session && pricing && <CheckoutPayment key={session.session_id} session={session} publishableKey={session.publishable_key || publishableKey} details={delivery} country={country} totalCents={totalCents} generationId={generationId} onBack={() => goToStep(0)} onRetry={() => { goToStep(0); void startPayment(undefined, true); }} onBusyChange={setLoading} onTotalChange={total => setPromotion({ totalCents: total, shipInstructionsPostcard })} />}
          </CheckoutStep></>}
        </div>}
      </div>}
    </main>
    <footer className="checkout-footer"><a href="mailto:support@brickbuilder.ai">Need help?</a><Link to="/privacy">Privacy Policy</Link><Link to="/terms">Terms of Service</Link></footer>
  </div>;
}
