import React, { useLayoutEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { Boxes, Coins, Package } from 'lucide-react';
import posthog from 'posthog-js';
import { BrickBuilderWordmark } from '../BrickBuilderWordmark';
import { BrickReader } from './BrickReader';
import './PaymentStatus.css';

export type Receipt = {
  kind: 'plan' | 'credit' | 'order';
  item: string;
  detail: string;
  amount?: number;
  currency?: string;
};

const titles = { plan: 'You’re ready to build!', credit: 'Credits added!', order: 'Order confirmed!' };
const icons = { plan: Boxes, credit: Coins, order: Package };

type Props = { phase: 'processing'; wallet?: boolean }
  | { phase: 'checking' }
  | { phase: 'confirmed'; receipt: Receipt; onDone: () => void }
  | { phase: 'pending'; onRetry?: () => void; onDone: () => void };

export function PaymentStatus(props: Props) {
  const panel = useRef<HTMLDivElement>(null);
  const receipt = props.phase === 'confirmed' ? props.receipt : null;
  const Icon = receipt && icons[receipt.kind];
  const wallet = props.phase === 'processing' && props.wallet;
  const pending = props.phase === 'pending';
  const title = receipt ? titles[receipt.kind] : pending ? 'Payment confirmation pending'
    : props.phase === 'processing' ? 'Processing your payment' : 'Confirming your payment';

  useLayoutEffect(() => {
    // A wallet may still own focus or be waiting on a second device. Keep
    // the animation passive until Stripe returns to the receipt page.
    if (wallet) return;
    // Keep Stripe's body-level authentication frames interactive during 3DS.
    const root = document.getElementById('root');
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    const inert = root?.inert;
    if (root) root.inert = true;
    document.body.style.overflow = 'hidden';
    panel.current?.focus({ preventScroll: true });
    return () => {
      if (root) root.inert = !!inert;
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    };
  }, [wallet]);

  const done = () => {
    if (!('onDone' in props)) return;
    posthog.capture(`${receipt?.kind ?? 'order'}_confirmation_done_clicked`, { confirmed: !!receipt });
    props.onDone();
  };
  return createPortal(<div className={`payment-status is-${props.phase}`} ref={panel} tabIndex={-1}
    role={wallet ? 'status' : 'dialog'} aria-labelledby="payment-status-title" onKeyDown={e => { if (e.key === 'Escape') done(); }}>
    <div className="payment-status-content">
      <BrickBuilderWordmark className="payment-wordmark" />
      {!pending && <BrickReader paid={!!receipt} />}
      <div aria-live="polite" aria-atomic="true">
        <h1 id="payment-status-title">{title}</h1>
        {!receipt && <p>{pending ? 'Check My Orders before trying another payment.' : 'Keep this page open while we check with Stripe.'}</p>}
      </div>
      {receipt && Icon && <div className="payment-receipt">
        <div className="payment-item"><span><Icon size={26}/></span><div><strong>{receipt.item}</strong><p>{receipt.detail}</p></div></div>
        {typeof receipt.amount === 'number' && <div className="payment-amount">Total paid<strong>
          {(receipt.amount / 100).toLocaleString('en-US', { style: 'currency', currency: receipt.currency || 'USD' })}
        </strong></div>}
      </div>}
      {pending && props.onRetry && <button type="button" onClick={props.onRetry}>Check again</button>}
      {'onDone' in props && <button type="button" className="payment-done" onClick={done}>{pending ? 'View my orders' : 'Done'}</button>}
    </div>
  </div>, document.body);
}
