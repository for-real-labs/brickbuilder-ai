import { supabase } from '../lib/supabase';

const storageKey = 'brickbuilder:referral-visit';
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const lifetime = 30 * 24 * 60 * 60 * 1000;
type Attribution = { expires: number } & ({ id: string } | { referrer: string });
let memory: Attribution | undefined;
let pending: Promise<void> | undefined;

function savedAttribution(): Attribution | undefined {
  try {
    const value = JSON.parse(localStorage.getItem(storageKey) || 'null');
    if (Number.isFinite(value?.expires) && value.expires > Date.now()) {
      if (typeof value.id === 'string' && uuid.test(value.id)) return { id: value.id, expires: value.expires };
      if (typeof value.referrer === 'string' && uuid.test(value.referrer)) {
        return { referrer: value.referrer, expires: value.expires };
      }
    }
  } catch { /* Storage can be disabled; preserve attribution in this tab. */ }
  return memory && memory.expires > Date.now() ? memory : undefined;
}

function saveAttribution(value?: Attribution): void {
  memory = value;
  try {
    if (value) localStorage.setItem(storageKey, JSON.stringify(value));
    else localStorage.removeItem(storageKey);
  } catch { /* Use memory. */ }
}

/** Save the link before navigation and obtain a server receipt before creating an account. */
export function captureReferralLink(): Promise<void> {
  if (pending) return pending;

  let visit = savedAttribution();
  if (visit && 'id' in visit) return Promise.resolve();
  const referrer = new URLSearchParams(window.location.search).get('ref') || '';
  if (!visit) {
    if (!uuid.test(referrer)) return Promise.resolve();
    visit = { referrer, expires: Date.now() + lifetime };
    saveAttribution(visit);
  }

  const candidate = visit;
  pending = (async () => {
    try {
      const { data, error } = await supabase.rpc('begin_referral_visit', { p_referrer: candidate.referrer });
      if (error) return;

      const current = savedAttribution();
      if (!current || !('referrer' in current) || current.referrer !== candidate.referrer) return;
      if (typeof data === 'string' && uuid.test(data)) {
        saveAttribution({ id: data, expires: candidate.expires });
      } else if (data === null) {
        // The server rejected this sender. Allow a subsequent shared link to count.
        saveAttribution();
      }
    } catch { /* Retry from storage when the visitor starts signup. */ }
  })().finally(() => { pending = undefined; });
  return pending;
}

export async function referralSignupMetadata(): Promise<{ referral_visit?: string }> {
  if (pending) await pending;
  await captureReferralLink();
  const value = savedAttribution();
  return value && 'id' in value ? { referral_visit: value.id } : {};
}

/** OAuth returns to this browser; the server checks account age and confirmation. */
export async function claimPendingReferral(): Promise<void> {
  await pending;
  const value = savedAttribution();
  if (!value || !('id' in value)) return;
  try {
    const { error } = await supabase.rpc('claim_account_referral', { p_visit: value.id });
    if (error) return; // Retain the receipt for a retry after a network failure.
    const current = savedAttribution();
    if (current && 'id' in current && current.id === value.id) saveAttribution();
  } catch { /* Auth must continue even if attribution needs a later retry. */ }
}
