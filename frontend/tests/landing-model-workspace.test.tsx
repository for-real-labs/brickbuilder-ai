import { orderPricing } from './fixtures/orderPricing';
vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => ({ featureAccess: 'allowed', getFeatureAccess: () => 'allowed', requireFeature: () => true, enabled: false, openUpgrade: vi.fn(), retryAccess: vi.fn() }) }));
import React, { act } from 'react';
import { readFileSync } from 'node:fs';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, afterEach, expect, it, vi } from 'vitest';
import posthog from 'posthog-js';
import LandingPage from '../src/pages/LandingPage';
import { GetGenerationsByImageApiService, type GenerationIteration } from '../src/services/getGenerationsByImageApi';
import { GetGenerationApiService, type GetGenerationResponse } from '../src/services/getGenerationApi';
import { LdrToMpdApiService } from '../src/services/ldrToMpdApi';
import { PipAgentApiService } from '../src/services/pipAgentApi';
import { LlmToBricksApiService } from '../src/services/llmToBricksApi';
import { useLandingModel, type LandingModel } from '../src/hooks/useLandingModel';
import type { GenerationActivity } from '../src/hooks/useGenerationActivity';
import { BuildBuddyApi } from '../src/services/buildBuddyApi';
import { GetPriceApiService } from '../src/services/getPriceApi';
import { UpdateGenerationNameApiService } from '../src/services/updateGenerationNameApi';
import { GenerationEmailApi } from '../src/services/generationEmailApi';
import { GetUserGenerationsApiService, type GenerationWithOrder } from '../src/services/getUserGenerationsApi';
import { LandingModelWorkspace, modelEditSuggestion } from '../src/components/LandingModelWorkspace';
import { SaveModelButton } from '../src/components/SaveModelButton';

const auth = vi.hoisted(() => ({ isSupabaseConfigured: false, session: null as null | { access_token: string; user: { id: string } } }));
const transfer = vi.hoisted(() => ({ local: false, openHostedModel: vi.fn(), pending: null, error: null }));
vi.mock('../src/hooks/useLocalModelTransfer', () => ({ useLocalModelTransfer: () => transfer }));
const activity = vi.hoisted(() => ({ rows: [] as GenerationActivity[], track: vi.fn() }));
const navigate = vi.hoisted(() => vi.fn());
const query = vi.hoisted(() => ({ value: '', state: undefined as { forkHistoryId: string } | undefined, set: vi.fn() }));
const buddy = vi.hoisted(() => ({ updateTurn: vi.fn(), routeMessage: vi.fn() }));
const viewer = vi.hoisted(() => ({ loaded: undefined as undefined | (() => void), markViewed: vi.fn(), select: undefined as undefined | ((index: number | null) => void) }));
const inbox = vi.hoisted(() => ({ notifications: [] as import('../src/services/generationNotificationsApi').ModelNotification[] }));
vi.mock('../src/contexts/GenerationNotificationsContext', () => ({ useGenerationNotifications: () => ({ notifications: inbox.notifications, unread_count: inbox.notifications.length, markViewed: viewer.markViewed }) }));
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
vi.mock('react-router-dom', () => ({ Link: "a", useNavigate: () => navigate, useLocation: () => ({ state: query.state }), useSearchParams: () => {
  const [, rerender] = React.useReducer(value => value + 1, 0);
  return [new URLSearchParams(query.value), (...args: unknown[]) => { query.set(...args); rerender(); }];
} }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => ({ session: null, loading: false, ...auth }) }));
vi.mock('../src/hooks/useGenerationActivity', async () => ({
  ...await vi.importActual('../src/hooks/useGenerationActivity'),
  useGenerationActivity: () => ({ generations: activity.rows, trackGeneration: activity.track, dismissGeneration: vi.fn() }),
}));
vi.mock('../src/services/localProvidersApi', () => ({ isLocalDevelopment: () => true, LocalProvidersApiService: {
  getProviderStatus: async () => ({ cli_connected: true }),
  getApiKeyStatus: async () => ({ api_key_configured: true }),
} }));
vi.mock('../src/hooks/useBuildBuddyChat', () => ({ useBuildBuddyChat: () => ({ turns: [], startTurn: () => 1,
  routing: false, routeMessage: buddy.routeMessage,
  requestReply: vi.fn(), updateTurn: buddy.updateTurn, resetConversation: vi.fn() }) }));
vi.mock('../src/services/getGenerationStatsApi', () => ({ GetGenerationStatsApiService: { getGenerationStats: async () => ({ generation_count: 1, brick_count: 100 }) } }));
vi.mock('../src/services/getCommunityGenerationsApi', () => ({ GetCommunityGenerationsApiService: { getCommunityGenerations: async () => ({ generations: [] }) } }));
vi.mock('../src/pages/InstructionsPage', () => ({ InstructionsViewer: ({ backToModelButton, mobileBackButton }: { backToModelButton: React.ReactNode; mobileBackButton?: React.ReactNode }) => <div>Building instructions{mobileBackButton ?? backToModelButton}<div className="instructions-canvas"><canvas /></div><div className="instructions-parts">Parts list</div></div> }));
vi.mock('../src/components/ThreeLDRViewer', () => ({ ThreeLDRViewer: ({ modelContent, modelName, modelPath, onModelLoaded, showRuler, showModelControls, animateModelBuild, onRecolorPartSelect, recolorOverrides }: { recolorOverrides?: ReadonlyMap<number, number>; onRecolorPartSelect?: (index: number | null) => void; showRuler?: boolean; showModelControls?: boolean; modelContent?: string; modelName?: string; modelPath?: string; onModelLoaded?: () => void; animateModelBuild?: boolean }) => {
  if (modelPath) return <div data-testid="generation-3d-animation" data-scene={modelPath} />;
  viewer.loaded = onModelLoaded;
  viewer.select = onRecolorPartSelect;
  return <div data-testid="viewer" data-recolor={JSON.stringify([...recolorOverrides ?? []])} data-model-name={modelName} data-ruler={String(showRuler)} data-controls={String(showModelControls)} data-animate-build={String(animateModelBuild)}>{modelContent}</div>;
} }));
vi.mock('../src/components/FallingBricks', () => ({ default: () => <canvas data-testid="falling-bricks" /> }));
vi.mock('../src/components/SEO', () => ({ SEO: () => null }));
vi.mock('../src/components/LoginModal', () => ({ default: () => null }));
vi.mock('../src/components/SiteFooter', () => ({ SiteFooter: () => null }));
vi.mock('../src/components/ProfileMenu', () => ({ ProfileMenu: () => null }));
vi.mock('../src/components/NotificationMenu', () => ({ NotificationMenu: () => null }));
vi.mock('../src/components/StreamingMeshViewer', () => ({ default: () => null }));

let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
const generation = (id: string, endpoint = 'novaToBricks'): GetGenerationResponse => ({
  generation_id: id, status: 'completed', endpoint, prompt: 'A castle', name: 'Castle',
  example_edit_prompt: 'Add a drawbridge', mpd_url: '/castle.mpd', ldr_content: 'castle ldr',
  external_image_url: null, processed_image_url: null, detail_level: 40,
  xyzrgb_url: null, problematic_xyzrgb_url: null, error_message: null,
});
const historyBuild = (id: string, prompt: string, created_at = '2026-10-19T18:00:00Z'): GenerationWithOrder => ({
  id, prompt, created_at, status: 'completed', user_id: 'guest', user_type: 'anonymous',
  detail_level: 40, endpoint: 'novaToBricks',
});

it('shows recorded build details and resets the section when another model opens', async () => {
  const saved = { ...generation('castle'), build_details: { prompt: 'A white castle', ai_model: 'gpt-6.2-sol', piece_limit: 125 } };
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: saved, content: 'castle' }} busy={false}>{null}</LandingModelWorkspace>));
  expect(container.querySelector('details')?.textContent).toContain('A white castle');
  expect(container.querySelector('details')?.textContent).toContain('gpt-6.2-sol');
  expect(container.querySelector('details')?.textContent).toContain('125');
  const section = [...container.querySelectorAll('button')].find(button => button.textContent === 'Section')!;
  await act(async () => section.click());
  expect(container.querySelector('label input[type="range"]')).not.toBeNull();
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('other'), content: 'other' }} busy={false}>{null}</LandingModelWorkspace>));
  expect(container.querySelector('label input[type="range"]')).toBeNull();
});

it('opens a previous revision beside the displayed version without switching the model', async () => {
  vi.spyOn(GetGenerationsByImageApiService, 'getGenerationsByImage').mockResolvedValueOnce({
    generations: [{ ...historyBuild('castle', 'Castle'), generation_id: 'castle', version: 2 },
      { ...historyBuild('original', 'Original castle'), generation_id: 'castle', version: 1 }], total_count: 2,
  });
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValueOnce({ ...generation('original'), mpd_url: null, ldr_content: 'older geometry' });
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValueOnce({ mpd_content: 'older geometry' } as never);
  const onView = vi.fn();
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: { ...generation('castle'), version: 2 }, content: 'newer geometry' }}
    busy={false} onViewPreviousEdit={onView}>{null}</LandingModelWorkspace>));
  const compare = container.querySelector<HTMLButtonElement>('[aria-label="Compare with version 1"]')!;
  await act(async () => compare.click());
  expect(container.querySelector('[aria-label="Displayed version"]')?.textContent).toContain('newer geometry');
  expect(container.querySelector('[aria-label="Comparison version"]')?.textContent).toContain('older geometry');
  for (const label of ['Displayed version', 'Comparison version']) {
    const stage = container.querySelector(`[aria-label="${label}"] [data-testid="viewer"]`)?.parentElement;
    expect(stage?.classList.contains('h-[min(45dvh,28rem)]')).toBe(true);
    expect(stage?.classList.contains('overflow-hidden')).toBe(true);
  }
  expect(onView).not.toHaveBeenCalled();
});

it.each([false, true])('saves a single selected placement (automatic: %s)', async automatic => {
  vi.useFakeTimers();
  const row = '1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat';
  vi.spyOn(GetGenerationApiService, 'getRecolorEditor').mockResolvedValueOnce({
    content: `0 FILE preview.ldr\n0 !COLOUR Trans_Clear CODE 47 VALUE #FCFCFC EDGE #C3C3C3 ALPHA 128\n${row}\n${row}`,
    pieces: [{ part: '3001', color: 4 }, { part: '3001', color: 4 }],
    palette: { '3001': [2, 4, 19, 47] },
  });
  const save = vi.spyOn(GetGenerationApiService, 'recolor').mockResolvedValueOnce('recolored');
  const onView = vi.fn();
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: { ...generation('castle'), can_recolor: true }, content: 'model' }}
    busy={false} onViewPreviousEdit={onView}>{null}</LandingModelWorkspace>));
  const button = (name: string) => [...container.querySelectorAll('button')].find(element => element.textContent === name);
  await act(async () => button('Recolor pieces')!.click());
  expect(container.querySelector('.landing-model-stage')?.textContent).toContain('Recolor Mode');
  expect(button('Save')).toBeUndefined();
  await act(async () => { viewer.select?.(0); viewer.select?.(1); });
  expect(container.querySelector('[aria-label="Tan"]')).not.toBeNull();
  await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Green"]')!.click());
  const canvas = container.querySelector('[data-testid="viewer"]');
  expect(canvas?.textContent?.split('\n').slice(-2)).toEqual([row, row]);
  expect(canvas?.getAttribute('data-recolor')).toBe('[[1,2]]');
  expect(container.querySelector('[aria-label="Transparent"] [aria-label="Trans Clear"]')).not.toBeNull();
  expect(container.textContent).toContain('Unsaved changes');
  expect(button('Save')?.disabled).toBe(false);
  if (automatic) {
    await act(async () => vi.advanceTimersByTimeAsync(9_999));
    expect(save).not.toHaveBeenCalled();
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(container.textContent).toContain('Auto-saved');
    await act(async () => vi.advanceTimersByTimeAsync(3_000));
    expect(container.textContent).not.toContain('Auto-saved');
  } else {
    await act(async () => button('Save')!.click());
  }
  expect(save).toHaveBeenCalledExactlyOnceWith('castle', [{ placement: 1, replacement: 2 }]);
  expect(onView).toHaveBeenCalledWith('recolored');
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: { ...generation('recolored'), can_recolor: true }, content: 'saved model' }}
    busy={false} onViewPreviousEdit={onView}>{null}</LandingModelWorkspace>));
  expect(container.querySelector('[data-testid="viewer"]')).toBe(canvas);
  expect(canvas?.getAttribute('data-recolor')).toBe('[[1,2]]');
  expect(container.querySelector('[aria-label="Green"]')?.getAttribute('aria-pressed')).toBe('true');
  expect(GetGenerationApiService.getRecolorEditor).toHaveBeenCalledTimes(1);
  vi.useRealTimers();
});
beforeEach(() => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  Object.defineProperty(HTMLDialogElement.prototype, 'show', { configurable: true, value: vi.fn(function(this: HTMLDialogElement) { this.open = true; }) });
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value: vi.fn(function(this: HTMLDialogElement) { this.open = true; }) });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value: vi.fn(function(this: HTMLDialogElement) { this.open = false; }) });
  auth.isSupabaseConfigured = false;
  auth.session = null;
  transfer.local = false;
  transfer.openHostedModel.mockClear();
  buddy.updateTurn.mockClear();
  buddy.routeMessage.mockReset().mockResolvedValue({ id: 1, intent: 'generate', confidence: 1 });
  viewer.loaded = undefined;
  viewer.markViewed.mockReset().mockResolvedValue(undefined);
  inbox.notifications = [];
  window.history.replaceState(null, '', '/');
  navigate.mockClear();
  query.value = '';
  query.state = undefined;
  query.set.mockReset();
  query.set.mockImplementation((next, options) => {
    query.value = next(new URLSearchParams(query.value)).toString();
    query.state = options?.state;
  });
  vi.spyOn(GetPriceApiService, 'getPrice').mockResolvedValue({ generation_id: 'castle', total_price: 44.77, order_pricing: orderPricing(4477), total_weight: .5263, total_parts: 370, currency: 'USD', parts_breakdown: [] } as never);
  vi.spyOn(GenerationEmailApi, 'status').mockResolvedValue({ subscribed: false, email: null });
  vi.spyOn(LlmToBricksApiService, 'watchOutput').mockResolvedValue(true);
  vi.spyOn(GetUserGenerationsApiService, 'getUserGenerations').mockResolvedValue({
    generations: [], total_count: 0, total_user_generations: 0, all_orders: [], has_more: false,
  });
  sessionStorage.clear();
  vi.useFakeTimers();
  vi.setSystemTime(new Date('2026-10-19T19:00:00Z'));
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => setTimeout(() => callback(performance.now()), 16));
  vi.stubGlobal('cancelAnimationFrame', clearTimeout);
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, text: async () => 'castle mpd', json: async () => ({ stargazers_count: 0 }) })));
  container = document.createElement('div'); document.body.append(container); root = createRoot(container);
  activity.rows = [];
  activity.track.mockImplementation(row => { activity.rows = [row, ...activity.rows]; });
});
afterEach(() => { act(() => root.unmount()); container.remove(); window.history.replaceState(null, '', '/'); vi.useRealTimers(); vi.unstubAllGlobals(); });
const input = () => container.querySelector<HTMLInputElement>('#landing-build-prompt')!;
const backToModel = () => [...container.querySelectorAll('button')].find(button => button.textContent === 'Back to model')!;
function type(text: string) {
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input(), text);
    input().dispatchEvent(new Event('input', { bubbles: true }));
  });
}
const submit = () => act(async () => container.querySelector<HTMLFormElement>('form')!.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));

