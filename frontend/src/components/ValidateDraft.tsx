import React, { useRef, useState } from 'react';
import posthog from 'posthog-js';
import { DraftValidationConflict, NovaToBricksApiService } from '../services/novaToBricksApi';
import type { DraftValidationStatus } from '../services/getGenerationApi';
import { getGeneratedModelPath } from '../utils/generationRoutes';

const messages: Record<DraftValidationStatus, string> = {
  in_progress: 'Validation is already in progress.',
  completed: 'Validation has already completed for this draft.',
  cancelled: 'The validation attempt was cancelled.',
  failed: 'Validation failed. The BrickBuilder AI team will review this model within 24 hours.',
};

export function ValidateDraft({ id, fork = false, status, creditsReturned }: {
  id: string; fork?: boolean; status?: DraftValidationStatus | null; creditsReturned?: boolean;
}) {
  const submitting = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState('');

  async function validate() {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    posthog.capture('pip_validation_requested', { generation_id: id, shared_draft: fork });
    try {
      const revision = await NovaToBricksApiService.validateDraft(id);
      window.location.assign(getGeneratedModelPath(revision, true));
    } catch (cause) {
      if (cause instanceof DraftValidationConflict) setConflict(cause.message);
      else submitting.current = false;
      setBusy(false);
      if (!(cause instanceof DraftValidationConflict)) setError(cause instanceof Error ? cause.message : 'Unable to start validation.');
    }
  }

  if (status || conflict) return <span role="status" className="max-w-full break-words text-sm">
    {status ? messages[status] : conflict}
    {status === 'failed' && creditsReturned && ' Your validation credits were refunded.'}
  </span>;

  return <span className="relative z-20 inline-flex flex-wrap items-center gap-2">
    <button type="button" disabled={busy} onClick={validate} className="landing-action-button">
      {busy ? 'Starting…' : 'Validate'}
    </button>
    <small>{fork ? '20 credits · Creates your own copy' : '20 credits'}</small>
    {error && <span role="alert">{error}</span>}
  </span>;
}
