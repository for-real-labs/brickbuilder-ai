import type { DraftValidationStatus } from '../services/getGenerationApi';
import { DraftValidationStatusMessage } from './ValidateDraft';
import React, { useEffect, useId, useRef } from 'react';
import { AlertTriangle } from 'lucide-react';
import posthog from 'posthog-js';

export function PipDraftNotice({ id, creditsReturned, validationStatus, validationCreditsReturned }: {
  id: string; creditsReturned?: boolean; validationStatus?: DraftValidationStatus | null;
  validationCreditsReturned?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const description = useId();
  const storageKey = `brickbuilder:pip-draft-notice:${id}`;

  useEffect(() => {
    try {
      if (sessionStorage.getItem(storageKey)) return;
    } catch { /* The notice works without browser storage. */ }
    dialog.current?.showModal();
    posthog.capture('pip_draft_notice_shown', { generation_id: id });
  }, [id, storageKey]);

  const close = () => {
    try { sessionStorage.setItem(storageKey, 'closed'); } catch { /* The dialog can still close. */ }
    dialog.current?.close();
    posthog.capture('pip_draft_notice_dismissed', { generation_id: id });
  };

  return <dialog ref={dialog} aria-labelledby={title} aria-describedby={description}
    className="pip-draft-notice m-auto max-h-[85dvh] w-[min(28rem,calc(100%-2rem))] overflow-y-auto rounded-2xl bg-white p-5 shadow-xl backdrop:bg-slate-900/40 sm:p-6"
    onCancel={event => { event.preventDefault(); event.stopPropagation(); close(); }}>
    <h2 id={title} className="flex items-start gap-2 text-lg font-semibold text-slate-900">
      <AlertTriangle aria-hidden="true" className="mt-1 size-5 shrink-0 text-red-600" />
      This build has unverified connections.
    </h2>
    <p id={description} className="mt-3 text-sm leading-relaxed text-slate-600">
      This model failed some checks. {creditsReturned && !validationStatus && 'Your credits have been returned. '}
      You can order the parts as-is, edit the model, or export it.
    </p>
    <div className="mt-5 flex flex-wrap items-center justify-end gap-2">
      {validationStatus && <DraftValidationStatusMessage status={validationStatus} creditsReturned={validationCreditsReturned} />}
      <button type="button" className="landing-action-button" autoFocus onClick={close}>Close</button>
    </div>
  </dialog>;
}
