import { BrickBuilderWordmark } from '../components/BrickBuilderWordmark';
import { CompatibleBricks } from '../components/CompatibleBricks';
import { ImportedStudioOrder } from "../components/ImportedStudioOrder";
import React from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, Check, ChevronDown, Info, LockKeyhole, Package, Truck } from "lucide-react";
import posthog from "posthog-js";
import { paymentDiagnostics } from "../utils/paymentDiagnostics";
import { CreateCheckoutSessionApiService, type CreateCheckoutSessionResponse } from "../services/createCheckoutSessionApi";
import { GetPriceApiService } from "../services/getPriceApi";
import { ThreeLDRViewer } from "../components/ThreeLDRViewer";
import { GenerationTitle } from "../components/GenerationTitle";
import { GetGenerationApiService } from "../services/getGenerationApi";
import { LdrToMpdApiService } from "../services/ldrToMpdApi";
import { SEO } from "../components/SEO";
import { CheckoutStep } from "../components/checkout/CheckoutStep";
import { InstructionsPostcard } from "../components/checkout/InstructionsPostcard";
import { CheckoutPayment } from "../components/checkout/CheckoutPayment";
import { supabase } from "../lib/supabase";
import { usePet } from "../contexts/PetContext";
import { useAuth } from "../contexts/AuthContext";
import { getOrderReturnModelPath } from "../utils/generationRoutes";
import { getOrderPricing, formatOrderPrice, getShippingContact, INSTRUCTIONS_POSTCARD_CENTS, type DeliveryDetails, type OrderQuote } from "../utils/orderCheckout";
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
  const id = new URLSearchParams(location.search).get('imported');
  if (id && /^[a-f0-9-]{36}$/i.test(id)) return <ImportedStudioOrder id={id} />;
  return <OrderCheckout />;
}
function OrderCheckout() {
  const { user, session: authSession } = useAuth();
  const { pet } = usePet();
  const location = useLocation();
  const navigate = useNavigate();
  const state = React.useMemo(() => {
    const linkedId = new URLSearchParams(location.search).get('id');
    if (linkedId) {
      const saved = restoreOrderState(null);
      return { generation_id: linkedId, quantity: saved.generation_id === linkedId ? saved.quantity : undefined };
    }
    return restoreOrderState(location.state as LocationState | null);
  }, [location.state, location.search]);
  const lastGenerationId = localStorage.getItem('lastGenerationId');
  const generationId = state.generation_id || lastGenerationId || undefined;
  const [quantity, setQuantity] = React.useState(Number.isInteger(state.quantity) && state.quantity! >= 1 && state.quantity! <= 99 ? state.quantity! : 1);
  const [resolvedName, setResolvedName] = React.useState<string | null>(null);
  const [orderNameOverride, setOrderNameOverride] = React.useState<string | null>(state.orderNameOverride || null);
  const [owner, setOwner] = React.useState<{ generationId: string; userId: string | null } | null>(null);
  const [modelImage, setModelImage] = React.useState<string | null>(state.screenshots?.angle1 || null);
  const [shipInstructionsPostcard, setShipInstructionsPostcard] = React.useState(false);
  const name = orderNameOverride || resolvedName || state.name || 'Your Model';
  const canRename = Boolean(generationId && user?.id && authSession?.access_token && owner?.generationId === generationId && owner.userId === user.id);
  const [mpdContent, setMpdContent] = React.useState<string | null>(null);
  const [draftId, setDraftId] = React.useState<string | null>(null);
  const [modelLoading, setModelLoading] = React.useState(false);
  const [quote, setQuote] = React.useState<OrderQuote | null>(state.priceData || null);
  const [quoteLoading, setQuoteLoading] = React.useState(false);
  const [quoteError, setQuoteError] = React.useState(false);
  const [quoteAttempt, setQuoteAttempt] = React.useState(0);
  const [missingOnly, setMissingOnly] = React.useState(false);
  const [selectedOrderIds, setSelectedOrderIds] = React.useState<number[]>();
  const quotedOrderIds = missingOnly ? selectedOrderIds : undefined;
  const offer = quote?.missing_parts;
  const chosenOrders = selectedOrderIds ?? offer?.orders?.map(order => order.id) ?? [];
  const useMissing = Boolean(missingOnly && offer);
  const allOwned = useMissing && offer?.missing_count === 0;
  const pricing = getOrderPricing(useMissing && offer?.order_pricing && quote
    ? { ...quote, order_pricing: offer.order_pricing } : allOwned ? null : quote);
  const postcardCents = shipInstructionsPostcard ? INSTRUCTIONS_POSTCARD_CENTS : 0;
  const totalCents = (pricing?.totalCents ?? 0) + postcardCents;
  const fullTotalCents = (pricing?.fullTotalCents ?? 0) + postcardCents;
  const [step, setStep] = React.useState(0);
  const [country, setCountry] = React.useState('');
  const quoteCountry = country || 'US';
  const regionRequired = shippingCountries.find(destination => destination.code === country)?.requiresRegion === true;
  const shippingDays = getShippingDays(country);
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
  const partsCount = useMissing ? offer?.missing_count : quote?.total_parts ?? (Array.isArray(state.parts_list) ? state.parts_list.reduce((sum, part) => sum + (Number.isFinite(part.quantity) ? part.quantity : 0), 0) : undefined);

  React.useEffect(() => { setQuote(null); setMissingOnly(false); setSelectedOrderIds(undefined); }, [generationId, user?.id]);

  React.useEffect(() => { setOrderNameOverride(state.orderNameOverride || null); }, [generationId, state.orderNameOverride]);

  React.useEffect(() => {
    // Only cache model/order data. Contact details and payment secrets stay in memory.
    try { localStorage.setItem('orderState', JSON.stringify({ ...state, name, quantity, orderNameOverride: orderNameOverride || undefined, priceData: quote ? { ...quote, missing_parts: undefined, ownership_unavailable: undefined } : undefined, generation_id: generationId })); } catch { /* Checkout still works without storage. */ }
  }, [state, quote, generationId, name, orderNameOverride, quantity]);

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
        const data = await GetPriceApiService.getPrice(generationId, token, quoteCountry, quantity, ...(quotedOrderIds ? [quotedOrderIds] : []));
        if (!getOrderPricing(data)) throw new Error('No valid quote');
        if (!disposed) setQuote(data);
      } catch {
        if (!disposed) { setQuote(null); setQuoteError(true); posthog.capture('order_checkout_error', { generation_id: generationId, stage: 'pricing' }); }
      } finally { if (!disposed) setQuoteLoading(false); }
    })();
    return () => { disposed = true; };
  }, [generationId, quoteCountry, authSession?.access_token, quoteAttempt, quantity, quotedOrderIds]);

  React.useEffect(() => {
    if (step > 0) {
      stepFocusRef.current?.focus({ preventScroll: true });
      stepFocusRef.current?.scrollIntoView?.({ block: 'start', behavior: 'smooth' });
    }
  }, [step]);

  // Fetch model content for 3D preview
  React.useEffect(() => {
    const controller = new AbortController();
    setResolvedName(null);
    setModelImage(state.screenshots?.angle1 || null);
    const fetchModelContent = async () => {
      if (!generationId) {
        // Try to get from localStorage as fallback
        const storedMpd = localStorage.getItem('MPD_CONTENT') || localStorage.getItem('lastMpdContent');
        if (storedMpd) {
          setMpdContent(storedMpd);
        }
        return;
      }

      setModelLoading(true);
      try {
        const generationData = await GetGenerationApiService.getGeneration(generationId, controller.signal);
        if (controller.signal.aborted) return;
        const fetchedName = generationData.name || generationData.prompt || state.name || "Your Model";
        setResolvedName(fetchedName);
        setDraftId(generationData.is_unverified_draft ? generationId : null);
        if (generationData.preview_image_url) setModelImage(generationData.preview_image_url);
        
        // Get MPD content from URL or convert LDR to MPD (same as GeneratedModel)
        let mpdContent: string | null = null;
        
        if (generationData.mpd_url && !generationData.is_unverified_draft) {
          try {
            const mpdResponse = await fetch(generationData.mpd_url, { signal: controller.signal });
            if (mpdResponse.ok) {
              mpdContent = await mpdResponse.text();
            }
          } catch (mpdError) {
            console.warn('Failed to fetch MPD from URL:', mpdError);
          }
        }
        
        // If no MPD from URL, try converting LDR to MPD
        if (!mpdContent && generationData.ldr_content) {
          try {
            const modelName = fetchedName;
            const authToken = (await supabase.auth.getSession()).data.session?.access_token;
            const mpdData = await LdrToMpdApiService.convertLdrToMpd(
              generationData.ldr_content,
              modelName,
              authToken
            );
            mpdContent = mpdData.mpd_content;
          } catch (mpdError) {
            console.warn('Failed to convert LDR to MPD:', mpdError);
          }
        }
        
        if (mpdContent && !controller.signal.aborted) {
          setMpdContent(mpdContent);
        }
      } catch (error) {
        if (controller.signal.aborted) return;
        console.error('Failed to fetch model content:', error);
        // Try localStorage as fallback
        const storedMpd = localStorage.getItem('MPD_CONTENT') || localStorage.getItem('lastMpdContent');
        if (storedMpd) {
          setMpdContent(storedMpd);
        }
      } finally {
        if (!controller.signal.aborted) setModelLoading(false);
      }
    };

    void fetchModelContent();
    return () => controller.abort();
  }, [generationId, state.name, state.screenshots?.angle1]);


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
        generationId, brickowlCartId: state.cart_id || localStorage.getItem('current_cart_id') || undefined,
        uiMode: 'elements' as const, shipInstructionsPostcard, petId: pet.id,
        shippingAddress, customerEmail: delivery.email.trim(),
        ...(country === 'AR' ? { argentinaTaxId: argentinaTaxId.replaceAll('-', '') } : {}),
        ...(country === 'AE' ? { deliveryPhone: compactPhone } : {}),
      };
      // Keep both the session and its mounted Stripe fields when merely reviewing delivery.
      // This fingerprint stays in memory and is never logged or persisted.
      const input = JSON.stringify({ request: { ...request, priceCents: undefined }, account: identity?.user?.id || null });
      if (!forceNew && session && sessionInputRef.current === input) {
        setStep(1);
        posthog.capture('order_step_changed', { generation_id: generationId, step: 'Payment', direction: 'forward', session_reused: true });
        return;
      }
      const data = await CreateCheckoutSessionApiService.createCheckoutSession(request, token);
      if (!data.client_secret || !(data.publishable_key || publishableKey)) throw new Error('Embedded payment unavailable');
      if (country === 'AR' && !data.argentina_tax_id_saved) throw new Error('Customs information could not be saved');
      if (data.price_data && !useMissing) setQuote(data.price_data);
      setPaymentNotice(session ? (forceNew ? 'Payment has been restarted. Please enter your payment details again.' : 'Your order or delivery details changed, so please enter your payment details again.') : null);
      sessionInputRef.current = input;
      setSession(data); setPromotion(null); setStep(1);
      posthog.capture('order_step_changed', { generation_id: generationId, step: 'Payment', direction: 'forward' });
    } catch (cause) {
      if (useMissing && (cause as { status?: number })?.status === 409) {
        setQuoteAttempt(value => value + 1);
        setError('Your purchased parts or price changed. Review the updated quote before continuing.');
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
      <Link to={getOrderReturnModelPath(state.generation_id, lastGenerationId)} aria-label="BrickBuilder AI home" className="checkout-brand"><BrickBuilderWordmark /></Link>
      <span className="checkout-header-secure"><LockKeyhole size={16} />Secure checkout</span>
    </div></header>
    <main className="checkout-main">
      <button type="button" className="checkout-model-back" onClick={() => {
        posthog.capture('order_back_to_model_clicked', { generation_id: generationId });
        navigate(getOrderReturnModelPath(state.generation_id, lastGenerationId));
      }}><ArrowLeft size={16} />Back to model</button>
      <div className="checkout-intro"><div><h1>Checkout</h1></div>
        <nav className="checkout-progress" aria-label="Checkout progress">{stepNames.map((title, index) =>
          <span key={title} className={index <= step ? 'is-current' : ''} aria-current={index === step ? 'step' : undefined}>
            <i>{index < step ? <Check size={12} /> : index + 1}</i>{title}
          </span>)}</nav>
      </div>
      {!generationId ? <section className="checkout-empty"><Package size={40} /><h2>Your kit starts with a model</h2><p>Choose or create a model to see your kit price and check out.</p><Link to="/" className="checkout-primary">Create a model<ArrowRight size={18} /></Link></section> :
      <div className="checkout-layout">
        <aside className="checkout-summary" aria-label="Order summary">
          <div className="checkout-summary-body">
            <p className="checkout-kit-eyebrow">YOUR CUSTOM KIT</p>
            <GenerationTitle key={generationId} variant="order" generationId={generationId} name={name}
              canEdit={canRename && step === 0 && !loading} saveLocally={!canRename && step === 0 && !loading}
              accessToken={authSession?.access_token} onSaved={savedName => {
                if (canRename) { setResolvedName(savedName); setOrderNameOverride(null); }
                else setOrderNameOverride(savedName);
              }} />
            <div className="checkout-preview">{modelLoading ? <div role="status" className="checkout-preview-message"><span className="checkout-spinner" />Loading your model…</div> : mpdContent ? <ThreeLDRViewer modelContent={mpdContent} modelName={name} showModelControls={false} onPreviewCaptured={setModelImage} /> : state.screenshots?.angle1 ? <img src={state.screenshots.angle1} alt={name} /> : <div className="checkout-preview-message"><Package size={40} /><span>Your custom brick kit</span></div>}</div>
            {draftId && draftId === generationId && <p className="mt-2 text-sm leading-relaxed text-amber-900">Unverified build. You’re ordering the parts as-is.</p>}
            <div className="checkout-summary-model">{partsCount ? <p>{partsCount.toLocaleString()} pieces</p> : null}<label className="checkout-quantity">Qty
              <select aria-label="Model quantity" value={quantity} disabled={loading || step > 0} onChange={event => {
                const next = Number(event.target.value);
                setQuote(null); setSession(null); setPromotion(null); setQuantity(next);
                posthog.capture('order_quantity_changed', { generation_id: generationId, quantity: next });
              }}>{Array.from({ length: 99 }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}</option>)}</select>
            </label></div>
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
                <div><dt>Standard shipping</dt><dd>{formatOrderPrice(pricing.shippingCents)}</dd></div>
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
          </div>
        </aside>
        <div className="checkout-flow" ref={stepFocusRef} tabIndex={-1}>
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
              <InstructionsPostcard key={generationId} modelContent={mpdContent} selected={shipInstructionsPostcard} onChange={setShipInstructionsPostcard} disabled={loading} modelName={name} modelImage={modelImage} generationId={generationId} />
              {error && <p className="checkout-error" role="alert">{error}</p>}
              <div className="checkout-actions"><button type="submit" className="checkout-primary" disabled={loading || !pricing || quoteLoading || (missingOnly && !offer)}>{loading ? 'Preparing payment…' : 'Continue to payment'}{loading ? <span className="checkout-spinner" /> : <ArrowRight size={19} />}</button></div>
            </form>
          </CheckoutStep>
          <CheckoutStep title="Payment" number={2} active={step === 1} complete={false} disabled={loading} onEdit={() => {}}>
            {paymentNotice && <p role="status">{paymentNotice}</p>}
            {session && pricing && <CheckoutPayment key={session.session_id} session={session} publishableKey={session.publishable_key || publishableKey} details={delivery} country={country} totalCents={totalCents} generationId={generationId} onBack={() => goToStep(0)} onRetry={() => { goToStep(0); void startPayment(undefined, true); }} onBusyChange={setLoading} onTotalChange={total => setPromotion({ totalCents: total, shipInstructionsPostcard })} />}
          </CheckoutStep></>}
        </div>
      </div>}
    </main>
    <footer className="checkout-footer"><a href="mailto:support@brickbuilder.ai">Need help?</a><Link to="/privacy">Privacy Policy</Link><Link to="/terms">Terms of Service</Link></footer>
  </div>;
}
