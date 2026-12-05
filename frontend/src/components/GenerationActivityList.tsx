import { ValidateDraft } from './ValidateDraft';
import React from 'react';
import { NovaDraftDownload } from './NovaDraftDownload';
import { Box, CheckCircle2, Loader2, AlertCircle, Square, X } from 'lucide-react';
import { CancelGenerationButton } from './CancelGenerationButton';
import posthog from 'posthog-js';
import { GenerationActivity, isGenerationActive, isPreviewPending } from '../hooks/useGenerationActivity';
import { LlmPreviewLoader } from './LlmPreviewLoader';
import { inProcessAgent } from '../utils/buildingAgents';
import { LlmGenerationOutput } from './LlmGenerationOutput';
import { GenerationDuration } from './GenerationDuration';
import { GenerationElapsedTime } from './GenerationElapsedTime';
import { isAgentGeneration, isAllPartsAgentEndpoint } from '../utils/agentGeneration';
import { ResumeNovaButton } from './ResumeNovaButton';
import { getGeneratedModelPath } from '../utils/generationRoutes';
import { BUILD_DURATION_NOTICE, GetNotifiedButton } from './GetNotifiedButton';

export function GenerationActivityList({ generations, error, onOpen, onDismiss, onCancelled, onResumed, notificationPromptId, onNotificationPromptShown, buddyDialogue = false }: {
  generations: GenerationActivity[];
  error: string | null;
  onOpen: (id: string) => void;
  onDismiss?: (id: string) => void;
  onCancelled?: (id: string) => void;
  onResumed?: (sourceId: string, newId: string) => void;
  notificationPromptId?: string | null;
  onNotificationPromptShown?: () => void;
  buddyDialogue?: boolean;
}) {
  generations = generations.filter(generation => generation.status !== 'failed' || generation.isUnverifiedDraft || (isAllPartsAgentEndpoint(generation.endpoint) && generation.errorMessage?.includes('Download the unverified draft')));
  if (!generations.length && !error) return null;
  const activeCount = generations.filter(row => isGenerationActive(row.status)).length;
  return (
    <section aria-label="Your generations" className={buddyDialogue ? 'min-w-0 w-full text-left' : 'mx-auto mb-6 w-full max-w-4xl text-left'}>
      <div className="mb-4 px-1">
        <h2 className="text-lg font-semibold text-slate-900">Your generations{activeCount > 0 ? ` · ${activeCount} in progress` : ''}</h2>
        <p className="mt-1 text-sm text-slate-500">You can leave and come back. Your builds keep running.</p>
        {error && <p role="status" className="mt-2 text-sm text-amber-700">{error}</p>}
      </div>
      <div className={buddyDialogue ? 'grid min-w-0 grid-cols-1 gap-3' : 'grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3'}>
        {generations.map(generation => {
          const active = isGenerationActive(generation.status);
          const failed = generation.status === 'failed';
          const cancelled = generation.status === 'cancelled';
          const previewPending = isPreviewPending(generation);
          const agentGeneration = isAgentGeneration(generation.endpoint);
          const canOpen = active || generation.status === 'completed' || generation.isUnverifiedDraft;
          const title = generation.name || generation.prompt || 'Image reference';
          const openModel = () => {
            posthog.capture('landing_generation_opened', { generation_id: generation.id, status: generation.status });
            onOpen(generation.id);
          };
          const label = generation.status === 'queued' ? 'Queued'
            : generation.status === 'completed' ? 'Ready to build'
            : cancelled ? 'Generation cancelled' : failed ? 'Generation failed'
            : isAllPartsAgentEndpoint(generation.endpoint) ? 'Building your full set'
            : agentGeneration ? 'Designing bricks' : 'Building your model';
          return (
            <article key={generation.id} className={`relative min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm transition-colors ${canOpen ? 'hover:border-slate-400' : ''}`}>
              {!active && onDismiss && <button type="button" aria-label={`Dismiss ${title}`}
                className="absolute right-2 top-2 z-30 flex h-10 w-10 items-center justify-center rounded-full border border-slate-200 bg-white/95 text-slate-500 shadow-sm hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#f44336]"
                onClick={() => {
                  posthog.capture('landing_generation_dismissed', { generation_id: generation.id, status: generation.status });
                  onDismiss(generation.id);
                }}><X aria-hidden="true" className="h-4 w-4" /></button>}
              <div className={`relative overflow-hidden bg-slate-50 ${buddyDialogue ? 'h-24' : 'h-36'}`}>
                {previewPending
                  ? <div role="status" aria-label="Loading model preview" className="flex h-full items-center justify-center"><Loader2 aria-hidden="true" className="h-9 w-9 animate-spin text-slate-400" /></div>
                  : active && (agentGeneration || !generation.imageUrl)
                  ? <LlmPreviewLoader previewImageUrl={generation.imageUrl} compact />
                  : generation.imageUrl
                    ? <img src={generation.imageUrl} alt="" className="h-full w-full object-contain" />
                    : <div className="flex h-full items-center justify-center"><Box className="h-9 w-9 text-slate-300" /></div>}
              </div>
              <div className="p-4">
                <h3 className="break-words text-sm font-semibold text-slate-900">
                  {canOpen ? (
                    <a href={getGeneratedModelPath(generation.id)}
                      className="after:absolute after:inset-0 after:z-10 after:rounded-2xl after:content-[''] focus-visible:outline-none focus-visible:after:ring-2 focus-visible:after:ring-inset focus-visible:after:ring-[#f44336]"
                      onClick={event => {
                        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                        event.preventDefault();
                        openModel();
                      }}>{title}</a>
                  ) : title}
                </h3>
                {(!(active && agentGeneration) || buddyDialogue) && <p className={`mt-2 flex items-center gap-2 text-sm ${failed ? 'text-red-600' : 'text-slate-600'}`}>
                  {active ? <Loader2 aria-hidden="true" className="h-4 w-4 shrink-0 animate-spin" />
                    : cancelled ? <Square aria-hidden="true" className="h-4 w-4 shrink-0" />
                    : failed ? <AlertCircle aria-hidden="true" className="h-4 w-4 shrink-0" />
                    : <CheckCircle2 aria-hidden="true" className="h-4 w-4 shrink-0 text-green-600" />}
                  {label}
                </p>}
                {previewPending && <p className="mt-2 text-xs text-slate-500">Preparing preview…</p>}
                {generation.status === 'completed' && generation.previewWaitUntil && !previewPending && <p className="mt-2 text-xs text-slate-500">Preview unavailable. You can still view your model.</p>}
                {failed && generation.isUnverifiedDraft && <ValidateDraft id={generation.id} />}
                {failed && <p className="mt-2 break-words text-xs text-red-600">{generation.errorMessage || 'Please try generating this model again.'}</p>}
                {failed && isAllPartsAgentEndpoint(generation.endpoint) && generation.errorMessage?.includes('Download the unverified draft') && <NovaDraftDownload generationId={generation.id} />}
                {active && agentGeneration && !buddyDialogue && <LlmGenerationOutput generationId={generation.id} active />}
                {generation.status === 'completed' && <GenerationDuration seconds={generation.durationSeconds} />}
                {active && <GenerationElapsedTime startedAt={generation.createdAt} />}
                {active && <p className="mt-2 text-xs text-slate-500">{BUILD_DURATION_NOTICE}</p>}
                {active && (!buddyDialogue || !agentGeneration) && <GetNotifiedButton generationId={generation.id}
                  promptOnStart={notificationPromptId === generation.id} onPromptShown={onNotificationPromptShown} showLocalDuration={false} />}
                {active && <div className="relative z-20 w-fit"><CancelGenerationButton generationId={generation.id} onCancelled={() => onCancelled?.(generation.id)} /></div>}
                {(failed || cancelled) && generation.endpoint === 'novaToBricks' && !inProcessAgent(generation.buildingAgent) && onResumed &&
                  <div className="relative z-20 w-fit"><ResumeNovaButton generationId={generation.id} onResumed={id => onResumed(generation.id, id)} /></div>}
                {(generation.status === 'completed' || generation.isUnverifiedDraft) && <button type="button"
                  className="generation-view-model-pulse relative z-20 mt-3 min-h-10 w-full rounded-full border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#f44336] focus-visible:ring-offset-2"
                  onClick={openModel}>View model</button>}
              </div>
            </article>
          );
        })}
      </div>
    </section>
  );
}
