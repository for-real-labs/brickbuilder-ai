import { authenticatedApiFetch } from './apiFetch';

const mode = import.meta.env.VITE_API_MODE || 'local';
const base = mode === 'local' ? (import.meta.env.VITE_LOCAL_API_URL || 'http://127.0.0.1:8002')
  : mode === 'railway_staging' ? (import.meta.env.VITE_RAILWAY_API_URL_STAGING || 'https://brickai-backend-staging.up.railway.app')
    : (import.meta.env.VITE_RAILWAY_API_URL || 'https://brickai-backend-production.up.railway.app');

async function request(id: string, init: RequestInit = {}) {
  const response = await authenticatedApiFetch(`${base}/generation/${encodeURIComponent(id)}/notification-email`, init);
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : 'Could not save your notification. Please try again.');
  }
  const data = await response.json();
  return { subscribed: data.subscribed === true,
    email: typeof data.email === 'string' && data.email.trim() ? data.email : null };
}

export const GenerationEmailApi = {
  status: (id: string, signal?: AbortSignal) => request(id, { signal }),
  subscribe: (id: string, email?: string) => request(id, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email }),
  }),
};

export type ValidationReviewEmailStatus = 'ready' | 'pending' | 'sent' | 'failed';

async function validationReview(id: string, init: RequestInit): Promise<ValidationReviewEmailStatus> {
  const response = await authenticatedApiFetch(`${base}/generation/${encodeURIComponent(id)}/validation-review-email`, init);
  const data = await response.json().catch(() => ({}));
  if (response.ok && ['ready', 'pending', 'sent', 'failed'].includes(data.status)) return data.status;
  throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not email the user. Try again.');
}

export const ValidationReviewEmailApi = {
  status: (id: string, signal: AbortSignal) => validationReview(id, { signal }),
  queue: (id: string) => validationReview(id, { method: 'POST' }),
};
