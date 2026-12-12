import posthog from 'posthog-js';
import React, { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowLeft, Box, Mail } from 'lucide-react';
import { useLocation, useNavigate } from 'react-router-dom';
import { getOrderReceipt, type GenerationWithOrder, type OrderReceipt } from '../services/getUserGenerationsApi';
import { GetGenerationApiService } from '../services/getGenerationApi';
import { LdrToMpdApiService } from '../services/ldrToMpdApi';
import { SUPPORT_EMAIL } from '../services/supportApi';
import { OrderStatusBadge } from './OrderStatusBadge';

const ModelViewer = lazy(() => import('./ThreeLDRViewer').then(module => ({ default: module.ThreeLDRViewer })));
const usd = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });

export function formatOrderAmount(amount?: string | null) {
  return amount != null && amount.trim() !== '' && Number.isFinite(Number(amount))
    ? usd.format(Number(amount)) : 'Unavailable';
}

function OrderModel({ model, name }: { model: GenerationWithOrder; name: string }) {
  const image = model.order?.preview_image_url || model.preview_image_url;
  const [broken, setBroken] = useState<string>();
  const [packed, setPacked] = useState<{ path?: string; content?: string }>();
  const [unavailable, setUnavailable] = useState(false);
  const useImage = Boolean(image && image !== broken);
  useEffect(() => {
    if (useImage) return;
    const controller = new AbortController();
    async function loadModel() {
      const generation = await GetGenerationApiService.getGeneration(model.id, controller.signal);
      if (generation.mpd_url) return { path: generation.mpd_url };
      if (generation.ldr_content) {
        const { mpd_content } = await LdrToMpdApiService.convertLdrToMpd(generation.ldr_content, name, undefined, controller.signal);
        return { content: mpd_content };
      }
      throw new Error('Missing model');
    }
    loadModel().then(result => {
      if (!controller.signal.aborted) setPacked(result);
    }).catch(() => {
      if (!controller.signal.aborted) setUnavailable(true);
    });
    return () => controller.abort();
  }, [useImage, model.id, name]);
  if (useImage) return <img src={image!} alt={name} onError={() => setBroken(image!)} className="h-full w-full object-contain p-5" />;
  if (packed) return <Suspense fallback={<span>Loading model…</span>}><ModelViewer modelPath={packed.path} modelContent={packed.content}
    modelName={name} presentation="model" animateModelBuild={false} showModelControls={false} showRuler={false} /></Suspense>;
  return <span className="flex flex-col items-center gap-2 text-sm text-slate-500"><Box aria-hidden="true" />
    {unavailable ? 'Model preview unavailable' : 'Loading model…'}</span>;
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className="flex items-baseline justify-between gap-4 py-3">
    <dt className="text-slate-600">{label}</dt><dd className="text-right font-medium text-slate-900">{children}</dd>
  </div>;
}

function Receipt({ receipt }: { receipt: OrderReceipt }) {
  const address = receipt.address;
  const postcard = receipt.postcard_included === false ? 'Not purchased' : receipt.postcard_included === null
    ? 'Unavailable' : receipt.postcard_cents === null ? 'Purchased · price unavailable' : `Purchased · ${usd.format(receipt.postcard_cents / 100)}`;
  return <div className="ph-no-capture ph-mask divide-y divide-slate-200">
    <section className="p-5 sm:px-7 sm:py-6">
      <h2 className="font-bold text-lg">Payment</h2>
      <dl className="divide-y divide-slate-100 text-sm">
        <Row label="Payment method">{receipt.payment_method || 'Unavailable'}</Row>
        {receipt.custom_minifig && receipt.items?.map(item => <Row key={item.name} label={item.name}>{usd.format(item.cents / 100)}</Row>)}
        <Row label={receipt.custom_minifig ? "Figure quantity" : "Kit quantity"}>{receipt.quantity}</Row>
        {!receipt.custom_minifig && <Row label="Instructions postcard">{postcard}</Row>}
        <div className="flex items-baseline justify-between gap-3 pt-4">
          <dt className="font-semibold">Amount paid</dt><dd className="text-2xl font-bold tracking-tight">{formatOrderAmount(receipt.amount_paid)}</dd>
        </div>
      </dl>
    </section>
    <section className="p-5 sm:px-7 sm:py-6">
      <h2 className="font-bold text-lg mb-3">Shipping address</h2>
      {address ? <address className="not-italic leading-relaxed text-sm text-slate-700 break-words">
        {receipt.recipient && <div className="font-semibold text-slate-900">{receipt.recipient}</div>}
        <div>{address.line1}</div>{address.line2 && <div>{address.line2}</div>}
        <div>{[address.city, address.state].filter(Boolean).join(', ')} {address.postal_code}</div>
        <div>{address.country}</div>
      </address> : <p className="text-sm text-slate-600">Shipping address unavailable.</p>}
    </section>
  </div>;
}

