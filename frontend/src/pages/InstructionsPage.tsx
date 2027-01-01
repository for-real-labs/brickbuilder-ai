import { BrickBuilderWordmark } from '../components/BrickBuilderWordmark';
import { getGeneratedModelPath } from '../utils/generationRoutes';
import React, { useState, useEffect, useRef, useMemo, useCallback, useId } from 'react';
import { useSearchParams, useNavigate, useLocation } from 'react-router-dom';
import { BookletExport } from '../components/BookletExport';
import { LDrawParser, LDrawModel } from '../utils/ldrawParser';
import { stepDirection, instructionSceneContent, assemblyInstruction } from '../utils/instructionAssembly';
import { InstructionsLoading } from '../components/InstructionsLoading';
import { ViewerLoading } from '../components/ViewerLoading';
import { ThreeLDRViewer } from '../components/ThreeLDRViewer';
import { instructionPartKey, useInstructionPartImages } from '../components/InstructionPartImages';
import { supabase } from '../lib/supabase';
import { parseLDrawColors, getColorNameWithFallback } from '../utils/colorParser';
import { LdrToMpdApiService } from '../services/ldrToMpdApi';
import { isAllPartsAgentEndpoint } from "../utils/agentGeneration";
import { PipAgentApiService, InstructionPlanError } from '../services/pipAgentApi';
import { GetGenerationApiService, type GetGenerationResponse } from '../services/getGenerationApi';
import { useAuth } from '../contexts/AuthContext';
import { useBilling } from '../contexts/BillingContext';
import { InstructionsAccessGate } from '../components/PaidFeatureDialog';
import { Coins, Info, X, Palette, ArrowLeft, LayoutDashboard } from 'lucide-react';
import posthog from 'posthog-js';
import { SEO } from '../components/SEO';
import { SiteFooter } from '../components/SiteFooter';
import { ProfileMenu } from '../components/ProfileMenu';
import './InstructionsViewer.css';
import { getPartName, parsePartNames } from '../utils/partNames';
import { normalizeInstructionPartFilename, type InstructionPartHover } from '../utils/instructionPartPicking';

function Header() {
  const navigate = useNavigate();
  const { user, userProfile, isSupabaseConfigured } = useAuth();

  // Show profile menu if user is logged in OR if Supabase is not configured
  const showProfileMenu = user || !isSupabaseConfigured;

  return (
    <header className="flex items-center justify-between w-full relative landing-fade-in landing-delay-1" style={{ zIndex: 50 }}>
      <a href="/" className="flex items-center gap-3">
        <img
          src="/logo.svg"
          alt=""
          className="h-7 w-auto"
          onError={(e) => ((e.currentTarget as HTMLImageElement).style.display = "none")}
        />
        <BrickBuilderWordmark className="text-xl font-extrabold tracking-tight" />
      </a>

      {/* Login / Sign Up OR Account Menu */}
      <div className="flex items-center gap-3">
        {showProfileMenu ? (
          // Logged in or no Supabase: show dashboard and account dropdown
          <>
            {/* Dashboard button */}
            <button
              className="inline-flex items-center gap-1.5 bg-transparent text-slate-700 border-none text-sm px-3 h-9 cursor-pointer transition-all duration-200 hover:text-[#f44336] hover:-translate-y-px"
              onClick={() => navigate('/dashboard')}
            >
              <LayoutDashboard className="h-4 w-4" />
              Dashboard
            </button>

            {/* Account dropdown */}
            <ProfileMenu />
          </>
        ) : (
          // Not logged in: show login/signup buttons
          <>
            <button
              className="bg-transparent text-slate-600 border-none text-sm px-3 h-9 cursor-pointer transition-all duration-200 hover:text-black hover:-translate-y-px"
              onClick={() => navigate("/login")}
            >
              Login
            </button>

            <button
              className="bg-[#f44336] text-white rounded-full px-4 h-9 border-none text-sm font-medium cursor-pointer transition-all duration-200 hover:bg-[#ff6b6b] hover:-translate-y-px"
              onClick={() => navigate("/signup")}
            >
              Sign Up
            </button>
          </>
        )}
      </div>
      
    </header>
  );
}

function getMpdPartDefinitions(mpdContent: string) {
  const lines = mpdContent.split('\n');
  const headerLines: string[] = [];
  let headerComplete = false;

  for (const [index, rawLine] of lines.entries()) {
    const line = rawLine.trim();
    if (index > 0 && line.startsWith('0 FILE')) {
      return { headerJoined: headerLines.join('\n'), subfileJoined: lines.slice(index).join('\n') };
    }
    if (line.startsWith('1 ')) headerComplete = true;
    if (!headerComplete && line.startsWith('0 ') && !line.startsWith('0 STEP')) headerLines.push(rawLine);
  }

  return { headerJoined: headerLines.join('\n'), subfileJoined: '' };
}

