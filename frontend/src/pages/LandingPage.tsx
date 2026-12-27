import { usesMeshReference, meshEditPhotos } from '../services/meshReference';
import { inventorySources, useInventorySelection, type InventoryEntry } from '../hooks/useInventorySelection';
import { BrickBuilderWordmark } from '../components/BrickBuilderWordmark';
import { useBasicPartsInventory } from '../hooks/useBasicPartsInventory';
import { BasicInventorySummary } from '../components/BasicInventorySummary';
import { useBilling } from '../contexts/BillingContext';
import { openGenerationSubscription } from '../utils/generationSubscription';
import { getNativeMobileShellInfo } from '../utils/mobileShellAnalytics';
import { PipSuggestions, type PipOffer } from '../components/PipSuggestions';
import { ExistingPartsDesigner } from '../components/ExistingPartsDesigner';
import { inventoryQuantity, type PartsInventory } from '../services/partsInventoryApi';
import { LandingCreateInput } from '../components/LandingCreateInput';
import { isBuildFromToday } from '../utils/recentBuilds';
import { AiBillingSettings } from '../components/AiBillingSettings';
import { CreditBalance } from '../components/BillingComponents';
import { LandingSocialLinks } from "../components/LandingSocialLinks";
import { LandingToolsMenu, type LandingToolsHandle, type GenerationSettingsAction } from '../components/LandingToolsMenu';
import { isBuddyToolIntent } from '../utils/buddyTools';
import { LDrawUploadSection } from '../components/LDrawUploadSection';
import { ImageUploadSection } from '../components/ImageUploadSection';
import { IMAGE_UPLOAD_ACCEPT } from '../utils/prepareImageUpload';
import { MAX_REFERENCE_PHOTOS, buildPhotoOptions, encodeReferencePhoto, prepareReferencePhoto } from '../utils/referencePhotos';
import { usePhotoPreviews } from '../hooks/usePhotoPreviews';
import { AdditionalPhotoPreviews } from '../components/AdditionalPhotoPreviews';
import { IMAGE_LANDING_PAGES, type ImageLandingPath } from '../imageLandingPages';
import { GIFT_PROMPT_SUGGESTION } from '../utils/promptExamples';
import { PetAvatar, PetPromptGreeting } from '../components/PetCompanion';
import { usePet, usePetActivity } from '../contexts/PetContext';
import { BuildBuddyDialogue } from '../components/BuildBuddyDialogue';
import { BuildBuddyApi } from '../services/buildBuddyApi';
import { useBuildBuddyChat } from '../hooks/useBuildBuddyChat';
import { buildFailureMessage } from '../utils/buildProgress';
import { useLandingModel, type LandingModel } from '../hooks/useLandingModel';
import { LandingModelWorkspace } from '../components/LandingModelWorkspace';
import { PendingEditActions } from '../components/PendingEditActions';
import { CreateNewBuildsPrompt } from '../components/CreateNewBuildsPrompt';
import { useRecentCompletedBuilds } from '../hooks/useRecentCompletedBuilds';
import { useGenerationNotifications } from '../contexts/GenerationNotificationsContext';
import { getGeneratedModelPath } from '../utils/generationRoutes';
import { useLandingViewport } from '../hooks/useLandingViewport';
import { useMediaQuery } from '../hooks/useMediaQuery';
import './LandingPage.css';

import React, { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, ArrowUp, Coins, Image as ImageIcon, ChevronDown, Github, Sparkles, Star, Users, X } from "lucide-react";
import { SEO } from "../components/SEO";
import FallingBricks from "../components/FallingBricks";
import LoginModal from "../components/LoginModal";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { TextToBricksApiService } from "../services/textToBricksApi";
import { ImageToBricksApiService, StreamEvent, PipelineEvent } from "../services/imageToBricksApi";
import { GetGenerationApiService } from "../services/getGenerationApi";
import { recordAnonymousGeneration } from "../utils/anonGenerations";
import { useAuth } from "../contexts/AuthContext";
import { ProfileMenu } from "../components/ProfileMenu";
import { GenerationActivityList } from "../components/GenerationActivityList";
import { useGenerationActivity, isGenerationActive } from "../hooks/useGenerationActivity";
import { LocalPipKeySettings } from "../components/LocalPipKeySettings";
import { LocalOpenAiSetup } from "../components/LocalOpenAiSetup";
import { isAllPartsAgentEndpoint, isImportedModel } from "../utils/agentGeneration";
import { CHATGPT, CLAUDE_V1, type IndependentVersion, DEFAULT_PIP_OPTIONS, ONE_BY_ONE, PipAgentApiService, type BuildingAgentChoices } from "../services/pipAgentApi";
import { AGENT_MODEL_LABELS, BUILDING_AGENT_LABELS, inProcessAgent, isAgentModel,
  allPartsAgentEndpoint, type AgentModel, type BuildingAgent, DEFAULT_BUILDING_AGENT } from "../utils/buildingAgents";
import { isLocalDevelopment, LocalProvidersApiService } from "../services/localProvidersApi";
import {
  DEFAULT_LLM_MODEL,
  GENERATION_MODEL_OPTIONS,
  LlmToBricksApiService,
  getLlmModelOption,
} from "../services/llmToBricksApi";
import posthog from "posthog-js";
import { startPolling } from '../utils/polling';
import { useAnimatedGenerationStats } from '../hooks/useAnimatedGenerationStats';
import { GetGenerationStatsApiService, type GenerationStats } from '../services/getGenerationStatsApi';

// LocalStorage keys for persisting generated models
const STORAGE_KEYS = {
  LDR_CONTENT: 'lastLdrContent',
  MPD_CONTENT: 'lastMpdContent',
  MODEL_NAME: 'lastModelName',
  GENERATED_AT: 'lastGeneratedAt',
  GENERATION_ID: 'lastGenerationId'
};

// SessionStorage key for persisting landing form state across login redirects
const PENDING_LANDING_STATE_KEY = 'pendingLandingState';

type SizeValue = "tiny" | "medium" | "big";
const SIZE_PRESETS: { label: string; value: SizeValue }[] = [
  { label: "Tiny", value: "tiny" },
  { label: "Medium", value: "medium" },
  { label: "Big", value: "big" },
];

type ModelQuality = "regular" | "premium";
const MODEL_QUALITY_PRESETS: { label: string; value: ModelQuality; modelOption: string }[] = [
  { label: "Regular", value: "regular", modelOption: "a" },
  { label: "Premium", value: "premium", modelOption: "b" },
];
const DEFAULT_PROMPT_OPTION = "a";

type GenerationMethod = "3d" | "llm" | "pip";
const PREMIUM_CREDITS = 100;
const BUILD_MODES = [
  { value: 'llm', label: 'Basic bricks', credits: 2 },
  { value: 'pip', label: 'All parts', credits: 20 },
] as const;
const MinifigStudio = lazy(() => import('../minifig/Studio'));

export const DEFAULT_GENERATION_METHOD: GenerationMethod = "pip";
export type ThreeDModel = "sam3d" | "trellis";
export const DEFAULT_THREE_D_MODEL: ThreeDModel = "sam3d";

export function GenerationModelSelector({
  model = DEFAULT_LLM_MODEL,
  mode = DEFAULT_GENERATION_METHOD,
  disabled = false,
  onChange,
}: {
  model?: string;
  mode?: GenerationMethod;
  disabled?: boolean;
  onChange: (model: string) => void;
}) {
  return (
    <div className="relative min-w-0 w-full sm:w-auto">
      <label htmlFor="landing-render-model" className="sr-only">Model</label>
      <select
        id="landing-render-model"
        value={model}
        disabled={disabled}
        onChange={event => {
          const option = getLlmModelOption(event.target.value);
          const selected = event.target.value;
          if (!option || !GENERATION_MODEL_OPTIONS.some(option => option.id === selected) || selected === model || disabled) return;
          onChange(selected);
          posthog.capture('landing_render_model_selected', {
            generation_method: mode === '3d' ? 'llm' : mode, model: selected, provider: option.provider,
          });
        }}
        className="min-h-11 w-full min-w-0 appearance-none cursor-pointer rounded-full border border-slate-200 bg-white py-2 pl-4 pr-10 text-sm text-slate-700 transition-colors hover:border-red-200 focus:border-[#f44336] focus:outline-none focus:ring-2 focus:ring-red-100 disabled:cursor-not-allowed disabled:opacity-50 sm:w-52"
      >
        {GENERATION_MODEL_OPTIONS.map(option => (
          <option key={option.id} value={option.id}>{option.label}</option>
        ))}
      </select>
      <ChevronDown aria-hidden="true" className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
    </div>
  );
}

export default function LandingPage({ imageLandingPath }: { imageLandingPath?: ImageLandingPath } = {}) {
  const [visit, setVisit] = useState(0);
  useEffect(() => {
    const restore = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      setVisit(current => current + 1);
      posthog.capture('landing_visit_reset', { source: 'history_restore' });
    };
    window.addEventListener('pageshow', restore);
    return () => window.removeEventListener('pageshow', restore);
  }, []);
  return <LandingPageVisit key={`${imageLandingPath || '/'}:${visit}`} imageLandingPath={imageLandingPath} />;
}

