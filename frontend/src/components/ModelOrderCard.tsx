import React, { useState } from 'react';
import { ArrowRight, Package, Truck } from 'lucide-react';
import type { GetPriceResponse } from '../services/getPriceApi';
import { formatOrderPrice, getOrderPricing } from '../utils/orderCheckout';
import { MobileModelOrderBar } from './MobileModelOrderBar';
import './ModelOrderCard.css';

interface Props {
  quote: GetPriceResponse | null;
  loading: boolean;
  updating: boolean;
  error: string | null;
  onOrder: (source: 'card' | 'mobile_bar') => void;
  onResize?: () => void;
  onMobileDismiss?: () => void;
  showMobileBar?: boolean;
}

export function ModelOrderCard({ quote, loading, updating, error, onOrder, onResize, onMobileDismiss, showMobileBar = true }: Props) {
  const [mobileDismissed, setMobileDismissed] = useState(false);
  const pricing = getOrderPricing(quote);
  const needsConversion = quote?.conversion_credits != null;
  const unavailable = loading || updating || !!error || (!pricing && !needsConversion);
  const price = loading ? 'Pricing…' : pricing ? formatOrderPrice(pricing.partSubtotalCents) : '—';
  const status = loading ? 'Calculating your kit price…' : needsConversion ? (pricing ? 'Estimated after conversion' : 'Price available after conversion') : error || !pricing ? 'Price unavailable right now.' : null;

  return <>
    <section className="model-order-card" aria-label="Your brick kit">
      <div className="model-order-heading">
        <span className="model-order-icon"><Package size={20} aria-hidden="true" /></span>
        <div><h2>Bring it to life</h2><p>Your model, delivered to your door.</p></div>
      </div>
      <div className="model-order-price">
        <span className="model-order-total">{price}</span>
        <div className="model-order-price-details">
          {pricing && pricing.memberDiscountCents > 0 && <del className="model-order-original">{formatOrderPrice(pricing.fullPartSubtotalCents)}</del>}
          <span>{pricing ? 'USD + shipping' : ''}</span>
        </div>
      </div>
      {pricing && pricing.memberDiscountCents > 0 && <p className="model-member-discount">−{formatOrderPrice(pricing.memberDiscountCents)} {pricing.memberDiscountPercent}% subscriber discount</p>}
      {quote?.missing_parts && <p className="model-order-status">or<br />buy just unowned parts for {formatOrderPrice(quote.missing_parts.parts_cents)} before shipping</p>}
      {status && <p role="status" className="model-order-status">{status}</p>}
      {updating && <p role="status" className="model-order-status">Your kit will be ready to order when the update finishes.</p>}
      <button type="button" aria-label="Order my kit" className="model-order-button" disabled={unavailable} onClick={() => onOrder('card')}>
        Order my kit <ArrowRight size={19} aria-hidden="true" />
      </button>
      <div className="model-kit-details">
        {Boolean(quote?.total_parts) && <span><Package size={14} aria-hidden="true" />{quote?.total_parts.toLocaleString()} Pieces</span>}
        <span><Truck size={14} aria-hidden="true" />Delivery dates at checkout</span>
      </div>
      {onResize && <button type="button" className="model-resize-link" onClick={onResize} disabled={unavailable}>Adjust size &amp; price</button>}
    </section>
    {showMobileBar && !mobileDismissed && <MobileModelOrderBar quote={quote} loading={loading} updating={updating} error={error}
      onOrder={() => onOrder('mobile_bar')} onDismiss={() => { setMobileDismissed(true); onMobileDismiss?.(); }} />}
  </>;
}
