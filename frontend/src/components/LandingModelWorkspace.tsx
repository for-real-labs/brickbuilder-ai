import { FreestandingNotice } from './FreestandingNotice';
import { allPartsAgentEndpoint } from '../utils/buildingAgents';
import { isImportedModel } from '../utils/agentGeneration';
import { ValidateDraft } from './ValidateDraft';
import { ValidationReviewEmail } from './ValidationReviewEmail';
import React, { useCallback, useEffect, useId, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, BookOpen, ChevronLeft, ExternalLink, Maximize2, Minimize2, Ruler } from 'lucide-react';
import posthog from 'posthog-js';
import type { LandingModel } from '../hooks/useLandingModel';
import { useLocalModelTransfer } from '../hooks/useLocalModelTransfer';
import { useMediaQuery } from '../hooks/useMediaQuery';
import { LandingModelOrdering } from './LandingModelOrdering';
import { LandingPreviousEdits } from './LandingPreviousEdits';
import { useManualRecolor } from './ManualRecolor';
import { LandingCommunityAction } from './LandingCommunityAction';
import { PipDraftNotice } from './PipDraftNotice';
import { ModelShareMenu } from './ModelShareMenu';
import { SaveModelButton } from './SaveModelButton';
import { GenerationTitle } from './GenerationTitle';
import { LdrawGenerationAnimation } from './LdrawGenerationAnimation';
import { useGenerationNotifications } from '../contexts/GenerationNotificationsContext';
import { useBilling } from '../contexts/BillingContext';
import { PaidFeatureLock } from './PaidFeatureDialog';
import { InstructionsLoading } from './InstructionsLoading';
import { InstructionsViewer } from '../pages/InstructionsPage';
import { ThreeLDRViewer, type CameraState } from './ThreeLDRViewer';
import './LandingModelWorkspace.css';

const MOBILE_VIEWPORT = '(max-width: 767px)';

type ViewerCollapseSource = 'back_button' | 'escape' | 'viewer_toolbar';

export function modelEditSuggestion(model: LandingModel): string {
  const name = model.generation.name?.trim() || model.generation.prompt?.trim() || 'model';
  const example = model.generation.example_edit_prompt?.trim();
  return example || `Change the colors of the ${name}`;
}

