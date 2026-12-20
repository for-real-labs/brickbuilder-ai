import React, { useEffect, useRef, useState } from 'react';
import posthog from 'posthog-js';
import { ValidationReviewEmailApi, type ValidationReviewEmailStatus } from '../services/generationEmailApi';
import { startPolling } from '../utils/polling';

const messages = {
  pending: 'Email queued.',
  sent: 'Email sent. Support was copied.',
  failed: 'The email could not be delivered.',
};

export function ValidationReviewEmail({ id, initialStatus }: {
  id: string;
  initialStatus: ValidationReviewEmailStatus;
}) {
  const [status, setStatus] = useState(initialStatus);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const submitting = useRef(false);

  useEffect(() => {
    if (status !== 'pending') return;
    return startPolling(async signal => {
      const current = await ValidationReviewEmailApi.status(id, signal);
      if (!signal.aborted) setStatus(current);
    }, { intervalMs: 5000 }).stop;
  }, [id, status]);

  async function queue() {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    posthog.capture('pip_validation_review_email_clicked', { generation_id: id });
    try {
      const result = await ValidationReviewEmailApi.queue(id);
      setStatus(result);
      posthog.capture('pip_validation_review_email_queued', { generation_id: id, status: result });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not email the user. Try again.');
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  if (status !== 'ready') return <p role="status" className="text-sm">{messages[status]}</p>;

  return <div className="flex flex-wrap items-center gap-2">
    <button type="button" className="landing-action-button" disabled={busy} onClick={() => void queue()}>
      {busy ? 'Queuing email…' : 'Email user'}
    </button>
    {error && <span role="alert" className="break-words text-sm">{error}</span>}
  </div>;
}