it('keeps the upload-first welcome screen stable while typing and after clearing the input', async () => {
  await act(async () => root.render(<LandingPage />));
  const shell = container.querySelector('.landing-page')!;
  expect(shell.classList.contains('landing-page--conversation-started')).toBe(false);
  act(() => input().focus());
  expect(shell.classList.contains('landing-page--conversation-started')).toBe(false);
  expect(container.querySelector('.pet-avatar--listening')).not.toBeNull();
  type('A little castle');
  expect(shell.classList.contains('landing-page--conversation-started')).toBe(false);
  expect(shell.querySelector('.landing-model-workspace, .landing-generation-workspace')).toBeNull();
  expect(shell.querySelector('.landing-model-conversation')).not.toBeNull();
  type('');
  expect(shell.classList.contains('landing-page--conversation-started')).toBe(false);
});

it('keeps the landing headline and stats visible while the prompt is focused', async () => {
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[aria-label="BrickBuilder generation statistics"]')).not.toBeNull();
  expect(container.textContent).toContain('The Easiest Way to Make LEGO®');
  act(() => input().focus());
  expect(container.querySelector('[aria-label="BrickBuilder generation statistics"]')).not.toBeNull();
  act(() => input().blur());
  expect(container.querySelector('[aria-label="BrickBuilder generation statistics"]')).not.toBeNull();
});

it('starts docked for a generation URL before the model finishes loading', async () => {
  query.value = 'id=castle';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockReturnValue(new Promise(() => {}));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-page--conversation-started')).not.toBeNull();
  expect(container.querySelector('.landing-page-intro')?.getAttribute('aria-hidden')).toBe('true');
});

it('shows the instructions shell before a linked model has loaded', async () => {
  const { LocalProvidersApiService } = await import('../src/services/localProvidersApi');
  const setup = vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus');
  query.value = 'id=castle&exact=1&instructions=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockReturnValue(new Promise(() => {}));
  await act(async () => root.render(<LandingPage />));
  expect(setup).not.toHaveBeenCalled();
  const panel = container.querySelector('[aria-label="Expanded instructions"]')!;
  expect(panel.querySelector('.instructions-step-heading')?.textContent).toContain('Building Instructions');
  expect(panel.querySelector('.instructions-navigation button:disabled')).not.toBeNull();
  expect(panel.querySelector('.instructions-canvas [role="status"]')?.getAttribute('aria-label')).toBe('Loading building instructions');
  expect(backToModel().disabled).toBe(false);
  await act(async () => vi.advanceTimersByTimeAsync(30_000));
  expect(panel.querySelector('.instructions-canvas [role="alert"]')?.textContent).toContain('took too long');
  act(() => panel.querySelector<HTMLButtonElement>('.instructions-retry')!.click());
  expect(panel.querySelector('.instructions-canvas [role="status"]')).not.toBeNull();
  query.set.mockImplementationOnce(update => { query.value = update(new URLSearchParams(query.value)).toString(); });
  act(() => backToModel().click());
  expect(container.querySelector('[aria-label="Expanded instructions"]')).toBeNull();
});

it('starts with a choice instead of showing background builds or model cards', async () => {
  sessionStorage.setItem('brickbuilder.landing-model:guest', 'saved-castle');
  activity.rows = [
    { id: 'failed', status: 'failed', endpoint: 'novaToBricks', prompt: 'Old concert stage' },
    { id: 'pending', status: 'processing', endpoint: 'novaToBricks', prompt: 'Background car' },
    { id: 'cancelled', status: 'cancelled', endpoint: 'novaToBricks', prompt: 'Cancelled dragon' },
  ];
  inbox.notifications = [{ id: 'ready', prompt: 'Ready castle', status: 'completed', seen: false, updated_at: '2026-10-17', is_edit: false }];
  vi.mocked(GetUserGenerationsApiService.getUserGenerations).mockResolvedValue({
    generations: [historyBuild('ready', 'Ready castle')], total_count: 1, total_user_generations: 1, all_orders: [], has_more: false,
  });
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration');
  const watch = vi.mocked(LlmToBricksApiService.watchOutput);
  for (let visit = 0; visit < 2; visit++) {
    await act(async () => root.render(<LandingPage />));
    expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
    expect(container.querySelector('.landing-recent-builds')?.textContent).toBe('Recent builds');
    expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('Want to see them?');
    expect(container.querySelector('.landing-page--conversation-started')).toBeNull();
    expect(container.querySelector('[aria-label="Your current builds"]')).toBeNull();
    expect(input()).not.toBeNull();
    expect(container.querySelector('[aria-label="Your generations"]')).toBeNull();
    expect(container.querySelector('[aria-label="Build progress workspace"]')).toBeNull();
    expect(container.querySelector('.pet-chat-message--user')).toBeNull();
    expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
    expect(container.textContent).not.toContain('Old concert stage');
    expect(container.textContent).not.toContain('Background car');
    expect(container.textContent).not.toContain('Cancelled dragon');
    expect(container.textContent).not.toContain('Oops!');
    expect(container.querySelector('.pet-dialogue')).toBeNull();
    act(() => root.render(null));
  }
  expect(get).not.toHaveBeenCalled();
  expect(watch).not.toHaveBeenCalled();
});

it('shows processing and recent completed builds inside pet dialogue only after Show builds', async () => {
  activity.rows = [{ id: 'working', status: 'processing', endpoint: 'novaToBricks', prompt: 'Rocket' }];
  inbox.notifications = [{ id: 'ready', prompt: 'Ready car', status: 'completed', seen: false,
    updated_at: '2026-10-18', is_edit: false }];
  vi.mocked(GetUserGenerationsApiService.getUserGenerations).mockResolvedValue({
    generations: [historyBuild('ready', 'Ready car')], total_count: 1, total_user_generations: 1, all_orders: [], has_more: false,
  });
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[aria-label="Your current builds"]')).toBeNull();
  expect(input()).not.toBeNull();
  expect(container.querySelector('[aria-label="Your generations"]')).toBeNull();
  act(() => container.querySelector<HTMLButtonElement>('.landing-recent-builds')!.click());
  expect(container.querySelector('.landing-page--conversation-started')).not.toBeNull();
  expect(container.querySelector('.landing-model-workspace, .landing-generation-workspace')).toBeNull();
  const rows = [...container.querySelectorAll('[aria-label="Your current builds"] li')];
  expect(rows).toHaveLength(2);
  expect(rows[0].textContent).toContain('Rocket');
  expect(rows[1].textContent).toContain('Ready car');
  expect(container.querySelector('.pet-dialogue')?.contains(rows[0])).toBe(true);
  expect(Array.from(container.querySelectorAll('.pet-chat-message .pet-chat-bubble button')).some(button => button.textContent === 'Go back')).toBe(true);
  expect(container.querySelector('[aria-label="Your generations"]')).toBeNull();
  act(() => Array.from(container.querySelectorAll<HTMLButtonElement>('.pet-dialogue button'))
    .find(button => button.textContent === 'Go back')!.click());
  expect(container.querySelector('[aria-label="Your current builds"]')).toBeNull();
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  expect(input().getAttribute('aria-label')).toBe('Describe your model');
});

it('offers a scroll-up cue only while builds are hidden above the dialogue', async () => {
  activity.rows = [{ id: 'today', status: 'processing', endpoint: 'novaToBricks', createdAt: '2026-10-19T18:00:00Z' }];
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.pet-builds-scroll-hint')).toBeNull();
  act(() => container.querySelector<HTMLButtonElement>('.landing-recent-builds')!.click());
  const dialogue = container.querySelector<HTMLElement>('.pet-dialogue')!;
  const scrollTo = vi.fn();
  dialogue.scrollTo = scrollTo;
  const scroll = (top: number) => act(() => {
    dialogue.scrollTop = top;
    dialogue.dispatchEvent(new Event('scroll', { bubbles: true }));
  });

  scroll(120);
  const cue = container.querySelector<HTMLButtonElement>('.pet-builds-scroll-hint button')!;
  expect(cue.textContent).toBe('Scroll up to see more builds');
  act(() => cue.click());
  expect(scrollTo).toHaveBeenCalledWith({ top: 0, behavior: 'smooth' });
  expect(posthog.capture).toHaveBeenCalledWith('landing_builds_scroll_up_clicked', { surface: 'pet_dialogue' });
  scroll(0);
  expect(container.querySelector('.pet-builds-scroll-hint')).toBeNull();
  scroll(120);
  act(() => Array.from(dialogue.querySelectorAll<HTMLButtonElement>('button'))
    .find(button => button.textContent === 'Go back')!.click());
  expect(container.querySelector('.pet-builds-scroll-hint')).toBeNull();
});

it('shows the headline and stats on plain landing visits and hides them on model links', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(container.querySelector('.landing-page-intro')?.getAttribute('aria-hidden')).toBe('true');
  act(() => root.render(null));
  query.value = '';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
  expect(container.querySelector('.landing-page-intro')?.getAttribute('aria-hidden')).toBe('false');
});

it('keeps the viewer, ruler and editing controls visible while composing an edit on desktop', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));

  act(() => input().focus());
  type('Add a drawbridge');

  expect(input()).toBe(document.activeElement);
  expect(input().value).toBe('Add a drawbridge');
  expect(container.querySelector('.landing-page')?.hasAttribute('data-model-edit-focused')).toBe(false);
  expect(container.querySelector('.landing-model-title-row')).not.toBeNull();
  expect(container.querySelector('.landing-model-toolbar')).not.toBeNull();
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-ruler')).toBe('true');
});

it.each([true, false])('focuses the mobile model editor and restores ruler visibility to %s on exit', async (rulerOn) => {
  vi.stubGlobal('matchMedia', (queryText: string) => ({
    matches: queryText === '(max-width: 1023px)',
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  }));
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  const page = container.querySelector('.landing-page')!;
  const model = container.querySelector('[data-testid="viewer"]')!;
  const background = container.querySelector('[data-testid="falling-bricks"]')!;
  const rulerToggle = () => container.querySelector<HTMLButtonElement>('.landing-ruler-toggle')!;
  if (!rulerOn) act(() => rulerToggle().click());

  act(() => input().focus());
  type('Add a drawbridge');
  expect(page.hasAttribute('data-model-edit-focused')).toBe(true);
  expect(model.getAttribute('data-ruler')).toBe('false');
  expect(container.querySelector('.landing-model-toolbar, .landing-model-bottom-toolbar, .landing-model-share-overlay, .landing-model-title-row')).toBeNull();
  expect(container.querySelector('[data-testid="viewer"]')).toBe(model);
  expect(container.querySelector('[data-testid="falling-bricks"]')).toBe(background);

  act(() => container.querySelector<HTMLButtonElement>('[aria-label="Apply edit"]')!.focus());
  expect(page.hasAttribute('data-model-edit-focused')).toBe(true);
  act(() => model.dispatchEvent(new Event('pointerdown', { bubbles: true })));
  expect(page.hasAttribute('data-model-edit-focused')).toBe(false);
  expect(model.getAttribute('data-ruler')).toBe(String(rulerOn));
  expect(rulerToggle().getAttribute('aria-pressed')).toBe(String(rulerOn));
  expect(input().value).toBe('Add a drawbridge');

  act(() => input().focus());
  act(() => page.dispatchEvent(new Event('pointerdown', { bubbles: true })));
  expect(page.hasAttribute('data-model-edit-focused')).toBe(false);
  expect(model.getAttribute('data-ruler')).toBe(String(rulerOn));

  act(() => input().focus());
  act(() => input().blur());
  expect(page.hasAttribute('data-model-edit-focused')).toBe(false);
  expect(model.getAttribute('data-ruler')).toBe(String(rulerOn));
});

it('shows the model name at the top of the viewer while retaining it for model actions', async () => {
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false}><div>Conversation</div></LandingModelWorkspace>));
  const stage = container.querySelector('[aria-label="3D model viewer"]')!;
  expect(stage.textContent).not.toContain('Castle');
  expect(stage.querySelector('[data-testid="viewer"]')?.getAttribute('data-model-name')).toBe('Castle');
  expect(stage.querySelector('[data-testid="viewer"]')?.getAttribute('data-ruler')).toBe('true');
  expect(stage.querySelector('[data-testid="viewer"]')?.getAttribute('data-controls')).toBe('false');
  const heading = container.querySelector('.landing-model-heading')!;
  const workspace = container.querySelector('.landing-model-workspace')!;
  expect(heading.querySelector('h2')?.textContent).toBe('Castle');
  expect(workspace.contains(heading)).toBe(false);
  expect(heading.compareDocumentPosition(workspace) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(workspace.querySelector('.landing-model-toolbar')).not.toBeNull();
});

it('renames the viewer model and keeps the new name in model actions', async () => {
  const save = vi.spyOn(UpdateGenerationNameApiService, 'updateGenerationName')
    .mockResolvedValue({ generation_id: 'castle', name: 'Moon Castle' });
  const onNameSaved = vi.fn();
  const model = { generation: generation('castle'), content: 'model' };
  const render = () => root.render(<LandingModelWorkspace model={model} busy={false} canRename accessToken="token" onNameSaved={onNameSaved}>{null}</LandingModelWorkspace>);
  await act(async () => render());
  expect(container.querySelector('.landing-model-heading h2')?.textContent).toBe('Castle');
  act(() => container.querySelector<HTMLButtonElement>('.landing-model-heading-edit')!.click());
  const input = container.querySelector<HTMLInputElement>('.landing-model-rename-input')!;
  act(() => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, ' Moon Castle ');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await act(async () => container.querySelector('form[aria-label="Rename model"]')!
    .dispatchEvent(new Event('submit', { bubbles: true, cancelable: true })));
  expect(save).toHaveBeenCalledWith('castle', 'Moon Castle', 'token');
  expect(onNameSaved).toHaveBeenCalledWith('castle', 'Moon Castle');
  model.generation.name = 'Moon Castle';
  await act(async () => render());
  expect(container.querySelector('.landing-model-heading h2')?.textContent).toBe('Moon Castle');
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-model-name')).toBe('Moon Castle');
});

it('offers sign in to rename when the viewer has no session', async () => {
  const onRenameRequest = vi.fn();
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }}
    busy={false} onRenameRequest={onRenameRequest}>{null}</LandingModelWorkspace>));
  act(() => container.querySelector<HTMLButtonElement>('.landing-model-heading-edit')!.click());
  expect(onRenameRequest).toHaveBeenCalledOnce();
  expect(posthog.capture).toHaveBeenCalledWith('generation_name_edit_login_requested', { generation_id: 'castle' });
});