export function DashboardOrderDetails({ orderId, model }: { orderId: number; model?: GenerationWithOrder }) {
  const navigate = useNavigate();
  const location = useLocation();
  const heading = useRef<HTMLHeadingElement>(null);
  const [receipt, setReceipt] = useState<OrderReceipt>();
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => { heading.current?.focus(); }, []);
  useEffect(() => {
    if (!Number.isSafeInteger(orderId) || orderId <= 0) { setError('Order not found.'); return; }
    const controller = new AbortController();
    setError('');
    getOrderReceipt(orderId, controller.signal).then(result => {
      if (!controller.signal.aborted) setReceipt(result);
    }).catch(cause => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : 'Could not load your order details.');
    });
    return () => controller.abort();
  }, [orderId, attempt]);

  const order = model?.order;
  const name = order?.name?.trim() || model?.name?.trim() || order?.prompt?.trim() || 'Custom brick model';
  const date = order?.created_at && new Date(order.created_at);
  return <div className="mx-auto max-w-4xl text-slate-900">
    <button type="button" onClick={() => {
      posthog.capture('dashboard_order_back_clicked');
      if (location.state?.fromOrders) navigate(-1);
      else navigate('/dashboard?tab=orders', { replace: true });
    }}
      className="inline-flex items-center gap-2 py-2 mb-3 text-sm font-medium text-slate-600 hover:text-slate-950">
      <ArrowLeft size={17} aria-hidden="true" /> Back to orders
    </button>
    <div className="flex items-center gap-3 mb-5 flex-wrap">
      <h1 ref={heading} tabIndex={-1} className="text-2xl sm:text-3xl font-extrabold tracking-tight focus:outline-none">
        {Number.isSafeInteger(orderId) && orderId > 0 ? `Order #${orderId}` : 'Order details'}
      </h1>
      {order && <OrderStatusBadge order={order} />}
    </div>
    <div className="rounded-2xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      <div className={model ? 'grid md:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)]' : ''}>
        {model && <section className="p-5 sm:p-6 border-b md:border-b-0 md:border-r border-slate-200">
          <div className="aspect-square max-h-72 md:max-h-none bg-slate-50 rounded-xl overflow-hidden flex items-center justify-center">
            {order?.custom_minifig ? receipt?.sticker_sheet && <img src={receipt.sticker_sheet} alt="Your printed sticker sheet" className="object-contain w-full" /> : <OrderModel key={model.id} model={model} name={name} />}
          </div>
          <h2 className="font-bold text-lg mt-4 break-words">{name}</h2>
          {date && Number.isFinite(date.valueOf()) && <p className="text-sm text-slate-600 mt-1">Ordered {date.toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric' })}</p>}
        </section>}
        <div>
          {receipt && <Receipt receipt={receipt} />}
          {!receipt && !error && <p role="status" className="p-6 text-slate-600">Loading order details…</p>}
          {(error || receipt?.payment_lookup_failed) && <div role="alert" className="px-5 py-4 text-sm text-slate-700">
            {error || 'Some checkout details could not be loaded.'} <button type="button" onClick={() => { posthog.capture('dashboard_order_details_retried'); setAttempt(value => value + 1); }}
              className="underline font-semibold">Try again</button>
          </div>}
        </div>
      </div>
      <footer className="flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-slate-200 px-5 sm:px-7 py-4 text-sm">
        <Mail size={16} aria-hidden="true" /><span>Order support</span>
        <a className="font-semibold underline underline-offset-2" onClick={() => posthog.capture('dashboard_order_support_clicked')} href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>
      </footer>
    </div>
  </div>;
}
