import React, { useEffect, useState } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import posthog from 'posthog-js';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';
import { authenticatedApiFetch } from '../services/apiFetch';
import { SEO } from '../components/SEO';
import { PaymentStatus } from '../components/checkout/PaymentStatus';

type Session = { paid: boolean; amount_total: number; currency: string };

function OrderResult({ sessionId, minifig }: { sessionId: string | null; minifig: boolean }) {
  const navigate = useNavigate();
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(!!sessionId);
  const [attempt, setAttempt] = useState(0);
  const done = () => navigate('/dashboard?tab=orders', { replace: true });

  useEffect(() => {
    if (!sessionId) return;
    const controller = new AbortController();
    const path = minifig ? 'minifig' : 'kit';
    const request = minifig ? fetch : authenticatedApiFetch;
    const url = `${BUILDER_API_BASE_URL}/${path}/checkout/${encodeURIComponent(sessionId)}`;
    void request(url, { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(result => { if (!controller.signal.aborted) setSession(result); })
      .catch(() => { /* An interrupted lookup is not proof that the payment failed. */ })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [attempt, sessionId, minifig]);

  if (loading) return <PaymentStatus phase="checking" />;
  if (session?.paid !== true) return <PaymentStatus phase="pending" onDone={done} onRetry={sessionId ? () => {
    posthog.capture('order_confirmation_retry_clicked');
    setLoading(true);
    setAttempt(value => value + 1);
  } : undefined} />;
  return <PaymentStatus phase="confirmed" onDone={done} receipt={{
    kind: 'order', item: minifig ? 'Custom minifig' : 'Custom brick order',
    detail: 'We’ll send tracking details when your order ships.',
    amount: session.amount_total, currency: session.currency,
  }} />;
}

export default function Success() {
  const [params] = useSearchParams();
  return <>
    <SEO title="Order status — BrickBuilder" description="Check your brick order." url="https://brickbuilder.ai/success" noIndex />
    <OrderResult key={params.toString()} sessionId={params.get('session_id')} minifig={params.get('product') === 'minifig'} />
  </>;
}