it('loads the linked model instead of the saved workspace or newest dashboard generation', async () => {
  query.value = 'id=linked%20%26%20model&exact=1';
  sessionStorage.setItem('brickbuilder.landing-model:guest', 'saved');
  activity.rows = [{ id: 'newest', status: 'completed', endpoint: 'novaToBricks', prompt: 'Newest' }];
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({ ...generation(id), name: id }));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-model-name')).toBe('linked & model');
  expect(container.querySelector('.landing-model-heading h2')?.textContent).toBe('linked & model');
  expect(container.querySelector('[data-testid="viewer"]')?.textContent).toBe('castle mpd');
  expect(get.mock.calls.every(([id]) => id === 'linked & model')).toBe(true);
  expect(sessionStorage.getItem('brickbuilder.landing-model:guest')).toBe('linked & model');
});

it.each([true, false])('shows instruction verification only for a checked vehicle (%s)', async checked => {
  query.value = 'id=mustang&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('mustang'), vehicle_instructions_checked: checked,
  });
  await act(async () => root.render(<LandingPage />));
  expect(container.textContent?.includes('Instruction steps connected')).toBe(checked);
});

it('loads a different model when the landing link changes and clears the link when creating a new model', async () => {
  query.value = 'id=first&exact=1&campaign=share';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({ ...generation(id), name: id }));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-model-name')).toBe('first');
  query.value = 'id=second&exact=1&campaign=share';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-model-name')).toBe('second');
  act(() => container.querySelector<HTMLButtonElement>('.landing-create-new')!.click());
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
  expect(sessionStorage.getItem('brickbuilder.landing-model:guest')).toBeNull();
  expect(query.value).toBe('campaign=share');
});

it('keeps a linked pending model selected until its geometry is ready', async () => {
  query.value = 'id=pending';
  let ready = false;
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({ ...generation(id), status: ready ? 'completed' : 'processing' }));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
  expect(container.querySelector('[aria-label="Loading your model"]')).toBeNull();
  ready = true;
  await act(async () => vi.advanceTimersByTimeAsync(5000));
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(container.querySelector('[aria-label="Loading your model"]')).toBeNull();
});

it('opens the exact suggested Sián and carries the typed request into the edit field', async () => {
  const id = '79949ae4-8294-4fe1-91d8-3216ad97f7e9';
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation(id, 'uploadLdraw'));
  const generate = vi.spyOn(PipAgentApiService, 'generate');
  await act(async () => root.render(<LandingPage />));
  type('make a red Aventador');
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-example-match')!.click());
  expect(get).toHaveBeenCalledWith(id, expect.anything());
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(input().getAttribute('aria-label')).toBe('Describe changes to your model');
  expect(input().value).toBe('make a red Aventador');
  expect(generate).not.toHaveBeenCalled();
});

it('shows a completed build without suggestions and resets from the page header', async () => {
  vi.spyOn(PipAgentApiService, 'generate').mockResolvedValue({ generation_id: 'castle', message: 'Started' });
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[aria-label="Model suggestions"]')).toBeNull();
  type('A castle'); await submit();
  expect(container.querySelector('[data-testid="viewer"]')?.textContent).toBe('castle mpd');
  expect(container.querySelector('[aria-label="Upload image"]')).not.toBeNull();
  expect(container.querySelector('[aria-label="Model suggestions"]')).toBeNull();
  expect(container.querySelector('.landing-model-order-trigger')).toBeNull();
  const createNew = container.querySelector<HTMLButtonElement>('header .landing-create-new')!;
  expect(createNew.textContent).toBe('Create new');
  expect(createNew.querySelector('.lucide-sparkles')).not.toBeNull();
  expect(createNew.querySelector('span')?.className).not.toContain('hidden');
  act(() => createNew.click());
  expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
  expect(container.querySelector('[aria-label="Build progress workspace"]')).toBeNull();
  expect(container.querySelector('[aria-label="Your generations"]')).toBeNull();
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  expect(container.querySelector('.landing-recent-builds')?.textContent).toBe('Recent builds');
  expect(input().getAttribute('aria-label')).toBe('Describe your model');
  expect(container.querySelector('[aria-label="Upload image"]')).not.toBeNull();
  expect(input().value).toBe('');
  await act(async () => vi.advanceTimersByTimeAsync(5000));
  expect(container.querySelector('[aria-label="Model suggestions"]')).toBeNull();
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_create_new_clicked', { generation_id: 'castle' });
});

it('offers recent completed builds after Create new, including viewed ones, with processing first', async () => {
  query.value = 'id=castle&exact=1';
  activity.rows = [{ id: 'working', status: 'processing', endpoint: 'novaToBricks', prompt: 'Rocket', createdAt: '2026-10-19T18:00:00Z' }];
  inbox.notifications = [
    { id: 'ready', prompt: 'Ready car', status: 'completed', seen: false, updated_at: '2026-10-18', is_edit: false },
    { id: 'seen', prompt: 'Already viewed', status: 'completed', seen: true, updated_at: '2026-10-17', is_edit: false },
  ];
  vi.mocked(GetUserGenerationsApiService.getUserGenerations).mockResolvedValue({
    generations: [historyBuild('ready', 'Ready car'), historyBuild('seen', 'Already viewed', '2026-10-17')],
    total_count: 2, total_user_generations: 2, all_orders: [], has_more: false,
  });
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => generation(id));
  await act(async () => root.render(<LandingPage />));
  act(() => container.querySelector<HTMLButtonElement>('header .landing-create-new')!.click());
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  expect(input()).not.toBeNull();
  act(() => container.querySelector<HTMLButtonElement>('.landing-recent-builds')!.click());
  const rows = [...container.querySelectorAll('[aria-label="Your current builds"] li')];
  expect(rows).toHaveLength(3);
  expect(rows[0].textContent).toContain('Rocket');
  expect(rows[1].textContent).toContain('Ready car');
  expect(rows[1].textContent).toContain('View model');
  expect(rows[2].textContent).toContain('Already viewed');
  await act(async () => rows[1].querySelector('a')!.click());
  expect(query.value).toContain('id=ready');
});

it('pages recent builds in the pet dialogue and offers more after the first five', async () => {
  const builds = Array.from({ length: 7 }, (_, index) => historyBuild(`build-${index}`, `Build ${index}`, `2026-10-${String(19 - index).padStart(2, '0')}T18:00:00Z`));
  vi.mocked(GetUserGenerationsApiService.getUserGenerations).mockResolvedValue({
    generations: builds, total_count: 7, total_user_generations: 7, all_orders: [], has_more: false,
  });
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  act(() => container.querySelector<HTMLButtonElement>('.landing-recent-builds')!.click());
  let rows = [...container.querySelectorAll('[aria-label="Your current builds"] li')];
  expect(rows).toHaveLength(5);
  expect(rows[0].textContent).toContain('Build 0');
  expect(container.querySelector('.pet-dialogue')?.textContent).toContain('Want to view more?');
  act(() => Array.from(container.querySelectorAll<HTMLButtonElement>('.pet-dialogue button')).find(button => button.textContent === 'Yes, show more')!.click());
  rows = [...container.querySelectorAll('[aria-label="Your current builds"] li')];
  expect(rows).toHaveLength(2);
  expect(rows[0].textContent).toContain('Build 5');
  expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('Want to view more?');
  expect(posthog.capture).toHaveBeenCalledWith('landing_recent_builds_more_clicked', { page: 1, completed_count: 7 });
});

it('offers upload and text entry without a random build action on the welcome screen', async () => {
  await act(async () => root.render(<LandingPage />));
  const form = container.querySelector('form[aria-label="Create a brick model"]')!;
  expect(form.querySelector('[aria-label="Upload image"]')).not.toBeNull();
  expect(form.querySelector('[aria-label="Describe your model"]')).not.toBeNull();
  expect(form.textContent).not.toContain('Try something random');
});

it('does not offer a build list without builds from today', async () => {
  vi.mocked(GetUserGenerationsApiService.getUserGenerations).mockResolvedValue({
    generations: [historyBuild('old', 'Old castle', '2026-10-18T18:00:00Z')], total_count: 1, total_user_generations: 1, all_orders: [], has_more: false,
  });
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.pet-dialogue')).toBeNull();
  expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('Show me');
  expect(input()).not.toBeNull();
});

it('offers Show me for completed or processing builds from today without listing them immediately', async () => {
  vi.setSystemTime(new Date('2026-10-19T18:01:00Z'));
  activity.rows = [{ id: 'working', status: 'processing', endpoint: 'novaToBricks', prompt: 'Rocket', createdAt: '2026-10-19T18:00:00Z' }];
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('Rocket');
  expect(container.querySelector('.pet-dialogue')).toBeNull();
  expect(container.querySelector('.landing-recent-builds')?.textContent).toBe('Recent builds');
  act(() => root.render(null));
  activity.rows = [];
  vi.mocked(GetUserGenerationsApiService.getUserGenerations).mockResolvedValue({
    generations: [historyBuild('ready', 'Ready castle')], total_count: 1, total_user_generations: 1, all_orders: [], has_more: false,
  });
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('Ready castle');
});

it('keeps the opening question and composer if the last processing build clears', async () => {
  activity.rows = [{ id: 'working', status: 'processing', endpoint: 'novaToBricks', prompt: 'Rocket' }];
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  expect(input()).not.toBeNull();
  activity.rows = [];
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
  expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('0 builds');
  expect(input()).not.toBeNull();
});

it.each(['llmToBricks', 'novaToBricks', 'textTo3d'])('shows only falling 3D bricks in the %s viewer slot while generating', async endpoint => {
  query.value = 'id=building&exact=1';
  activity.rows = [{ id: 'building', status: 'processing', endpoint, prompt: 'A cat', createdAt: new Date().toISOString() }];
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ ...generation('building', endpoint), status: 'processing' });
  const cancel = vi.spyOn(GetGenerationApiService, 'cancelGeneration').mockResolvedValue(undefined);
  await act(async () => root.render(<LandingPage />));
  const conversation = container.querySelector('[aria-label="Build buddy conversation"]')!;
  const workspace = container.querySelector('[aria-label="Build progress workspace"]')!;
  expect(conversation.querySelector('.pet-avatar--building')).not.toBeNull();
  expect(workspace.querySelector('[aria-label="Bricks falling onto a table"]')).not.toBeNull();
  expect(workspace.querySelector('[data-testid="generation-3d-animation"]')?.getAttribute('data-scene')).toMatch(/\.mpd$/);
  expect(workspace.querySelector('article')).toBeNull();
  expect(container.querySelector('[aria-label="Your generations"]')).toBeNull();
  expect(workspace.compareDocumentPosition(conversation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(container.querySelector('#landing-build-prompt')).toBeNull();
  const actions = container.querySelector('[aria-label="Generation in progress actions"]')!;
  expect(conversation.compareDocumentPosition(actions) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(container.querySelector('[aria-label="Build dialogue"]')?.textContent?.match(/Building for/g)).toHaveLength(1);
  expect(actions.textContent).toContain('Building for');
  expect(actions.textContent).toContain('This takes around 2-5 minutes typically. You can safely close this window.');
  expect(container.querySelector('button[type="submit"][aria-label="Create"]')).toBeNull();
  await act(async () => Array.from(actions.querySelectorAll<HTMLButtonElement>('button')).find(button => button.textContent === 'Cancel')!.click());
  expect(cancel).toHaveBeenCalledExactlyOnceWith('building');
  expect(activity.track).toHaveBeenCalledWith(expect.objectContaining({ id: 'building', status: 'cancelled' }));
});

it('hides the order banner while editing and restores it after focus leaves the composer', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[aria-label="Order your brick kit"]')).not.toBeNull();
  act(() => input().focus());
  expect(container.querySelector('[aria-label="Order your brick kit"]')).toBeNull();
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  act(() => input().blur());
  expect(container.querySelector('[aria-label="Order your brick kit"]')).not.toBeNull();
});

it.each(['success', 'insufficient credits'])('handles the one-credit viewer reply (%s) without rendering or editing', async outcome => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle', 'pipModelCall'));
  const edit = vi.spyOn(PipAgentApiService, 'edit');
  const reply = vi.spyOn(BuildBuddyApi, 'viewerReply');
  if (outcome === 'success') reply.mockResolvedValue('Your set is already visible in the 3D viewer.');
  else reply.mockRejectedValue(new Error('You need 1 available credit for a viewer reply.'));
  buddy.routeMessage.mockResolvedValueOnce({ id: 1, intent: 'preview_model', confidence: 1 });
  await act(async () => root.render(<LandingPage />));
  act(() => input().focus());
  expect(container.textContent).not.toContain('costs 1 credit');
  type('Can you show me an image of the set?');
  await submit();
  expect(reply).toHaveBeenCalledExactlyOnceWith('castle', 'guest', undefined);
  expect(buddy.updateTurn).toHaveBeenCalledWith(1, outcome === 'success'
    ? { reply: 'Your set is already visible in the 3D viewer.' }
    : { error: 'You need 1 available credit for a viewer reply.' });
  expect(container.querySelector('img[alt^="Preview of"]')).toBeNull();
  expect(edit).not.toHaveBeenCalled();
  expect(activity.track).not.toHaveBeenCalled();
  expect(query.value).toBe('id=castle&exact=1');
});

it('opens in Standard and applies an explicit Premium selection to the existing model', async () => {
  auth.session = { access_token: 'token', user: { id: 'owner' } };
  query.value = 'id=castle&exact=1';
  vi.spyOn(PipAgentApiService, 'buildingAgents').mockResolvedValue({
    agents: ['pip-agent'], models: { 'pip-agent': ['gpt-6.2-sol', 'claude-opus-5-6-premium'] }, examples: [],
  });
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ ...generation('castle'), pip_premium: true });
  const edit = vi.spyOn(PipAgentApiService, 'edit').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  await act(async () => root.render(<LandingPage />));
  act(() => container.querySelector<HTMLButtonElement>('header nav button[aria-controls]')!.click());
  act(() => container.querySelector<HTMLButtonElement>('ul[aria-label="Tools"] [aria-label="Generation settings"]')!.click());
  const [standard, premium] = container.querySelectorAll<HTMLButtonElement>('[aria-label="Generation quality"] button');
  expect(standard.getAttribute('aria-pressed')).toBe('true');
  act(() => premium.click());
  expect(container.querySelector<HTMLSelectElement>('#landing-premium-version')!.value).toBe('pip-premium');
  act(() => container.querySelector<HTMLButtonElement>('[aria-label="Dismiss generation settings"]')!.click());
  expect(container.textContent).toContain('Premium · 100 credits');
  type('Add a drawbridge');
  await submit();
  expect(edit).toHaveBeenCalledWith('castle', 'Add a drawbridge', 'token', undefined,
    expect.objectContaining({ agentModel: 'claude-opus-5-6-premium', premiumVersion: 'pip-premium' }));
  expect(activity.track).toHaveBeenCalledWith(expect.objectContaining({ id: 'edited', isPremium: true }));
});

