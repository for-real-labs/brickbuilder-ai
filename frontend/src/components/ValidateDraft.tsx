import React, { useRef, useState } from 'react';
import posthog from 'posthog-js';
import { NovaToBricksApiService } from '../services/novaToBricksApi';
import { getGeneratedModelPath } from '../utils/generationRoutes';

export function ValidateDraft({ id, ownerOnly = false }: { id: string; ownerOnly?: boolean }) {
  const submitting = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function validate() {
    if (submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    posthog.capture('pip_validation_requested', { generation_id: id });
    try {
      const revision = await NovaToBricksApiService.validateDraft(id);
      window.location.assign(getGeneratedModelPath(revision, true));
    } catch (cause) {
      submitting.current = false;
      setBusy(false);
      setError(cause instanceof Error ? cause.message : 'Unable to start validation.');
    }
  }

  return <span className="relative z-20 inline-flex flex-wrap items-center gap-2">
    <button type="button" disabled={busy || ownerOnly} onClick={validate} className="landing-action-button">
      {busy ? 'Starting…' : 'Validate'}
    </button>
    <small>{ownerOnly ? 'Only the build owner can validate' : '20 credits'}</small>
    {error && <span role="alert">{error}</span>}
  </span>;
}