export function InstructionsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const linkedStep = searchParams.get('step');
  const onStepChange = useCallback((step: number) => {
    if (searchParams.get('step') === String(step)) return;
    setSearchParams(previous => {
      const next = new URLSearchParams(previous);
      next.set('step', String(step));
      return next;
    }, { replace: true, state: location.state });
  }, [searchParams, setSearchParams, location.state]);
  const localKey = searchParams.get('local');
  if (localKey && !searchParams.get('id')) {
    return <LocalBookletInstructions key={localKey} localKey={localKey} initialStep={Number(linkedStep) || 1} onStepChange={onStepChange} />;
  }
  return <InstructionsViewer key={searchParams.get('id') || 'local'} generationId={searchParams.get('id')}
    initialStep={linkedStep === null ? undefined : Number(linkedStep)} navigationState={location.state}
    onStepChange={onStepChange} />;
}

function localModelFingerprint(ldr: string | null) {
  if (!ldr) return null;
  // Key local models by their contents so two uploads with the same filename stay independent.
  let hash = 2166136261;
  for (let index = 0; index < ldr.length; index++) {
    hash = Math.imul(hash ^ ldr.charCodeAt(index), 16777619);
  }
  return `${ldr.length}:${hash >>> 0}`;
}

function instructionProgressKey(generationId: string | null, ldr: string | null) {
  if (generationId) return `brickbuilder:instruction-step:generation:${generationId}`;
  const fingerprint = localModelFingerprint(ldr);
  return fingerprint ? 'brickbuilder:instruction-step:local:' + fingerprint : null;
}

function LocalBookletInstructions({ localKey, initialStep, onStepChange }: {
  localKey: string; initialStep: number; onStepChange: (step: number) => void;
}) {
  const [source, setSource] = useState<{ ldrContent: string; modelName: string; mpdContent?: string } | null>(() => {
    try {
      const ldrContent = localStorage.getItem('lastLdrContent');
      if (ldrContent && localModelFingerprint(ldrContent) === localKey) {
        return { ldrContent, modelName: localStorage.getItem('lastModelName') || 'model.ldr', mpdContent: localStorage.getItem('lastMpdContent') || undefined };
      }
    } catch { /* The builder can still choose their local file. */ }
    return null;
  });
  const [message, setMessage] = useState('');
  if (source) return <InstructionsViewer generationId={null} initialStep={initialStep} navigationState={source} onStepChange={onStepChange} />;
  return <main className="local-booklet-source">
    <BrickBuilderWordmark /><h1>Open your building instructions</h1>
    <p>This booklet was made from a local model. Choose the original LDraw file to open step {initialStep}.</p>
    <label>Model file <input type="file" accept=".ldr,.mpd" onChange={async event => {
      const file = event.target.files?.[0];
      if (!file) return;
      posthog.capture('instructions_booklet_local_file_selected');
      try {
        const ldrContent = await file.text();
        if (localModelFingerprint(ldrContent) !== localKey) {
          setMessage('Choose the same model file that was used to make this booklet.');
          return;
        }
        setSource({ ldrContent, modelName: file.name });
      } catch { setMessage('Could not read the file. Please choose it again.'); }
    }} /></label>
    {message && <p role="alert">{message}</p>}
  </main>;
}

function getInitialStepIndex(linkedStep: number | undefined, progressKey: string | null, stepCount: number) {
  let step = linkedStep;
  if (step === undefined && progressKey) {
    try {
      step = Number(localStorage.getItem(progressKey));
    } catch {
      // The viewer must also work when browser storage is unavailable.
    }
  }
  return step !== undefined && Number.isInteger(step) && step >= 1 && step <= stepCount ? step - 1 : 0;
}

interface InstructionsViewerProps {
  generationId: string | null;
  generation?: GetGenerationResponse;
  initialStep?: number;
  navigationState?: unknown;
  onStepChange?: (step: number) => void;
  backToModelButton?: React.ReactNode;
  mobileBackButton?: React.ReactNode;
  embedded?: boolean;
  active?: boolean;
}