it('submits a focused model edit on the first touch before the order banner returns', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({ ...generation(id), status: id === 'edited' ? 'processing' : 'completed' }));
  const edit = vi.spyOn(PipAgentApiService, 'edit').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  await act(async () => root.render(<LandingPage />));
  act(() => input().focus());
  type('Add a drawbridge');
  expect(container.querySelector('[aria-label="Order your brick kit"]')).toBeNull();
  const send = container.querySelector<HTMLButtonElement>('button[aria-label="Apply edit"]')!;
  const touch = new Event('pointerdown', { bubbles: true, cancelable: true });
  Object.defineProperty(touch, 'pointerType', { value: 'touch' });
  await act(async () => {
    send.dispatchEvent(touch);
    input().blur();
    send.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 }));
  });
  expect(touch.defaultPrevented).toBe(true);
  expect(edit).toHaveBeenCalledExactlyOnceWith('castle', 'Add a drawbridge', undefined, undefined, { model: 'claude-opus-5-5', authMode: 'api_key', buildingAgent: 'pip-agent' });
  expect(container.querySelector('[aria-label="Building your edited model"]')).not.toBeNull();
});

it('restores the order banner when a returning phone app has closed its keyboard', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  vi.stubGlobal('innerHeight', 844);
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  const viewport = Object.assign(new EventTarget(), { height: 844, offsetTop: 0 });
  vi.stubGlobal('visualViewport', viewport);
  await act(async () => root.render(<LandingPage />));
  act(() => input().focus());
  expect(container.querySelector('[aria-label="Order your brick kit"]')).toBeNull();
  viewport.height = 450;
  act(() => viewport.dispatchEvent(new Event('resize')));
  viewport.height = 844;
  act(() => document.dispatchEvent(new Event('visibilitychange')));
  expect(container.querySelector('[aria-label="Order your brick kit"]')).not.toBeNull();
  expect(document.activeElement).not.toBe(input());
});

it('clears the loading dialogue when a linked build is ready to edit', async () => {
  query.value = 'id=castle&exact=1';
  localStorage.setItem('brickbuilder.build-buddy-seen', 'true');
  inbox.notifications = [{ id: 'other', prompt: 'Other model', status: 'completed', seen: false, updated_at: '2026-10-17', is_edit: false }];
  activity.rows = [{ id: 'castle', status: 'processing', endpoint: 'novaToBricks', prompt: 'A castle' }];
  let ready = false;
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async () => ({ ...generation('castle'), status: ready ? 'completed' : 'processing' }));
  await act(async () => root.render(<LandingPage />));
  const dialogue = container.querySelector('[aria-label="Build buddy conversation"]')!;
  expect(dialogue.textContent).not.toContain('Welcome back');
  expect(dialogue.textContent).not.toContain('Want to see');
  ready = true;
  await act(async () => vi.advanceTimersByTimeAsync(5000));
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(container.querySelector('[aria-label="Build buddy conversation"]')).toBeNull();
  expect(container.querySelector('[aria-label="Your generations"]')).toBeNull();
  expect(input().getAttribute('aria-label')).toBe('Describe changes to your model');
});

it('orders the ready landing model using its displayed quote and dismisses only the mobile banner', async () => {
  query.value = 'id=castle&exact=1';
  activity.rows = [{ id: 'castle', status: 'completed', endpoint: 'novaToBricks', prompt: 'Castle' }];
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  const dialogue = container.querySelector('[aria-label="Build buddy conversation"]');
  const banner = container.querySelector('[aria-label="Order your brick kit"]')!;
  expect(banner.textContent).toContain('$38.97');
  await act(async () => banner.querySelector<HTMLButtonElement>('[aria-label="Order this model"]')!.click());
  expect(navigate).toHaveBeenCalledWith('/order', { state: expect.objectContaining({
    generation_id: 'castle', name: 'Castle', priceData: expect.objectContaining({ total_price: 44.77 }),
  }) });
  act(() => banner.querySelector<HTMLButtonElement>('[aria-label="Dismiss order banner"]')!.click());
  expect(container.querySelector('[aria-label="Order your brick kit"]')).toBeNull();
  expect(container.querySelector('[aria-label="Build buddy conversation"]')).toBe(dialogue);
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_order_banner_dismissed', { generation_id: 'castle' });
});

it('puts the hosted-view action next to instructions and uses the same model for checkout', async () => {
  transfer.local = true;
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  const actions = container.querySelector('.landing-model-bottom-toolbar')!;
  expect([...actions.querySelectorAll('button')].slice(0, 2).map(button => button.textContent)).toEqual([
    'Show instructions', 'View on BrickBuilder.ai',
  ]);
  await act(async () => actions.querySelectorAll('button')[1].click());
  expect(transfer.openHostedModel).toHaveBeenLastCalledWith('view', 'Castle', 'castle ldr');
  await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Order this model"]')!.click());
  expect(transfer.openHostedModel).toHaveBeenLastCalledWith('order', 'Castle', 'castle ldr');
  expect(navigate).not.toHaveBeenCalledWith('/order', expect.anything());
});

it('keeps the hosted model saved after reopening and allows saving again after deletion', async () => {
  auth.session = { access_token: 'account-token', user: { id: 'owner' } };
  let hasCopy = false;
  const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'POST') hasCopy = true;
    return { ok: true, json: async () => ({ saved: hasCopy }) };
  });
  vi.stubGlobal('fetch', fetch);
  const saveButton = () => container.querySelector<HTMLButtonElement>('button[aria-label="Save to profile"]')!;
  const expectSaved = () => {
    const button = container.querySelector<HTMLButtonElement>('button[aria-label="Saved to profile"]')!;
    expect(button.disabled).toBe(true);
    expect(button.getAttribute('aria-pressed')).toBe('true');
    expect(button.querySelector('svg')?.getAttribute('fill')).toBe('currentColor');
  };
  await act(async () => root.render(<SaveModelButton generationId="castle" />));
  expect(fetch).toHaveBeenCalledWith(expect.stringContaining('/generation/castle/save'), expect.objectContaining({
    method: 'GET', cache: 'no-store', headers: expect.objectContaining({ authorization: 'Bearer account-token' }),
  }));
  expect(saveButton().querySelector('span')?.className).toContain('hidden md:inline');
  await act(async () => saveButton().click());
  expect(fetch).toHaveBeenCalledWith(expect.stringContaining('/generation/castle/save'), expect.objectContaining({
    method: 'POST', headers: expect.objectContaining({ authorization: 'Bearer account-token' }),
  }));
  expectSaved();

  await act(async () => root.render(null));
  await act(async () => root.render(<SaveModelButton generationId="castle" />));
  expectSaved();

  hasCopy = false;
  await act(async () => window.dispatchEvent(new Event('focus')));
  expect(saveButton().disabled).toBe(false);
  expect(saveButton().querySelector('svg')?.getAttribute('fill')).toBe('none');
  await act(async () => saveButton().click());
  expectSaved();
  expect(fetch.mock.calls.filter(([, init]) => init?.method === 'POST')).toHaveLength(2);
});

it('shows the model beside a desktop order pane and keeps the mobile banner for phones', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-model-heading h2')?.textContent).toBe('Castle');
  expect(container.querySelector('.model-order-dialog')).toBeNull();
  const layout = container.querySelector('.landing-model-layout--orderable')!;
  expect(layout.querySelector('.landing-model-panel')).not.toBeNull();
  expect(layout.querySelector('[aria-label="Order pane"] .model-order-card')).not.toBeNull();
  expect(layout.querySelector('[aria-label="Order pane"]')?.textContent).toContain('$38.97');
  const banner = container.querySelector('.model-mobile-order')!;
  expect(banner.classList.contains('model-mobile-order--all-screens')).toBe(false);
  expect(banner.textContent).toContain('370 pieces · before shipping');
  expect(banner.querySelector('strong')?.textContent).toBe('$38.97');
});

it('keeps the dialogue outside the viewer alongside the order pane', async () => {
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false}>
    <div>Model conversation</div>
  </LandingModelWorkspace>));
  const viewer = container.querySelector('[aria-label="Model preview"]')!;
  const dialogue = container.querySelector('[aria-label="Build dialogue"]')!;
  const order = container.querySelector('[aria-label="Order pane"]')!;
  expect(viewer.contains(dialogue)).toBe(false);
  expect(viewer.contains(order)).toBe(false);
  expect(dialogue.textContent).toBe('Model conversation');
  expect(order.querySelector('[aria-label="Your brick kit"]')).not.toBeNull();
});

it('places the desktop dialogue above the order card with room from the top', () => {
  const pageCss = readFileSync('src/pages/LandingPage.css', 'utf8');
  const workspaceCss = readFileSync('src/components/LandingModelWorkspace.css', 'utf8');
  const layoutRule = pageCss.match(/\.landing-model-host:has\(\.landing-model-layout\)\s*\{([^}]+)\}/)?.[1];
  const dialogueRule = pageCss.match(/\.landing-model-conversation--model-card\s*\{([^}]+)\}/)?.[1];
  const orderRule = workspaceCss.match(/\.landing-desktop-order\s*\{([^}]+)\}/g)?.at(-1);

  expect(pageCss).toMatch(/grid-template-rows:\s*auto minmax\(0, 1fr\)/);
  expect(layoutRule).toMatch(/row-gap:\s*16px\s*;/);
  expect(dialogueRule).toMatch(/grid-row:\s*1\s*;/);
  expect(dialogueRule).toMatch(/margin-top:\s*24px\s*;/);
  expect(dialogueRule).toMatch(/padding:\s*12px 18px 18px\s*;/);
  expect(orderRule).toMatch(/grid-row:\s*2\s*;/);
  expect(orderRule).toMatch(/align-self:\s*end\s*;/);
  expect(pageCss).toMatch(/\.landing-model-conversation--model-card \.pet-conversation-input\s*\{\s*height:\s*50px\s*;\s*\}/);
});

it('marks only model dialogue for the desktop sidebar card', async () => {
  const renderWorkspace = (model: LandingModel | null) => act(async () => root.render(
    <LandingModelWorkspace model={model} busy={false}><div>Conversation</div></LandingModelWorkspace>,
  ));
  await renderWorkspace(null);
  expect(container.querySelector('[aria-label="Build dialogue"]')?.classList.contains('landing-model-conversation--model-card')).toBe(false);
  await renderWorkspace({ generation: generation('castle'), content: 'model' });
  expect(container.querySelector('[aria-label="Build dialogue"]')?.classList.contains('landing-model-conversation--model-card')).toBe(true);
});

it('keeps a dismissed banner closed for the current model and shows it for the next completed model', async () => {
  const renderModel = (id: string, busy = false) => act(async () => root.render(<LandingModelWorkspace
    model={{ generation: generation(id), content: 'model' }} busy={busy}
   ><div>Conversation</div></LandingModelWorkspace>));
  await renderModel('first');
  act(() => container.querySelector<HTMLButtonElement>('[aria-label="Dismiss order banner"]')!.click());
  await renderModel('first', true);
  await renderModel('first');
  expect(container.querySelector('.model-mobile-order')).toBeNull();
  await renderModel('second');
  expect(container.querySelector('.model-mobile-order')).not.toBeNull();
  expect(GetPriceApiService.getPrice).toHaveBeenLastCalledWith('second', undefined);
});

it('never applies a late quote to a different displayed model', async () => {
  let finish!: (quote: Awaited<ReturnType<typeof GetPriceApiService.getPrice>>) => void;
  vi.mocked(GetPriceApiService.getPrice).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValue({ generation_id: 'second', total_price: 20, order_pricing: orderPricing(2000), total_weight: 0, total_parts: 10, parts_breakdown: [] } as never);
  const renderModel = (id: string) => act(async () => root.render(<LandingModelWorkspace
    model={{ generation: generation(id), content: 'model' }} busy={false}
   ><div>Conversation</div></LandingModelWorkspace>));
  await renderModel('first');
  expect(container.querySelector<HTMLButtonElement>('[aria-label="Order this model"]')!.disabled).toBe(true);
  await renderModel('second');
  await act(async () => finish({ generation_id: 'first', total_price: 100, order_pricing: orderPricing(10000), total_weight: 0, total_parts: 100, parts_breakdown: [] } as never));
  expect(container.querySelector('.model-mobile-order strong')?.textContent).toBe('$14.20');
  act(() => container.querySelector<HTMLButtonElement>('[aria-label="Order this model"]')!.click());
  expect(navigate).toHaveBeenCalledWith('/order', { state: expect.objectContaining({
    generation_id: 'second', priceData: expect.objectContaining({ total_price: 20 }),
  }) });
});

it('keeps a failed landing quote unorderable while allowing the banner to be dismissed', async () => {
  vi.mocked(GetPriceApiService.getPrice).mockRejectedValue(new Error('Pricing unavailable'));
  query.value = 'id=castle&exact=1';
  activity.rows = [{ id: 'castle', status: 'completed', endpoint: 'novaToBricks', prompt: 'Castle' }];
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector<HTMLButtonElement>('[aria-label="Order this model"]')!.disabled).toBe(true);
  expect(container.querySelector('.model-mobile-order')?.textContent).toContain('Price unavailable right now');
  act(() => container.querySelector<HTMLButtonElement>('[aria-label="Dismiss order banner"]')!.click());
  expect(container.querySelector('.model-mobile-order')).toBeNull();
  expect(navigate).not.toHaveBeenCalled();
});

it('keeps ordering unavailable for other unapproved models', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ ...generation('castle'), orderable: false });
  query.value = 'id=castle&exact=1';
  activity.rows = [{ id: 'castle', status: 'completed', endpoint: 'novaToBricks', prompt: 'Castle' }];
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.model-mobile-order')).toBeNull();
  expect(container.querySelector('.landing-model-order-trigger')).toBeNull();
  expect(container.textContent).not.toContain('order button');
  expect(GetPriceApiService.getPrice).not.toHaveBeenCalled();
});

it('requests a kit quote for a Studio import even when the generation has no saved parts list', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('castle'), endpoint: 'uploadLdraw', orderable: false,
  });
  query.value = 'id=castle&exact=1';
  await act(async () => root.render(<LandingPage />));
  expect(vi.mocked(GetPriceApiService.getPrice).mock.calls[0]?.[0]).toBe('castle');
  expect(container.querySelector('.landing-desktop-order')).not.toBeNull();
});

it('keeps the LDraw upload page intro visible when a previous chat workspace is saved', async () => {
  sessionStorage.setItem('brickbuilder.landing-model:guest', 'castle');
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage imageLandingPath="use-ai-to-edit-ldraw" />));
  expect(container.querySelector('.landing-page-intro')).toBeNull();
  expect(container.querySelector('[aria-label="Choose LDraw file"]')).not.toBeNull();
  expect(container.querySelector('.landing-page')).toBeNull();
});

