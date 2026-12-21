import { isAppleApp } from '../services/applePurchases';
import React, { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Coins, CreditCard, ArrowUpRight, RefreshCw } from 'lucide-react';
import posthog from 'posthog-js';
import { useAuth } from '../contexts/AuthContext';
import { useBilling } from '../contexts/BillingContext';
import { billingDate, CreditPacks } from '../components/BillingComponents';
import { PetAvatar } from '../components/PetCompanion';
import { PaymentStatus, type Receipt } from '../components/checkout/PaymentStatus';
import { BillingHeader } from '../components/BillingHeader';
import { PLAN_GENERATIONS } from '../utils/planDisplay';
import { LEGACY_MASTER_PLAN, type BillingAccount } from '../services/billingApi';

const paymentConfirmed = (account: BillingAccount | null) => account?.purchase_confirmed
  ?? account?.subscription_checkout_confirmed ?? false;

export default function BillingPage() {
  const { user } = useAuth();
  const { account, plans, enabled, busy, loading, error, sync, refresh, manage, signIn, openUpgrade, restore } = useBilling();
  const [params, setParams] = useSearchParams();
  const sessionId = params.get('session_id') ?? undefined;
  const [confirmation, setConfirmation] = useState<{ owner: string; receipt: Receipt } | null>(null);
  const receipt = confirmation && confirmation.owner === user?.id && !sessionId ? confirmation.receipt : null;
  const confirmed = !!receipt;
  const [confirming, setConfirming] = useState(Boolean(sessionId));
  const [attempt, setAttempt] = useState(0);

  const trackedTransaction = useRef<string | undefined>(undefined);
  const confirmCheckout = (result: BillingAccount | null) => {
    if (!user || !result || !paymentConfirmed(result)) return;
    const transactionId = result.subscription_transaction_id;
    if (transactionId && trackedTransaction.current !== transactionId) {
      trackedTransaction.current = transactionId;
      const page = window as Window & { dataLayer?: unknown[] };
      (page.dataLayer ??= []).push({ event: 'subscription_confirmed', transaction_id: transactionId });
    }
    const total = { amount: result.checkout_total, currency: result.checkout_currency };
    const planName = plans.find(p => p.key === result.plan_key)?.name;
    const summary: Receipt = result.purchase_confirmed ? {
      ...total, kind: 'credit', item: result.checkout_credits ? `${result.checkout_credits.toLocaleString()} credits` : 'Credit pack',
      detail: 'Use them on your next build. They never expire.',
    } : {
      ...total, kind: 'plan', item: planName ? `${planName} plan` : 'Monthly subscription',
      detail: `Plan active · ${result.monthly_credits.toLocaleString()} credits each month`,
    };
    setConfirmation({ owner: user.id, receipt: summary });
    posthog.capture(result.purchase_confirmed ? 'billing_credit_pack_confirmed' : 'billing_subscription_confirmed', { plan_key: result.plan_key });
    setParams({}, { replace: true });
  };
  useEffect(() => {
    if (!user || receipt) return;
    setConfirmation(null);
    let active = true;
    setConfirming(Boolean(sessionId));
    void sync(sessionId).then(result => {
      if (!active) return;
      setConfirming(false);
      if (!sessionId) return;
      confirmCheckout(result);
    });
    return () => { active = false; };
  }, [user?.id, sessionId, attempt]);
  const tester = account?.subscription_provider === 'external_tester';
  const apple = account?.subscription_provider === 'apple';
  const plan = plans.find(p => p.key === (apple ? account?.apple_plan : account?.plan_key)) ?? (account?.plan_key === 'master' ? LEGACY_MASTER_PLAN : undefined);
  const maxPlan = plan?.key === 'creator' || plan?.key === 'master';
  const labels: Record<string, string> = { pip_ideas: 'Pip idea previews', minifig_edit: 'Custom minifig edit', viewer_reply: 'Model viewer reply', referral: 'Account referral reward', purchase: 'Credits purchased', purchase_refund: 'Purchase refunded', welcome: 'Existing credits preserved', monthly: 'Monthly credits', upgrade: 'Plan upgrade', generation: 'AI build or edit', refund: 'Build credit returned' };
  return <div className="billing-page"><BillingHeader /><main className="billing-account-main">
    <div className="billing-account-title"><div><h1>Credits & billing</h1></div><PetAvatar state={confirmed ? 'celebrating' : 'idle'} /></div>
    {!sessionId && error && (enabled || account) && <div className="billing-error" role="alert">{error} <button onClick={() => { posthog.capture('billing_retry_clicked'); void refresh(); }}>Try again</button></div>}
    {confirmed && <p className="billing-confirmation" role="status">You’re all set. Your payment is confirmed and your credits are ready.</p>}
    {confirming && user && <PaymentStatus phase="checking" />}
    {receipt && user && <PaymentStatus phase="confirmed" receipt={receipt} onDone={() => setConfirmation(null)} />}
    {!confirming && user && sessionId && <p role="status">
      {error || 'Still waiting for payment confirmation. Your credits will appear after Stripe confirms payment.'}{' '}
      <button className="billing-text-link" onClick={() => {
        posthog.capture('billing_confirmation_retry_clicked');
        setAttempt(value => value + 1);
      }}>Check again</button>
    </p>}
    {!user ? <section className="billing-account-card"><h2>Your credits live with your account.</h2><p>Sign in to see your balance, receipts, and subscription.</p><button className="billing-primary" onClick={signIn}>Sign in</button></section>
      : !enabled && !account ? <p className="billing-launch-notice" role="status">Subscription checkout is temporarily unavailable.</p>
      : loading || !account ? <p role="status">{error ? 'Your account details will appear when billing reconnects.' : 'Loading your credits…'}</p> : <>
        <div className="billing-account-grid"><section className="billing-account-card"><div className="billing-card-label"><Coins size={18} /><span>AVAILABLE CREDITS</span></div>
          <p className="billing-big-balance">{account.credits_remaining}</p>
          {!apple && account.plan_key !== 'free' && <><div className="billing-balance-row"><span>Monthly credits</span><strong>{account.monthly_remaining} / {account.monthly_credits}</strong></div>
          <progress max={Math.max(1, account.monthly_credits)} value={account.monthly_remaining} aria-label="Monthly credits remaining" /></>}
          {!apple && account.plan_key !== 'free' && <p className="billing-muted">{account.trial_expires_at && account.period_end === account.trial_expires_at ? 'Trial credits expire' : account.cancel_at_period_end ? 'Paid credits expire' : 'Monthly credits reset'} {billingDate(account.period_end)}.</p>}
        </section><section className="billing-account-card"><div className="billing-card-label"><CreditCard size={18} /><span>YOUR PLAN</span></div>
          <h2 className="billing-account-plan">{plan?.name ?? 'No active plan'}{plan && <span>{tester ? 'Included with tester access' : apple ? 'Billed monthly by Apple' : `$${plan.monthly_cents / 100} / month`}</span>}</h2>
          {plan ? <p className="billing-plan-allowance">{plan.credits.toLocaleString()} credits each month. {PLAN_GENERATIONS[plan.key]} LEGO® generations per month.</p>
            : <p className="billing-plan-allowance">Subscribe to generate models with AI.</p>}
          {tester ? <p>{account.trial_expires_at ? <>Your trial ends on {billingDate(account.trial_expires_at)}. </> : null}No payment is required.</p> : apple ? <p>Paid features available through {billingDate(account.apple_expires_at!)}. Check renewal or cancellation in Apple subscription settings. Your unused Apple credits never expire.</p> : account.cancel_at_period_end ? <p className="billing-cancel-status">Subscription canceled. Your paid plan continues until {billingDate(account.period_end)}. You won’t be charged again.</p>
            : account.has_subscription ? <p>Renews monthly. Next billing date: {billingDate(account.period_end)}.</p> : null}
          {['past_due', 'unpaid', 'incomplete', 'paused'].includes(account.subscription_status) && <p role="status" className="billing-error">Your payment needs attention. Open billing to update your payment method.</p>}
          {(!tester || account.trial_expires_at) && <div className="billing-plan-actions"><button type="button" className="billing-primary" disabled={busy} onClick={() => {
            posthog.capture('billing_plan_action_clicked', { plan_key: plan?.key ?? 'free', action: maxPlan ? 'change' : 'upgrade' });
            openUpgrade(maxPlan ? 'billing_plan_change' : 'billing_plan_upgrade');
          }}>{account.trial_expires_at ? 'Continue plan' : maxPlan ? 'Change plan' : plan ? 'Upgrade plan' : 'Explore plans'}</button></div>}
          {account.has_subscription && !tester && <div className="billing-account-actions"><button className="billing-secondary" disabled={busy} onClick={() => void manage('manage')}>{apple ? 'Manage Apple subscription' : 'Manage billing & receipts'} <ArrowUpRight size={16} /></button>
            {!account.cancel_at_period_end && <button className="billing-cancel-button" disabled={busy} onClick={() => void manage('cancel')}>Cancel subscription</button>}</div>}
          {!tester && account.has_subscription && <p className="billing-muted">{apple ? 'Payments and cancellation are handled by Apple.' : 'Payments and cancellation are handled securely by Stripe.'}</p>}
        </section></div>
        <section className="billing-account-card billing-history"><div className="billing-history-heading"><h2>Credit history</h2><button type="button" aria-label="Refresh credit history" onClick={() => { posthog.capture('billing_history_refreshed'); void refresh(); }}><RefreshCw size={17} /></button></div>
          {account.history.length ? <div className="billing-table-wrap"><table><thead><tr><th>Activity</th><th>Date</th><th>Credits</th></tr></thead><tbody>
            {account.history.map(row => <tr key={row.id}><td>{labels[row.kind] ?? 'Credit adjustment'}<span>{row.kind === 'referral' ? 'Referral credits' : row.bucket === 'apple' ? 'Purchased credits' : row.bucket === 'bonus' ? 'Bonus credits' : 'Monthly credits'}</span></td><td>{billingDate(row.created_at)}</td><td className={row.amount > 0 ? 'billing-positive' : ''}>{row.amount > 0 ? '+' : ''}{row.amount}</td></tr>)}
          </tbody></table></div> : <p>Your builds and credit updates will appear here.</p>}
          <p className="billing-muted">Your 30 most recent credit updates.</p></section>
      </>}
    {isAppleApp() && <button className="billing-secondary" disabled={busy} onClick={() => void restore()}>Restore Apple purchases</button>}
    <CreditPacks source="billing" />
  </main></div>;
}
