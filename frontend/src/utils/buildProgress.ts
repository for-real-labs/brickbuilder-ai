import { GENERATION_SUBSCRIPTION_MESSAGE } from './generationSubscription';

export const BUILD_FAILURE_MESSAGE = 'Oops! I couldn’t make your build. Please try again.';

export const GUEST_GENERATION_LIMIT_MESSAGE = 'You have used your 3 free guest generations. Sign in to keep building.';
export const GUEST_CREDITS_LIMIT_MESSAGE = 'Not enough guest credits for this build. Sign in for 75 free monthly credits.';
const LEGACY_GUEST_CREDITS_LIMIT_MESSAGE = 'Not enough lifetime guest credits for this build. Your free allowance is 75 credits: 3 All parts builds or 37 Basic builds, or a mix. Sign in for 75 free monthly credits.';

export function isGuestLimitMessage(message: string) {
  return message === GUEST_GENERATION_LIMIT_MESSAGE || message === GUEST_CREDITS_LIMIT_MESSAGE;
}

// Quota errors are actionable public messages; keep infrastructure errors generic.
export function buildFailureMessage(error: unknown): string {
  const message = error instanceof Error ? error.message : error;
  if (message === LEGACY_GUEST_CREDITS_LIMIT_MESSAGE || message === 'You have used your free Basic guest trial. Sign in for your remaining monthly credits, usable for Basic or All parts builds.') return GUEST_CREDITS_LIMIT_MESSAGE;
  if (typeof message === 'string' && message.startsWith('You have used your available credits.')) return 'You’re out of BrickBuilder credits.';
  if (message === GENERATION_SUBSCRIPTION_MESSAGE
    || message === 'Choose valid reference images within the supported size.'
    || message === 'The saved parts list is unavailable. Choose another parts list to continue.'
    || message === 'Could not load the saved parts list. Try again.'
    || message === 'This model has no saved geometry to edit.') return message;
  if (message === 'Generation cancelled. Your AI account was not charged.') return message;
  if (typeof message === 'string' && /^Add your (OpenAI|Claude|openai|anthropic) API key in AI billing settings, or (choose BrickBuilder credits|select BrickBuilder credits)\.$/.test(message)) return message;
  return typeof message === 'string' && (/^You have reached the daily limit of ([1-9]|[12][0-9]|30) generations\. Please wait until /.test(message)
    || /^AI builds are paused after [1-9]\d{0,2} failed or canceled attempts within 24 hours\. Please wait until /.test(message)
    || message === 'AI builds are temporarily paused while other builds finish. Please wait for a running build to finish before trying again. Your credits have not been charged for this request.'
    || isGuestLimitMessage(message)
    || message === 'You can have up to 3 generations running at a time. Wait for one to finish or cancel one before starting another.')
    ? message : BUILD_FAILURE_MESSAGE;
}

/** Condense the latest streamed activity; never display the full reasoning log. */
export function summarizeBuildProgress(notes: string, fallback = 'Planning your build'): string {
  const phrases = notes.slice(-4000).replace(/```[\s\S]*?(?:```|$)/g, '')
    .split(/\n+|[.!?]\s+/)
    .map(line => line.replace(/^[\s#>*\-]+/, '').replace(/[*_\x60]/g, '').trim())
    .filter(line => /[a-z]/i.test(line) && !/^[{\[\d]|^\s*"[^"\n]+"\s*:/.test(line));
  const latest = [...phrases].reverse().find(line => line.split(/\s+/).length >= 3) ?? phrases.at(-1);
  if (!latest) return fallback;
  const action = latest.match(/\b(?:checking|preparing|building|designing|adding|adjusting|choosing|coloring|colouring|connecting|refining|shaping|creating|placing|planning|reviewing|finishing|applying|assembling|packing|saving|rendering)\b.*$/i)?.[0] ?? latest;
  const summary = action.replace(/[.!…]+$/, '').split(/\s+/).slice(0, 8).join(' ').replace(/[,;:]$/, '');
  return summary.charAt(0).toUpperCase() + summary.slice(1);
}