it.each(['novaToBricks', 'llmToBricks', 'uploadLdraw'])('edits %s with animation and restores the new viewer when ready', async endpoint => {
  query.value = 'id=castle&exact=1';
  activity.rows = [{ id: 'castle', status: 'completed', endpoint, prompt: 'Castle' }];
  let ready = false;
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => id === 'castle'
    ? generation(id, endpoint) : { ...generation(id, endpoint), name: 'Castle with bridge', status: ready ? 'completed' : 'processing', example_edit_prompt: 'Add flags' });
  const nova = vi.spyOn(PipAgentApiService, 'edit').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  const llm = vi.spyOn(LlmToBricksApiService, 'generate').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  await act(async () => root.render(<LandingPage />));
  type('Add a drawbridge');
  expect(container.querySelector('.landing-page--conversation-started')).not.toBeNull();
  await submit();
  if (endpoint === 'llmToBricks') {
    expect(llm).toHaveBeenCalledExactlyOnceWith({ sourceGenerationId: 'castle', prompt: 'Add a drawbridge', model: 'claude-opus-5-5' }, undefined);
    expect(nova).not.toHaveBeenCalled();
  } else {
    expect(nova).toHaveBeenCalledExactlyOnceWith('castle', 'Add a drawbridge', undefined, undefined, { model: 'claude-opus-5-5', authMode: 'api_key', buildingAgent: 'pip-agent' });
    expect(llm).not.toHaveBeenCalled();
  }
  expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
  expect(container.querySelector('[aria-label="Building your edited model"] [data-testid="generation-3d-animation"]')).not.toBeNull();
  expect(container.querySelector('#landing-build-prompt')).toBeNull();
  const editActions = container.querySelector('[aria-label="Generation in progress actions"]')!;
  expect(editActions.textContent).toContain('This takes around 2-5 minutes typically. You can safely close this window.');
  expect(container.querySelector('[aria-label="Build dialogue"]')?.textContent?.match(/Building for/g)).toHaveLength(1);
  expect(container.querySelector('[aria-label="Generation in progress actions"]')?.textContent).toContain('Cancel');
  expect(container.querySelector('[aria-label="Generation in progress actions"]')?.textContent).toContain('Start new');
  expect(container.querySelector('.landing-model-toolbar')).toBeNull();
  expect(container.querySelector('.model-mobile-order')).toBeNull();
  expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('email');
  expect(container.querySelector('.pet-dialogue')?.textContent || '').not.toContain('Your generations');
  expect(container.textContent).not.toContain('Updating your model');
  expect(container.querySelector<HTMLButtonElement>('.landing-create-new')!.disabled).toBe(false);
  ready = true;
  await act(async () => vi.advanceTimersByTimeAsync(5000));
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(input().disabled).toBe(false);
  expect(container.querySelector('[aria-label="Model suggestions"]')).toBeNull();
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-model-name')).toBe('Castle with bridge');
});

it.each(['Cancel', 'Start new'])('%s leaves an in-progress edit without keeping its animation on screen', async action => {
  query.value = 'id=castle&exact=1';
  activity.rows = [{ id: 'castle', status: 'completed', endpoint: 'novaToBricks', prompt: 'Castle' }];
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({ ...generation(id), status: id === 'edited' ? 'processing' : 'completed' }));
  vi.spyOn(PipAgentApiService, 'edit').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  const cancel = vi.spyOn(GetGenerationApiService, 'cancelGeneration').mockResolvedValue(undefined);
  await act(async () => root.render(<LandingPage />));
  type('Add a drawbridge');
  await submit();
  expect(container.querySelector('[aria-label="Building your edited model"] [data-testid="generation-3d-animation"]')).not.toBeNull();
  const actionButton = Array.from(container.querySelectorAll<HTMLButtonElement>('[aria-label="Generation in progress actions"] button'))
    .find(button => button.textContent === action)!;
  await act(async () => actionButton.click());
  expect(container.querySelector('[aria-label="Building your edited model"]')).toBeNull();
  if (action === 'Cancel') {
    expect(cancel).toHaveBeenCalledExactlyOnceWith('edited');
    expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
    expect(input().getAttribute('aria-label')).toBe('Describe changes to your model');
    expect(query.value).toContain('id=castle');
  } else {
    expect(cancel).not.toHaveBeenCalled();
    expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
    expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
    expect(input().getAttribute('aria-label')).toBe('Describe your model');
    expect(query.value).not.toContain('id=');
  }
});

it('keeps the current model and edit text available after an edit request fails', async () => {
  query.value = 'id=castle&exact=1';
  activity.rows = [{ id: 'castle', status: 'completed', prompt: 'Castle' }];
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  vi.spyOn(PipAgentApiService, 'edit').mockRejectedValue(new Error('Please try again'));
  await act(async () => root.render(<LandingPage />));
  type('Add a bridge'); await submit();
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(input().value).toBe('Add a bridge');
  expect(input().disabled).toBe(false);
  expect(buddy.updateTurn).toHaveBeenCalledWith(1, {
    error: 'Oops! I couldn’t make your build. Please try again.', reply: undefined,
  });
  expect(container.querySelector('.pet-dialogue [role="status"]')?.textContent)
    .toBe('Oops! I couldn’t make your build. Please try again.');
  expect(container.textContent).not.toContain('Generation Failed');
});

it('falls back to LDR conversion and ignores a late model response after reset', async () => {
  let model!: ReturnType<typeof useLandingModel>;
  function Probe() { model = useLandingModel('guest'); return null; }
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ ...generation('castle'), mpd_url: null });
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: 'converted', message: 'Converted' });
  await act(async () => root.render(<Probe />));
  await act(async () => model.open('castle'));
  expect(convert).toHaveBeenCalledWith('castle ldr', 'Castle', undefined, expect.any(AbortSignal));
  expect(model.model?.content).toBe('converted');
  await act(async () => model.open('castle'));
  expect(model.model?.content).toBe('converted');
  expect(model.busy).toBe(false);
  let finish!: (value: GetGenerationResponse) => void;
  vi.mocked(GetGenerationApiService.getGeneration).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  await act(async () => model.open('late'));
  act(() => model.reset());
  await act(async () => finish(generation('late')));
  expect(model.model).toBeNull();
  expect(model.busy).toBe(false);
});

it('ignores saved workspaces on plain visits and clears the displayed model when accounts change', async () => {
  let model!: ReturnType<typeof useLandingModel>;
  function Probe({ owner }: { owner: string }) { model = useLandingModel(owner); return null; }
  sessionStorage.setItem('brickbuilder.landing-model:builder', 'castle');
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<Probe owner="builder" />));
  expect(model.model).toBeNull();
  await act(async () => model.open('castle'));
  expect(model.model?.generation.generation_id).toBe('castle');
  await act(async () => root.render(<Probe owner="someone-else" />));
  expect(model.model).toBeNull();
  expect(model.targetId).toBeNull();
  await act(async () => root.render(<Probe owner="builder" />));
  expect(model.model).toBeNull();
  act(() => model.reset());
  expect(sessionStorage.getItem('brickbuilder.landing-model:builder')).toBeNull();
});

it('shows edit model with a cursor on model links without cycling suggestions', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  expect(input().placeholder).toBe('');
  expect(container.querySelector('.landing-empty-input-hint')?.textContent).toBe('edit model');
  type('Add a flag'); type('');
  await act(async () => vi.advanceTimersByTimeAsync(2000));
  expect(input().placeholder).toBe('');
  expect(container.querySelector('.landing-empty-input-hint')?.textContent).toBe('edit model');
  expect(container.querySelector('[aria-label="Model suggestions"]')).toBeNull();
});

it('uses the saved edit suggestion or falls back to a color edit', () => {
  const model: LandingModel = { generation: { ...generation('castle'), example_edit_prompt: null }, content: 'mpd' };
  expect(modelEditSuggestion(model)).toBe('Change the colors of the Castle');
  model.generation.example_edit_prompt = 'Add more detail to the Castle';
  expect(modelEditSuggestion(model)).toBe('Add more detail to the Castle');
});

it('keeps landing-model initialization safe for public-page prerendering', () => {
  const browserWindow = window;
  function ServerProbe() { const model = useLandingModel('guest'); return <span>{model.targetId || 'New build'}</span>; }
  try {
    vi.stubGlobal('window', undefined);
    expect(renderToStaticMarkup(<ServerProbe />)).toBe('<span>New build</span>');
  } finally { vi.stubGlobal('window', browserWindow); }
});

it('opens an email-linked generation ahead of the saved model and other active builds, and clears the link on create new', async () => {
  query.value = 'id=email-build&exact=1&utm_source=email';
  sessionStorage.setItem('brickbuilder.landing-model:guest', 'saved-castle');
  activity.rows = [{ id: 'another-build', status: 'processing', prompt: 'Car', endpoint: 'novaToBricks' }];
  const load = vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => generation(id));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-animate-build')).toBe('false');
  expect(load.mock.calls.map(call => call[0])).toEqual(['email-build']);
  expect(sessionStorage.getItem('brickbuilder.landing-model:guest')).toBe('email-build');
  expect(viewer.markViewed).not.toHaveBeenCalled();
  await act(async () => viewer.loaded!());
  expect(viewer.markViewed).toHaveBeenCalledWith('email-build');
  act(() => container.querySelector<HTMLButtonElement>('.landing-create-new')!.click());
  expect(query.value).toBe('utm_source=email');
  expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
});

it('opens a saved failed build from an email link as a guest', async () => {
  query.value = 'id=email-build&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('email-build'), status: 'failed', ldr_content: null, mpd_url: '/draft.mpd',
    is_unverified_draft: true, is_shared_draft: true, orderable: false,
  });
  vi.stubGlobal('fetch', vi.fn(async () => new Response('0 Draft MPD')));

  await act(async () => root.render(<LandingPage />));

  expect(fetch).toHaveBeenCalledWith('/draft.mpd', expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(container.textContent).toContain('Unverified build');
});

it('waits for a rendered model before acknowledging notifications and retries a failed receipt', async () => {
  viewer.markViewed.mockRejectedValueOnce(new Error('offline')).mockResolvedValue(undefined);
  const model = { generation: generation('castle'), content: 'castle mpd' };
  await act(async () => root.render(<LandingModelWorkspace model={model} busy={false}>{null}</LandingModelWorkspace>));
  expect(container.querySelector('[data-testid="viewer"]')?.getAttribute('data-animate-build')).toBe('true');
  expect(viewer.markViewed).not.toHaveBeenCalled();
  await act(async () => viewer.loaded!());
  expect(viewer.markViewed).toHaveBeenCalledTimes(1);
  await act(async () => vi.advanceTimersByTimeAsync(5000));
  expect(viewer.markViewed).toHaveBeenCalledTimes(2);
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('second'), content: 'second mpd' }} busy={false}>{null}</LandingModelWorkspace>));
  expect(viewer.markViewed).toHaveBeenCalledTimes(2);
});

it.each(['failed', 'cancelled'] as const)('preserves the previous model and allows retrying after a %s edit', async status => {
  let model!: ReturnType<typeof useLandingModel>;
  function Probe() { model = useLandingModel('guest'); return null; }
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValueOnce(generation('castle'))
    .mockResolvedValueOnce({ ...generation('edited'), status });
  await act(async () => root.render(<Probe />));
  await act(async () => model.open('castle'));
  await act(async () => model.open('edited', true));
  expect(model.model?.generation.generation_id).toBe('castle');
  expect(model.busy).toBe(false);
  expect(model.error).toBeTruthy();
});


it('puts Create new next to the brand and keeps it outside the account controls and viewer', async () => {
  auth.isSupabaseConfigured = true;
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-model-toolbar .landing-create-new')).toBeNull();
  const brand = container.querySelector('header > .landing-header-brand')!;
  expect(brand.querySelector('button.landing-create-new')?.textContent).toBe('Create new');
  expect(container.querySelector('header > nav .landing-create-new')).toBeNull();
  expect(brand.nextElementSibling?.tagName).toBe('NAV');
  expect(container.querySelector('header nav')?.textContent).toContain('Sign up');
});


it.each([true, false])('keeps the preview and restricted edit composer free of idle controls (mobile: %s)', async mobile => {
  vi.stubGlobal('matchMedia', () => ({ matches: mobile, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  auth.session = { user: { id: 'owner' }, access_token: 'owner-token' };
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('castle', 'pipToBricks'), can_link_parts_list: true,
  });
  const greet = vi.spyOn(BuildBuddyApi, 'modelGreeting');
  await act(async () => root.render(<LandingPage />));
  expect(greet).not.toHaveBeenCalled();
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(container.querySelector('form[aria-label="Edit your brick model"]')).not.toBeNull();
  expect(container.querySelector('.pet-dialogue')).toBeNull();
  expect(container.textContent).not.toContain('Use a saved parts list');
  await act(async () => input().focus());
  expect(container.querySelector('.pet-dialogue')).toBeNull();
});


it('replaces the old model with only the build animation during an edit', async () => {
  const render = (model: LandingModel | null, pendingEdit: boolean) => act(async () => root.render(
    <LandingModelWorkspace model={model} busy={pendingEdit} pendingEdit={pendingEdit}><p>Conversation</p></LandingModelWorkspace>));
  await render(null, false);
  await render(null, true);
  expect(container.querySelector('[data-testid="generation-3d-animation"]')).toBeNull();
  await render({ generation: generation('castle'), content: 'castle mpd' }, true);
  expect(container.querySelectorAll('[data-testid="generation-3d-animation"]')).toHaveLength(1);
  expect(container.querySelector('[data-testid="viewer"]')).toBeNull();
  expect(container.querySelector('.landing-model-toolbar')).toBeNull();
  expect(container.querySelector('.model-mobile-order')).toBeNull();
});

it.each(['failed', 'cancelled'] as const)('removes the centered loading state after a linked build is %s', async status => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ ...generation('castle'), status });
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-model-loading')).toBeNull();
  expect(container.querySelector('[role="alert"]')).not.toBeNull();
});


it('opens an emailed instructions link in a dialog after the model loads and lets the buyer return', async () => {
  query.value = 'id=castle&exact=1&instructions=1';
  let finish!: (value: GetGenerationResponse) => void;
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockReturnValue(new Promise(resolve => { finish = resolve; }));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[aria-modal="true"]')).toBeNull();
  await act(async () => finish(generation('castle')));
  const dialog = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
  expect(dialog.getAttribute('aria-label')).toBe('Expanded instructions');
  expect(dialog.getAttribute('aria-modal')).toBeNull();
  expect(dialog.dataset.expanded).toBe('true');
  expect(container.querySelector('header .landing-create-new')).not.toBeNull();
  expect(container.querySelector('.landing-expanded-footer .landing-view-back')?.textContent).toBe('Go Back');
  expect(container.textContent).toContain('Building instructions');
  expect(document.body.style.overflow).toBe('hidden');
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_view_expanded', { generation_id: 'castle', view: 'instructions', source: 'url' });
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-view-back')!.click());
  await act(async () => root.render(<LandingPage />));
  expect(dialog.dataset.expanded).toBe('false');
  expect(document.body.style.overflow).toBe('');
  await act(async () => backToModel().click());
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-create-new')!.click());
  expect(query.value).toBe('');
});