export function LandingModelWorkspace({ model, busy, animateModelBuild = true, loadingModelLink = false, onRetryModelLink, pendingEdit = false, building = false, composerFocused = false, editFocused = false, onOrderBarHeightChange, canRename = false, accessToken, onRenameRequest, onNameSaved, onViewPreviousEdit, onRecolorSaved, historyId, onNoVersion, onConvertKit, createNew, children }: {
  model: LandingModel | null;
  busy: boolean;
  animateModelBuild?: boolean;
  loadingModelLink?: boolean;
  onRetryModelLink?: (generationId: string) => void;
  pendingEdit?: boolean;
  building?: boolean;
  composerFocused?: boolean;
  editFocused?: boolean;
  onOrderBarHeightChange?: (height: number) => void;
  canRename?: boolean;
  accessToken?: string;
  onRenameRequest?: () => void;
  onNameSaved?: (id: string, name: string) => void;
  onRecolorSaved?: (id: string) => void;
  onViewPreviousEdit?: (id: string, historyId?: string) => void;
  historyId?: string;
  onNoVersion?: () => void;
  onConvertKit?: () => void;
  createNew?: React.ReactNode;
  children: React.ReactNode;
}) {
  const generation = model?.generation;
  const generationId = generation?.generation_id;
  const recolor = useManualRecolor(generationId, onRecolorSaved ?? onViewPreviousEdit);
  const camera = useRef<{ id?: string; view: CameraState }>();
  const cameraChanged = useCallback((view: CameraState) => { camera.current = { id: generationId, view }; }, [generationId]);
  const unverified = Boolean(generation?.is_unverified_draft);
  const pipDraft = unverified && (generation?.endpoint === 'pipModelCall'
    || (generation?.building_agent && allPartsAgentEndpoint(generation.building_agent) === 'pipModelCall'));
  const sharedDraft = Boolean(generation?.is_shared_draft);
  const modelName = generation?.name || generation?.prompt || (sharedDraft ? 'Shared draft' : 'My model');
  const transfer = useLocalModelTransfer(generationId);
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedInstructionsId = searchParams.get('instructions') === '1' ? searchParams.get('id') : null;
  const linkedStep = searchParams.get('step');
  const { markViewed } = useGenerationNotifications();
  const { getFeatureAccess, requireFeature } = useBilling();
  const featureAccess = getFeatureAccess('instructions', generationId ?? requestedInstructionsId);
  const promptedInstructions = useRef<string | null>(null);
  const [readyId, setReadyId] = useState<string | null>(null);
  const [dismissedOrderId, setDismissedOrderId] = useState<string | null>(null);
  const preview = useRef<{ id: string; png: string } | null>(null);
  const stage = useRef<HTMLDivElement>(null);
  const stageId = useId();
  const [instructionsId, setInstructionsId] = useState<string | null>(null);
  const lastInstructionStep = useRef<{ id: string; step: number } | null>(null);
  const mobile = useMediaQuery(MOBILE_VIEWPORT);
  const [showRuler, setShowRuler] = useState(!mobile);
  const [section, setSection] = useState<{ id: string; height: number }>();
  const sectionHeight = section?.id === generationId ? section?.height : undefined;
  const [viewerExpanded, setExpanded] = useState(false);
  const expandButton = useRef<HTMLButtonElement>(null);
  const instructionsButton = useRef<HTMLButtonElement>(null);
  const backButton = useRef<HTMLButtonElement>(null);
  const focusMobileBack = useCallback((button: HTMLButtonElement | null) => button?.focus({ preventScroll: true }), []);
  const collapseRef = useRef<(source: ViewerCollapseSource) => void>(() => {});
  const showingInstructions = !editFocused && featureAccess === 'allowed' && !pendingEdit && generationId === requestedInstructionsId;
  const loadingInstructions = !model && loadingModelLink && Boolean(requestedInstructionsId) && featureAccess === 'allowed';
  const [linkAttempt, setLinkAttempt] = useState(0);
  const [linkTimedOut, setLinkTimedOut] = useState(false);
  useEffect(() => {
    setLinkTimedOut(false);
    if (!loadingInstructions) return;
    const timeout = window.setTimeout(() => setLinkTimedOut(true), 30_000);
    return () => window.clearTimeout(timeout);
  }, [loadingInstructions, requestedInstructionsId, linkAttempt]);

  const mobileInstructions = mobile && (showingInstructions || loadingInstructions);
  const expanded = !editFocused && (viewerExpanded || mobileInstructions || loadingInstructions
    || (showingInstructions && instructionsId !== generationId));
  const expandLabel = showingInstructions ? (expanded ? 'Exit expanded instructions' : 'Expand instructions') : 'Expand 3D viewer';
  useEffect(() => {
    setInstructionsId(id => id === generationId ? id : null);
    setExpanded(false);
  }, [generationId]);
  useEffect(() => {
    if (!showingInstructions || !generationId || instructionsId === generationId) return;
    setInstructionsId(generationId);
    setExpanded(true);
    posthog.capture('landing_model_view_expanded', {
      generation_id: generationId, view: 'instructions', source: 'url',
    });
  }, [showingInstructions, generationId, instructionsId]);
  const setInstructionUrl = useCallback((step: number | null | undefined) => {
    if (!generationId && !(step === null && requestedInstructionsId)) return;
    if (typeof step === 'number' && requestedInstructionsId === generationId && linkedStep === String(step)) return;
    setSearchParams(current => {
      const next = new URLSearchParams(current);
      if (step === null) {
        next.delete('instructions');
        next.delete('step');
      } else if (generationId) {
        next.set('id', generationId);
        next.set('instructions', '1');
        if (step === undefined) next.delete('step');
        else next.set('step', String(step));
      }
      return next;
    }, { replace: true, ...(historyId && { state: { forkHistoryId: historyId } }) });
  }, [generationId, historyId, requestedInstructionsId, linkedStep, setSearchParams]);
  const onInstructionStepChange = useCallback((step: number) => {
    if (!generationId || !showingInstructions) return;
    lastInstructionStep.current = { id: generationId, step };
    setInstructionUrl(step);
  }, [generationId, showingInstructions, setInstructionUrl]);
  useEffect(() => {
    if (generation && requestedInstructionsId === generation.generation_id && featureAccess !== 'allowed'
      && featureAccess !== 'loading' && promptedInstructions.current !== generation.generation_id) {
      promptedInstructions.current = generation.generation_id;
      requireFeature('instructions', 'instructions_link', generation.generation_id);
    }
  }, [generation?.generation_id, requestedInstructionsId, featureAccess, requireFeature]);
  useEffect(() => {
    if (!expanded) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && (!mobile || !event.defaultPrevented) && !document.querySelector('.landing-community-dialog[open], .landing-previous-edits-dialog[open], .pip-draft-notice[open]')) { event.preventDefault(); collapseRef.current('escape'); }
    };
    document.addEventListener('keydown', onKeyDown);
    if (!mobileInstructions) backButton.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = previousOverflow;
      (mobileInstructions ? instructionsButton : expandButton).current?.focus();
    };
  }, [expanded, generationId, mobile, mobileInstructions]);
  const collapse = (source: ViewerCollapseSource) => {
    posthog.capture('landing_model_view_collapsed', {
      generation_id: generationId ?? requestedInstructionsId, view: showingInstructions || loadingInstructions ? 'instructions' : 'model', source,
    });
    setExpanded(false);
    if (loadingInstructions || mobileInstructions || (showingInstructions && source === 'back_button' && window.matchMedia('(min-width: 900px)').matches)) {
      setInstructionUrl(null);
    }
  };
  useEffect(() => { collapseRef.current = collapse; });
  useEffect(() => {
    const element = stage.current;
    if (!element) return;
    // Let the viewer handle rotation/zoom without passing gestures to the page.
    // Instruction navigation, the parts list and the controls help keep their normal scrolling.
    const preventPageScroll = (event: Event) => {
      const target = event.target;
      if (target instanceof Element && target.closest('.landing-recolor-palette')) return;
      if (element.dataset.view === 'instructions') {
        if (!(target instanceof Element) || !target.closest('.instructions-canvas')
          || target.closest('.instructions-controls-help-panel')) return;
      }
      if (event.cancelable) event.preventDefault();
      event.stopPropagation();
    };
    element.addEventListener('touchmove', preventPageScroll, { passive: false });
    element.addEventListener('wheel', preventPageScroll, { passive: false });
    return () => {
      element.removeEventListener('touchmove', preventPageScroll);
      element.removeEventListener('wheel', preventPageScroll);
    };
  }, [generation?.generation_id]);
  const orderable = isImportedModel(generation?.endpoint) ? Boolean(onConvertKit) : generation?.orderable !== false;
  useEffect(() => {
    if (unverified || !generation || readyId !== generation.generation_id || busy) return;
    let cancelled = false;
    let retry: ReturnType<typeof setTimeout>;
    const acknowledge = async () => {
      try { await markViewed(readyId); }
      catch { if (!cancelled) retry = setTimeout(acknowledge, 5000); }
    };
    void acknowledge();
    return () => { cancelled = true; clearTimeout(retry); };
  }, [generation?.generation_id, readyId, busy, markViewed, unverified]);
  const mobileBackButton = mobileInstructions ? <button ref={focusMobileBack} type="button" className="instructions-mobile-back"
    onClick={() => collapse('back_button')}>
    <ChevronLeft size={18} aria-hidden="true" />Back
  </button> : undefined;
  const backToModelButton = (showingInstructions || loadingInstructions) && !mobile && <button type="button" className="instructions-heading-button" disabled={busy && !loadingInstructions}
    aria-controls={stageId} onClick={() => {
      posthog.capture('landing_model_3d_view_clicked', { generation_id: generationId ?? requestedInstructionsId, source: 'instructions_header' });
      setInstructionUrl(null);
      (expanded ? backButton : expandButton).current?.focus();
    }}>Back to model</button>;
  const retryModelLink = () => {
    if (!requestedInstructionsId) return;
    posthog.capture('instructions_retry_clicked', { generation_id: requestedInstructionsId, source: 'landing', phase: 'model_link' });
    setLinkAttempt(attempt => attempt + 1);
    onRetryModelLink?.(requestedInstructionsId);
  };
  const reviewEmailStatus = generation?.validation_review_email_status;
  const validation = generation && !busy && !pendingEdit && (pipDraft || reviewEmailStatus) && (
    <div className="mt-2" role="group" aria-label="Draft validation">
      {pipDraft ? <ValidateDraft key={generation.generation_id} id={generation.generation_id} fork={sharedDraft}
        status={generation.validation_status} creditsReturned={generation.validation_credits_returned}
        canRepeat={generation.can_repeat_validation} />
        : reviewEmailStatus && <ValidationReviewEmail key={generation.generation_id}
          id={generation.generation_id} initialStatus={reviewEmailStatus} />}
    </div>
  );

  return <>
    {loadingInstructions && <dialog open className="landing-model-panel" data-expanded="true" data-view="instructions"
      aria-label="Expanded instructions" onCancel={event => { event.preventDefault(); collapse('escape'); }}>
      <section className="landing-model-workspace" data-view="instructions" aria-label="Your model workspace">
        <div id={stageId} className="landing-model-stage" data-view="instructions" aria-label="Instructions viewer">
          <InstructionsLoading embedded backToModelButton={backToModelButton} mobileBackButton={mobileBackButton}
            error={linkTimedOut ? 'Loading the model took too long.' : undefined} onRetry={retryModelLink} />
        </div>
      </section>
    </dialog>}
    {!model && building && !loadingInstructions && <section className="landing-generation-workspace" aria-label="Build progress workspace">
      <LdrawGenerationAnimation />
    </section>}
    {unverified && !sharedDraft && generationId && !pendingEdit && <PipDraftNotice key={generationId} id={generationId} creditsReturned={generation?.credits_returned} validationStatus={generation?.validation_status} validationCreditsReturned={generation?.validation_credits_returned} />}
    {model && generation && <div className={`landing-model-layout${orderable ? ' landing-model-layout--orderable' : ''}`}>
    <dialog open className="landing-model-panel"
      data-expanded={expanded} data-view={showingInstructions ? 'instructions' : 'model'}
      role={expanded ? 'dialog' : 'region'}
      aria-label={expanded ? (showingInstructions ? 'Expanded instructions' : 'Expanded 3D viewer') : 'Model preview'}
      onCancel={event => { event.preventDefault(); collapse('escape'); }}>
      {!editFocused && !showingInstructions && (!pendingEdit || createNew) && <div className="landing-model-title-row">
        {createNew && <div className="landing-model-create-new">{createNew}</div>}
        {!pendingEdit && <GenerationTitle key={generation.generation_id} variant="viewer"
          name={modelName} generationId={generation.generation_id}
          canEdit={canRename && !busy} accessToken={accessToken} onEditRequest={onRenameRequest}
          onSaved={name => onNameSaved?.(generation.generation_id, name)} />}
      </div>}
      {!pendingEdit && !showingInstructions && <FreestandingNotice content={generation.ldr_content || model.content} />}
      <section className="landing-model-workspace" data-view={pendingEdit ? 'building' : showingInstructions ? 'instructions' : 'model'} aria-label="Your model workspace">
        <div ref={stage} id={stageId} className="landing-model-stage" data-recolor={recolor.active || undefined} data-view={pendingEdit ? 'building' : showingInstructions ? 'instructions' : 'model'} aria-label={pendingEdit ? 'Building your edited model' : showingInstructions ? 'Instructions viewer' : '3D model viewer'}>
          {pendingEdit ? <LdrawGenerationAnimation /> : <>
            {!showingInstructions && <ThreeLDRViewer key={recolor.active ? recolor.source : generation.generation_id} modelContent={recolor.active ? recolor.content ?? model.content : model.content}
              recolorPartCount={recolor.active ? recolor.partCount : undefined}
              recolorOverrides={recolor.active ? recolor.overrides : undefined}
              selectedRecolorPart={recolor.active ? recolor.selected : null}
              onRecolorPartSelect={recolor.active && recolor.partCount ? recolor.select : undefined}
              initialCameraState={recolor.active && camera.current?.id === generationId ? camera.current?.view : undefined}
              onCameraChange={cameraChanged} preserveOrientation={recolor.active} autoRotate={!recolor.active}
              onModelLoaded={() => setReadyId(generation.generation_id)}
              onPreviewCaptured={png => { preview.current = { id: generation.generation_id, png }; }}
              modelName={modelName} generationId={generation.generation_id}
              animateModelBuild={!recolor.active && animateModelBuild && instructionsId !== generation.generation_id} showModelControls={false}
              showRuler={!editFocused && !recolor.active && showRuler} sectionHeight={editFocused || recolor.active ? undefined : sectionHeight} />}
            {!showingInstructions && recolor.controls}
            {!mobile && !showingInstructions && recolor.palette}
            {featureAccess === 'allowed' && (showingInstructions || instructionsId === generation.generation_id) &&
              <div className="landing-instructions-view" hidden={!showingInstructions}>
                <InstructionsViewer key={generation.generation_id} generationId={generation.generation_id} generation={generation}
                  initialStep={linkedStep === null ? undefined : Number(linkedStep)} onStepChange={onInstructionStepChange} embedded active={showingInstructions}
                  backToModelButton={backToModelButton} mobileBackButton={mobileBackButton} />
              </div>}
          </>}
        </div>
        {unverified && !pendingEdit && <span className="landing-unverified-badge">
          <AlertTriangle size={14} aria-hidden="true" />Unverified build
        </span>}
        {!unverified && !transfer.local && !editFocused && !pendingEdit && !busy && !showingInstructions &&
          <SaveModelButton key={generation.generation_id} generationId={generation.generation_id} />}
        {!editFocused && !pendingEdit && !recolor.active && <div className="landing-model-toolbar">
          <div className="landing-view-controls">
          {!showingInstructions && <button type="button" className="landing-action-button"
            aria-pressed={sectionHeight !== undefined} onClick={() => {
              setSection(sectionHeight === undefined ? { id: generation.generation_id, height: 100 } : undefined);
              posthog.capture('landing_model_section_toggled', { generation_id: generation.generation_id, enabled: sectionHeight === undefined });
            }}>Section</button>}
          {!showingInstructions && <button type="button" className="landing-action-button landing-ruler-toggle"
            aria-label={showRuler ? 'Hide ruler' : 'Show ruler'} title={showRuler ? 'Hide ruler' : 'Show ruler'}
            aria-pressed={showRuler} aria-controls={stageId} onClick={() => {
              setShowRuler(!showRuler);
              posthog.capture('landing_model_ruler_toggled', {
                generation_id: generation.generation_id, visible: !showRuler, source: 'viewer_toolbar',
              });
            }}>
            <span className="landing-ruler-icon"><Ruler size={18} aria-hidden="true" />
              {!showRuler && <svg className="landing-ruler-slash" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M3 21 21 3" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              </svg>}
            </span>
          </button>}
          <button ref={expandButton} type="button" className="landing-action-button landing-view-expand" hidden={expanded && (!showingInstructions || mobile)}
            aria-label={expandLabel} title={expandLabel} aria-expanded={expanded} aria-haspopup={expanded ? undefined : 'dialog'}
            onClick={() => {
              if (expanded) {
                collapse('viewer_toolbar');
                return;
              }
              posthog.capture('landing_model_view_expanded', {
                generation_id: generation.generation_id, view: showingInstructions ? 'instructions' : 'model', source: 'viewer_footer',
              });
              setExpanded(true);
            }}>
            {expanded ? <Minimize2 size={18} aria-hidden="true" /> : <Maximize2 size={18} aria-hidden="true" />}
          </button>
          </div>
        </div>}
        {!unverified && !editFocused && !pendingEdit && !busy && !showingInstructions && !recolor.active && !isImportedModel(generation.endpoint) && <div className="landing-model-share landing-model-share-overlay">
            <ModelShareMenu generationId={generation.generation_id} modelName={modelName} placement="above" />
          </div>}
      </section>
      {mobile && !pendingEdit && !showingInstructions && recolor.palette}
      {!editFocused && !pendingEdit && !showingInstructions && !recolor.active && sectionHeight !== undefined && <label
        className="mx-3 flex items-center gap-2 py-2 text-sm font-medium text-slate-700">
        Section height
        <input className="min-w-0 flex-1 accent-[#f44336]" type="range" min={0} max={100} value={sectionHeight}
          onChange={event => setSection({ id: generation.generation_id, height: event.currentTarget.valueAsNumber })} />
        <span className="tabular-nums">{sectionHeight}%</span>
      </label>}
      {generation.vehicle_instructions_checked && !transfer.local && !unverified && !pendingEdit && !busy && !expanded &&
          <p className="landing-vehicle-checks">Assembly checks passed · Instruction steps connected</p>}
      {!editFocused && !pendingEdit && <div key={`actions-${generation.generation_id}`} className="landing-model-bottom-toolbar" hidden={expanded}>
          {!showingInstructions && <button ref={instructionsButton} type="button" className="landing-action-button landing-instructions-toggle" disabled={busy || recolor.active}
            aria-controls={stageId} onClick={() => {
              if (!requireFeature('instructions', 'viewer_footer', generation.generation_id)) return;
              posthog.capture('landing_model_instructions_clicked', {
                generation_id: generation.generation_id, source: 'viewer_footer',
              });
              setInstructionsId(generation.generation_id);
              if (mobile) posthog.capture('landing_model_view_expanded', {
                generation_id: generation.generation_id, view: 'instructions', source: 'viewer_footer',
              });
              const lastStep = lastInstructionStep.current;
              setInstructionUrl(lastStep?.id === generation.generation_id ? lastStep.step : undefined);
            }}>
            <BookOpen size={16} aria-hidden="true" />
            <span>{unverified ? 'Show draft steps' : 'Show instructions'}</span>
            {featureAccess !== 'allowed' && <PaidFeatureLock />}
          </button>}
          {!unverified && transfer.local && !showingInstructions && <button type="button" className="landing-action-button"
            disabled={busy || Boolean(transfer.pending)}
            onClick={() => void transfer.openHostedModel('view', generation.name || 'Local brick model', generation.ldr_content)}>
            <ExternalLink size={16} aria-hidden="true" />
            <span>{transfer.pending === 'view' ? 'Opening…' : 'View on BrickBuilder.ai'}</span>
          </button>}
          {generation.can_recolor && !showingInstructions && onViewPreviousEdit && <button type="button"
            className="landing-action-button" aria-pressed={recolor.active} disabled={busy || recolor.dirty || recolor.saving}
            onClick={recolor.toggle}>Recolor pieces</button>}
          {onViewPreviousEdit && <LandingPreviousEdits id={generation.generation_id}
            historyId={historyId} token={accessToken} busy={busy || recolor.dirty || recolor.saving} onView={(id, anchor) => { if (recolor.active) recolor.toggle(); onViewPreviousEdit(id, anchor); }} onNoVersion={onNoVersion} model={model} />}
          {!unverified && !historyId && !isImportedModel(generation.endpoint) && <LandingCommunityAction
            id={generation.generation_id} busy={busy} onNameSaved={onNameSaved}
            preview={() => preview.current?.id === generation.generation_id ? preview.current.png : undefined} />}
      </div>}
      {!editFocused && !showingInstructions && !pendingEdit && !expanded && generation.build_details && <details
        key={generation.generation_id} className="mx-3 mt-2 rounded-lg border border-slate-200 p-2 text-sm text-slate-700"
        onToggle={event => { if (event.currentTarget.open) posthog.capture('landing_model_build_details_opened', { generation_id: generation.generation_id }); }}>
        <summary className="cursor-pointer font-medium">Build details</summary>
        <dl className="mt-2 grid min-w-0 gap-2 break-words sm:grid-cols-[max-content_minmax(0,1fr)]">
          <dt className="font-medium">Prompt</dt><dd className="whitespace-pre-wrap">{generation.build_details.prompt || 'Unavailable'}</dd>
          <dt className="font-medium">AI model</dt><dd>{generation.build_details.ai_model || 'Unavailable'}</dd>
          <dt className="font-medium">Piece limit</dt><dd>{generation.build_details.piece_limit ?? 'No limit recorded'}</dd>
        </dl>
      </details>}
      {transfer.error && <p role="alert" className="mt-2 text-sm text-red-700">{transfer.error}</p>}
      {!mobileInstructions && <div className="landing-expanded-footer" hidden={!expanded}>
        <button ref={backButton} type="button" className="landing-action-button landing-view-back" onClick={() => collapse('back_button')}>
          <ArrowLeft size={20} aria-hidden="true" /><span>Go Back</span>
        </button>
      </div>}
    </dialog>
    {orderable && !pendingEdit && <LandingModelOrdering key={generation.generation_id}
        model={model} busy={busy || Boolean(transfer.pending)} onConvert={onConvertKit}
        onHostedOrder={transfer.local ? () => void transfer.openHostedModel('order', generation.name || 'Local brick model', generation.ldr_content) : undefined}
        showMobileBar={dismissedOrderId !== generation.generation_id && !composerFocused}
        onHeightChange={onOrderBarHeightChange} onDismiss={() => {
          setDismissedOrderId(generation.generation_id);
          posthog.capture('landing_model_order_banner_dismissed', { generation_id: generation.generation_id });
        }} />}
    </div>}
    <section className={`landing-model-conversation${model ? ' landing-model-conversation--model-card' : ''}`} aria-label="Build dialogue">
      {children}
      {validation}
    </section>
  </>;
}
