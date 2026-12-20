import React, { useId, useRef, useState } from 'react';
import posthog from 'posthog-js';
import { DraftValidationConflict, PipAgentApiService } from '../services/pipAgentApi';
import type { DraftValidationStatus } from '../services/getGenerationApi';
import { draftValidationMessages } from '../utils/draftValidation';
import { getGeneratedModelPath } from '../utils/generationRoutes';

export function DraftValidationStatusMessage({ status, creditsReturned }: {
  status: DraftValidationStatus;
  creditsReturned?: boolean;
}) {
  return <span role="status" className="max-w-full break-words text-sm">
    {draftValidationMessages[status]}
    {(status === 'failed' || status === 'cancelled') && creditsReturned && ' Your validation credits were refunded.'}
  </span>;
}

export function ValidateDraft({ id, fork = false, status, creditsReturned, canRepeat = false }: {
  id: string; fork?: boolean; status?: DraftValidationStatus | null; creditsReturned?: boolean; canRepeat?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const description = useId();
  const submitting = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState('');
  const properties = { generation_id: id, shared_draft: fork };

  function openConfirmation() {
    setError('');
    dialog.current?.showModal();
    posthog.capture('pip_validation_confirmation_shown', properties);
  }

  function dismissConfirmation() {
    dialog.current?.close();
    posthog.capture('pip_validation_confirmation_dismissed', properties);
  }

  async function validate() {
    if (submitting.current) return;
    submitting.current = true;
    dialog.current?.close();
    setBusy(true);
    posthog.capture('pip_validation_requested', properties);
    try {
      const revision = await PipAgentApiService.validateDraft(id);
      window.location.assign(getGeneratedModelPath(revision, true));
    } catch (cause) {
      submitting.current = false;
      setBusy(false);
      if (cause instanceof DraftValidationConflict && !canRepeat) setConflict(cause.message);
      else setError(cause instanceof Error ? cause.message : 'Unable to start validation.');
    }
  }

  return <div className="space-y-2">
    {status && <DraftValidationStatusMessage status={status} creditsReturned={creditsReturned} />}
    {!status && conflict && <span role="status" className="max-w-full break-words text-sm">{conflict}</span>}
    {(canRepeat || (!status && !conflict)) && <div className="relative z-20 flex flex-wrap items-center gap-2">
      <button type="button" disabled={busy} onClick={openConfirmation} className="landing-action-button">
        {busy ? 'Starting…' : 'Validate'}
      </button>
      <small>{fork ? '20 credits · Creates your own copy' : '20 credits'}</small>
      {error && <span role="alert" className="break-words text-sm">{error}</span>}
      <dialog ref={dialog} aria-labelledby={title} aria-describedby={description}
        className="m-auto max-h-[85dvh] w-[min(28rem,calc(100%-2rem))] overflow-y-auto rounded-2xl bg-white p-5 shadow-xl backdrop:bg-slate-900/40 sm:p-6"
        onCancel={event => { event.preventDefault(); event.stopPropagation(); dismissConfirmation(); }}>
        <h2 id={title} className="text-lg font-semibold text-slate-900">Validate this draft?</h2>
        <p id={description} className="mt-3 text-sm leading-relaxed text-slate-600">
          {!canRepeat && 'You get one validation attempt per draft. '}
          If validation succeeds, you’ll use 20 credits. If it fails, your credits will be returned and the BrickBuilder AI team will review the model within 24 hours.
        </p>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <button type="button" className="landing-action-button" autoFocus onClick={dismissConfirmation}>Cancel</button>
          <button type="button" className="landing-action-button" onClick={() => void validate()}>Start validation</button>
        </div>
      </dialog>
    </div>}
  </div>;
}