it('responds to instructions URL navigation for the same model and resets for another model', async () => {
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => generation(id));
  query.value = 'id=castle&instructions=0';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-model-panel')?.getAttribute('data-view')).toBe('model');
  query.value = 'id=castle&instructions=1';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-model-panel')?.getAttribute('data-expanded')).toBe('true');
  query.value = 'id=rover';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-model-panel')?.getAttribute('data-view')).toBe('model');
  expect(container.querySelector('.landing-model-panel')?.getAttribute('aria-modal')).toBeNull();
  expect(document.body.style.overflow).toBe('');
});

it('does not open instructions without an explicit model ID', async () => {
  query.value = 'instructions=1';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-model-panel')).toBeNull();
});

it('opens mobile instructions expanded and returns to the model with the dialogue below the viewer', async () => {
  vi.stubGlobal('matchMedia', (queryText: string) => ({
    matches: queryText === '(max-width: 767px)', addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }));
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));

  const header = container.querySelector('.landing-header--model')!;
  const panel = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
  const createNew = panel.querySelector<HTMLButtonElement>('.landing-model-create-new button')!;
  const title = panel.querySelector('.landing-model-heading')!;
  const conversation = container.querySelector('.landing-model-conversation')!;
  const instructions = () => panel.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!;
  expect(header.querySelector('.landing-header-github')).not.toBeNull();
  expect(createNew.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(instructions().compareDocumentPosition(conversation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

  await act(async () => instructions().click());
  expect(panel.dataset.expanded).toBe('true');
  expect(panel.dataset.view).toBe('instructions');
  expect(panel.querySelector<HTMLButtonElement>('.landing-view-expand')?.hidden).toBe(true);
  expect(document.body.style.overflow).toBe('hidden');

  expect(panel.querySelector('.landing-expanded-footer')).toBeNull();
  const back = panel.querySelector<HTMLButtonElement>('.landing-instructions-view .instructions-mobile-back')!;
  expect(back.textContent?.trim()).toBe('Back');
  expect(back.querySelector('.lucide-chevron-left')).not.toBeNull();
  expect(document.activeElement).toBe(back);
  await act(async () => back.click());
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_view_collapsed', {
    generation_id: 'castle', view: 'instructions', source: 'back_button',
  });
  expect(panel.dataset.expanded).toBe('false');
  expect(panel.dataset.view).toBe('model');
  expect(query.value).toBe('id=castle&exact=1');
  expect(document.activeElement).toBe(instructions());

  query.value = 'id=castle&exact=1&instructions=1&step=4';
  await act(async () => root.render(<LandingPage />));
  expect(panel.dataset.expanded).toBe('true');
  expect(panel.dataset.view).toBe('instructions');
  await act(async () => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })));
  expect(panel.dataset.view).toBe('model');
  expect(query.value).toBe('id=castle&exact=1');

  await act(async () => panel.querySelector<HTMLButtonElement>('.landing-model-create-new button')!.click());
  expect(container.querySelector('.landing-model-panel')).toBeNull();
  expect(container.querySelector('.landing-header--model')).toBeNull();
});

it('places the instructions button below the viewer and updates the URL without adding history', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  const frame = container.querySelector('.landing-model-workspace')!;
  const button = container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!;
  const conversation = container.querySelector('.landing-model-conversation');
  expect(button.textContent).toBe('Show instructions');
  expect(button.querySelector('.lucide-book-open')).not.toBeNull();
  expect(button.classList.contains('landing-action-button')).toBe(true);
  expect(container.querySelector('.landing-create-new')?.classList.contains('landing-action-button')).toBe(true);
  expect(button.parentElement?.classList.contains('landing-model-bottom-toolbar')).toBe(true);
  expect(container.querySelector('header .landing-create-new')).not.toBeNull();
  expect(frame.contains(button)).toBe(false);
  expect(frame.querySelector('.landing-model-stage')?.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(button.closest('.landing-model-conversation')).toBeNull();
  await act(async () => button.click());
  expect(container.querySelector('[aria-label="Instructions viewer"]')).not.toBeNull();
  expect(container.textContent).toContain('Building instructions');
  expect(button.isConnected).toBe(false);
  expect(frame.contains(backToModel())).toBe(true);
  expect(document.getElementById(backToModel().getAttribute('aria-controls')!)).not.toBeNull();
  expect(container.querySelector('.landing-model-conversation')).toBe(conversation);
  expect(query.value).toBe('id=castle&exact=1&instructions=1');
  expect(query.set).toHaveBeenLastCalledWith(expect.any(Function), { replace: true });
  expect(navigate).not.toHaveBeenCalled();
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_instructions_clicked', { generation_id: 'castle', source: 'viewer_footer' });
  await act(async () => backToModel().click());
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(container.querySelector('.landing-instructions-toggle')?.textContent).toBe('Show instructions');
  expect(query.value).toBe('id=castle&exact=1');
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_3d_view_clicked', { generation_id: 'castle', source: 'instructions_header' });
});

it('blocks scroll gestures on the model and instruction canvas, while allowing chat and parts scrolling', async () => {
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false}>
    <div className="test-chat">Conversation</div></LandingModelWorkspace>));
  const stage = container.querySelector('.landing-model-stage')!;
  const scrollGesture = (target: Element, type: string) => {
    const event = new Event(type, { bubbles: true, cancelable: true });
    act(() => target.dispatchEvent(event));
    return event.defaultPrevented;
  };
  for (const type of ['wheel', 'touchmove']) {
    expect(scrollGesture(stage, type)).toBe(true);
    expect(scrollGesture(container.querySelector('.test-chat')!, type)).toBe(false);
  }
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!.click());
  for (const type of ['wheel', 'touchmove']) {
    expect(scrollGesture(stage.querySelector('canvas')!, type)).toBe(true);
    expect(scrollGesture(stage.querySelector('.instructions-parts')!, type)).toBe(false);
  }
  const remove = vi.spyOn(stage, 'removeEventListener');
  act(() => root.render(null));
  expect(remove).toHaveBeenCalledWith('touchmove', expect.any(Function));
  expect(remove).toHaveBeenCalledWith('wheel', expect.any(Function));
});

it('disables instruction toggling while editing and resets to the model when the selected build changes', async () => {
  const render = (id: string, busy = false) => act(async () => root.render(<LandingModelWorkspace
    model={{ generation: generation(id), content: id }} busy={busy}>{null}</LandingModelWorkspace>));
  await render('castle', true);
  const button = container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!;
  expect(button.disabled).toBe(true);
  act(() => button.click());
  expect(container.querySelector('[aria-label="Instructions viewer"]')).toBeNull();
  await render('castle');
  await act(async () => button.click());
  expect(backToModel()).toBeDefined();
  await render('rover');
  expect(backToModel()).toBeUndefined();
  expect(container.querySelector('.landing-instructions-toggle')?.textContent).toBe('Show instructions');
  expect(container.querySelector('[data-testid="viewer"]')?.textContent).toBe('rover');
});

it.each(['model', 'instructions'] as const)('expands %s and returns with the same viewer and focus', async view => {
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false}>{null}</LandingModelWorkspace>));
  if (view === 'instructions') await act(async () => container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!.click());
  const content = container.querySelector(view === 'model' ? '[data-testid="viewer"]' : '.landing-instructions-view');
  const expand = container.querySelector<HTMLButtonElement>('.landing-view-expand')!;
  const dialog = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
  const back = container.querySelector<HTMLButtonElement>('.landing-view-back')!;
  const overflow = document.body.style.overflow;
  expect(expand.getAttribute('aria-label')).toBe(view === 'model' ? 'Expand 3D viewer' : 'Expand instructions');
  await act(async () => expand.click());
  expect(dialog.showModal).not.toHaveBeenCalled();
  expect(dialog.getAttribute('aria-modal')).toBeNull();
  expect(dialog.dataset.expanded).toBe('true');
  expect(document.activeElement).toBe(back);
  expect(back.textContent).toBe('Go Back');
  expect(back.closest('.landing-expanded-footer')).not.toBeNull();
  expect(document.body.style.overflow).toBe('hidden');
  expect(dialog.contains(content)).toBe(true);
  expect(expand.hidden).toBe(view === 'model');
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_view_expanded', { generation_id: 'castle', view, source: 'viewer_footer' });
  await act(async () => back.click());
  expect(dialog.dataset.expanded).toBe('false');
  expect(dialog.open).toBe(true);
  expect(dialog.getAttribute('aria-modal')).toBeNull();
  expect(dialog.contains(content)).toBe(true);
  expect(document.body.style.overflow).toBe(overflow);
  expect(document.activeElement).toBe(expand);
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_view_collapsed', { generation_id: 'castle', view, source: 'back_button' });
  expect(navigate).not.toHaveBeenCalled();
});

it.each(['model', 'instructions'] as const)('fills the landing viewport and hides the top menu in expanded %s', async view => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  const style = document.createElement('style');
  style.textContent = readFileSync('src/pages/LandingPage.css', 'utf8') + readFileSync('src/components/LandingModelWorkspace.css', 'utf8');
  document.head.append(style);
  const banner = document.createElement('aside');
  banner.setAttribute('data-app-banner', '');
  container.before(banner);
  try {
    await act(async () => root.render(<LandingPage />));
    const header = container.querySelector('header')!;
    const panel = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
    if (view === 'instructions') await act(async () => panel.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!.click());
    expect(getComputedStyle(header).display).not.toBe('none');
    expect(getComputedStyle(banner).display).not.toBe('none');

    await act(async () => panel.querySelector<HTMLButtonElement>('.landing-view-expand')!.click());
    expect(panel.dataset.view).toBe(view);
    expect(getComputedStyle(panel).position).toBe('fixed');
    expect(getComputedStyle(panel).inset).toBe('0');
    expect(getComputedStyle(header).display).toBe('none');
    expect(getComputedStyle(banner).display).toBe('none');

    act(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', cancelable: true })));
    expect(getComputedStyle(header).display).not.toBe('none');
    expect(getComputedStyle(banner).display).not.toBe('none');
  } finally {
    banner.remove();
    style.remove();
  }
});

it('hides the model actions in both expanded views and restores them after collapsing', async () => {
  query.value = 'id=castle&exact=1&instructions=1&step=4';
  vi.spyOn(GetGenerationsByImageApiService, 'getGenerationsByImage').mockResolvedValueOnce({
    generations: [{ ...historyBuild('castle', 'A castle'), generation_id: 'castle', version: 1 }], total_count: 1,
  });
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }}
    busy={false} onViewPreviousEdit={vi.fn()}>{null}</LandingModelWorkspace>));
  const toolbar = container.querySelector<HTMLElement>('.landing-model-bottom-toolbar')!;
  const panel = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
  expect(toolbar.hidden).toBe(true);
  expect(toolbar.textContent).toContain('Previous edits');
  expect(toolbar.textContent).toContain('Post to Community');
  expect(backToModel().closest('[hidden]')).toBeNull();
  await act(async () => backToModel().click());
  expect(panel.dataset.view).toBe('model');
  expect(panel.dataset.expanded).toBe('true');
  expect(toolbar.hidden).toBe(true);
  expect(query.value).toBe('id=castle&exact=1');
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-view-back')!.click());
  expect(toolbar.hidden).toBe(false);
  expect([...toolbar.querySelectorAll(':scope > button')].map(button => button.textContent)).toEqual([
    'Show instructions', 'Previous edits', 'Post to Community',
  ]);
});

it('supports Escape in expanded instructions, then restores scrolling on unmount', async () => {
  query.value = 'id=castle&instructions=1';
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false}>{null}</LandingModelWorkspace>));
  const expand = container.querySelector<HTMLButtonElement>('.landing-view-expand')!;
  const dialog = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
  expect(dialog.dataset.expanded).toBe('true');
  expect(dialog.getAttribute('aria-label')).toBe('Expanded instructions');
  const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
  act(() => document.dispatchEvent(escape));
  expect(escape.defaultPrevented).toBe(true);
  expect(dialog.dataset.expanded).toBe('false');
  expect(dialog.dataset.view).toBe('instructions');
  expect(document.activeElement).toBe(expand);
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_view_collapsed', { generation_id: 'castle', view: 'instructions', source: 'escape' });
  document.body.style.overflow = 'clip';
  await act(async () => expand.click());
  act(() => root.render(null));
  expect(document.body.style.overflow).toBe('clip');
  document.body.style.overflow = '';
});

it('keeps the instructions sidebar and Go Back behavior at a zoomed desktop width', async () => {
  const sidebarQuery = '(min-width: 900px)';
  const workspaceCss = readFileSync('src/components/LandingModelWorkspace.css', 'utf8');
  const viewerCss = readFileSync('src/pages/InstructionsViewer.css', 'utf8');
  expect(workspaceCss.split(`@media ${sidebarQuery} {`)[1]).toMatch(/\.instructions-parts\s*\{\s*grid-column: 1/);
  expect(viewerCss.split(`@media ${sidebarQuery} {`)[1]).toMatch(/\.instructions-parts\[data-all-parts\]\s*\{\s*max-height: none/);
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === sidebarQuery }));
  query.value = 'id=castle&instructions=1&step=2';
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false}>{null}</LandingModelWorkspace>));
  const dialog = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
  expect(dialog.dataset.view).toBe('instructions');
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-view-back')!.click());
  expect(dialog.dataset.view).toBe('model');
  expect(dialog.dataset.expanded).toBe('false');
  expect(query.value).toBe('id=castle');
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
});

it('toggles expanded desktop instructions from the top-right control without changing the linked step', async () => {
  query.value = 'id=castle&instructions=1&step=4';
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false}>{null}</LandingModelWorkspace>));
  const dialog = container.querySelector<HTMLDialogElement>('.landing-model-panel')!;
  const toggle = dialog.querySelector<HTMLButtonElement>('.landing-model-toolbar .landing-view-expand')!;
  expect(toggle.hidden).toBe(false);
  expect(toggle.getAttribute('aria-label')).toBe('Exit expanded instructions');
  await act(async () => toggle.click());
  expect(dialog.dataset.expanded).toBe('false');
  expect(dialog.dataset.view).toBe('instructions');
  expect(toggle.getAttribute('aria-label')).toBe('Expand instructions');
  expect(document.activeElement).toBe(toggle);
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_view_collapsed', { generation_id: 'castle', view: 'instructions', source: 'viewer_toolbar' });
  await act(async () => toggle.click());
  expect(dialog.dataset.expanded).toBe('true');
  expect(toggle.getAttribute('aria-label')).toBe('Exit expanded instructions');
  expect(query.value).toBe('id=castle&instructions=1&step=4');
});