function LandingPageVisit({ imageLandingPath }: { imageLandingPath?: ImageLandingPath }) {
  const nativeIosApp = getNativeMobileShellInfo()?.platform === 'ios';
  const { pet } = usePet();
  const ldrawLanding = imageLandingPath === 'use-ai-to-edit-ldraw';
  const imageLanding = imageLandingPath ? IMAGE_LANDING_PAGES[imageLandingPath] : null;
  const landingViewportRef = useLandingViewport(!ldrawLanding);
  const { session, userProfile, loading: authLoading, isSupabaseConfigured } = useAuth();
  const canSeeRegularIdeas = session?.user.email?.toLowerCase() === 'jakejohnson3700@gmail.com';
  const localDevelopment = isLocalDevelopment();
  const [agentChoices, setAgentChoices] = useState<{ account: string; agents: BuildingAgent[];
    models: Partial<Record<BuildingAgent, AgentModel[]>>; examples: BuildingAgent[];
    premiumVersions?: BuildingAgentChoices['premiumVersions'] }>();
  const [examplesChoice, setExamplesChoice] = useState<{ account: string; on: boolean }>();
  const [oneByOneOwner, setOneByOneOwner] = useState<string>();
  const [engineChoice, setEngineChoice] = useState<{ account: string; version: IndependentVersion }>();
  const [largerPartsOwner, setLargerPartsOwner] = useState<string>();
  const [premiumOwner, setPremiumOwner] = useState<string>();
  const [modelChoice, setModelChoice] = useState<{ account: string; agent: BuildingAgent; model: AgentModel }>();
  const settingsOwner = session?.user.id ?? (localDevelopment ? 'local' : undefined);
  const accessToken = session?.access_token;
  const choices = agentChoices && agentChoices.account === settingsOwner ? agentChoices : undefined;
  const buildingAgent = DEFAULT_BUILDING_AGENT;
  const offeredModels = choices?.models[buildingAgent] ?? [];
  const offersPremium = offeredModels.includes('claude-opus-5-6-premium');
  const offeredVersions = choices?.premiumVersions ?? [];
  const agentModels: AgentModel[] = offeredModels.filter(model => model !== 'claude-opus-5-6-premium');
  const selectedModel = modelChoice && modelChoice.account === settingsOwner && modelChoice.agent === buildingAgent
    && agentModels.includes(modelChoice.model) ? modelChoice.model : undefined;
  const offersExamples = choices?.examples.includes(buildingAgent) || (localDevelopment && buildingAgent === DEFAULT_BUILDING_AGENT);
  useEffect(() => {
    if (!settingsOwner || (!localDevelopment && !accessToken)) return;
    const controller = new AbortController();
    let retry: ReturnType<typeof setTimeout>;
    const loadChoices = async () => {
      try {
        const choices = await PipAgentApiService.buildingAgents(accessToken, controller.signal);
        if (!controller.signal.aborted) setAgentChoices({ account: settingsOwner, ...choices });
      } catch (error) {
        if (controller.signal.aborted) return;
        setAgentChoices(undefined);
        // The local API can still be starting when Vite serves the page.
        if (localDevelopment && error instanceof TypeError) retry = setTimeout(loadChoices, 2000);
      }
    };
    void loadChoices();
    return () => { controller.abort(); clearTimeout(retry); };
  }, [accessToken, settingsOwner, localDevelopment]);
  const buddyChat = useBuildBuddyChat(pet.id, session?.access_token, session?.user.id || 'guest');
  const { generations, error: activityError, trackGeneration, dismissGeneration } = useGenerationActivity(
    session?.user.id || "anonymous", session?.access_token, !authLoading,
  );
  const { active: notificationActive, notifications } = useGenerationNotifications();
  const [createNewStage, setCreateNewStage] = useState<'list' | null>(null);
  const [recentBuildPage, setRecentBuildPage] = useState(0);
  const [recentBuildRefresh, setRecentBuildRefresh] = useState(0);
  const completedBuilds = useRecentCompletedBuilds(session?.access_token, session?.user.id, `${recentBuildRefresh}:${notifications.map(row => `${row.id}:${row.status}`).join(',')}`);
  const [prompt, setPrompt] = useState("");
  const previewOffer = useRef<PipOffer>(null);
  const [chosenIdea, setChosenIdea] = useState<string | null>(null);
  const [inventoryOpen, setInventoryOpen] = useState(false);
  const [minifigOpen, setMinifigOpen] = useState(() => typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('design') === 'minifig');
  const selection = useInventorySelection();
  const partsInventory = selection.inventory;
  const [hasEnteredChat, setHasEnteredChat] = useState(false);
  const [giftPlanning, setGiftPlanning] = useState(false);
  const giftReplyPending = buddyChat.turns.some(turn => turn.kind === 'gift' && !turn.reply);
  useEffect(() => {
    setGiftPlanning(false);
    setHasEnteredChat(false);
  }, [session?.user.id]);
  useEffect(() => {
    if (hasEnteredChat) posthog.capture('build_buddy_contextual_suggestion_shown');
  }, [hasEnteredChat]);
  const [notificationPromptId, setNotificationPromptId] = useState<string | null>(null);
  const [orderBarHeight, setOrderBarHeight] = useState(0);
  const [inputValidationMessage, setInputValidationMessage] = useState<string | null>(null);
  const checkingLocalPipKey = useRef(false);
  const toolsRef = useRef<LandingToolsHandle>(null);
  const promptInputRef = useRef<HTMLInputElement>(null);
  const settingsReturnFocus = useRef<HTMLButtonElement | null>(null);
  const settingsCloseRef = useRef<HTMLButtonElement>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const toggleSettings = (expanded: boolean) => {
    setSettingsOpen(expanded);
    posthog.capture('landing_generation_settings_toggled', { expanded });
  };
  const dismissSettings = () => {
    toggleSettings(false);
    settingsReturnFocus.current?.focus();
  };
  useEffect(() => { if (settingsOpen) settingsCloseRef.current?.focus(); }, [settingsOpen]);
  const handleSettingsKeyDown = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    dismissSettings();
  };
  const [size, setSize] = useState<SizeValue>("big");
  const [modelQuality, setModelQuality] = useState<ModelQuality>("regular");
  const startWithAllParts = typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('mode') === 'all_parts';
  const basicBricksEnabled = import.meta.env.VITE_ENABLE_BASIC_BRICKS === 'true';
  const [generationMethod, setGenerationMethod] = useState<GenerationMethod>(DEFAULT_GENERATION_METHOD);
  const [threeDModel, setThreeDModel] = useState<ThreeDModel>(DEFAULT_THREE_D_MODEL);
  const [maxPartsInput, setMaxPartsInput] = useState('');
  const maxParts = maxPartsInput === '' ? undefined : Number(maxPartsInput);
  const [llmModel, setLlmModel] = useState<string>(DEFAULT_LLM_MODEL);
  const generationSettings: GenerationSettingsAction = {
    open: settingsOpen,
    controls: 'landing-generation-settings',
    onOpen: trigger => { settingsReturnFocus.current = trigger; toggleSettings(true); },
  };

  const { account: billingAccount } = useBilling();
  const [photos, setPhotos] = useState<File[]>([]);
  const photoPreviews = usePhotoPreviews(photos);
  const imgFile = photos[0];
  const imagePreviewUrl = photoPreviews[0]?.url ?? null;
  const photoLimitReached = photos.length >= MAX_REFERENCE_PHOTOS;
  const preparingPhotosRef = useRef(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [preparingImage, setPreparingImage] = useState(false);
  const [imageUploadError, setImageUploadError] = useState<string | null>(null);
  const uploadRevision = useRef(0);

  const [focused, setFocused] = useState(false);
  const submittedOnTouch = useRef(false);
  const keyboardWasVisible = useRef(false);
  useEffect(() => {
    if (!focused) { keyboardWasVisible.current = false; return; }
    const viewport = window.visualViewport;
    const isTouchDevice = window.matchMedia?.('(pointer: coarse)').matches || navigator.maxTouchPoints > 0;
    if (!isTouchDevice) return;
    const keyboardOpen = () => Boolean(viewport && window.innerHeight - viewport.height - viewport.offsetTop > 120);
    const restoreBannerIfKeyboardClosed = () => {
      if (keyboardOpen()) { keyboardWasVisible.current = true; return; }
      if (keyboardWasVisible.current || document.visibilityState === 'visible') promptInputRef.current?.blur();
    };
    const onVisibilityChange = () => { if (document.visibilityState === 'visible') restoreBannerIfKeyboardClosed(); };
    const onViewportResize = () => {
      if (keyboardOpen()) keyboardWasVisible.current = true;
      else if (keyboardWasVisible.current) restoreBannerIfKeyboardClosed();
    };
    viewport?.addEventListener('resize', onViewportResize);
    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('pageshow', restoreBannerIfKeyboardClosed);
    return () => {
      viewport?.removeEventListener('resize', onViewportResize);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('pageshow', restoreBannerIfKeyboardClosed);
    };
  }, [focused]);

  // NEW: in‑place loading state
  const [loading, setLoading] = useState(false);
  const generationAbortRef = useRef<AbortController | null>(null);
  const [activeGenerationId, setActiveGenerationId] = useState<string | null>(null);

  // Generated model state
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedModelId = searchParams.get('id');
  const { state: locationState } = useLocation();
  const historyId = typeof locationState?.forkHistoryId === 'string' ? locationState.forkHistoryId : undefined;
  const [linkedModelId] = useState(requestedModelId);
  const landingModel = useLandingModel(session?.user.id || 'guest', session?.access_token, requestedModelId);
  const generation = landingModel.model?.generation;
  // A completed build always opens in Standard. Only a deliberate test selection changes its model.
  const premium = !generation && offersPremium && !!settingsOwner && premiumOwner === settingsOwner;
  const oneByOne = premium && oneByOneOwner === settingsOwner;
  const engineVersion = premium && engineChoice && engineChoice.account === settingsOwner
    && offeredVersions.includes(engineChoice.version) ? engineChoice.version : undefined;
  const useLargerParts = premium && !engineVersion && largerPartsOwner === settingsOwner;
  const agentModel = premium ? 'claude-opus-5-6-premium' : selectedModel ?? (agentModels.length ? 'gpt-6.2-sol' : undefined);
  const pipUsesOpenAi = buildingAgent === DEFAULT_BUILDING_AGENT && !agentModel?.startsWith('claude-');
  const useExamples = premium || (offersExamples && (examplesChoice && examplesChoice.account === settingsOwner ? examplesChoice.on : true));
  useEffect(() => {
    if (generation) {
      setPremiumOwner(undefined);
      setOneByOneOwner(undefined);
      setEngineChoice(undefined);
      setLargerPartsOwner(undefined);
      setModelChoice(undefined);
    }
  }, [generation?.generation_id]);
  const viewerSelection = `${session?.user.id || 'guest'}:${generation?.generation_id || ''}`;
  const activeViewer = useRef(viewerSelection);
  activeViewer.current = viewerSelection;
  const sharedDraft = Boolean(generation?.is_shared_draft);
  const displayedMethod = generation
    ? (usesMeshReference(generation) || generation.mode === 'all_parts' || isAllPartsAgentEndpoint(generation.endpoint) || isImportedModel(generation.endpoint) ? 'pip' : 'llm')
    : generationMethod;
  const basicInventory = useBasicPartsInventory(generationMethod === 'llm' ? partsInventory : null);
  useEffect(() => {
    if (!generation) return;
    setMaxPartsInput(generation.max_parts == null ? '' : String(generation.max_parts));
  }, [landingModel.model?.generation.generation_id]);

  const openModel = useCallback((id: string, retainModel = false, editHistoryId?: string, silent = false) => {
    landingModel.open(id, retainModel, silent);
    setSearchParams(current => {
      const next = new URLSearchParams(current);
      next.set('id', id);
      next.set('exact', '1');
      next.delete('instructions');
      next.delete('step');
      return next;
    }, { replace: true, ...(editHistoryId && { state: { forkHistoryId: editHistoryId } }) });
  }, [landingModel.open, setSearchParams]);
  const [editSubmitting, setEditSubmitting] = useState(false);
  const editSubmittingRef = useRef(false);
  const modelBusy = landingModel.busy || editSubmitting;
  const pendingEdit = Boolean(landingModel.model && !editSubmitting && landingModel.busy
    && landingModel.targetId !== landingModel.model.generation.generation_id);
  const pendingEditId = pendingEdit && landingModel.targetId !== landingModel.model?.generation.generation_id
    ? landingModel.targetId : null;
  const selectedActiveGeneration = generations.find(row => row.id === landingModel.targetId && isGenerationActive(row.status));
  const acceptedGenerationId = loading ? activeGenerationId
    : selectedActiveGeneration?.id || activeGenerationId || landingModel.targetId;
  const awaitingGenerationId = editSubmitting || (loading && !acceptedGenerationId);
  const pendingGeneration = !createNewStage && !landingModel.model && Boolean(acceptedGenerationId)
    && (loading || landingModel.pending || Boolean(selectedActiveGeneration) || landingModel.busy);
  const pendingGenerationId = pendingEdit ? pendingEditId
    : pendingGeneration ? selectedActiveGeneration?.id || activeGenerationId || landingModel.targetId : null;
  const pendingActivity = generations.find(row => row.id === pendingGenerationId);
  const processingBuilds = [...generations.filter(row => isGenerationActive(row.status))];
  for (const row of notificationActive || []) {
    if (!generations.some(generation => generation.id === row.id)) processingBuilds.push({
      id: row.id, prompt: row.prompt, status: row.status, createdAt: row.created_at,
    });
  }
  processingBuilds.sort((left, right) => (right.createdAt || '').localeCompare(left.createdAt || ''));
  const reloadVisit = useRef(typeof performance !== 'undefined'
    && typeof performance.getEntriesByType === 'function'
    && (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.type === 'reload').current;
  const restoredPendingOwner = useRef<string | null>(null);
  const pendingOwner = session?.user.id || 'guest';
  useEffect(() => {
    if (requestedModelId) { restoredPendingOwner.current = pendingOwner; return; }
    if (!reloadVisit || restoredPendingOwner.current === pendingOwner || authLoading || ldrawLanding
      || createNewStage || hasEnteredChat || loading) return;
    const pending = processingBuilds[0];
    if (!pending) return;
    restoredPendingOwner.current = pendingOwner;
    openModel(pending.id);
    posthog.capture('landing_pending_generation_restored', { generation_id: pending.id });
  }, [reloadVisit, requestedModelId, pendingOwner, authLoading, ldrawLanding, createNewStage, hasEnteredChat, loading, processingBuilds, openModel]);
  const visitGenerationIds = new Set(buddyChat.turns.map(turn => turn.generationId));
  const displayedGenerations = generations.filter(row => ldrawLanding || row.id === landingModel.targetId || visitGenerationIds.has(row.id))
    .map(row => row.id === landingModel.model?.generation.generation_id
    ? { ...row, status: landingModel.model.generation.status, isUnverifiedDraft: landingModel.model.generation.is_unverified_draft, previewWaitUntil: undefined } : row);
  const [generationError, setGenerationError] = useState<string | null>(null);

  const navigate = useNavigate();
  const [generationStats, setGenerationStats] = useState<GenerationStats | null>(null);
  const animatedGenerationStats = useAnimatedGenerationStats(localDevelopment ? null : generationStats);
  const displayedGenerationStats = localDevelopment ? generationStats : animatedGenerationStats;
  useEffect(() => {
    const polling = startPolling(async signal => {
      const stats = await GetGenerationStatsApiService.getGenerationStats(signal);
      if (!signal.aborted) setGenerationStats(stats);
    }, { intervalMs: 30_000 });
    return polling.stop;
  }, []);
  // Login modal state
  const [showLoginModal, setShowLoginModal] = useState(false);
  const [pendingGenerateAfterLogin, setPendingGenerateAfterLogin] = useState<{ prompt: string; photos: File[]; edit: boolean } | null>(null);
  const requireGenerationSignup = (requestedPrompt: string, requestedPhotos: File[], edit = false) => {
    if (!isSupabaseConfigured && localDevelopment) return false;
    if (authLoading) return true;
    if (!localDevelopment && (!session || billingAccount?.paid_features === false)) {
      openGenerationSubscription();
      return true;
    }
    if (session) return false;
    setPrompt(requestedPrompt);
    setPhotos(requestedPhotos);
    setPendingGenerateAfterLogin({ prompt: requestedPrompt, photos: requestedPhotos, edit });
    setShowLoginModal(true);
    posthog.capture('generation_signup_gate_shown', { surface: 'landing', input_type: requestedPhotos.length ? 'image' : 'text', is_edit: edit });
    return true;
  };

  // Restore pending form state after returning from a login redirect
  useEffect(() => {
    const raw = sessionStorage.getItem(PENDING_LANDING_STATE_KEY);
    if (!raw) return;
    sessionStorage.removeItem(PENDING_LANDING_STATE_KEY);
    try {
      const payload = JSON.parse(raw) as {
        prompt?: string;
        size?: SizeValue;
        modelQuality?: ModelQuality;
        generationMethod?: string;
        threeDModel?: string;
        llmModel?: string;
        maxParts?: number;
        partsInventory?: PartsInventory;
        inventoryEntries?: InventoryEntry[];
        resumeGeneration?: boolean;
        edit?: boolean;
        photos?: { name: string; type: string; base64: string }[];
        image?: { name: string; type: string; base64: string } | null;
      };
      if (typeof payload.prompt === 'string') setPrompt(payload.prompt);
      if (Number.isInteger(payload.maxParts) && payload.maxParts! >= 1 && payload.maxParts! <= 100000) setMaxPartsInput(String(payload.maxParts));
      if (payload.size) setSize(payload.size);
      if (payload.modelQuality) setModelQuality(payload.modelQuality);
      const hasInventory = Boolean(payload.partsInventory || payload.inventoryEntries?.length);
      const basicDraft = payload.generationMethod === 'llm' || (payload.generationMethod === '3d' && hasInventory);
      const resume3d = payload.resumeGeneration && payload.generationMethod === '3d' && !hasInventory;
      setGenerationMethod(resume3d ? '3d' : basicDraft && basicBricksEnabled && !startWithAllParts ? 'llm' : DEFAULT_GENERATION_METHOD);
      if (payload.inventoryEntries?.length) {
        selection.update(payload.inventoryEntries);
      } else if (payload.partsInventory?.parts?.length && typeof payload.partsInventory.name === 'string') {
        selection.update([{ inventory: payload.partsInventory, copies: 1 }]);
      }
      if (payload.resumeGeneration) {
        if (payload.threeDModel === 'sam3d' || payload.threeDModel === 'trellis') setThreeDModel(payload.threeDModel);
        if (GENERATION_MODEL_OPTIONS.some(option => option.id === payload.llmModel)) setLlmModel(payload.llmModel!);
      }
      const savedPhotos = payload.photos ?? (payload.image ? [payload.image] : []);
      const restoredPhotos = savedPhotos.slice(0, MAX_REFERENCE_PHOTOS).flatMap(photo => {
        try {
          const bytes = Uint8Array.from(atob(photo.base64), character => character.charCodeAt(0));
          return [new File([bytes], photo.name, { type: photo.type })];
        } catch (error) {
          console.warn('Failed to restore uploaded image after login:', error);
          return [];
        }
      });
      setPhotos(restoredPhotos);
      if (payload.resumeGeneration) {
        if (basicDraft && !basicBricksEnabled && !payload.edit) {
          setInputValidationMessage('Your draft is ready. Select Generate to build with All parts for 20 credits.');
        } else {
          setPendingGenerateAfterLogin({ prompt: payload.prompt || '', photos: restoredPhotos, edit: Boolean(payload.edit) });
        }
      }
    } catch (err) {
      console.warn('Failed to parse pending landing state:', err);
    }
  }, []);

  const onPickImage = (uploadPosition: 'landing_upload_card' | 'input_left_icon' | 'image_upload_section' | 'buddy_dialogue' = 'image_upload_section') => {
    if (photoLimitReached || preparingPhotosRef.current) return;
    posthog.capture('landing_image_picker_opened', { page: imageLandingPath ?? '/', upload_position: uploadPosition });
    fileInputRef.current?.click();
  };
  useEffect(() => {
    if (!ldrawLanding) posthog.capture('landing_image_upload_control_shown', {
      page: imageLandingPath ?? '/', upload_position: imageLanding ? 'input_left_icon' : 'landing_upload_card',
    });
  }, [imageLandingPath, ldrawLanding]);
  const selectPhotos = async (files: File[], source: 'picker' | 'drop') => {
    const selected = files.slice(0, MAX_REFERENCE_PHOTOS - photos.length);
    if (!selected.length || preparingPhotosRef.current) return;
    if (settingsOpen) toggleSettings(false);
    const revision = ++uploadRevision.current;
    preparingPhotosRef.current = true;
    setPreparingImage(true);
    setImageUploadError(null);
    const results = await Promise.allSettled(selected.map(prepareReferencePhoto));
    if (revision !== uploadRevision.current) return;
    const prepared = results.flatMap(result => result.status === 'fulfilled' ? [result.value] : []);
    const failure = results.find(result => result.status === 'rejected');
    if (failure) setImageUploadError(failure.reason instanceof Error ? failure.reason.message : 'Unable to read this image.');
    if (prepared.length) {
      setGiftPlanning(false);
      setPhotos(current => [...current, ...prepared]);
      setInputValidationMessage(null);
      for (const photo of prepared) {
        posthog.capture('landing_image_uploaded', { page: imageLandingPath ?? '/', source, format: photo.type });
      }
    }
    preparingPhotosRef.current = false;
    setPreparingImage(false);
  };
  const removePhoto = (index: number) => {
    setPhotos(current => current.filter((_, photoIndex) => photoIndex !== index));
    setImageUploadError(null);
    posthog.capture('landing_image_removed', { page: imageLandingPath ?? '/', photo_position: index + 1 });
  };
  const clearPhotos = () => {
    uploadRevision.current++;
    preparingPhotosRef.current = false;
    setPreparingImage(false);
    setImageUploadError(null);
    setPhotos([]);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };
  const onFileChange: React.ChangeEventHandler<HTMLInputElement> = (event) => {
    const files = Array.from(event.target.files ?? []);
    event.target.value = '';
    void selectPhotos(files, 'picker');
  };

  // Drag-and-drop state & handlers
  const [isDragging, setIsDragging] = useState(false);
  const dragCounter = useRef(0);

  const handleDragEnter = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current++;
    if (!photoLimitReached && e.dataTransfer.types.includes('Files')) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    dragCounter.current--;
    if (dragCounter.current === 0) {
      setIsDragging(false);
    }
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setIsDragging(false);
    dragCounter.current = 0;
    if (loading || buddyChat.routing || modelBusy) return;
    void selectPhotos(Array.from(e.dataTransfer.files ?? []), 'drop');
  };

  // Persist current form state so it can be restored after a login redirect.
  const savePendingLandingState = async (): Promise<void> => {
    try {
      const draftPhotos = await Promise.all(photos.map(async file => ({
        name: file.name, type: file.type, base64: (await encodeReferencePhoto(file)).imageBase64,
      })));
      const payload = {
        prompt,
        size,
        modelQuality,
        generationMethod: pendingGenerateAfterLogin?.edit ? displayedMethod : generationMethod,
        threeDModel,
        llmModel,
        maxParts,
        inventoryEntries: selection.entries,
        photos: draftPhotos,
        resumeGeneration: Boolean(pendingGenerateAfterLogin),
        edit: pendingGenerateAfterLogin?.edit,
      };
      sessionStorage.setItem(PENDING_LANDING_STATE_KEY, JSON.stringify(payload));
    } catch (err) {
      throw new Error('Unable to save your draft before sign-in. Try a smaller image.', { cause: err });
    }
  };

  const blockWithoutLocalPipKey = async (text: string, photo: File | null) => {
    if (checkingLocalPipKey.current) return true;
    checkingLocalPipKey.current = true;
    try {
      const status = await LocalProvidersApiService.getApiKeyStatus('openai', undefined, false);
      if (status.api_key_configured !== false) return false;
      setHasEnteredChat(true);
      const id = buddyChat.startTurn(text, photo);
      buddyChat.updateTurn(id, { reply: 'I need an OpenAI API key to build. A TypeSafe (Jev) API key is optional and helps me find better examples. You can add both in Settings.' });
      posthog.capture('landing_local_generation_openai_key_required');
      return true;
    } catch {
      return false;
    } finally {
      checkingLocalPipKey.current = false;
    }
  };

  const onGenerate = async (requestedPrompt = prompt, requestedPhotos = photos, existingTurnId?: number) => {
    const requestedImage = requestedPhotos[0];
    // Prevent multiple simultaneous calls
    if (loading || preparingImage) return;

    if (imageLanding && !requestedImage && !requestedPrompt.trim()) {
      setImageUploadError('Upload an image to get started. You can add optional instructions below.');
      posthog.capture('landing_generation_image_required', { page: imageLandingPath });
      return;
    }

    // Validate input: either text prompt or image required
    if (!requestedImage && !requestedPrompt.trim()) {
      setGenerationError(null);
      setInputValidationMessage("Describe what you’d like to build, or upload an image to get started.");
      promptInputRef.current?.focus();
      posthog.capture("landing_generation_input_required");
      return;
    }

    if (localDevelopment && existingTurnId === undefined && generationMethod === 'pip' && pipUsesOpenAi &&
        await blockWithoutLocalPipKey(requestedPrompt.trim(), requestedImage ?? null)) return;
    setInputValidationMessage(null);

    if (partsInventory && generationMethod === 'llm' && !basicInventory.result?.inventory) {
      setInputValidationMessage(basicInventory.loading ? 'Checking your pieces. Please wait…' : basicInventory.error || 'No pieces match the Basic bricks palette. Choose All parts in generation settings.');
      return;
    }
    if (requireGenerationSignup(requestedPrompt, requestedPhotos)) return;

    // Clear previous results and errors
    setGenerationError(null);
    
    // Clear old recently prompted generation ID before starting new one
    localStorage.removeItem('recently_prompted_generation_id');
    
    // Start loading
    setCreateNewStage(null);
    setLoading(true);
    const controller = new AbortController();
    generationAbortRef.current = controller;
    setActiveGenerationId(null);
    const generationStartedAt = new Date().toISOString();
    const submittedPrompt = requestedPrompt.trim();
    const turnId = existingTurnId ?? buddyChat.startTurn(submittedPrompt, requestedImage);
    
    try {
      const referencePhotos = await Promise.all(requestedPhotos.map(encodeReferencePhoto));
      const imageBase64 = referencePhotos[0]?.imageBase64;
      buddyChat.requestReply(turnId, submittedPrompt, imageBase64, requestedImage?.type);
      // Convert size to voxelSize (similar to BrickBuilder component)
      // scale conversion from: https://chatgpt.com/share/690f88ae-7234-8006-bca8-a56e991721fb
      const getVoxelSize = (size: SizeValue): number => {
        switch (size) {
          case 'tiny': return Math.round((40 + 199) / 18.333);
          case 'medium': return Math.round((125 + 199) / 18.333);
          case 'big': return 40;
          default: return Math.round((125 + 199) / 18.333);
        }
      };
      
      let postResponse;
      let modelName: string;
      
      // Get modelOption based on quality selection
      const modelOption = MODEL_QUALITY_PRESETS.find(q => q.value === modelQuality)?.modelOption || 'b';
      
      const promptOption = DEFAULT_PROMPT_OPTION;
      
      // Get auth token if user is logged in
      const authToken = session?.access_token;
      
      // The viewer owns progress visuals. The stream only supplies the active build ID.
      const handleStreamEvent = (event: StreamEvent) => {
        if (controller.signal.aborted || !('type' in event) || event.type !== 'pipeline') return;
        const pipeline = event as PipelineEvent;
        if (pipeline.generation_id) {
          setActiveGenerationId(pipeline.generation_id);
          clearPhotos();
        }
      };

      // Image generation always streams via the SSE endpoint. The 3D model
      // only decides how the 3D step runs: SAM3D (streamed live voxels) or
      // Trellis (non-streamed).
      const stream3d = threeDModel === 'sam3d';

      if (generationMethod === 'pip') {
        postResponse = await PipAgentApiService.generate({
          ...DEFAULT_PIP_OPTIONS,
          inventorySources: inventorySources(selection.entries),
          partsInventory: partsInventory ?? undefined,
          maxParts,
          model: llmModel,
          buildingAgent,
          agentModel: localDevelopment && !premium ? selectedModel : agentModel,
          useExamples,
          ...(oneByOne && { premiumVersion: ONE_BY_ONE }),
          ...(engineVersion && { premiumVersion: engineVersion }),
          ...(useLargerParts && { useLargerParts: true }),
          prompt: requestedPrompt.trim() || undefined,
          ...(buildPhotoOptions(referencePhotos) ?? { imageBase64: undefined }),
          detailLevel: getVoxelSize(size),
        }, authToken);
        modelName = requestedPrompt.trim() || requestedImage?.name.replace(/\.[^/.]+$/, '') || 'full-set-model';
      } else if (generationMethod === 'llm') {
        postResponse = await LlmToBricksApiService.generate(
          {
            inventorySources: inventorySources(selection.entries),
            partsInventory: partsInventory ? basicInventory.result?.inventory ?? undefined : undefined,
            prompt: requestedPrompt.trim() || undefined,
            ...buildPhotoOptions(referencePhotos),
            detailLevel: getVoxelSize(size),
            model: llmModel,
            maxParts,
          },
          authToken,
        );
        modelName = requestedPrompt.trim() || requestedImage?.name.replace(/\.[^/.]+$/, '') || 'llm-model';
      } else if (requestedImage) {
        console.log(`Generating from image (3D model: ${threeDModel}):`, requestedImage.name);
        postResponse = await ImageToBricksApiService.generateBricksFromImageStream(
          referencePhotos[0].imageBase64,
          getVoxelSize(size),
          authToken,
          modelOption,
          promptOption,
          handleStreamEvent,
          stream3d,
          'trimesh',
          requestedPrompt.trim(),
          controller.signal,
          referencePhotos.slice(1),
        );
        modelName = requestedPrompt.trim() || requestedImage.name.replace(/\.[^/.]+$/, ''); // Remove file extension
      } else {
        console.log(`Generating from text prompt (3D model: ${threeDModel}):`, requestedPrompt.trim());
        postResponse = await TextToBricksApiService.generateBricksFromTextStream(
          requestedPrompt.trim(),
          getVoxelSize(size),
          authToken,
          modelOption,
          promptOption,
          handleStreamEvent,
          stream3d,
          'trimesh',
          controller.signal,
        );
        modelName = requestedPrompt.trim();
      }
      
      if (controller.signal.aborted) return;
      const generationId = postResponse.generation_id;
      buddyChat.updateTurn(turnId, { generationId, method: generationMethod });
      setPrompt('');
      posthog.capture('generation_started', { generation_id: generationId, page: window.location.pathname,
        input_type: requestedImage ? 'image' : 'text', generation_method: generationMethod, generation_source: 'composer' });
      clearPhotos();
      setActiveGenerationId(generationId);
      console.log('Generation started, polling for status:', generationId);
      
      // Save generation ID immediately so page reload can resume polling
      localStorage.setItem(STORAGE_KEYS.GENERATION_ID, generationId);
      // Save as recently prompted generation for priority checking on page load
      localStorage.setItem('recently_prompted_generation_id', generationId);
      // If created while logged out, remember it so it can be claimed on login.
      if (!session) recordAnonymousGeneration(generationId);
      
      if (generationMethod === 'llm' || generationMethod === 'pip') {
        openModel(generationId);
        trackGeneration({ id: generationId, prompt: modelName, status: 'started', endpoint: generationMethod === 'pip' ? allPartsAgentEndpoint(buildingAgent) : 'llmToBricks',
          isPremium: generationMethod === 'pip' && premium,
          buildingAgent: generationMethod === 'pip' ? inProcessAgent(buildingAgent) : undefined, createdAt: generationStartedAt });
        setNotificationPromptId(generationId);
        setCreateNewStage(null);
        setLoading(false);
        return;
      }

      const completedGeneration = await GetGenerationApiService.pollUntilComplete(
        generationId, () => {}, 2500, Infinity, controller.signal
      );

      console.log('Generation completed:', completedGeneration.generation_id);
      
      if (controller.signal.aborted) return;
      setLoading(false);
      openModel(completedGeneration.generation_id);
      if (!session) recordAnonymousGeneration(completedGeneration.generation_id);
      
    } catch (error) {
      if (controller.signal.aborted) return;
      if (error instanceof DOMException && error.name === 'AbortError') {
        setLoading(false);
        setActiveGenerationId(null);
        localStorage.removeItem('recently_prompted_generation_id');
        return;
      }
      console.error('Generation failed:', error);
      const message = buildFailureMessage(error);
      setGenerationError(message);
      buddyChat.updateTurn(turnId, { error: message, reply: undefined });
      setLoading(false);
      // Clear the recently prompted ID on failure
      localStorage.removeItem('recently_prompted_generation_id');
    }
  };

  const submitModelEdit = async (existingTurnId?: number, requestedPrompt = prompt, requestedPhotos = photos) => {
    const model = landingModel.model;
    if (!model || modelBusy || preparingImage || editSubmittingRef.current || !requestedPrompt.trim()) return;
    const editAgent = inProcessAgent(model.generation.building_agent) ?? buildingAgent;
    if (requireGenerationSignup(requestedPrompt, requestedPhotos, true)) return;
    editSubmittingRef.current = true;
    setCreateNewStage(null);
    setEditSubmitting(true);
    setGenerationError(null);
    const submittedPrompt = requestedPrompt.trim();
    const sourceId = model.generation.generation_id;
    const turnId = existingTurnId ?? buddyChat.startTurn(submittedPrompt, requestedPhotos[0] ?? null);
    buddyChat.requestReply(turnId, submittedPrompt);
    posthog.capture('landing_model_ai_edit_submitted', { generation_id: sourceId, prompt_length: submittedPrompt.length, has_image: Boolean(requestedPhotos.length) });
    try {
      const referencePhotos = await Promise.all(requestedPhotos.map(encodeReferencePhoto));
      const mesh = usesMeshReference(model.generation);
      const editPhotos = mesh ? await meshEditPhotos(model.generation.glb_url, referencePhotos) : referencePhotos;
      const pip = mesh || model.generation.mode === 'all_parts' || isAllPartsAgentEndpoint(model.generation.endpoint) || isImportedModel(model.generation.endpoint);
      const response = pip
        ? await PipAgentApiService.edit(sourceId, submittedPrompt, session?.access_token, buildPhotoOptions(editPhotos), {
          model: llmModel, maxParts, authMode: 'api_key',
          buildingAgent: editAgent,
          agentModel: selectedModel,
        })
        : await LlmToBricksApiService.generate({ sourceGenerationId: sourceId, prompt: submittedPrompt, model: llmModel, maxParts, ...buildPhotoOptions(referencePhotos) }, session?.access_token);
      const id = response.generation_id;
      localStorage.setItem(STORAGE_KEYS.GENERATION_ID, id);
      if (!session) recordAnonymousGeneration(id);
      buddyChat.updateTurn(turnId, { generationId: id, method: pip ? 'pip' : 'llm' });
      trackGeneration({ id, prompt: submittedPrompt, status: 'started', endpoint: pip ? allPartsAgentEndpoint(editAgent) : 'llmToBricks',
        buildingAgent: inProcessAgent(editAgent), createdAt: new Date().toISOString() });
      openModel(id, true);
      clearPhotos();
      setNotificationPromptId(id);
      setCreateNewStage(null);
      setPrompt('');
    } catch (error) {
      console.error('Model edit failed:', error);
      const message = buildFailureMessage(error);
      setGenerationError(message);
      buddyChat.updateTurn(turnId, { error: message, reply: undefined });
      posthog.capture('landing_model_ai_edit_failed', { generation_id: sourceId });
    } finally {
      editSubmittingRef.current = false;
      setEditSubmitting(false);
    }
  };

  const resetWorkspace = () => {
    restoredPendingOwner.current = pendingOwner;
    landingModel.reset();
    setSearchParams(current => {
      const next = new URLSearchParams(current);
      next.delete('id');
      next.delete('exact');
      next.delete('instructions');
      next.delete('step');
      return next;
    }, { replace: true });
    setGiftPlanning(false);
    setPrompt('');
    setGenerationError(null);
    setInputValidationMessage(null);
    clearPhotos();
  };
  const resetToWelcome = () => {
    resetWorkspace();
    buddyChat.resetConversation();
    setHasEnteredChat(false);
    setRecentBuildPage(0);
    setRecentBuildRefresh(current => current + 1);
    setCreateNewStage(null);
  };
  const createNewModel = () => {
    posthog.capture('landing_model_create_new_clicked', { generation_id: landingModel.model?.generation.generation_id });
    resetToWelcome();
  };

  const submitGeneration = (requestedPrompt = prompt, requestedPhotos = photos, existingTurnId?: number) => {
    if (loading) return;
    posthog.capture('landing_generate_clicked', {
      page: window.location.pathname,
      input_type: requestedPhotos.length ? 'image' : 'text',
      generation_method: generationMethod,
      model: generationMethod === '3d' ? threeDModel
        : generationMethod === 'pip' && buildingAgent === 'pip-agent' ? agentModel ?? 'gpt-6.2-sol' : llmModel,
      has_prompt: Boolean(requestedPrompt.trim()),
      has_image: Boolean(requestedPhotos.length),
      size,
      is_authenticated: Boolean(session),
    });
    void onGenerate(requestedPrompt, requestedPhotos, existingTurnId);
  };
  const showBuilds = () => {
    posthog.capture('landing_builds_opened', { surface: 'pet_dialogue', processing_count: processingBuilds.length, completed_count: completedBuilds.length });
    setRecentBuildPage(0);
    setRecentBuildRefresh(current => current + 1);
    setCreateNewStage('list');
  };
  const returnToWelcome = () => {
    posthog.capture('landing_chat_back_clicked', { surface: 'pet_dialogue' });
    buddyChat.resetConversation();
    setHasEnteredChat(false);
    setGiftPlanning(false);
    setPrompt('');
    setInputValidationMessage(null);
    clearPhotos();
  };

  const startGiftPlanning = (message: string, id: number) => {
    setGiftPlanning(true);
    setPrompt('');
    clearPhotos();
    setInputValidationMessage(null);
    buddyChat.updateTurn(id, { kind: 'gift' });
    void buddyChat.requestGiftReply(id, message, true);
    promptInputRef.current?.focus();
  };

  const sendGiftMessage = (message: string, id: number) => {
    if (giftReplyPending || !message) return;
    buddyChat.updateTurn(id, { kind: 'gift' });
    setPrompt('');
    void buddyChat.requestGiftReply(id, message);
  };

  const suggestImageUpload = (id: number) => {
    setGiftPlanning(false);
    setPrompt('');
    const desktop = window.matchMedia?.('(min-width: 768px) and (hover: hover) and (pointer: fine)').matches ?? false;
    buddyChat.updateTurn(id, { kind: 'upload', reply: desktop
      ? 'Drop a picture here, or click Upload image below.'
      : 'Tap Upload image below to pick a picture.' });
  };

  const voxelBuild = ['glbToBricks', 'objToBricks', 'voxelsToBricks'].includes(landingModel.model?.generation.endpoint ?? '');
  const handleUserMessage = async () => {
    if (buddyChat.routing || loading || preparingImage || (landingModel.model && modelBusy) || giftReplyPending) return;
    if (!prompt.trim() && !imgFile) {
      if (!landingModel.model) submitGeneration();
      return;
    }
    const text = prompt.trim();
    const mayPreview = canSeeRegularIdeas && !partsInventory && !landingModel.model && generationMethod === 'pip'
      && !chosenIdea && !buddyChat.turns.length;
    if (imgFile && mayPreview && previewOffer.current?.open()) return;
    setFocused(false);
    // Attaching a reference is an explicit build or edit request. Keep the written brief intact.
    if (imgFile || (!landingModel.model && (partsInventory || (generationMethod === 'pip' && text === chosenIdea)))) {
      setHasEnteredChat(true);
      if (landingModel.model) void submitModelEdit(undefined, text, photos);
      else submitGeneration(text, photos);
      return;
    }
    // Edits use the saved design's model. The backend checks its provider key.
    if (localDevelopment && !landingModel.model && pipUsesOpenAi && await blockWithoutLocalPipKey(text, null)) return;
    // Keep the preview dialog mounted while the local key check is in flight.
    setHasEnteredChat(true);
    const result = await buddyChat.routeMessage(text, null,
      landingModel.model ? landingModel.model.generation.name || landingModel.model.generation.prompt || 'Current model' : undefined,
      giftPlanning);
    if (!result) return;
    if (result.intent === 'preview_model') {
      if (activeViewer.current !== viewerSelection) return;
      const id = landingModel.model?.generation.generation_id;
      setPrompt('');
      setGiftPlanning(false);
      setGenerationError(null);
      if (!id) {
        buddyChat.updateTurn(result.id, { reply: 'Open a model to see it in the viewer.' });
        return;
      }
      try {
        const reply = await BuildBuddyApi.viewerReply(id, session?.user.id ?? 'guest', session?.access_token);
        buddyChat.updateTurn(result.id, { reply });
        posthog.capture('build_buddy_tool_used', { action: 'preview_model', has_model: true });
      } catch (error) {
        buddyChat.updateTurn(result.id, { error: error instanceof Error ? error.message : 'Could not complete the viewer reply. Please try again.' });
        posthog.capture('build_buddy_tool_failed', { action: 'preview_model', has_model: true });
      }
    } else if (isBuddyToolIntent(result.intent)) {
      setPrompt('');
      setGiftPlanning(false);
      const reply = await toolsRef.current?.runTool(result.intent, landingModel.model?.generation.generation_id)
        || 'I couldn’t open that tool. Try the Tools menu.';
      buddyChat.updateTurn(result.id, { reply });
    } else if (result.intent === 'generate') {
      setGiftPlanning(false);
      if (mayPreview && previewOffer.current?.open()) {
        // Return the first routed prompt to its composer until a build is explicitly chosen.
        buddyChat.resetConversation();
        setHasEnteredChat(false);
        return;
      }
      if (landingModel.model) void submitModelEdit(result.id, result.buildPrompt ?? text, photos);
      else submitGeneration(result.buildPrompt ?? text, photos, result.id);
    } else if (result.intent === 'upload') {
      posthog.capture('build_buddy_suggestion_submitted', { suggestion: 'upload' });
      suggestImageUpload(result.id);
    } else if (result.intent === 'gift') {
      if (giftPlanning && text.toLowerCase().replace(/[.!?]+$/, '') !== GIFT_PROMPT_SUGGESTION.toLowerCase()) {
        sendGiftMessage(text, result.id);
      } else {
        posthog.capture('build_buddy_suggestion_submitted', { suggestion: 'gift' });
        startGiftPlanning(text, result.id);
      }
    } else {
      setPrompt('');
      buddyChat.requestReply(result.id, text, undefined, undefined, result.intent);
    }
  };

  // Resume only after AuthContext exposes the new token; never reuse a guest closure.
  useEffect(() => {
    if (!pendingGenerateAfterLogin || !session || authLoading || loading) return;
    if (partsInventory && generationMethod === 'llm' && basicInventory.loading) return;
    if (pendingGenerateAfterLogin.edit && !landingModel.model) return;
    const pending = pendingGenerateAfterLogin;
    setPendingGenerateAfterLogin(null);
    setShowLoginModal(false);
    sessionStorage.removeItem(PENDING_LANDING_STATE_KEY);
    posthog.capture('generation_signup_gate_completed', { surface: 'landing' });
    if (pending.edit) void submitModelEdit(undefined, pending.prompt, pending.photos);
    else void onGenerate(pending.prompt, pending.photos);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingGenerateAfterLogin, session, authLoading, loading, landingModel.model, partsInventory, generationMethod, basicInventory.loading]);

  const petState = usePetActivity(loading || modelBusy || displayedGenerations.some(row => isGenerationActive(row.status)), Boolean(landingModel.model), Boolean(generationError || landingModel.error));

  const sendLabel = buddyChat.routing ? 'Sending…' : landingModel.model ? modelBusy ? 'Editing…' : 'Apply edit' : giftPlanning ? 'Send' : 'Create';
  const latestChatTurn = buddyChat.turns.at(-1);
  const canReturnToWelcome = Boolean(latestChatTurn?.reply || latestChatTurn?.error)
    && !buddyChat.turns.some(turn => turn.generationId)
    && !landingModel.model && !pendingGeneration && !pendingEdit && !loading && !buddyChat.routing
    && !createNewStage;
  const nextConversationStarted = !ldrawLanding
    && (hasEnteredChat || buddyChat.turns.length > 0 || Boolean(requestedModelId) || Boolean(landingModel.model) || Boolean(createNewStage));
  // Preserve the composer stage while routing or uploading; a loading flag is
  // not evidence that the server has accepted a background generation.
  const previousConversationStage = useRef(false);
  const waitingForSubmission = buddyChat.routing || awaitingGenerationId;
  const conversationStarted = waitingForSubmission ? previousConversationStage.current : nextConversationStarted;
  useEffect(() => {
    if (!waitingForSubmission) previousConversationStage.current = nextConversationStarted;
  }, [waitingForSubmission, nextConversationStarted]);
  const welcomeScreen = !conversationStarted && !ldrawLanding && !imageLanding;
  const compactEditor = useMediaQuery('(max-width: 1023px)');
  const modelEditFocused = Boolean(compactEditor && focused && landingModel.model && !pendingEdit && !pendingGeneration);
  useEffect(() => {
    if (!modelEditFocused) return;
    const onOutsidePointerDown = (event: PointerEvent) => {
      const form = promptInputRef.current?.form;
      if (!form || !(event.target instanceof Node) || form.contains(event.target)) return;
      if (document.activeElement instanceof HTMLElement && form.contains(document.activeElement)) {
        document.activeElement.blur();
      }
      setFocused(false);
    };
    document.addEventListener('pointerdown', onOutsidePointerDown, true);
    return () => document.removeEventListener('pointerdown', onOutsidePointerDown, true);
  }, [modelEditFocused]);
  const footerEnabled = !ldrawLanding && !conversationStarted && !pendingGeneration && !inventoryOpen && !minifigOpen;
  const uploadFirstComposer = welcomeScreen && !landingModel.model;
  useEffect(() => {
    if (!prompt && !focused) setChosenIdea(null);
  }, [prompt, focused]);
  const suggestions = (canSeeRegularIdeas || partsInventory) && generationMethod === 'pip'
    && !landingModel.model && (uploadFirstComposer || imageLanding)
    ? <PipSuggestions ref={previewOffer} input={{ prompt, photos, inventory: partsInventory, token: session?.access_token }}
        onBuild={() => submitGeneration(prompt.trim(), photos)}
        busy={loading || buddyChat.routing || preparingImage || modelBusy}
        onSelect={(idea, references) => {
          setChosenIdea(idea);
          setPrompt(idea);
          setPhotos(references);
          setImageUploadError(null);
          setInputValidationMessage(null);
          setGiftPlanning(false);
          if (settingsOpen) toggleSettings(false);
        }} />
    : null;
  const createNew = (requestedModelId || landingModel.model) ? <button type="button" className="landing-create-new landing-action-button"
    disabled={editSubmitting || buddyChat.routing} onClick={createNewModel}>
    <Sparkles aria-hidden="true" className="h-4 w-4 shrink-0" /><span>Create new</span>
  </button> : null;
  const todayProcessingBuilds = processingBuilds.filter(row => isBuildFromToday(row.createdAt));
  const todayCompletedBuilds = completedBuilds.filter(row => isBuildFromToday(row.created_at));
  const hasBuildsToday = todayProcessingBuilds.length > 0 || todayCompletedBuilds.length > 0;

  const generationActivity = (
    <GenerationActivityList generations={landingModel.model ? displayedGenerations.filter(row => row.status !== 'completed') : displayedGenerations} error={displayedGenerations.length || ldrawLanding ? activityError : null} onDismiss={dismissGeneration} buddyDialogue={!ldrawLanding}
      notificationPromptId={notificationPromptId} onNotificationPromptShown={() => setNotificationPromptId(null)}
      onOpen={id => { openModel(id); window.scrollTo({ top: 0, behavior: 'smooth' }); }}
      onCancelled={id => {
        const row = generations.find(generation => generation.id === id);
        if (row) trackGeneration({ ...row, status: 'cancelled', previewWaitUntil: undefined });
      }} />
  );

  return (
    <div
      ref={landingViewportRef}
      data-model-edit-focused={modelEditFocused || undefined}
      className={ldrawLanding ? "min-h-screen overflow-x-hidden text-slate-900 relative" : `landing-page text-slate-900${welcomeScreen ? ' landing-page--welcome' : ''}${conversationStarted ? ' landing-page--conversation-started' : ''}${footerEnabled ? ' landing-page--browse' : ''}`}
      style={{ backgroundColor: "#fbfbfd", '--landing-order-banner-height': `${orderBarHeight}px` } as React.CSSProperties}
      onDragEnter={inventoryOpen || minifigOpen ? undefined : handleDragEnter}
      onDragLeave={inventoryOpen || minifigOpen ? undefined : handleDragLeave}
      onDragOver={inventoryOpen || minifigOpen ? undefined : handleDragOver}
      onDrop={inventoryOpen || minifigOpen ? undefined : handleDrop}
    >
      {/* Drag-and-drop overlay */}
      {isDragging && (
        <div
          className="fixed inset-0 flex items-center justify-center bg-black/40 backdrop-blur-sm"
          style={{ zIndex: 9999, pointerEvents: 'none' }}
        >
          <div className="rounded-2xl border-4 border-dashed border-white bg-white/20 px-12 py-10 text-center">
            <ImageIcon className="mx-auto mb-3 h-12 w-12 text-white" />
            <p className="text-xl font-semibold text-white">Drop image to upload</p>
          </div>
        </div>
      )}
      <SEO
        title={imageLanding?.title}
        description={imageLanding?.description}
        keywords={imageLanding?.keywords}
        url={`https://brickbuilder.ai/${imageLandingPath ?? ""}`}
      />

      <FallingBricks density={22} opacity={0.25} zIndex={0} christmas />

      <LoginModal
        open={showLoginModal}
        intent={pendingGenerateAfterLogin ? "claim_credits" : "sign_in"}
        onClose={() => {
          setShowLoginModal(false);
          setPendingGenerateAfterLogin(null);
          sessionStorage.removeItem(PENDING_LANDING_STATE_KEY);
        }}
        onSuccess={() => setShowLoginModal(false)}
        redirectTo={typeof window === 'undefined' ? '/' : window.location.pathname + window.location.search}
        onBeforeOAuthRedirect={savePendingLandingState}
      />
      <div className={`mx-auto flex w-full max-w-screen-xl flex-col px-4 sm:px-6 md:px-8 lg:px-10 pt-6 relative ${ldrawLanding ? 'min-h-screen pb-8' : 'landing-page-shell'}`} style={{ zIndex: 10 }}>
        <LandingHeader toolsRef={toolsRef} model={landingModel.model} modelBusy={modelBusy} createNew={createNew} page={`/${imageLandingPath ?? ''}`} onLoginClick={() => setShowLoginModal(true)}
          generationSettings={ldrawLanding ? undefined : generationSettings} />

        {!ldrawLanding && !landingModel.model && <div className="existing-parts-tabs" role="group" aria-label="Design source">
          <button type="button" aria-pressed={!inventoryOpen && !minifigOpen} onClick={() => {
            setMinifigOpen(false); setInventoryOpen(false); posthog.capture('existing_parts_tab_selected', { tab: 'create' });
          }}>Create a design</button>
          <button type="button" aria-pressed={inventoryOpen} disabled={loading || modelBusy || buddyChat.routing} onClick={() => {
            setMinifigOpen(false); setInventoryOpen(true); setSettingsOpen(false); posthog.capture('existing_parts_tab_selected', { tab: 'existing_set' });
          }}>Design from existing parts</button>
          <button type="button" aria-pressed={minifigOpen} disabled={loading || modelBusy || buddyChat.routing} onClick={() => {
            setInventoryOpen(false); setMinifigOpen(true); setSettingsOpen(false); posthog.capture('existing_parts_tab_selected', { tab: 'custom_minifig' });
          }}>Custom minifig</button>
        </div>}
        {minifigOpen ? <Suspense fallback={<p>Loading minifig studio…</p>}><MinifigStudio key={session?.user.id || "guest"} owner={session?.user.id || "guest"} onLogin={() => setShowLoginModal(true)} /></Suspense> : inventoryOpen ? <ExistingPartsDesigner onLogin={() => setShowLoginModal(true)} onSelect={inventory => {
          selection.update([...selection.entries, { inventory, copies: 1 }]);
          if (generationMethod === '3d') setGenerationMethod(basicBricksEnabled ? 'llm' : DEFAULT_GENERATION_METHOD);
          setInventoryOpen(false);
          setGiftPlanning(false); setCreateNewStage(null);
        }} /> : <main className={`${partsInventory ? 'landing-inventory-return ' : ''}flex flex-1 flex-col items-center text-center w-full ${ldrawLanding ? '' : 'landing-page-main'}`}>
          {ldrawLanding ? <h1 className="sr-only">{imageLanding?.uploadTitle || 'Build a custom brick model with BrickBuilder'}</h1>
            : <div className={`landing-page-intro${conversationStarted ? ' landing-page-intro--hidden' : ''}`} aria-hidden={conversationStarted}>
              <div className="landing-page-intro-content">
                <div className={`landing-hero-heading${welcomeScreen ? ' landing-hero-heading--with-pet' : ''}${nativeIosApp ? ' landing-hero-heading--compatible' : ''}`}>
                  {welcomeScreen && <div className="landing-hero-pet landing-fade-in landing-delay-2"><PetAvatar state={focused ? 'listening' : petState} /></div>}
                  <h1 className={`landing-hero-title landing-fade-in landing-delay-2${partsInventory ? ' landing-inventory-title' : ''}`}>{partsInventory
                    ? <>Build with <span>{partsInventory.name}</span></>
                    : <>The Easiest Way to <span>{nativeIosApp ? 'Make LEGO-compatible Models' : 'Make LEGO®'}</span></>}</h1>
                </div>
                {partsInventory ? <div className="existing-parts-summary">
                  <span>{inventoryQuantity(partsInventory).toLocaleString()} pieces · Your parts and colors only</span>
                  {generationMethod === 'llm' && <BasicInventorySummary {...basicInventory} />}
                  <button type="button" onClick={() => { setInventoryOpen(true); posthog.capture('existing_parts_add_clicked'); }}>Add a set or parts list</button>
                  <div className="inventory-entries">
                    {selection.entries.map(({ inventory, copies }, index) => {
                      const change = (next: number) => {
                        const entries = selection.entries.slice();
                        if (next) entries[index] = { inventory, copies: next };
                        else entries.splice(index, 1);
                        if (selection.update(entries)) posthog.capture(next ? 'existing_parts_quantity_changed' : 'existing_parts_removed',
                          { source: inventory.source, copies: next, source_count: entries.length });
                      };
                      return <div className="inventory-entry" key={index}>
                        <span>{selection.entries.length === 1 ? 'Copies' : inventory.name}</span>
                        <button type="button" aria-label={`Fewer copies of ${inventory.name}`} disabled={copies === 1} onClick={() => change(copies - 1)}>−</button>
                        <strong>{copies}</strong>
                        <button type="button" aria-label={`More copies of ${inventory.name}`} onClick={() => change(copies + 1)}>+</button>
                        <button type="button" aria-label={`Remove ${inventory.name}`} onClick={() => change(0)}>Remove</button>
                      </div>;
                    })}
                  </div>
                  {selection.error && <p role="alert" className="existing-parts-error">{selection.error}</p>}
                </div> : <p className="landing-hero-description landing-fade-in landing-delay-5">{nativeIosApp
                  ? 'BrickBuilder is an AI brick model generator that turns text or images into ready-to-build LEGO-compatible models in minutes'
                  : 'BrickBuilder is an AI LEGO® generator that turns text or images into ready-to-build LEGO® models in minutes'}</p>}

              </div>
            </div>}
          <div className={ldrawLanding ? 'w-full' : 'landing-page-content'}>
          <div className={`landing-page-content-inner mx-auto flex w-full flex-col items-center gap-6 ${landingModel.model ? 'max-w-6xl' : 'max-w-3xl'}`}>
            {localDevelopment && !landingModel.model && pipUsesOpenAi && !(searchParams.get('id') && searchParams.get('instructions') === '1') && <LocalOpenAiSetup />}
            {ldrawLanding && <div className="w-full landing-fade-in landing-delay-3">
              <PetPromptGreeting mode="upload" state={petState} showPetSwitch={false} />
              <h2 className="mb-1 text-left text-xl font-semibold text-slate-900">{imageLanding?.uploadTitle}</h2>
              <p className="mb-4 text-left text-sm text-slate-600">{imageLanding?.uploadDescription}</p>
              <LDrawUploadSection format={searchParams.get('format') === 'io' ? 'io' : searchParams.get('format') === 'ldraw' ? 'ldraw' : undefined} authToken={session?.access_token} onImported={id => {
                localStorage.setItem('lastGenerationId', id);
                if (!session) recordAnonymousGeneration(id);
                navigate(getGeneratedModelPath(id, true));
              }} />
            </div>}
            {!ldrawLanding && <div className="landing-model-host relative z-20 w-full">
              <LandingModelWorkspace model={landingModel.model} busy={modelBusy || buddyChat.routing}
                animateModelBuild={!linkedModelId || landingModel.model?.generation.generation_id !== linkedModelId}
                loadingModelLink={Boolean(requestedModelId && !landingModel.error && !landingModel.pending)} onRetryModelLink={landingModel.open}
                pendingEdit={pendingEdit} building={pendingGeneration} composerFocused={focused} editFocused={modelEditFocused}
                createNew={createNew} canRename={!sharedDraft && !historyId && Boolean(session?.access_token)} accessToken={session?.access_token}
                onRenameRequest={!sharedDraft && !historyId && !session ? () => setShowLoginModal(true) : undefined} onNameSaved={landingModel.rename}
                onConvertKit={() => void submitModelEdit(undefined,
                  'Convert this model to use only available Brickwith parts and colors. Keep every available part unchanged where possible, and preserve the overall shape, size, and colors as closely as possible.', null)}
                onOrderBarHeightChange={setOrderBarHeight} historyId={historyId}
                onRecolorSaved={id => openModel(id, true, historyId, true)}
                onViewPreviousEdit={sharedDraft && !historyId ? undefined : (id, anchor) => openModel(id, false, anchor)} onNoVersion={resetToWelcome}>
              {!welcomeScreen && <BuildBuddyDialogue turns={buddyChat.turns} generations={displayedGenerations} errorMessage={generationError}
                selectedGenerationId={requestedModelId || landingModel.targetId}
                model={landingModel.model ? { id: landingModel.model.generation.generation_id,
                  orderable: landingModel.model.generation.orderable !== false && !isImportedModel(landingModel.model.generation.endpoint) } : null}
                reasoningOnly={pendingEdit} currentOnly showModelGreeting={false} showGenerationElapsedTime={!pendingEdit && !pendingGeneration} showOpeningMessage={Boolean(linkedModelId && requestedModelId === linkedModelId && !landingModel.model && !pendingGeneration)}
                welcomeMessage={hasBuildsToday ? 'You have some recent builds, want to see them?' : `Hi! I’m ${pet.name}, your brick building buddy.`}
                showBuildsScrollHint={Boolean(createNewStage && !landingModel.model)}
                currentMessage={createNewStage && !landingModel.model ? <CreateNewBuildsPrompt
                  processing={processingBuilds} completed={completedBuilds} page={recentBuildPage} pageSize={5}
                  onBack={() => { posthog.capture('landing_builds_back_clicked', { surface: 'pet_dialogue' }); setCreateNewStage(null); }}
                  onMore={() => setRecentBuildPage(current => current + 1)}
                  onCancelled={id => {
                    const row = processingBuilds.find(generation => generation.id === id);
                    if (row) trackGeneration({ ...row, status: 'cancelled', previewWaitUntil: undefined });
                  }}
                  onView={id => { setCreateNewStage(null); openModel(id); window.scrollTo({ top: 0, behavior: 'smooth' }); }} /> : undefined}
                welcomeActions={hasBuildsToday ? <div className="pet-chat-actions">
                  <button type="button" className="pet-chat-action" onClick={showBuilds}>Show me</button>
                </div> : undefined}
                onBackToWelcome={canReturnToWelcome ? returnToWelcome : undefined}
                onViewGeneration={id => { openModel(id); window.scrollTo({ top: 0, behavior: 'smooth' }); }}
                state={(focused && !loading && !modelBusy) || buddyChat.routing ? 'listening' : petState} authLoading={authLoading}
                username={session ? userProfile?.username || session.user.user_metadata?.full_name || session.user.user_metadata?.name || session.user.user_metadata?.username : null}>
              </BuildBuddyDialogue>}
            {(pendingEdit || pendingGeneration) ? <PendingEditActions key={pendingGenerationId || 'starting'} generationId={pendingGenerationId}
              startedAt={pendingActivity?.createdAt} isEdit={pendingEdit} isValidation={landingModel.pendingValidation}
              premium={!pendingEdit && (pendingActivity?.isPremium ?? landingModel.pendingPremium)}
              onCancelled={() => {
                const row = generations.find(generation => generation.id === pendingGenerationId);
                if (row) trackGeneration({ ...row, status: 'cancelled', previewWaitUntil: undefined });
                setNotificationPromptId(null);
                if (landingModel.pendingValidation) return; // Keep the attempt open so polling can show its cancellation status.
                if (pendingEdit && landingModel.model) openModel(landingModel.model.generation.generation_id, true);
                else { generationAbortRef.current?.abort(); resetToWelcome(); setLoading(false); setActiveGenerationId(null); }
              }}
              onStartNew={createNewModel} /> : null}
            {!pendingEdit && !pendingGeneration && createNewStage !== 'list' ? <form
              aria-label={landingModel.model ? "Edit your brick model" : "Create a brick model"}
              className="w-full"
              onBlur={event => {
                if (!event.currentTarget.contains(event.relatedTarget)) setFocused(false);
              }}
              onSubmit={event => {
                event.preventDefault();
                if (settingsOpen) toggleSettings(false);
                void handleUserMessage();
              }}
            >
              {imageLanding && !landingModel.model && <>
                <h2 className="mb-1 text-left text-xl font-semibold text-slate-900">{imageLanding.uploadTitle}</h2>
                <p className="mb-4 text-left text-sm text-slate-600">{imageLanding.uploadDescription}</p>
                <ImageUploadSection previewUrl={imagePreviewUrl} fileName={imgFile?.name} extraPhotos={photoPreviews.slice(1)} photoLimitReached={photoLimitReached} onRemoveExtra={index => removePhoto(index + 1)} busy={loading || buddyChat.routing || preparingImage}
                  error={imageUploadError} onPick={() => onPickImage('image_upload_section')} onRemove={() => removePhoto(0)} />
              </>}
              {uploadFirstComposer ? <LandingCreateInput suggestions={suggestions} multiline={Boolean(chosenIdea)} onOpenExample={openModel} prompt={prompt} onChange={value => {
                setPrompt(value);
                if (settingsOpen) toggleSettings(false);
                if (value.trim()) setInputValidationMessage(null);
              }} onFocus={() => setFocused(true)} onBlur={() => setFocused(false)} inputRef={promptInputRef}
                previewUrl={imagePreviewUrl} fileName={imgFile?.name} extraPhotos={photoPreviews.slice(1)}
                photoLimitReached={photoLimitReached} onRemoveExtra={index => removePhoto(index + 1)}
                onPick={() => { setGiftPlanning(false); onPickImage('landing_upload_card'); }} onRemove={() => removePhoto(0)}
                generationSettings={generationSettings}
                busy={loading || buddyChat.routing || preparingImage}
                validationId={inputValidationMessage ? 'generation-input-help' : undefined} /> : <>
              <div className="flex w-full items-center gap-2">
                <div className="relative min-w-0 flex-1">
                  <button type="button" aria-label="Upload image" title="Upload image"
                    disabled={loading || buddyChat.routing || preparingImage || modelBusy || photoLimitReached} onClick={() => { setGiftPlanning(false); onPickImage('input_left_icon'); }}
                    className="absolute left-2 top-1/2 z-10 inline-flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-xl text-slate-500 transition-colors hover:bg-red-50 hover:text-[#f44336] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-300 disabled:cursor-not-allowed disabled:opacity-50">
                    <ImageIcon aria-hidden="true" className="h-5 w-5" />
                  </button>
                  <input
                    id="landing-build-prompt"
                    ref={promptInputRef}
                    aria-label={landingModel.model ? "Describe changes to your model" : "Describe your model"}
                    maxLength={2000}
                    aria-describedby={inputValidationMessage ? "generation-input-help" : undefined}
                    value={prompt}
                    onFocus={() => setFocused(true)}
                    onClick={() => setFocused(true)}
                    onChange={(event: React.ChangeEvent<HTMLInputElement>) => {
                      setPrompt(event.target.value);
                      if (settingsOpen) toggleSettings(false);
                      if (event.target.value.trim()) setInputValidationMessage(null);
                    }}
                    onKeyDown={event => {
                      if (event.key !== 'Enter') return;
                      event.preventDefault();
                      if (event.repeat || event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229) return;
                      event.currentTarget.form?.requestSubmit();
                    }}
                    placeholder={landingModel.model && imgFile ? "Describe changes using this image" : imgFile || imageLanding ? "Add optional image instructions" : ""}
                    className={`pet-conversation-input h-16 w-full rounded-2xl border border-gray-200 bg-white pl-14 pr-16 text-base shadow-sm transition-colors focus:border-red-500 focus:outline-none focus:ring-2 focus:ring-red-500 disabled:cursor-not-allowed disabled:opacity-50`}
                    disabled={loading || buddyChat.routing || preparingImage || (Boolean(landingModel.model) && modelBusy)}
                  />
                  {!imageLanding && !imgFile && !prompt && !focused && !loading && !buddyChat.routing &&
                    <span className={`landing-empty-input-hint`} aria-hidden="true">{voxelBuild ? 'Edit this LEGO build with AI' : landingModel.model ? 'edit model' : 'build anything'}<span className="landing-empty-input-caret" /></span>}
                  <button
                    type="submit" aria-label={sendLabel} title={sendLabel}
                    onPointerDown={event => {
                      if (event.pointerType !== 'touch' || !landingModel.model) { submittedOnTouch.current = false; return; }
                      event.preventDefault();
                      submittedOnTouch.current = true;
                      event.currentTarget.form?.requestSubmit();
                    }}
                    onClick={event => {
                      if (submittedOnTouch.current && event.detail > 0) event.preventDefault();
                      submittedOnTouch.current = false;
                    }}
                    disabled={loading || buddyChat.routing || preparingImage || giftReplyPending || (Boolean(landingModel.model) && modelBusy)}
                    className="absolute right-2 top-1/2 inline-flex h-11 w-11 -translate-y-1/2 items-center justify-center rounded-full bg-[#f44336] text-white transition-colors hover:bg-[#ff6b6b] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-300 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    <ArrowUp aria-hidden="true" className="h-5 w-5" />
                  </button>
                </div>
              </div>
              {suggestions && <div className="mt-3">{suggestions}</div>}</>}

              {premium && displayedMethod === 'pip' && !landingModel.model && !settingsOpen && !loading && (
                <p role="status" className="mt-2 text-center text-sm font-medium text-slate-700">
                  Premium · {PREMIUM_CREDITS} credits
                </p>
              )}
              {waitingForSubmission && <p role="status" className="mt-3 px-2 text-center text-sm leading-6 text-slate-600">
                {buddyChat.routing ? 'Preparing your request…' : imgFile ? 'Uploading image and starting your build…' : 'Starting your build…'}
                {' '}Keep this page open until your build starts.
              </p>}
              {processingBuilds.length > 0 && <button type="button"
                className="landing-processing-builds mx-auto mt-2 flex min-h-11 max-w-full items-center justify-center rounded-full px-4 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-300"
                onClick={() => {
                  posthog.capture('landing_processing_generations_clicked', { processing_count: processingBuilds.length });
                  navigate('/dashboard?tab=generations');
                }}>
                View generations in process
              </button>}
              {inputValidationMessage && (
                <p id="generation-input-help" role="status" className="mt-3 text-center text-sm leading-6 text-slate-600">
                  {inputValidationMessage}
                </p>
              )}
              <div id="landing-generation-settings" hidden={!settingsOpen}
                onKeyDown={handleSettingsKeyDown} className="mt-3 rounded-2xl border border-slate-200 bg-white p-4 text-left shadow-sm">
                <div className="-ml-2 -mt-2 mb-3 flex items-center gap-1">
                  <button ref={settingsCloseRef} type="button" aria-label="Dismiss generation settings" onClick={dismissSettings}
                    className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-300">
                    <X size={18} aria-hidden="true" />
                  </button>
                  <h3 className="text-sm font-semibold text-slate-900">Generation settings</h3>
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-2 text-left sm:gap-3">
                  <div id="landing-builder-mode" role="group" aria-label="Mode"
                    className="flex min-h-11 w-full shrink-0 items-center rounded-full border border-slate-200 bg-slate-100 p-1 sm:w-auto">
                    {BUILD_MODES.filter(mode => basicBricksEnabled || mode.value !== 'llm').map(({ value, label, credits }) => (
                      <button key={value} type="button" value={value}
                        aria-label={label}
                        aria-pressed={(displayedMethod === '3d' ? 'llm' : displayedMethod) === value}
                        disabled={Boolean(landingModel.model) || loading || buddyChat.routing || displayedMethod === '3d'}
                        onClick={() => {
                          if (value === displayedMethod) return;
                          setGenerationMethod(value);
                          posthog.capture('landing_generation_method_selected', { generation_method: value });
                        }}
                        className={`min-h-9 flex flex-1 flex-col items-center gap-1 whitespace-nowrap rounded-full px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-200 disabled:cursor-not-allowed disabled:opacity-50 ${(displayedMethod === '3d' ? 'llm' : displayedMethod) === value ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`}>
                        <span>{label}</span>
                        <span className="credit-balance generation-mode-cost"><Coins size={14} aria-hidden="true" /><span>{value === 'pip' && premium ? PREMIUM_CREDITS : credits}</span><span>credits</span></span>
                      </button>
                    ))}
                  </div>
                  <label className="min-w-0 flex-1 text-sm font-medium text-slate-700" htmlFor="generation-max-parts">
                    Maximum parts
                    <input id="generation-max-parts" type="number" inputMode="numeric" min="1"
                      max={100000} step="1"
                      placeholder="No limit"
                      value={maxPartsInput} onChange={event => setMaxPartsInput(event.target.value)}
                      onBlur={() => posthog.capture('landing_max_parts_changed', { max_parts: Number.isInteger(maxParts) ? maxParts : null })}
                      disabled={Boolean(landingModel.model) || loading || modelBusy || buddyChat.routing || displayedMethod === '3d'}
                      className="mt-1 min-h-11 w-full min-w-28 rounded-xl border border-slate-300 bg-white px-3 text-sm" />
                  </label>
                </div>
                {displayedMethod === "pip" && offersPremium && (
                  generation ? <p className="mt-3 text-sm font-medium text-slate-700">Standard edit · 20 credits</p> :
                  <div role="group" aria-label="Generation quality" className="mt-3 flex gap-2">
                    {(['Standard', 'Premium'] as const).map(tier => {
                      const active = premium === (tier === 'Premium');
                      return (
                        <button key={tier} type="button" aria-pressed={active} disabled={loading || modelBusy || buddyChat.routing}
                          onClick={() => {
                            setModelChoice(undefined);
                            if (tier === 'Standard') {
                              setLargerPartsOwner(undefined);
                              setOneByOneOwner(undefined);
                              setEngineChoice(undefined);
                            }
                            setPremiumOwner(tier === 'Premium' ? settingsOwner : undefined);
                            posthog.capture('landing_pip_quality_selected', { quality: tier });
                          }}
                          className={`min-h-11 flex-1 rounded-xl border px-2 py-2 text-sm font-medium ${active
                            ? 'border-slate-800 bg-slate-800 text-white' : 'border-slate-200 text-slate-700'}`}>
                          {tier}<span className="block text-xs">{tier === 'Premium' ? `Opus 5.6 · ${PREMIUM_CREDITS} credits` : '20 credits'}</span>
                        </button>
                      );
                    })}
                  </div>
                )}
                {displayedMethod === "pip" && premium && (
                  <div className="mt-3 w-full min-w-0 text-sm font-medium text-slate-700">
                    <label htmlFor="landing-premium-version">Pip Premium version</label>
                    <select id="landing-premium-version" value={engineVersion ?? (oneByOne ? ONE_BY_ONE : 'pip-premium')}
                      disabled={loading || modelBusy || buddyChat.routing}
                      className="mt-1 min-h-11 w-full min-w-0 rounded-xl border border-slate-300 bg-white px-3 text-base disabled:opacity-50 sm:text-sm"
                      onChange={event => {
                        const version = event.target.value;
                        setOneByOneOwner(version === ONE_BY_ONE ? settingsOwner : undefined);
                        setEngineChoice(settingsOwner && (version === CLAUDE_V1 || version === CHATGPT)
                          && offeredVersions.includes(version) ? { account: settingsOwner, version } : undefined);
                        posthog.capture('landing_pip_premium_version_selected', { premium_version: version });
                      }}>
                      <option value="pip-premium">Current Pip Premium</option>
                      <option value={ONE_BY_ONE}>One-by-one subassemblies</option>
                      {offeredVersions.includes(CLAUDE_V1) && <option value={CLAUDE_V1}>Pip Premium Claude v1</option>}
                      {offeredVersions.includes(CHATGPT) && <option value={CHATGPT}>Pip Premium ChatGPT</option>}
                    </select>
                  </div>
                )}
                {displayedMethod === "pip" && premium && !engineVersion && (
                  <label htmlFor="landing-larger-parts" className="mt-3 flex min-h-11 cursor-pointer items-start gap-3">
                    <input id="landing-larger-parts" type="checkbox" checked={useLargerParts}
                      disabled={loading || modelBusy || buddyChat.routing}
                      className="mt-1 h-5 w-5 shrink-0 rounded border-slate-300 disabled:opacity-50"
                      onChange={event => {
                        const enabled = event.target.checked;
                        setLargerPartsOwner(enabled ? settingsOwner : undefined);
                        posthog.capture('landing_pip_larger_parts_toggled', { enabled });
                      }} />
                    <span className="min-w-0 text-sm font-medium text-slate-700">
                      Use larger parts
                      <span className="mt-0.5 block text-xs font-normal text-slate-500">
                        Prefer larger bricks, plates and curved pieces while keeping small details.
                      </span>
                    </span>
                  </label>
                )}
                {displayedMethod === "pip" && !premium && agentModels.length > 1 && (
                  <div className="mt-3 w-full text-sm font-medium text-slate-700 sm:max-w-72">
                      <>
                        <label htmlFor="landing-agent-model" className="mt-3 block">{BUILDING_AGENT_LABELS[buildingAgent]} model</label>
                        <select id="landing-agent-model" value={agentModel}
                          disabled={loading || modelBusy || buddyChat.routing}
                          className="mt-1 min-h-11 w-full rounded-xl border border-slate-300 bg-white px-3 text-sm disabled:opacity-50"
                          onChange={event => {
                            const model = isAgentModel(event.target.value) ? event.target.value : agentModels[0];
                            setModelChoice(settingsOwner ? { account: settingsOwner, agent: buildingAgent, model } : undefined);
                            posthog.capture('landing_agent_model_selected', { building_agent: buildingAgent, agent_model: model });
                          }}>
                          {agentModels.map(model => <option key={model} value={model}>{AGENT_MODEL_LABELS[model]}</option>)}
                        </select>
                      </>
                  </div>
                )}
                {displayedMethod === "pip" && premium && (
                  <p role="status" className="mt-3 text-sm leading-5 text-slate-700">
                    {engineVersion === CHATGPT
                      ? 'This experimental engine uses Opus and Sonnet to match proportions, refine the shape and check how pieces connect. New builds only, without a parts list.'
                      : engineVersion === CLAUDE_V1
                      ? 'A separate engine: Pip writes the model as a build script, checks every draft for clashes and loose parts and reviews it from six angles. New builds only, without a parts list.'
                      : oneByOne
                      ? 'Pip plans the model from references, then builds and checks each section before starting the next.'
                      : 'Opus uses matching sets and assemblies, reviews the build from multiple angles and renders a studio preview.'}
                  </p>
                )}
                {displayedMethod === "pip" && !generation && !premium && (localDevelopment || agentModels.length > 1) && offersExamples && (
                  <label htmlFor="landing-agent-examples" className="mt-3 flex min-h-11 cursor-pointer items-start gap-3">
                    <input id="landing-agent-examples" type="checkbox" checked={useExamples}
                      disabled={displayedMethod !== 'pip' || Boolean(landingModel.model) || loading || modelBusy || buddyChat.routing}
                      className="mt-1 h-5 w-5 shrink-0 rounded border-slate-300 disabled:opacity-50"
                      onChange={event => {
                        const on = event.target.checked;
                        setExamplesChoice(settingsOwner ? { account: settingsOwner, on } : undefined);
                        posthog.capture('landing_agent_examples_toggled', { building_agent: buildingAgent, enabled: on });
                      }} />
                    <span className="min-w-0">
                      <span className="block">Show example builds first</span>
                      <span className="mt-0.5 block break-words text-xs font-normal text-slate-500">
                        {BUILDING_AGENT_LABELS[buildingAgent]} is shown the real LEGO sets closest to your request
                        before it starts, to see how such a model is built. Adds a little AI cost.
                      </span>
                    </span>
                  </label>
                )}
                {settingsOpen && (localDevelopment ? <LocalPipKeySettings /> : <AiBillingSettings key={session?.user.id || 'guest'} />)}
              </div>
              <input ref={fileInputRef} type="file" multiple accept={IMAGE_UPLOAD_ACCEPT} className="hidden" onChange={onFileChange} disabled={photoLimitReached || loading || buddyChat.routing || preparingImage || (Boolean(landingModel.model) && modelBusy)} />
              {/* Image thumbnail preview */}
              {!uploadFirstComposer && (!imageLanding || landingModel.model) && imagePreviewUrl && (
                <div className="mt-3 flex items-center gap-3 rounded-lg border border-gray-200 bg-white p-3 shadow-sm">
                  <img
                    src={imagePreviewUrl}
                    alt="Uploaded preview"
                    className="w-20 h-20 object-cover rounded-md"
                  />
                  <div className="min-w-0 flex-1 text-left">
                    <p className="break-all text-sm font-medium text-slate-700">{imgFile?.name}</p>
                    <p className="text-xs text-slate-500 mt-1">
                      {imgFile && (imgFile.size / 1024).toFixed(1)} KB
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => removePhoto(0)}
                    disabled={preparingImage || loading || buddyChat.routing || modelBusy}
                    className="text-slate-400 hover:text-red-500 transition-colors"
                    aria-label="Remove image"
                  >
                    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
                    </svg>
                  </button>
                </div>
              )}
              {!uploadFirstComposer && (!imageLanding || landingModel.model) && <AdditionalPhotoPreviews
                photos={photoPreviews.slice(1)} busy={preparingImage || loading || buddyChat.routing || modelBusy} onRemove={index => removePhoto(index + 1)} />}
            </form> : null}
            {welcomeScreen && hasBuildsToday && <button type="button" className="landing-recent-builds pet-chat-action" onClick={showBuilds}>Recent builds</button>}
              {landingModel.error && <p role="alert" className="mt-3 text-left text-sm text-red-600">{landingModel.error}</p>}
              {(!imageLanding || landingModel.model) && imageUploadError && <p role="alert" className="text-sm text-red-600">{imageUploadError}</p>}
              {(!imageLanding || landingModel.model) && preparingImage && <p role="status" className="text-sm text-slate-500">Preparing your image…</p>}
              </LandingModelWorkspace>
            </div>}

          </div>

          {ldrawLanding && generationActivity}
          </div>
        </main>}
        {!minifigOpen && !inventoryOpen && !ldrawLanding && <div className={`landing-page-stats${conversationStarted ? ' landing-page-stats--hidden' : ''}`} aria-hidden={conversationStarted} aria-label="BrickBuilder generation statistics">
                  <div className="landing-stat"><span className="block text-[14px] font-semibold tabular-nums text-slate-900 sm:text-[16.8px]">{displayedGenerationStats ? displayedGenerationStats.generation_count.toLocaleString() : '—'}</span><span className="landing-stat-label">models generated</span></div>
                  <div className="landing-stat-divider" aria-hidden="true" />
                  <div className="landing-stat"><span className="block text-[14px] font-semibold tabular-nums text-slate-900 sm:text-[16.8px]">{displayedGenerationStats ? displayedGenerationStats.brick_count.toLocaleString() : '—'}</span><span className="landing-stat-label">bricks generated</span></div>
                  <a href="/community" className="landing-community-link"
                    onClick={() => posthog.capture('landing_view_community_clicked', { surface: 'generation_stats' })}>
                    View community models<ArrowRight size={16} aria-hidden="true" />
                  </a>
                </div>}


      </div>
      {footerEnabled && <footer className="landing-page-help">
        <div>Need help?{' '}
          <a href="mailto:support@brickbuilder.ai"
            onClick={() => posthog.capture('landing_help_email_clicked')}>support@brickbuilder.ai</a>
        </div>
        <LandingSocialLinks />
        <a href="/blog" onClick={() => posthog.capture('landing_blog_clicked')}>Blog</a>
        <p className="landing-trademark">
          LEGO® is a trademark of the LEGO Group, which does not sponsor, authorize, or endorse this site.
        </p>
      </footer>}
    </div>
  );
}

