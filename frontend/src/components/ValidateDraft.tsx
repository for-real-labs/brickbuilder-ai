import React, { useId, useRef, useState } from 'react';
import { PromptPhotoEditor } from './PromptPhotoEditor';
import { encodeReferencePhoto } from '../utils/referencePhotos';
import './PipSuggestions.css';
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

  async function validate(guidance: string, files: File[]) {
    if (submitting.current) return;
    submitting.current = true;
    dialog.current?.close();
    setBusy(true);
    posthog.capture('pip_validation_requested', { ...properties, guidance_length: guidance.length, photo_count: files.length });
    try {
      const revision = guidance || files.length
        ? await PipAgentApiService.validateDraft(id, guidance, await Promise.all(files.map(encodeReferencePhoto)))
        : await PipAgentApiService.validateDraft(id);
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
        className="pip-ideas"
        onCancel={event => { event.preventDefault(); event.stopPropagation(); dismissConfirmation(); }}>
        <section>
          <h2 id={title}>Validate and repair</h2>
          <p id={description} className="mb-4 mt-2 text-sm leading-relaxed text-slate-600">
            What should the AI keep in mind during repairs? Add a note, up to four photos, or both. This is optional.
          </p>
          <PromptPhotoEditor key={id} validation prompt="" photos={[]} onBack={dismissConfirmation} onChoose={validate}>
            <p className="mt-3 text-xs leading-relaxed text-slate-600">
              {!canRepeat && 'You get one validation attempt per draft. '}
              If validation succeeds, you’ll use 20 credits. If it fails, your credits will be returned and the BrickBuilder AI team will review the model within 24 hours.
            </p>
          </PromptPhotoEditor>
        </section>
      </dialog>
    </div>}
  </div>;
}