it('returns to the inline model when the selected build changes while expanded', async () => {
  const render = (id: string) => act(async () => root.render(<LandingModelWorkspace model={{ generation: generation(id), content: id }} busy={false}>{null}</LandingModelWorkspace>));
  await render('castle');
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-view-expand')!.click());
  await render('rover');
  expect(container.querySelector('.landing-model-panel')?.getAttribute('data-expanded')).toBe('false');
  expect(container.querySelector('[data-testid="viewer"]')?.textContent).toBe('rover');
  expect(document.body.style.overflow).toBe('');
});

it('shows icon only expand control and Share at the bottom right of the model', async () => {
  const style = document.createElement('style');
  style.textContent = readFileSync('src/components/LandingModelWorkspace.css', 'utf8');
  document.head.append(style);
  try {
    await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'model' }} busy={false} onRenameRequest={vi.fn()}>{null}</LandingModelWorkspace>));
    const controls = container.querySelector('.landing-model-toolbar')!;
    expect(controls.querySelectorAll('button')).toHaveLength(3);
    expect(controls.querySelector('.landing-view-expand')?.getAttribute('aria-label')).toBe('Expand 3D viewer');
    expect(controls.querySelector('.landing-view-expand')?.textContent).toBe('');
    const instructionsButton = container.querySelector<HTMLButtonElement>('.landing-model-bottom-toolbar .landing-instructions-toggle')!;
    expect(container.querySelector('.landing-model-workspace')?.contains(instructionsButton)).toBe(false);
    expect(instructionsButton.textContent).toBe('Show instructions');
    expect(container.textContent).not.toContain('Edit in BrickBuilder Studio');
    const shareButton = container.querySelector<HTMLButtonElement>('.landing-model-workspace .landing-model-share button')!;
    expect(shareButton.textContent).toContain('Share');
    expect(container.querySelector('.landing-model-bottom-toolbar')?.textContent).toContain('Post to Community');
    expect(getComputedStyle(shareButton).fontWeight).toBe(getComputedStyle(instructionsButton).fontWeight);
    expect(getComputedStyle(shareButton).lineHeight).toBe('20px');
    for (const button of [controls.querySelector('button:first-child')!, container.querySelector('.landing-model-heading-edit')!,
      controls.querySelector('.landing-view-expand')!, controls.querySelector('.landing-ruler-toggle')!, instructionsButton, shareButton]) {
      expect(getComputedStyle(button).height).toBe('44px');
      expect(getComputedStyle(button).fontSize).toBe('14px');
      expect(getComputedStyle(button).fontFamily).toBe(getComputedStyle(instructionsButton).fontFamily);
    }
    expect(container.querySelector('.landing-model-export')).toBeNull();
    await act(async () => (container.querySelector('.landing-model-share button') as HTMLButtonElement).click());
    expect(container.querySelector('[role="dialog"][aria-label="Share model"]')?.className).toContain('bottom-full');
    await act(async () => container.querySelector<HTMLButtonElement>('.landing-view-expand')!.click());
    expect(container.querySelector('.landing-model-share')).not.toBeNull();
    expect(getComputedStyle(container.querySelector('.landing-view-back')!).height).toBe('44px');
  } finally {
    style.remove();
  }
});

it('keeps share unavailable for pending edits and uploaded models', async () => {
  for (const [busy, endpoint] of [[true, 'novaToBricks'], [false, 'uploadLdraw']] as const) {
    await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle', endpoint), content: 'model' }} busy={busy}>{null}</LandingModelWorkspace>));
    expect(container.querySelector('.landing-model-share')).toBeNull();
  }
});

it.each(['novaToBricks', 'llmToBricks'])('sends an attached edit image to %s with the text and source model', async endpoint => {
  query.value = 'id=castle';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => generation(id, endpoint));
  const nova = vi.spyOn(PipAgentApiService, 'edit').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  const llm = vi.spyOn(LlmToBricksApiService, 'generate').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  vi.stubGlobal('FileReader', class {
    result = 'data:image/png;base64,cGl4ZWxz';
    onload?: () => void;
    readAsDataURL() { Promise.resolve().then(() => this.onload?.()); }
  });
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:reference'), revokeObjectURL: vi.fn() }));
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[aria-label="Upload image"]')).not.toBeNull();
  const picker = container.querySelector<HTMLInputElement>('input[type="file"]')!;
  Object.defineProperty(picker, 'files', { value: [new File(['pixels'], 'reference.png', { type: 'image/png' })] });
  await act(async () => picker.dispatchEvent(new Event('change', { bubbles: true })));
  expect(container.querySelector('img[alt="Uploaded preview"]')).not.toBeNull();
  type('Match these colors');
  await submit();
  const image = { imageBase64: 'cGl4ZWxz', imageMediaType: 'image/png' };
  if (endpoint === 'novaToBricks') expect(nova).toHaveBeenCalledWith('castle', 'Match these colors', undefined, image, { model: 'claude-opus-5-5', authMode: 'api_key', buildingAgent: 'pip-agent' });
  else expect(llm).toHaveBeenCalledWith({ sourceGenerationId: 'castle', prompt: 'Match these colors', model: 'claude-opus-5-5', ...image }, undefined);
});


it('shows the normal footer on the landing page without adding it to the model workspace', async () => {
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-page--browse footer')).not.toBeNull();

  let resolveModel!: (value: GetGenerationResponse) => void;
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockReturnValue(new Promise(resolve => { resolveModel = resolve; }));
  query.value = 'id=castle&exact=1';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-page--browse, .landing-page-help')).toBeNull();
  await act(async () => resolveModel(generation('castle')));
  expect(container.querySelector('[data-testid="viewer"]')).not.toBeNull();
  expect(container.querySelector('.landing-page-help')).toBeNull();

  query.value = '';
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('.landing-page--browse footer')).not.toBeNull();
});

it('starts with the ruler off on mobile and restores it after editing if enabled', async () => {
  vi.stubGlobal('matchMedia', (media: string) => ({
    matches: media === '(max-width: 767px)' || media === '(max-width: 1023px)', addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }));
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue(generation('castle'));
  await act(async () => root.render(<LandingPage />));
  const viewer = container.querySelector('[data-testid="viewer"]')!;
  const rulerToggle = () => container.querySelector<HTMLButtonElement>('.landing-ruler-toggle')!;
  expect(rulerToggle().getAttribute('aria-label')).toBe('Show ruler');
  expect(viewer.getAttribute('data-ruler')).toBe('false');

  act(() => rulerToggle().click());
  expect(viewer.getAttribute('data-ruler')).toBe('true');
  act(() => input().focus());
  expect(viewer.getAttribute('data-ruler')).toBe('false');
  act(() => input().blur());
  expect(rulerToggle().getAttribute('aria-label')).toBe('Hide ruler');
  expect(viewer.getAttribute('data-ruler')).toBe('true');
});

it('toggles measurements beside expand and preserves the choice across viewer modes', async () => {
  await act(async () => root.render(<LandingModelWorkspace model={{ generation: generation('castle'), content: 'castle mpd' }} busy={false}>{null}</LandingModelWorkspace>));
  const toggle = container.querySelector<HTMLButtonElement>('.landing-ruler-toggle')!;
  const rulerVisible = () => container.querySelector('[data-testid="viewer"]')?.getAttribute('data-ruler');
  expect(toggle.nextElementSibling?.classList.contains('landing-view-expand')).toBe(true);
  expect(rulerVisible()).toBe('true');
  await act(async () => toggle.click());
  expect(rulerVisible()).toBe('false');
  expect(toggle.getAttribute('aria-label')).toBe('Show ruler');
  expect(toggle.getAttribute('aria-pressed')).toBe('false');
  expect(toggle.querySelector('.landing-ruler-slash')).not.toBeNull();
  expect(posthog.capture).toHaveBeenCalledWith('landing_model_ruler_toggled', {
    generation_id: 'castle', visible: false, source: 'viewer_toolbar',
  });
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-view-expand')!.click());
  expect(rulerVisible()).toBe('false');
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-view-back')!.click());
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-instructions-toggle')!.click());
  expect(container.querySelector('.landing-ruler-toggle')).toBeNull();
  await act(async () => backToModel().click());
  expect(rulerVisible()).toBe('false');
  await act(async () => container.querySelector<HTMLButtonElement>('.landing-ruler-toggle')!.click());
  expect(rulerVisible()).toBe('true');
  expect(container.querySelector('.landing-ruler-slash')).toBeNull();
});


it('restores a pending build on landing refresh into the URL and loading workspace', async () => {
  vi.stubGlobal('performance', { now: () => 0, getEntriesByType: () => [{ type: 'reload' }] });
  activity.rows = [{ id: 'pending-build', prompt: 'A castle', status: 'processing', endpoint: 'novaToBricks' }];
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'pending-build', status: 'processing' } as never);
  await act(async () => root.render(<LandingPage />));
  expect(new URLSearchParams(query.value).get('id')).toBe('pending-build');
  expect(container.querySelector('[aria-label="Build progress workspace"]')).not.toBeNull();
  expect(posthog.capture).toHaveBeenCalledWith('landing_pending_generation_restored', { generation_id: 'pending-build' });
});

it('shows the generating state after refreshing an explicit pending link even before history loads', async () => {
  query.value = 'id=pending-build';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ generation_id: 'pending-build', status: 'processing' } as never);
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('[aria-label="Build progress workspace"]')).not.toBeNull();
  expect(container.querySelector('#landing-build-prompt')).toBeNull();
});

it('keeps all edit versions in order when opening an older revision', async () => {
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({
    ...generation(id), version: id === 'castle' ? 4 : 1,
  }));
  const row = (id: string, version: number, status = 'completed'): GenerationIteration => ({
    id, version, status, generation_id: 'family', user_id: 'builder', prompt: id, created_at: '2026-11-04T00:00:00Z',
  });
  const revisions = [row('original', 1), row('newer', 5), row('failed', 3, 'failed'), row('castle', 4), row('second', 2)];
  const versions = vi.spyOn(GetGenerationsByImageApiService, 'getGenerationsByImage')
    .mockImplementation(async () => ({ generations: [...revisions], total_count: revisions.length }));
  const restore = vi.spyOn(GetGenerationsByImageApiService, 'restoreVersion').mockImplementation(async () => {
    revisions.push(row('restored', 6));
    return 'restored';
  });
  const remove = vi.spyOn(GetGenerationsByImageApiService, 'deleteGeneration').mockImplementation(async () => {
    revisions.pop();
    return 'newer';
  });
  const button = (label: string) => container.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)!;
  const confirmation = () => container.querySelector<HTMLDialogElement>('dialog[aria-describedby][open]')!;
  const confirmButton = (label: string) => [...confirmation().querySelectorAll('button')].find(button => button.textContent === label)!;
  try {
    await act(async () => root.render(<LandingPage />));
    const toolbar = container.querySelector('.landing-model-bottom-toolbar')!;
    expect([...toolbar.querySelectorAll(':scope > button')].map(button => button.textContent)).toEqual([
      'Show instructions', 'Previous edits', 'Post to Community',
    ]);
    expect(toolbar.previousElementSibling?.classList.contains('landing-model-workspace')).toBe(true);
    await act(async () => [...toolbar.querySelectorAll('button')].find(button => button.textContent === 'Previous edits')!.click());
    const dialog = toolbar.querySelector<HTMLDialogElement>('.landing-previous-edits-dialog')!;
    expect(dialog.open).toBe(true);
    const rows = [...dialog.querySelectorAll('li')];
    const titles = (items: HTMLLIElement[]) => items.map(item => item.querySelector('div > span:nth-child(2) > span:nth-child(2)')?.textContent);
    expect(titles(rows)).toEqual(['newer', 'castle', 'failed', 'second', 'original']);
    expect(rows[1].getAttribute('aria-current')).toBe('true');
    expect(button('View version 3').disabled).toBe(true);
    expect(button('Restore version 5').disabled).toBe(true);
    expect(button('Delete version 5').disabled).toBe(false);
    expect(toolbar.textContent).not.toContain('Delete model');
    await act(async () => button('View version 1').click());
    expect(query.value).toBe('id=original&exact=1');
    const previous = [...container.querySelectorAll('button')].find(button => button.textContent === 'Previous edits')!;
    await act(async () => previous.click());
    const reopened = [...container.querySelectorAll<HTMLLIElement>('.landing-previous-edits-dialog li')];
    expect(titles(reopened)).toEqual(['newer', 'castle', 'failed', 'second', 'original']);
    expect(reopened[4].getAttribute('aria-current')).toBe('true');
    act(() => button('Restore version 1').click());
    expect(confirmation().querySelector('h2')?.textContent).toBe('Restore version 1?');
    act(() => confirmButton('Cancel').click());
    expect(restore).not.toHaveBeenCalled();
    act(() => button('Restore version 1').click());
    await act(async () => confirmButton('Restore version').click());
    expect(restore).toHaveBeenCalledWith('original', expect.any(String), undefined);
    expect(query.value).toBe('id=restored&exact=1');

    await act(async () => [...container.querySelectorAll('button')].find(button => button.textContent === 'Previous edits')!.click());
    act(() => button('Delete version 6').click());
    expect(confirmation().querySelector('h2')?.textContent).toBe('Delete version 6?');
    act(() => confirmButton('Cancel').click());
    expect(remove).not.toHaveBeenCalled();
    act(() => button('Delete version 6').click());
    await act(async () => confirmButton('Delete version').click());
    expect(remove).toHaveBeenCalledWith('restored', 'version', undefined);
    expect(query.value).toBe('id=newer&exact=1');
  } finally { versions.mockRestore(); restore.mockRestore(); remove.mockRestore(); }
});

it.each(['llmToBricks', 'novaToBricks'])('restores and locks the saved mode and maximum when reopening %s', async endpoint => {
  query.value = 'id=castle';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('castle', endpoint), max_parts: 37,
  });
  await act(async () => root.render(<LandingPage />));
  await vi.waitFor(() => expect(container.querySelector<HTMLInputElement>('#generation-max-parts')?.value).toBe('37'));
  const all = container.querySelector<HTMLButtonElement>('button[value="pip"]')!;
  expect(container.querySelector('button[value="llm"]')).toBeNull();
  expect(all.disabled).toBe(true);
  expect(all.getAttribute('aria-pressed')).toBe(String(endpoint === 'novaToBricks'));
  expect(container.querySelector<HTMLInputElement>('#generation-max-parts')!.disabled).toBe(true);

  act(() => container.querySelector<HTMLButtonElement>('.landing-create-new')!.click());
  await act(async () => root.render(<LandingPage />));
  expect(container.querySelector('button[value="pip"]')?.getAttribute('aria-pressed')).toBe('true');
  expect(container.querySelector('button[value="llm"]')).toBeNull();
});

