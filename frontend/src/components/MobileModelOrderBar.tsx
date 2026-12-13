import React, { useEffect, useRef } from 'react';
import { ArrowRight, X } from 'lucide-react';
import type { GetPriceResponse } from '../services/getPriceApi';
import { formatOrderPrice, getOrderPricing } from '../utils/orderCheckout';
import './MobileModelOrderBar.css';

interface Props {
  quote: GetPriceResponse | null;
  loading: boolean;
  updating: boolean;
  error: string | null;
  showOnDesktop?: boolean;
  onOrder: () => void;
  onDismiss: () => void;
  onHeightChange?: (height: number) => void;
}

export function MobileModelOrderBar({ quote, loading, updating, error, onOrder, onDismiss, onHeightChange, showOnDesktop = false }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const pricing = getOrderPricing(quote);
  const needsConversion = quote?.conversion_credits != null;
  const status = loading ? 'Checking parts…' : needsConversion ? (pricing ? 'Estimated after conversion' : 'Price after conversion')
    : error || !pricing ? 'Price unavailable right now' : `${quote?.total_parts.toLocaleString() ?? '—'} pieces`;
  useEffect(() => {
    if (!onHeightChange) return;
    const measure = () => onHeightChange(ref.current?.getBoundingClientRect().height ?? 0);
    measure();
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    if (ref.current) observer?.observe(ref.current);
    window.addEventListener('resize', measure);
    return () => { observer?.disconnect(); window.removeEventListener('resize', measure); onHeightChange(0); };
  }, [onHeightChange]);

  return <div ref={ref} className={`model-mobile-order${showOnDesktop ? ' model-mobile-order--all-screens' : ''}`} aria-label="Order your brick kit">
    <button type="button" className="model-mobile-order-dismiss" aria-label="Dismiss order banner" onClick={onDismiss}>
      <X size={18} aria-hidden="true" />
    </button>
    <div>{pricing && pricing.memberDiscountCents > 0 && <del className="model-mobile-original">{formatOrderPrice(pricing.fullPartSubtotalCents)}</del>}
      <strong>{loading ? 'Pricing…' : pricing ? formatOrderPrice(pricing.partSubtotalCents) : '—'}</strong>
      {pricing && pricing.memberDiscountCents > 0 && <span className="model-mobile-member">{pricing.memberDiscountPercent}% member savings on bricks</span>}
      <span>{status}{pricing && !loading && !error ? ' · before shipping' : ''}</span>
      {quote?.missing_parts && <span>or<br />buy just unowned parts for {formatOrderPrice(quote.missing_parts.parts_cents)} before shipping</span>}</div>
    <button type="button" aria-label="Order this model" className="model-order-button"
      disabled={loading || updating || !!error || (!pricing && !needsConversion)} onClick={onOrder}>
      Order my kit <ArrowRight size={18} aria-hidden="true" />
    </button>
  </div>;
}