function InstructionsControlsHelp({ generationId, embedded }: Pick<InstructionsViewerProps, 'generationId' | 'embedded'>) {
  const [open, setOpen] = useState(false);
  const helpId = useId();
  const wrapper = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const help = useRef<HTMLElement>(null);
  const triggerLabel = open ? 'Close 3D controls' : '3D controls';
  const closeHelp = (method: 'button' | 'escape') => {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
    posthog.capture('instructions_viewer_controls_closed', {
      generation_id: generationId, source: embedded ? 'landing' : 'instructions', method,
    });
  };

  useEffect(() => {
    if (!open) return;
    help.current?.focus({ preventScroll: true });
    const dismissOutside = (event: Event) => {
      if (event.target instanceof Node && !wrapper.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener('pointerdown', dismissOutside);
    document.addEventListener('focusin', dismissOutside);
    return () => {
      document.removeEventListener('pointerdown', dismissOutside);
      document.removeEventListener('focusin', dismissOutside);
    };
  }, [open]);

  return <div ref={wrapper} className="instructions-controls-help" onKeyDown={event => {
    if (!open || event.key !== 'Escape') return;
    event.preventDefault();
    event.stopPropagation();
    closeHelp('escape');
  }}>
    <button ref={trigger} type="button" className="instructions-controls-help-toggle" aria-label={triggerLabel}
      title={triggerLabel} aria-expanded={open} aria-controls={helpId} onClick={() => {
        if (open) {
          closeHelp('button');
          return;
        }
        posthog.capture('instructions_viewer_controls_opened', {
          generation_id: generationId, source: embedded ? 'landing' : 'instructions',
        });
        setOpen(true);
      }}>
      {open ? <X size={18} aria-hidden="true" /> : <Info size={18} aria-hidden="true" />}
    </button>
    <section ref={help} id={helpId} className="instructions-controls-help-panel" aria-label="3D controls" tabIndex={-1} hidden={!open}>
      <table>
        <thead><tr><td /><th scope="col">Desktop</th><th scope="col">Mobile</th></tr></thead>
        <tbody>
          <tr><th scope="row">Rotate</th><td>Left-click and drag</td><td>One-finger drag</td></tr>
          <tr><th scope="row">Pan</th><td>Right-click and drag</td><td>Two-finger drag</td></tr>
          <tr><th scope="row">Zoom</th><td>Scroll</td><td>Pinch in or out</td></tr>
        </tbody>
      </table>
    </section>
  </div>;
}

export function InstructionsViewer(props: InstructionsViewerProps) {
  const { getFeatureAccess } = useBilling();
  const featureAccess = getFeatureAccess('instructions', props.generationId);
  return <>
    {!props.embedded && featureAccess !== 'allowed' && <Header />}
    <InstructionsAccessGate embedded={props.embedded} generationId={props.generationId}><UnlockedInstructionsViewer {...props} /></InstructionsAccessGate>
  </>;
}

function UnlockedInstructionsViewer({ generationId, generation, initialStep, navigationState, onStepChange, backToModelButton, mobileBackButton, embedded = false, active = true }: InstructionsViewerProps) {
  const navigate = useNavigate();
  const { ldrContent: navigationLdr, modelName: navigationModelName, mpdContent: navigationMpd } =
    (navigationState as { ldrContent?: string; modelName?: string; mpdContent?: string } | null) ?? {};
  // Core state
  const [model, setModel] = useState<LDrawModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [currentStepIndex, setCurrentStepIndex] = useState(0);
  const [showPartsList, setShowPartsList] = useState(false);
  const [showStepParts, setShowStepParts] = useState(false);
  const partsListId = useId();
  const [partHover, setPartHover] = useState<InstructionPartHover | null>(null);
  const [stepInputValue, setStepInputValue] = useState('1'); // Separate state for input field
  
  // LDR content for download
  const [ldrContent, setLdrContent] = useState<string | null>(null);
  const progressKey = useMemo(() => instructionProgressKey(generationId, ldrContent), [generationId, ldrContent]);
  
  // MPD content for download
  const [mpdContent, setMpdContent] = useState<string | null>(null);

  const partNames = useMemo(() => parsePartNames(mpdContent || ldrContent || ''), [mpdContent, ldrContent]);

  // State to toggle showing all colors vs highlighting new parts
  const [xrayOverride, setXrayOverride] = useState<boolean>();
  const [showAllColors, setShowAllColors] = useState(false);

  // Camera orientation state for preserving view across steps
  const [cameraState, setCameraState] = useState<{
    position: { x: number; y: number; z: number };
    target: { x: number; y: number; z: number };
  } | null>(null);

  // Clear camera state when returning to first step for consistent starting point
  useEffect(() => {
    if (currentStepIndex === 0) {
      setCameraState(null);
    }
  }, [currentStepIndex]);

  useEffect(() => {
    if (active && model?.steps[currentStepIndex] && !loading && !error) onStepChange?.(currentStepIndex + 1);
  }, [active, currentStepIndex, model, loading, error, onStepChange]);

  useEffect(() => {
    if (!progressKey || !active || !model?.steps[currentStepIndex] || loading || error) return;
    try {
      localStorage.setItem(progressKey, String(currentStepIndex + 1));
    } catch {
      // Navigation still works when browser storage is unavailable or full.
    }
  }, [active, currentStepIndex, model, loading, error, progressKey]);

  const providedGenerationId = generation?.generation_id;
  const generationEndpoint = generation?.endpoint;
  const generationPrompt = generation?.prompt;
  const generationName = generation?.name;
  const generationLdr = generation?.ldr_content;
  const unverifiedDraft = generation?.is_unverified_draft;

  // Get LDR content from navigation state, URL params, or localStorage
  useEffect(() => {
    let disposed = false;
    const request = new AbortController();
    const timeout = generationId ? window.setTimeout(() => {
      request.abort();
      setError('Loading building instructions took too long.');
      setLoading(false);
    }, 60_000) : undefined;
    setModel(null);
    setMpdContent(null);
    setCameraState(null);
    setXrayOverride(undefined);
    setShowAllColors(false);
    setShowPartsList(false);
    setShowStepParts(false);
    const parseModel = async () => {
      // Check for id parameter in URL
      
      if (generationId) {
        // Fetch generation data from API
        try {
          setLoading(true);
          setError(null);
          
          const generationData = providedGenerationId === generationId
            ? { endpoint: generationEndpoint, prompt: generationPrompt, name: generationName, ldr_content: generationLdr, is_unverified_draft: unverifiedDraft }
            : await GetGenerationApiService.getGeneration(generationId, request.signal);
          if (disposed || request.signal.aborted) return;
          const { prompt } = generationData;
          const ldr_content = isAllPartsAgentEndpoint(generationData.endpoint) && !generationData.is_unverified_draft
            ? await PipAgentApiService.instructions(generationId, request.signal)
            : generationData.ldr_content;
          
          if (disposed || request.signal.aborted) return;
          if (!ldr_content) {
            throw new Error('No LDR content found in generation data');
          }
          
          // Parse the LDR content
          const parsedModel = LDrawParser.parseLDRContent(ldr_content, generationData.name?.trim() || prompt || 'Generated Model');
          
          setModel(parsedModel);
          setLdrContent(ldr_content);
          
          const initialIndex = getInitialStepIndex(initialStep, instructionProgressKey(generationId, ldr_content), parsedModel.steps.length);
          setCurrentStepIndex(initialIndex);
          setStepInputValue(String(initialIndex + 1));
          
          // Convert LDR to MPD
          try {
            const authToken = (await supabase.auth.getSession()).data.session?.access_token;
            if (disposed || request.signal.aborted) return;
            const mpdData = await LdrToMpdApiService.convertLdrToMpd(
              ldr_content, 
              prompt || 'Generated Model', 
              authToken,
              request.signal
            );
            if (disposed || request.signal.aborted) return;
            if (!mpdData.mpd_content) throw new Error('Missing converted instructions');
            setMpdContent(mpdData.mpd_content);
          } catch (mpdError) {
            if (disposed || request.signal.aborted) return;
            throw new Error('Failed to prepare building instructions');
          }
          
          setLoading(false);
          return;
          
        } catch (err) {
          if (disposed || request.signal.aborted) return;
          console.error('Failed to fetch generation data:');
          setError(err instanceof InstructionPlanError ? err.message : 'Failed to load building instructions.');
          setLoading(false);
          return;
        }
      }
      
      let ldrContent = navigationLdr;
      let modelName = navigationModelName || 'model.ldr';
      
      // If not in state, try localStorage
      if (!ldrContent) {
        ldrContent = localStorage.getItem('lastLdrContent') || undefined;
        modelName = localStorage.getItem('lastModelName') || 'model.ldr';
      }
      
      if (!ldrContent) {
        setError('No LEGO model data found. Please go back and upload a model first.');
        setLoading(false);
        return;
      }

      setLoading(true);
      setError(null);

      try {
        const parsedModel = LDrawParser.parseLDRContent(ldrContent, modelName);
        
        setModel(parsedModel);
        setLdrContent(ldrContent);
        
        const initialIndex = getInitialStepIndex(initialStep, instructionProgressKey(null, ldrContent), parsedModel.steps.length);
        setCurrentStepIndex(initialIndex);
        setStepInputValue(String(initialIndex + 1));
        
        let cachedMpd = navigationMpd;
        try {
          if (!cachedMpd && localStorage.getItem('lastLdrContent') === ldrContent) {
            cachedMpd = localStorage.getItem('lastMpdContent') || undefined;
          }
        } catch { /* An explicitly opened file also works without storage. */ }
        const packed = cachedMpd || (await LdrToMpdApiService.convertLdrToMpd(ldrContent, modelName,
          (await supabase.auth.getSession()).data.session?.access_token, request.signal)).mpd_content;
        if (disposed) return;
        setMpdContent(packed);
        try {
          localStorage.removeItem('lastMpdContent');
          localStorage.setItem('lastLdrContent', ldrContent);
          localStorage.setItem('lastModelName', modelName);
          localStorage.setItem('lastMpdContent', packed);
        } catch { /* Large local models can exceed the browser storage quota. */ }
      } catch (err) {
        if (disposed) return;
        console.error('Failed to parse LDR content:', err);
        setError(`Failed to parse LDR content: ${err}`);
      } finally {
        if (!disposed) setLoading(false);
      }
    };

    void parseModel().finally(() => window.clearTimeout(timeout));
    return () => {
      disposed = true;
      request.abort();
      window.clearTimeout(timeout);
    };
  }, [generationId, providedGenerationId, generationEndpoint, generationPrompt, generationName, generationLdr, unverifiedDraft, navigationLdr, navigationModelName, navigationMpd, loadAttempt]);

  // Parse MPD structure once when content loads (fast - just finds indices)
  const parsedMpd = useMemo(() => mpdContent ? getMpdPartDefinitions(mpdContent) : null, [mpdContent]);
  const sceneContent = useMemo(() => mpdContent && model
    ? instructionSceneContent(mpdContent, model.parts, model.steps.some(step => step.view?.attachments.length))
    : null, [model, mpdContent]);
  const currentStep = model?.steps[currentStepIndex];
  const stepParts = useMemo(() => currentStep ? LDrawParser.getPartsListForStep(currentStep) : [], [currentStep]);
  const allParts = useMemo(() => model ? LDrawParser.getPartsListForStep({ ...model.steps[0], parts: model.parts }) : [], [model]);
  const displayedParts = showPartsList ? allParts : stepParts;
  const colors = useMemo(() => parseLDrawColors(parsedMpd?.headerJoined ?? ''), [parsedMpd]);
  const partImages = useInstructionPartImages(displayedParts, parsedMpd?.headerJoined ?? '', parsedMpd?.subfileJoined ?? '', active);
  const hoveredPart = active && partHover?.stepIndex === currentStepIndex ? partHover : null;
  const hoveredRow = hoveredPart && stepParts.find(part => part.colorCode === hoveredPart.colorCode
    && normalizeInstructionPartFilename(part.filename) === normalizeInstructionPartFilename(hoveredPart.filename));
  const hoveredRowKey = hoveredRow ? instructionPartKey(hoveredRow) : null;
  const lastInspectedPart = useRef<string | null>(null);
  useEffect(() => {
    if (!hoveredRowKey) return;
    const key = `${currentStepIndex}:${hoveredRowKey}`;
    if (lastInspectedPart.current === key) return;
    lastInspectedPart.current = key;
    posthog.capture('instructions_part_inspected', { generation_id: generationId, step: currentStepIndex + 1, source: embedded ? 'landing' : 'instructions' });
  }, [hoveredRowKey, currentStepIndex, generationId, embedded]);

  // Camera change handler for preserving orientation
  const handleCameraChange = (newCameraState: {
    position: { x: number; y: number; z: number };
    target: { x: number; y: number; z: number };
  }) => {
    setCameraState(newCameraState);
  };
  
  const stepCount = model?.steps.length ?? 0;
  const moveStep = useCallback((direction: -1 | 1) => {
    const nextIndex = currentStepIndex + direction;
    if (nextIndex < 0 || nextIndex >= stepCount) return;

    posthog.capture('instructions_step_changed', { generation_id: generationId, step: nextIndex + 1, source: embedded ? 'landing' : 'instructions' });
    setCurrentStepIndex(nextIndex);
    setStepInputValue(String(nextIndex + 1));
  }, [currentStepIndex, stepCount, generationId, embedded]);

  useEffect(() => {
    if (!embedded || !active || loading || error || stepCount < 2) return;

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      if (event.defaultPrevented || event.isComposing || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const target = event.target;
      if (target instanceof HTMLElement && (target.isContentEditable || target.closest('input, textarea, select, dialog'))) return;

      event.preventDefault();
      moveStep(event.key === 'ArrowLeft' ? -1 : 1);
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [embedded, active, loading, error, stepCount, moveStep]);

  const retryInstructions = () => {
    posthog.capture('instructions_retry_clicked', { generation_id: generationId, source: embedded ? 'landing' : 'instructions' });
    setLoadAttempt(attempt => attempt + 1);
  };

  if (error) {
    if (embedded) return <InstructionsLoading embedded mobileBackButton={mobileBackButton} backToModelButton={backToModelButton}
      error={error} onRetry={retryInstructions} />;
    return (
      <div className="min-h-screen text-slate-900" style={{ backgroundColor: "#ffffff" }}>
        <div className="mx-auto flex min-h-screen w-full max-w-6xl flex-col px-4 sm:px-6 md:px-8 lg:px-10 pb-16 pt-6">
          <Header />
          <div className="flex-1 flex items-center justify-center">
            <div className="max-w-md mx-auto text-center p-6">
              <div className="bg-red-50 border border-red-200 rounded-xl p-4 mb-4">
                <p className="text-red-800 font-medium">Error</p>
                <p className="text-red-600 text-sm mt-1">{error}</p>
              </div>
              {generationId && <button type="button" className="instructions-retry mr-2" onClick={retryInstructions}>Try again</button>}
              <button
                onClick={() => navigate(-1)}
                className="px-6 py-2 bg-[#f44336] text-white rounded-full hover:bg-[#ff6b6b] transition-all"
              >
                Go Back
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }


  if (!loading && !currentStep) {
    if (embedded) return <div className="instructions-inline-message"><p role="status">No building steps found in this model.</p>{mobileBackButton ?? backToModelButton}</div>;
    return (
      <div className="min-h-screen text-slate-900" style={{ backgroundColor: "#ffffff" }}>
        <div className="mx-auto flex min-h-screen w-full max-w-6xl flex-col px-4 sm:px-6 md:px-8 lg:px-10 pb-16 pt-6">
          <Header />
          <div className="flex-1 flex items-center justify-center">
            <div className="max-w-md mx-auto text-center p-6">
              <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 mb-4">
                <p className="text-amber-800 font-medium">No Instructions Available</p>
                <p className="text-amber-700 text-sm mt-1">No building steps found in the model</p>
              </div>
              <button
                onClick={() => navigate(-1)}
                className="px-6 py-2 bg-[#f44336] text-white rounded-full hover:bg-[#ff6b6b] transition-all"
              >
                Go Back
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  const exportButton = model && <BookletExport model={model} content={sceneContent} ldrContent={ldrContent} names={partNames} colors={colors}
    generationId={generationId} localKey={generationId ? null : progressKey?.slice('brickbuilder:instruction-step:local:'.length) ?? null} embedded={embedded} />;
  const partsListButton = (
    <button type="button" className="instructions-heading-button instructions-parts-toggle" aria-pressed={showPartsList} aria-controls={partsListId}
      onClick={() => {
        setShowPartsList(!showPartsList);
        posthog.capture('instructions_parts_list_toggled', { generation_id: generationId, show_all_parts: !showPartsList, source: embedded ? 'landing' : 'instructions' });
      }}>
      {showPartsList ? 'Step parts' : 'Parts list'}
    </button>
  );
  const hasStepParts = Boolean(currentStep && active);
  const stepPartsButton = hasStepParts && stepParts.length > 0 && !showPartsList && (
    <button type="button" className="instructions-heading-button instructions-step-parts-toggle"
      aria-expanded={showStepParts} aria-controls={partsListId}
      onClick={() => {
        setShowStepParts(!showStepParts);
        posthog.capture('instructions_step_parts_toggled', {
          generation_id: generationId, step: currentStepIndex + 1, expanded: !showStepParts, source: embedded ? 'landing' : 'instructions',
        });
      }}>
      {showStepParts ? 'Hide parts this step' : 'Show parts this step'}
    </button>
  );

  const xray = !showAllColors && (xrayOverride ?? !!currentStep?.view?.xray);
  const instructionsContent = !model || !currentStep ? (
    <InstructionsLoading embedded={embedded} backToModelButton={backToModelButton} mobileBackButton={mobileBackButton} />
  ) : (
    <>        {/* Instructions Content */}
        <div className={embedded ? "instructions-embedded-content" : "bg-white rounded-2xl border border-slate-200 shadow-sm p-4 sm:p-6"}>
            <div className="space-y-1">

            {/* Current Step Display */}
              <div className={embedded ? "instructions-step" : "border border-slate-200 rounded-xl p-6"}>
              <div className="instructions-step-heading flex justify-between items-center mb-4">
                {mobileBackButton}
                <div className="instructions-step-title">
                  <h4 className="text-right text-lg font-semibold text-[#f44336]">
                    Step {currentStep.stepNumber}
                    {mobileBackButton && currentStep.parts.length > 0 && ` * Parts added ${currentStep.parts.length}`}
                  </h4>
                  {currentStep.view && (currentStep.view.scope.name || currentStep.view.attachments.length > 0) && (
                    <p className="instructions-bench-label">{assemblyInstruction(currentStep.view)}</p>
                  )}
                </div>
                {!mobileBackButton && <div className="instructions-heading-actions">
                  {backToModelButton}
                  {partsListButton}
                  {exportButton}
                </div>}
                {!mobileBackButton && currentStep.parts.length > 0 && <div className="text-sm text-slate-600">
                  Add {currentStep.parts.length} {currentStep.parts.length === 1 ? 'part' : 'parts'}
                </div>}
              </div>

              <div className={embedded ? "instructions-canvas" : "instructions-canvas mb-4 relative h-[380px] sm:h-[460px]"}>
                {mpdContent && active ? (
                  <>
                    <ThreeLDRViewer
                    modelContent={sceneContent || undefined}
                    instructionView={currentStep.view}
                    instructionXray={xray}
                    modelName={``}
                    autoRotate={false}
                    initialCameraState={cameraState || undefined}
                    onCameraChange={handleCameraChange}
                    preserveOrientation={true}
                    highlightNewParts={!showAllColors}
                    currentStepIndex={currentStepIndex}
                    onInstructionPartHover={setPartHover}
                    showBaseplate={false}
                    softenEdges={false}
                    showModelControls={false}
                    />
                    {hoveredPart && hoveredRow && (
                      <div className="instructions-part-tooltip" role="tooltip" data-below={hoveredPart.y < 92}
                        style={{ '--part-x': `${hoveredPart.x}px`, '--part-y': `${hoveredPart.y}px` } as React.CSSProperties}>
                        <strong>Type: {getPartName(hoveredRow.filename, partNames)}</strong>
                        <span>Color: {getColorNameWithFallback(hoveredPart.colorCode, colors)}</span>
                      </div>
                    )}
                    <button type="button" className="instructions-xray" aria-pressed={xray}
                      onClick={() => {
                        setXrayOverride(!xray);
                        setShowAllColors(false);
                        posthog.capture('instructions_xray_toggled', {
                          generation_id: generationId, step: currentStepIndex + 1, enabled: !xray,
                          source: embedded ? 'landing' : 'instructions',
                        });
                      }}>X-ray</button>
                    <InstructionsControlsHelp generationId={generationId} embedded={embedded} />
                    <button
                      type="button"
                      onClick={() => {
                        setShowAllColors(!showAllColors);
                        posthog.capture('instructions_colors_toggled', { generation_id: generationId, show_all_colors: !showAllColors, source: embedded ? 'landing' : 'instructions' });
                      }}
                      className={`instructions-colors-toggle transition-colors duration-200 ${
                        showAllColors
                          ? 'bg-[#f44336] text-white'
                          : 'bg-white text-slate-700 hover:bg-slate-100'
                      }`}
                      aria-pressed={showAllColors}
                      title={showAllColors ? 'Show new parts highlighted' : 'Show all colors'}
                    >
                      <Palette size={18} aria-hidden="true" />
                      <span>{showAllColors ? 'Hide colors' : 'Show colors'}</span>
                    </button>
                  </>
                ) : (
                  active && (loading ? <ViewerLoading label="Loading building instructions" /> :
                    <div className="instructions-inline-message" role="status">3D preview unavailable</div>)
                )}
              </div>

              {/* Step Navigation */}
              <div className="instructions-navigation bg-slate-50 p-3 sm:p-4 rounded-xl mb-4">
                {ldrContent?.includes('0 !BRICKBUILDER SUGGESTED_ORDER') && (
                  <p role="note" className="px-3 py-1 text-center text-xs font-medium text-amber-900 print:hidden">
                    Pip couldn’t verify every step. Check the order before building or printing.
                  </p>
                )}
                <p className="px-3 py-1 text-center text-sm text-slate-700 break-words">{stepDirection(currentStep)}</p>
                <div className="flex items-center justify-center space-x-2 sm:space-x-4">
                <button
                  onClick={() => moveStep(-1)}
                  disabled={currentStepIndex === 0}
                  className="py-2 px-3 sm:px-6 rounded-full text-xs sm:text-sm font-medium transition-all duration-200 disabled:cursor-not-allowed touch-manipulation"
                  style={{
                    backgroundColor: (currentStepIndex === 0) ? '#e2e8f0' : '#1e293b',
                    color: (currentStepIndex === 0) ? '#94a3b8' : '#FFFFFF',
                  }}
                  title={embedded ? "Previous step (←)" : "Go to previous step"}
                >
                  Previous
                </button>

                <div className="flex items-center space-x-1 sm:space-x-2">
                  <span className="text-slate-600 text-xs sm:text-base">Step</span>
                  <input
                    type="number"
                    min="1"
                    aria-label="Instruction step"
                    max={model.steps.length}
                    value={stepInputValue}
                    onChange={(e) => {
                      const value = e.target.value;
                      setStepInputValue(value); // Always update the input display

                      // Only update the actual step if it's a valid number
                      const stepNumber = parseInt(value);
                      if (!isNaN(stepNumber) && stepNumber >= 1 && stepNumber <= model.steps.length) {
                        posthog.capture('instructions_step_changed', { generation_id: generationId, step: stepNumber, source: embedded ? 'landing' : 'instructions' });
                        setCurrentStepIndex(stepNumber - 1);
                      }
                    }}
                    onBlur={() => {
                      // Reset to current step if invalid on blur
                      setStepInputValue(String(currentStepIndex + 1));
                    }}
                    className="w-12 sm:w-16 px-1 sm:px-2 py-1 text-center text-xs sm:text-base border border-slate-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-[#f44336] focus:border-transparent"
                  />
                  <span className="text-slate-600 text-xs sm:text-base">of {model.steps.length}</span>
                </div>

                <button
                  onClick={() => moveStep(1)}
                  disabled={currentStepIndex === model.steps.length - 1}
                  className="py-2 px-3 sm:px-6 rounded-full text-xs sm:text-sm font-medium transition-all duration-200 disabled:cursor-not-allowed touch-manipulation"
                  style={{
                    backgroundColor: currentStepIndex === model.steps.length - 1 ? '#e2e8f0' : '#1e293b',
                    color: currentStepIndex === model.steps.length - 1 ? '#94a3b8' : '#FFFFFF',
                  }}
                  title={embedded ? "Next step (→)" : "Go to next step"}
                >
                  Next
                </button>
                </div>
              </div>

              {mobileBackButton && <div className="instructions-parts-actions">
                {stepPartsButton}
                {partsListButton}
                {exportButton}
              </div>}

              {hasStepParts && <>
                {!mobileBackButton && stepPartsButton}
                <div id={partsListId} className="instructions-parts bg-slate-50 p-4 rounded-xl"
                  hidden={!showPartsList && !stepParts.length} data-step-parts-collapsed={(!showPartsList && !showStepParts) || undefined}
                  data-all-parts={showPartsList || undefined} data-build-together={(!showPartsList && currentStep.buildTogether) || undefined}>
                  <h5 className="font-medium mb-3 text-slate-900">
                    {showPartsList ? `Parts list · ${model.parts.length} pieces` : currentStep.buildTogether ? 'Assemble first' : 'Parts added in this step:'}
                  </h5>
                  {!showPartsList && currentStep.buildTogether && (
                    <p className="instructions-assembly-note">Connect these pieces first, then attach them to the model.</p>
                  )}
                  <ul className="instructions-parts-list">
                    {displayedParts.map(part => {
                      const key = instructionPartKey(part);
                      const image = partImages?.get(key);
                      return (
                        <li key={key} className="instructions-part-row text-slate-600" data-inspected={hoveredRowKey === key || undefined}>
                          <div className="instructions-part-thumbnail" aria-hidden="true">
                            {image && <img src={image} alt="" />}
                          </div>
                          <div>
                            <div>Type: {getPartName(part.filename, partNames)}</div>
                            <div>Color: {getColorNameWithFallback(part.colorCode, colors)}</div>
                            <div>Quantity: {part.quantity}</div>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              </>}
              </div>
            </div>
        </div></>
  );
  if (embedded) return model && currentStep
    ? <div className="instructions-embedded" aria-label="Building instructions">{instructionsContent}</div>
    : instructionsContent;

  return (
    <>
    <SEO title="Building Instructions — BrickBuilder" description="Step-by-step building instructions for your brick model." url="https://brickbuilder.ai/instructions" />
    <div className="min-h-screen text-slate-900" style={{ backgroundColor: "#ffffff" }}>
      <div className="mx-auto flex min-h-screen w-full max-w-6xl flex-col px-4 sm:px-6 md:px-8 lg:px-10 pb-16 pt-6">
        <Header />

        {/* Back to Model Button */}
        {generationId && (
          <button
            onClick={() => navigate(getGeneratedModelPath(generationId))}
            className="flex items-center gap-1.5 text-sm text-slate-500 hover:text-slate-700 mt-4 mb-2 transition-colors landing-fade-in landing-delay-2"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Model
          </button>
        )}

      <div className="flex-1 mt-6">
        {/* Page Title */}
        <h1 className="text-2xl sm:text-3xl font-bold text-slate-900 mb-2">
          Building Instructions
        </h1>
        <p className="text-sm text-slate-500 mb-6">
          {generationId && `id: ${generationId}`}
          {model && `${generationId ? ' • ' : ''}${stepCount} steps • ${model.parts.length} parts`}
        </p>

        {instructionsContent}
      </div>
      </div>
    </div>

    <SiteFooter />
    </>
  );
}