it('lets fork owners view the original and return to their edits without managing the original', async () => {
  query.value = 'id=my-edit&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => generation(id));
  const row = (id: string, version: number, is_fork_source = false): GenerationIteration => ({
    id, version, status: 'completed', generation_id: is_fork_source ? id : 'my-fork',
    is_fork_source, prompt: id, created_at: '2026-11-19T00:00:00Z',
  });
  const revisions = [row('my-edit', 2), row('first-edit', 1), row('shared-original', 0, true)];
  const history = vi.spyOn(GetGenerationsByImageApiService, 'getGenerationsByImage')
    .mockResolvedValue({ generations: revisions, total_count: revisions.length });
  const button = (name: string) => [...container.querySelectorAll('button')]
    .find(element => element.getAttribute('aria-label') === name || element.textContent === name)!;
  try {
    await act(async () => root.render(<LandingPage />));
    await act(async () => button('Previous edits').click());
    const originalRow = button('View original model').closest('li')!;
    expect(originalRow.textContent).toContain('Original model');
    expect(originalRow.querySelector('[aria-label^="Restore"], [aria-label^="Delete"]')).toBeNull();
    expect(originalRow.querySelector('[aria-label="Compare with original model"]')).not.toBeNull();
    expect(button('Restore version 1').disabled).toBe(false);
    await act(async () => button('View original model').click());

    expect(query.value).toBe('id=shared-original&exact=1');
    expect(query.state).toEqual({ forkHistoryId: 'my-edit' });
    expect(container.querySelector('.landing-model-bottom-toolbar')?.textContent).not.toContain('Post to Community');
    expect(history).toHaveBeenLastCalledWith(undefined, 'my-edit');

    await act(async () => button('Previous edits').click());
    expect(button('View original model').closest('li')?.getAttribute('aria-current')).toBe('true');
    expect(button('Delete version 2').disabled).toBe(false);
    await act(async () => button('View version 2').click());
    expect(query.value).toBe('id=my-edit&exact=1');
    expect(query.state).toBeUndefined();
  } finally { history.mockRestore(); }
});

it('opens a failed Pip revision with a dismissible refund notice and restores its prior version', async () => {
  query.value = 'id=pip-draft&exact=1';
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id =>
    id === 'pip-draft' ? { ...generation(id, 'pipModelCall'), status: 'failed', is_unverified_draft: true,
      credits_returned: true, ldr_content: 'draft ldr', mpd_url: null } : generation(id));
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: 'draft geometry' } as never);
  const revisions = [
    { id: 'pip-draft', version: 2, status: 'failed', is_unverified_draft: true },
    { id: 'verified', version: 1, status: 'completed' },
  ].map(row => ({ ...row, generation_id: 'model', user_id: 'builder', prompt: row.id, created_at: '2026-11-04T00:00:00Z' }));
  const versions = vi.spyOn(GetGenerationsByImageApiService, 'getGenerationsByImage')
    .mockResolvedValue({ generations: revisions, total_count: revisions.length });
  const restore = vi.spyOn(GetGenerationsByImageApiService, 'restoreVersion').mockResolvedValue('restored');
  const click = (label: string) => act(async () => [...container.querySelectorAll('button')]
    .find(button => button.textContent?.trim() === label)!.click());
  try {
    await act(async () => root.render(<LandingPage />));
    expect(container.querySelector('[data-testid="viewer"]')?.textContent).toBe('draft geometry');
    const notice = container.querySelector<HTMLDialogElement>('.pip-draft-notice')!;
    expect(notice.open).toBe(true);
    expect(notice.textContent).toContain('This build has unverified connections.');
    expect(notice.textContent).toContain('Your credits have been returned.');
    await click('Close');
    expect(notice.open).toBe(false);
    const warning = container.querySelector('.landing-unverified-badge')!;
    expect(warning.textContent).toContain('Unverified build');
    const editForm = container.querySelector('form[aria-label="Edit your brick model"]')!;
    const validation = container.querySelector('[aria-label="Draft validation"]')!;
    expect(editForm.compareDocumentPosition(validation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(validation.querySelector('button')?.textContent).toBe('Validate');
    expect(validation.textContent).toContain('20 credits');
    expect(warning.querySelector('button')).toBeNull();
    expect([...notice.querySelectorAll('button')].map(button => button.textContent)).toEqual(['Close']);
    expect([...container.querySelectorAll('button')].filter(button => button.textContent === 'Validate')).toHaveLength(1);
    expect(container.textContent).not.toContain('Show instructions');
    expect(container.textContent).not.toContain('Post to Community');
    expect(container.querySelector<HTMLButtonElement>('[aria-label="Order my kit"]')?.disabled).toBe(false);

    await click('Previous edits');
    const viewDraft = container.querySelector<HTMLButtonElement>('button[aria-label="View version 2"]')!;
    expect(viewDraft.disabled).toBe(false);
    const previous = container.querySelector<HTMLButtonElement>('button[aria-label="Restore version 1"]')!;
    expect(previous.disabled).toBe(false);
    await act(async () => previous.click());
    await click('Restore version');
    expect(restore).toHaveBeenCalledWith('verified', expect.any(String), undefined);
    expect(query.value).toBe('id=restored&exact=1');
  } finally {
    [get, convert, versions, restore].forEach(mock => mock.mockRestore());
  }
});

it('offers visitors their own validation copy from an exact failed-draft link', async () => {
  query.value = 'id=shared-draft&exact=1';
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('shared-draft', 'pipModelCall'), status: 'failed', name: null, prompt: null, is_unverified_draft: true,
    is_shared_draft: true, orderable: true, ldr_content: 'draft ldr', mpd_url: null,
  });
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: 'draft geometry' } as never);
  const validateDraft = vi.spyOn(PipAgentApiService, 'validateDraft').mockRejectedValue(new Error('Sign in to generate.'));
  try {
    await act(async () => root.render(<LandingPage />));
    expect(container.querySelector('[data-testid="viewer"]')?.textContent).toBe('draft geometry');
    expect(container.querySelector('h2')?.textContent).toContain('Shared draft');
    const warning = container.querySelector('.landing-unverified-badge');
    expect(warning?.textContent).toContain('Unverified build');
    const validation = container.querySelector('[aria-label="Draft validation"]')!;
    expect(container.querySelector('form[aria-label="Edit your brick model"]')!.compareDocumentPosition(validation) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(warning?.querySelector('button')).toBeNull();
    expect(validation.textContent).toContain('20 credits · Creates your own copy');
    const validate = validation.querySelector('button')!;
    expect(validate.textContent).toBe('Validate');
    expect(validate.disabled).toBe(false);
    await act(async () => validate.click());
    const confirmation = validation.querySelector<HTMLDialogElement>('dialog[open]')!;
    expect(confirmation.textContent).toContain('You get one validation attempt per draft.');
    expect(confirmation.textContent).toContain('you’ll use 20 credits');
    expect(confirmation.textContent).toContain('your credits will be returned');
    expect(confirmation.textContent).toContain('within 24 hours');
    await act(async () => confirmation.querySelector<HTMLButtonElement>('.pip-idea-actions button')!.click());
    expect(confirmation.open).toBe(false);
    expect(validateDraft).not.toHaveBeenCalled();
    await act(async () => validate.click());
    await act(async () => confirmation.querySelector<HTMLButtonElement>('.pip-primary')!.click());
    expect(validateDraft).toHaveBeenCalledOnce();
    expect(validateDraft).toHaveBeenCalledWith('shared-draft');
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:reference'), revokeObjectURL: vi.fn() }));
    vi.stubGlobal('FileReader', class {
      result = 'data:image/png;base64,cGl4ZWxz';
      onload?: () => void;
      readAsDataURL() { Promise.resolve().then(() => this.onload?.()); }
    });
    await act(async () => validate.click());
    const note = confirmation.querySelector('textarea')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(note, ' Keep the roof red ');
      note.dispatchEvent(new Event('input', { bubbles: true }));
    });
    const picker = confirmation.querySelector<HTMLInputElement>('input[type=file]')!;
    Object.defineProperty(picker, 'files', { value: [new File(['pixels'], 'roof.png', { type: 'image/png' })] });
    await act(async () => picker.dispatchEvent(new Event('change', { bubbles: true })));
    expect(confirmation.querySelector('[aria-label="Remove photo roof.png"]')).not.toBeNull();
    await act(async () => confirmation.querySelector<HTMLButtonElement>('.pip-primary')!.click());
    expect(validateDraft).toHaveBeenLastCalledWith('shared-draft', 'Keep the roof red',
      [{ imageBase64: 'cGl4ZWxz', imageMediaType: 'image/png' }]);
    expect(validation.querySelector('[role="alert"]')?.textContent).toBe('Sign in to generate.');
    expect(container.querySelector('.pip-draft-notice')).toBeNull();
    expect(container.querySelector('[aria-label="Build dialogue"]')).not.toBeNull();
    expect(input().getAttribute('aria-label')).toBe('Describe changes to your model');
    expect(container.textContent).not.toContain('Previous edits');
    expect(container.querySelector<HTMLButtonElement>('[aria-label="Order my kit"]')?.disabled).toBe(false);
  } finally {
    get.mockRestore();
    convert.mockRestore();
    validateDraft.mockRestore();
  }
});

it.each([true, false])('shows the same review status to the requester and shared viewers without another Validate button (%s)', async shared => {
  query.value = 'id=attempted-draft&exact=1';
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('attempted-draft', 'pipModelCall'), status: 'failed', is_unverified_draft: true,
    is_shared_draft: shared, orderable: true, validation_status: 'failed',
    validation_credits_returned: !shared, ldr_content: 'last draft ldr', mpd_url: '/older-verified.mpd',
  });
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: 'last draft geometry' } as never);
  const edit = vi.spyOn(PipAgentApiService, 'edit').mockResolvedValue({ generation_id: 'next-edit', message: 'Started' });
  try {
    await act(async () => root.render(<LandingPage />));
    expect(get.mock.calls.map(([id]) => id)).toEqual(['attempted-draft']);
    expect(convert.mock.calls[0][0]).toBe('last draft ldr');
    expect(container.querySelector('[data-testid="viewer"]')?.textContent).toBe('last draft geometry');
    const validation = container.querySelector('[aria-label="Draft validation"]')!;
    expect(validation.textContent).toContain('The BrickBuilder AI team will review this model within 24 hours.');
    expect(validation.textContent).toContain('support@brickbuilder.ai');
    expect(validation.textContent?.includes('Your validation credits were refunded.')).toBe(!shared);
    expect(validation.querySelector('button')).toBeNull();
    expect(container.querySelector('.pip-draft-notice')?.textContent ?? '').not.toContain('Validate');
    expect(container.querySelector<HTMLButtonElement>('[aria-label="Order my kit"]')?.disabled).toBe(false);
    expect(input().disabled).toBe(false);
    type('Add a window');
    await submit();
    expect(edit.mock.calls[0]?.slice(0, 2)).toEqual(['attempted-draft', 'Add a window']);
    expect(query.value).toBe('id=next-edit&exact=1');
  } finally {
    get.mockRestore();
    convert.mockRestore();
    edit.mockRestore();
  }
});

it.each([true, false])('opens a cancelled validation draft and shows Validate only for the admin (%s)', async canRepeat => {
  query.value = 'id=cancelled-validation&exact=1';
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('cancelled-validation', 'pipModelCall'), status: 'cancelled', is_unverified_draft: true,
    orderable: true, validation_status: 'cancelled', validation_source_id: 'source-draft',
    can_repeat_validation: canRepeat, validation_credits_returned: true, ldr_content: 'draft ldr', mpd_url: null,
  });
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockResolvedValue({ mpd_content: 'draft geometry' } as never);
  try {
    await act(async () => root.render(<LandingPage />));
    const validation = container.querySelector('[aria-label="Draft validation"]')!;
    const status = validation.querySelector('[role="status"]')?.textContent;
    expect(status).toContain('Validation attempt cancelled.');
    expect(status).toContain('one free validation attempt before BrickBuilder AI is notified');
    expect(status).toContain('within 24 hours, reach out at support@brickbuilder.ai');
    expect(status).toContain('Your validation credits were refunded.');
    expect(validation.querySelector('button')?.textContent).toBe(canRepeat ? 'Validate' : undefined);
  } finally {
    get.mockRestore();
    convert.mockRestore();
  }
});

it('shows a tipping warning only on the flagged model revision', async () => {
  const show = (id: string, content: string) => act(async () => root.render(
    <LandingModelWorkspace model={{ generation: { ...generation(id, 'pipModelCall'), ldr_content: content }, content: 'packed model' }} busy={false}>{null}</LandingModelWorkspace>
  ));
  const warning = 'It was detected that this model may not stand on its own.';
  await show('tilted', '0 FILE model.ldr\r\n0 !BRICKBUILDER TIPPING_RISK\r\n0 STEP');
  expect(container.textContent).toContain(warning);
  await show('stable', '0 FILE other.ldr\n0 STEP');
  expect(container.textContent).not.toContain(warning);
});

it.each(['ready', 'sent', undefined] as const)('shows the admin email action only on eligible validation results (%s)', async status => {
  query.value = 'id=reviewed-model&exact=1';
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('reviewed-model', 'pipModelCall'), status: 'completed',
    validation_source_id: 'source-draft', validation_review_email_status: status,
    ldr_content: 'validated ldr',
  });
  const { ValidationReviewEmailApi } = await import('../src/services/generationEmailApi');
  const queue = vi.spyOn(ValidationReviewEmailApi, 'queue').mockResolvedValue('pending');
  const delivery = vi.spyOn(ValidationReviewEmailApi, 'status').mockResolvedValue('sent');
  try {
    await act(async () => root.render(<LandingPage />));
    const validation = container.querySelector('[aria-label="Draft validation"]');
    if (!status) {
      expect(validation).toBeNull();
      return;
    }
    if (status === 'ready') {
      const button = validation?.querySelector('button');
      expect(button?.textContent).toBe('Email user');
      await act(async () => button?.click());
      expect(queue).toHaveBeenCalledExactlyOnceWith('reviewed-model');
      expect(delivery).toHaveBeenCalledWith('reviewed-model', expect.any(AbortSignal));
    }
    expect(validation?.querySelector('[role="status"]')?.textContent).toBe('Email sent. Support was copied.');
    expect(validation?.querySelector('button')).toBeNull();
  } finally {
    get.mockRestore();
    queue.mockRestore();
    delivery.mockRestore();
  }
});

it.each(['glbToBricks', 'objToBricks', 'imageToBricks', 'textToBricks', 'resizeModel'])('uses original mesh views for %s edits', async endpoint => {
  const mesh = await import('../src/services/meshReference');
  const views = ['front', 'rear'].map(imageBase64 => ({ imageBase64, imageMediaType: 'image/jpeg' }));
  const capture = vi.spyOn(mesh, 'meshEditPhotos').mockResolvedValue(views);
  query.value = 'id=castle&exact=1';
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    ...generation('castle', endpoint), mode: 'basic_bricks', glb_url: 'https://example.test/original.glb',
  });
  const edit = vi.spyOn(PipAgentApiService, 'edit').mockResolvedValue({ generation_id: 'edited', message: 'Started' });
  await act(async () => root.render(<LandingPage />));
  type('Add a drawbridge');
  await submit();
  expect(capture).toHaveBeenCalledWith('https://example.test/original.glb', []);
  expect(edit).toHaveBeenCalledWith('castle', 'Add a drawbridge', undefined, { referencePhotos: views }, expect.any(Object));
});