function LandingHeader({ onLoginClick, page, generationSettings, createNew, model, modelBusy, toolsRef }: { toolsRef?: React.RefObject<LandingToolsHandle | null>; model?: LandingModel | null; modelBusy?: boolean; onLoginClick: () => void; page: string; generationSettings?: GenerationSettingsAction; createNew?: React.ReactNode }) {
  const { user, isSupabaseConfigured } = useAuth();
  const [githubStars, setGithubStars] = useState<number | null>(null);
  const githubUrl = 'https://github.com/for-real-labs/brickbuilder-ai';
  useEffect(() => {
    const controller = new AbortController();
    void fetch('https://api.github.com/repos/for-real-labs/brickbuilder-ai', {
      signal: controller.signal, headers: { Accept: 'application/vnd.github+json' },
    }).then(response => response.ok ? response.json() : null).then(repo => {
      if (!controller.signal.aborted && Number.isSafeInteger(repo?.stargazers_count) && repo.stargazers_count >= 0) {
        setGithubStars(repo.stargazers_count);
      }
    }).catch(() => { /* Keep the repository link available when the count is unavailable. */ });
    return () => controller.abort();
  }, []);
  const formattedStars = githubStars === null ? null : new Intl.NumberFormat('en', {
    notation: 'compact', maximumFractionDigits: 1,
  }).format(githubStars);
  const showProfileMenu = user || !isSupabaseConfigured;

  return (
    <header className={`landing-header relative flex w-full items-center justify-between gap-2 landing-fade-in landing-delay-1${model ? ' landing-header--model' : ''}`} style={{ zIndex: 50 }}>
      <div className="landing-header-brand"><a href="/" className="flex min-w-0 items-center gap-2 sm:gap-3">
        <img
          src="/logo.svg"
          alt=""
          className="h-6 w-auto sm:h-7"
          onError={(e) => {
            const el = e.currentTarget as HTMLImageElement;
            el.style.display = "none";
          }}
        />
        <BrickBuilderWordmark className="text-lg font-extrabold tracking-tight sm:text-xl" />
      </a>
        {createNew}
      </div>

      {/* Login / Sign Up OR Account Menu */}
      <nav aria-label="Main navigation" className="flex shrink-0 items-center gap-2 sm:gap-3">
        <CreditBalance />
        {!isLocalDevelopment() && <a href="/community" aria-label="Community Models"
          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full px-2 text-xs font-semibold text-slate-700 transition-colors hover:bg-red-50 hover:text-[#f44336] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-500 sm:px-3 sm:text-sm"
          onClick={() => posthog.capture('landing_header_community_clicked', { page, navigation_layout: 'header', destination: '/community', tool: 'Community Models' })}>
          <Users size={16} aria-hidden="true" />
          <span className="sm:hidden">Models</span>
          <span className="hidden sm:inline">Community Models</span>
        </a>}
        <LandingToolsMenu ref={toolsRef} page={page} generationSettings={generationSettings} model={model} busy={modelBusy} />
        <a href={githubUrl} target="_blank" rel="noopener noreferrer" aria-label="View BrickBuilder on GitHub"
          className="landing-header-github inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-slate-900 px-2.5 text-xs font-semibold tabular-nums text-white hover:bg-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-500 sm:px-3 sm:text-sm"
          onClick={() => posthog.capture('landing_header_github_clicked', { page, navigation_layout: 'header', destination: githubUrl, tool: 'GitHub' })}>
          <Github size={16} aria-hidden="true" />
          {formattedStars !== null && <span className="landing-header-github-stars inline-flex items-center gap-1 max-[359px]:hidden" aria-label={`${githubStars} stars`}>
            <Star size={12} aria-hidden="true" />{formattedStars}
          </span>}
        </a>
        {showProfileMenu ? (
          // Logged in or no Supabase: show the account dropdown
          <>
            {/* Account dropdown */}
            <ProfileMenu showCredits={false} />
          </>
        ) : (
          // Not logged in: show login button
          <>
            <button
              className="h-8 rounded-full border-none bg-[#f44336] px-3 text-xs font-medium text-white cursor-pointer transition-all duration-200 hover:-translate-y-px hover:bg-[#ff6b6b] sm:h-9 sm:px-4 sm:text-sm"
              onClick={onLoginClick}
            >
              Sign up
            </button>
          </>
        )}
      </nav>

    </header>
  );
}
