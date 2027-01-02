import { readFileSync } from 'node:fs';
import { getGuestSession } from '../src/utils/guestSession';
import React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { createRoot } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { act } from 'react-dom/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('posthog-js', () => ({
  default: {
    capture: vi.fn(),
  },
}));

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');

  return {
    ...actual,
    useNavigate: () => processingNavigate,
    useLocation: () => ({ state: null }),
    useSearchParams: () => [new URLSearchParams(), vi.fn()],
  };
});

const processingNavigate = vi.hoisted(() => vi.fn());

const billingSettings = vi.hoisted(() => ({ enabled: false, account: null, loading: false, getFeatureAccess: () => 'allowed', openUpgrade: vi.fn() }));
vi.mock('../src/contexts/BillingContext', () => ({ useBilling: () => billingSettings }));

const authSettings = vi.hoisted(() => ({ user: null as { id: string } | null, isSupabaseConfigured: false, loading: false, session: null as { access_token: string; user: { id: string; email?: string } } | null }));

vi.mock('../src/contexts/AuthContext', () => ({
  useAuth: () => ({
    session: authSettings.session,
    loading: authSettings.loading,
    user: authSettings.user,
    isSupabaseConfigured: authSettings.isSupabaseConfigured,
  }),
}));

vi.mock('../src/components/SEO', () => ({
  SEO: () => null,
}));

vi.mock('../src/components/FallingBricks', () => ({
  default: () => null,
}));

vi.mock('../src/components/LoginModal', () => ({
  default: ({ open, intent, onClose, onBeforeOAuthRedirect }: any) => open ? <div role="dialog" data-intent={intent}>
    <button onClick={onClose}>Dismiss signup</button><button onClick={onBeforeOAuthRedirect}>Save signup draft</button>
  </div> : null,
}));

vi.mock('../src/components/StreamingMeshViewer', () => ({
  default: () => null,
}));

vi.mock('../src/components/SiteFooter', () => ({
  SiteFooter: () => <footer>Site footer</footer>,
}));

vi.mock('../src/components/GlbUploadCard', () => ({
  GlbUploadCard: () => null,
}));

vi.mock('../src/components/ProfileMenu', () => ({
  ProfileMenu: () => null,
}));

import LandingPage, { DEFAULT_GENERATION_METHOD, GenerationModelSelector } from '../src/pages/LandingPage';
import { DEFAULT_LLM_MODEL } from '../src/services/llmToBricksApi';
import { LlmToBricksApiService } from '../src/services/llmToBricksApi';
import { GetUserGenerationsApiService } from '../src/services/getUserGenerationsApi';
import { GetGenerationStatsApiService } from '../src/services/getGenerationStatsApi';
import { GetGenerationApiService } from '../src/services/getGenerationApi';
import { GetCommunityGenerationsApiService } from '../src/services/getCommunityGenerationsApi';
import { PipAgentApiService, DEFAULT_PIP_OPTIONS } from '../src/services/pipAgentApi';
import { LocalProvidersApiService, type LocalProviderStatus } from '../src/services/localProvidersApi';
import { GenerationEmailApi } from '../src/services/generationEmailApi';
import { PetProvider } from '../src/contexts/PetContext';
import { PetCompanion } from '../src/components/PetCompanion';
import { BuildBuddyApi } from '../src/services/buildBuddyApi';
import { PartsInventoryApi } from '../src/services/partsInventoryApi';
import * as suggestions from '../src/services/pipSuggestions';
import { LdrToMpdApiService } from '../src/services/ldrToMpdApi';

beforeEach(() => {
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value(this: HTMLDialogElement) { this.open = true; } });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value(this: HTMLDialogElement) { this.open = false; } });
  billingSettings.enabled = false;
  authSettings.user = null;
  authSettings.session = null; authSettings.loading = false;
  vi.spyOn(BuildBuddyApi, 'classify').mockResolvedValue({ intent: 'generate', confidence: 1 });
  vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus').mockResolvedValue({ api_key_configured: true });
});

afterEach(() => vi.unstubAllEnvs());

const connectedProvider = (id: LocalProviderStatus['id']): LocalProviderStatus => ({
  id, label: id, api_key_configured: false, cli_available: true, cli_connected: true,
  login: { status: 'connected' }, capabilities: ['browser_login'],
});

describe('LandingPage', () => {
  it('gives a fixed local Pip reply before classifying a prompt when the OpenAI key is missing', async () => {
    vi.stubEnv('VITE_API_MODE', 'local');
    const status = vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus').mockResolvedValue({ api_key_configured: false });
    const generate = vi.spyOn(PipAgentApiService, 'generate');
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      const prompt = container.querySelector<HTMLInputElement>('input[aria-label="Describe your model"]')!;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(prompt, 'Build a red boat');
        prompt.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => container.querySelector<HTMLButtonElement>('button[aria-label="Generate"]')!.click());
      expect(status).toHaveBeenCalledWith('openai', undefined, false);
      expect(container.querySelector('[aria-label="Build buddy conversation"]')?.textContent)
        .toContain('I need an OpenAI API key to build. A TypeSafe (Jev) API key is optional');
      expect(BuildBuddyApi.classify).not.toHaveBeenCalled();
      expect(generate).not.toHaveBeenCalled();
      expect(prompt.value).toBe('Build a red boat');
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  });

  it.each([true, false])('sends the local example search preference without an account: %s', async useExamples => {
    vi.stubEnv('VITE_API_MODE', 'local');
    const generate = vi.spyOn(PipAgentApiService, 'generate').mockResolvedValue({ generation_id: 'local-build', message: 'Started' });
    vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus').mockResolvedValue({ api_key_configured: true });
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      await act(async () => container.querySelector<HTMLButtonElement>('form [aria-label="Generation settings"]')!.click());
      const examples = container.querySelector<HTMLInputElement>('#landing-agent-examples')!;
      expect(examples.checked).toBe(true);
      if (!useExamples) act(() => examples.click());
      expect(examples.checked).toBe(useExamples);
      const prompt = container.querySelector<HTMLInputElement>('input[aria-label="Describe your model"]')!;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(prompt, 'A red boat');
        prompt.dispatchEvent(new Event('input', { bubbles: true }));
      });
      let resolveKey!: () => void;
      vi.mocked(LocalProvidersApiService.getApiKeyStatus).mockImplementationOnce(() =>
        new Promise(resolve => { resolveKey = () => resolve({ api_key_configured: true }); }));
      act(() => container.querySelector<HTMLButtonElement>('button[aria-label="Generate"]')!.click());
      expect(container.querySelector('.pip-suggest')).toBeNull();
      await act(async () => resolveKey());
      expect(generate).toHaveBeenCalledWith(expect.objectContaining({ buildingAgent: 'pip-agent', useExamples }), undefined);
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  });

  it('builds with the Pip agent on its default model, examples on, for an account that cannot choose', async () => {
    vi.stubEnv('VITE_API_MODE', 'production');
    const outsider = { id: 'outsider' };
    authSettings.session = { user: outsider, access_token: 'outsider-token' };
    authSettings.user = outsider;
    vi.spyOn(PipAgentApiService, 'buildingAgents').mockResolvedValue({ agents: ['pip-agent'], models: {}, examples: ['pip-agent'] });
    const generate = vi.spyOn(PipAgentApiService, 'generate').mockResolvedValue({ generation_id: 'pip-build', message: 'Started' });
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      expect(container.querySelector('.pip-suggest')).toBeNull();
      act(() => container.querySelector<HTMLButtonElement>('form [aria-label="Generation settings"]')!.click());
      expect(container.querySelector('#landing-building-agent')).toBeNull(); // no agent or model to choose
      expect(container.querySelector('#landing-agent-model')).toBeNull();
      const input = container.querySelector<HTMLInputElement>('input[aria-label="Describe your model"]')!;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A red boat');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => container.querySelector<HTMLButtonElement>('button[aria-label="Generate"]')!.click());
      expect(generate).toHaveBeenCalledWith(expect.objectContaining({
        buildingAgent: 'pip-agent', agentModel: undefined, useExamples: true, prompt: 'A red boat',
      }), 'outsider-token');
    } finally {
      act(() => root.unmount());
      container.remove();
      vi.unstubAllEnvs();
    }
  });

  it.each(['production', 'local'])('selects and submits the Pip model in %s settings', async mode => {
    vi.stubEnv('VITE_API_MODE', mode);
    if (mode === 'production') {
      authSettings.user = { id: 'approved' };
      authSettings.session = { user: authSettings.user, access_token: 'approved-token' };
    } else {
      vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus').mockImplementation(
        async provider => ({ api_key_configured: provider !== 'openai' }));
    }
    const access = vi.spyOn(PipAgentApiService, 'buildingAgents').mockResolvedValue({
      agents: ['pip-agent'],
      models: { 'pip-agent': ['gpt-6.2-sol', 'gpt-6.3-astra', 'claude-opus-5-6', 'gpt-6.2-astra', 'claude-opus-5-5', 'claude-sonnet-5-5', 'claude-fable-5-2', 'claude-opus-5-6-premium'] },
      examples: ['pip-agent'],
    });
    const generate = vi.spyOn(PipAgentApiService, 'generate').mockResolvedValue({ generation_id: 'pip-build', message: 'Started' });
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    const choose = (select: HTMLSelectElement, value: string) => act(() => {
      select.value = value;
      select.dispatchEvent(new Event('change', { bubbles: true }));
    });
    try {
      await act(async () => root.render(<LandingPage />));
      expect(access).toHaveBeenCalledWith(authSettings.session?.access_token, expect.any(AbortSignal));
      act(() => container.querySelector<HTMLButtonElement>('form [aria-label="Generation settings"]')!.click());
      expect(container.querySelector('#landing-building-agent')).toBeNull();
      let models = container.querySelector<HTMLSelectElement>('#landing-agent-model')!;
      expect(models.labels?.[0].textContent).toBe('Pip agent model');
      expect(Array.from(models.options).map(option => option.text)).toEqual(
        ['GPT-6.2 Sol', 'GPT-6.3 Astra', 'Claude Opus 5.6', 'GPT-6.2 Astra', 'Claude Opus 5.5', 'Claude Sonnet 5.5', 'Claude Fable 5.2']);
      expect(models.value).toBe('gpt-6.2-sol');
      const [standard, premium] = container.querySelectorAll<HTMLButtonElement>('[aria-label="Generation quality"] button');
      expect(standard.getAttribute('aria-pressed')).toBe('true');
      expect(container.querySelector('#generation-max-parts')?.getAttribute('max')).toBe('100000');
      choose(models, 'gpt-6.3-astra');
      expect(models.value).toBe('gpt-6.3-astra');
      const version = () => container.querySelector<HTMLSelectElement>('#landing-premium-version');
      expect(version()).toBeNull();
      act(() => premium.click());
      expect(version()?.labels?.[0].textContent).toBe('Pip Premium version');
      expect(version()?.value).toBe('pip-premium');
      choose(version()!, 'pip-one-by-one-subassemblies');
      expect(container.textContent).toContain('checks each section');
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith(
        'landing_pip_premium_version_selected', { premium_version: 'pip-one-by-one-subassemblies' });
      expect(container.textContent).toContain('Opus 5.6 · 100 credits');
      expect(premium.getAttribute('aria-pressed')).toBe('true');
      expect(Array.from(container.querySelectorAll('.generation-mode-cost')).map(el => el.textContent)).toContain('100credits');
      expect(container.textContent).not.toContain('200 credits');
      expect(container.querySelector('#landing-agent-examples')).toBeNull();
      expect(container.querySelector('#landing-agent-model')).toBeNull();
      const larger = () => container.querySelector<HTMLInputElement>('#landing-larger-parts');
      expect(larger()?.checked).toBe(false);
      act(() => larger()!.click());
      expect(larger()?.checked).toBe(true);
      act(() => standard.click());
      expect(larger()).toBeNull();
      expect(version()).toBeNull();
      models = container.querySelector<HTMLSelectElement>('#landing-agent-model')!;
      expect(models.value).toBe('gpt-6.2-sol');
      choose(models, 'claude-opus-5-6');
      // Example builds are on until the account turns them off.
      const examples = container.querySelector<HTMLInputElement>('#landing-agent-examples')!;
      expect(examples.checked).toBe(true);
      expect(examples.labels?.[0].textContent).toContain('Show example builds first');
      act(() => examples.click());
      expect(container.querySelector<HTMLInputElement>('#landing-agent-examples')!.checked).toBe(false);
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_agent_examples_toggled', { building_agent: 'pip-agent', enabled: false });
      act(() => container.querySelector<HTMLInputElement>('#landing-agent-examples')!.click());
      expect(container.querySelector<HTMLInputElement>('#landing-agent-examples')!.checked).toBe(true);
      if (mode === 'production') {
        act(() => premium.click());
        expect(version()?.value).toBe('pip-premium');
        choose(version()!, 'pip-one-by-one-subassemblies');
        expect(larger()?.checked).toBe(false);
        act(() => larger()!.click());
      }
      const input = container.querySelector<HTMLInputElement>('input[aria-label="Describe your model"]')!;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A red boat');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => container.querySelector<HTMLButtonElement>('button[aria-label="Generate"]')!.click());
      expect(generate).toHaveBeenCalledWith(expect.objectContaining({
        buildingAgent: 'pip-agent', agentModel: mode === 'production' ? 'claude-opus-5-6-premium' : 'claude-opus-5-6',
        useExamples: true, prompt: 'A red boat',
      }), authSettings.session?.access_token);
      expect(generate.mock.calls.at(-1)![0].premiumVersion).toBe(mode === 'production' ? 'pip-one-by-one-subassemblies' : undefined);
      expect(generate.mock.calls.at(-1)![0].useLargerParts).toBe(mode === 'production' ? true : undefined);
      const notice = container.querySelector('[aria-label="Generation in progress actions"]')?.textContent;
      if (mode === 'production') expect(notice).toContain('This typically takes 5-20 minutes.');
      else expect(notice).not.toContain('5-20 minutes');
    } finally {
      act(() => root.unmount());
      container.remove();
      access.mockRestore();
      generate.mockRestore();
    }
  });

  it.each([
    { selected: 'pip-premium', offered: true, oldServer: false },
    { selected: 'pip-premium', offered: false, oldServer: false },
    { selected: 'pip-premium', offered: true, oldServer: true },
    { selected: 'pip-premium-claude-v1', offered: true, oldServer: false },
  ])('defaults to the workshop and sends $selected (extra engine $offered, legacy server $oldServer)', async ({ selected, offered, oldServer }) => {
    vi.stubEnv('VITE_API_MODE', 'production');
    authSettings.user = { id: 'approved' };
    authSettings.session = { user: { ...authSettings.user, email: 'jakejohnson3700@gmail.com' }, access_token: 'approved-token' };
    const access = vi.spyOn(PipAgentApiService, 'buildingAgents').mockResolvedValue({
      agents: ['pip-agent'], models: { 'pip-agent': ['gpt-6.2-sol', 'claude-opus-5-6-premium'] }, examples: ['pip-agent'],
      ...(offered && { premiumVersions: ['pip-premium-claude-v1' as const] }),
      ...(oldServer && { legacyPremiumDefault: 'pip-premium-chatgpt' as const }),
    });
    const generate = vi.spyOn(PipAgentApiService, 'generate').mockResolvedValue({ generation_id: 'pip-build', message: 'Started' });
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    const choose = (select: HTMLSelectElement, value: string) => act(() => {
      select.value = value;
      select.dispatchEvent(new Event('change', { bubbles: true }));
    });
    try {
      await act(async () => root.render(<LandingPage />));
      act(() => container.querySelector<HTMLButtonElement>('form [aria-label="Generation settings"]')!.click());
      const [standard, premium] = container.querySelectorAll<HTMLButtonElement>('[aria-label="Generation quality"] button');
      act(() => premium.click());
      const version = () => container.querySelector<HTMLSelectElement>('#landing-premium-version')!;
      const larger = () => container.querySelector<HTMLInputElement>('#landing-larger-parts');
      expect(Array.from(version().options).map(option => [option.value, option.text])).toEqual([
        ['pip-premium', 'Pip Premium'], ['pip-one-by-one-subassemblies', 'One-by-one subassemblies'],
        ...(offered ? [['pip-premium-claude-v1', 'Pip Premium Claude v1']] : []),
      ]);
      expect(version().value).toBe('pip-premium');
      expect(larger()).toBeNull();
      expect(container.textContent).toContain('matches proportions');
      choose(version(), 'pip-one-by-one-subassemblies');
      act(() => larger()!.click());
      choose(version(), 'pip-premium');
      expect(larger()).toBeNull();
      choose(version(), 'pip-one-by-one-subassemblies');
      expect(larger()?.checked).toBe(false);
      act(() => standard.click());
      act(() => premium.click());
      expect(version().value).toBe('pip-premium');
      if (selected !== 'pip-premium') {
        choose(version(), selected);
        expect(version().value).toBe(selected);
        expect(container.textContent).toContain('six angles');
        expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith(
          'landing_pip_premium_version_selected', { premium_version: selected });
      }
      expect(larger()).toBeNull();
      const input = container.querySelector<HTMLInputElement>('input[aria-label="Describe your model"]')!;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A red boat');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => container.querySelector<HTMLButtonElement>('button[aria-label="Generate"]')!.click());
      expect(generate).toHaveBeenCalledWith(expect.objectContaining({ agentModel: 'claude-opus-5-6-premium', prompt: 'A red boat' }),
        'approved-token');
      expect(generate.mock.calls.at(-1)![0].reviewReferences).toBe(selected === 'pip-premium');
      expect(generate.mock.calls.at(-1)![0].premiumVersion).toBe(oldServer ? 'pip-premium-chatgpt' : selected);
      expect(generate.mock.calls.at(-1)![0].useLargerParts).toBeUndefined();
    } finally {
      act(() => root.unmount());
      container.remove();
      access.mockRestore();
      generate.mockRestore();
      vi.unstubAllEnvs();
    }
  });

  it.each([undefined, 'ios', 'android'] as const)('uses compatibility copy only for the native iOS shell (%s)', platform => {
    // The same iPhone Safari UA must keep website copy without the native marker.
    const userAgent = vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(
      'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1',
    );
    if (platform) window.__BRICKBUILDER_NATIVE_APP__ = { platform, version: '0.2.0' };
    else delete window.__BRICKBUILDER_NATIVE_APP__;
    try {
      const container = document.createElement('div');
      container.innerHTML = renderToStaticMarkup(<LandingPage />);
      expect(container.querySelector('h1')?.textContent).toBe(platform === 'ios'
        ? 'The Easiest Way to Make LEGO-compatible Models'
        : 'The Easiest Way to Make LEGO®');
      expect(container.querySelector('.landing-hero-description')?.textContent).toContain(platform === 'ios'
        ? 'ready-to-build LEGO-compatible models'
        : 'ready-to-build LEGO® models');
    } finally {
      delete window.__BRICKBUILDER_NATIVE_APP__;
      userAgent.mockRestore();
    }
  });

  it('keeps build buddy switching in Tools and out of generation settings without submitting', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 0 }) } as Response);
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });

    const generate = vi.spyOn(LlmToBricksApiService, 'generate');
    const container = document.createElement('div'); document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<MemoryRouter><PetProvider><LandingPage /><PetCompanion /></PetProvider></MemoryRouter>));
      expect(container.querySelector('.pet-greeting [aria-label^="Change Build Buddy"]')).toBeNull();
      expect(container.textContent).not.toContain('Try something random');
      const panel = container.querySelector<HTMLDivElement>('#landing-generation-settings')!;
      const tools = container.querySelector<HTMLButtonElement>('header nav button[aria-controls]')!;
      act(() => tools.click());
      act(() => container.querySelector<HTMLButtonElement>('ul[aria-label="Tools"] [aria-label="Generation settings"]')!.click());
      expect(panel.hidden).toBe(false);
      expect(panel.querySelector('[aria-label^="Change Build Buddy"]')).toBeNull();
      act(() => tools.click());
      const switchPet = container.querySelector<HTMLButtonElement>('ul[aria-label="Tools"] [aria-label="Change Build Buddy, currently Pip"]')!;
      expect(switchPet.type).toBe('button');
      expect(switchPet.textContent).toBe('Build Buddy');
      expect(switchPet.querySelector('.lucide-paw-print')).not.toBeNull();
      expect(container.querySelector('ul[aria-label="Tools"] [aria-label="Generation settings"]')?.textContent).toBe('Generation settings');
      expect(switchPet.closest('li')?.previousElementSibling?.getAttribute('role')).toBe('separator');
      act(() => { switchPet.focus(); switchPet.click(); });
      expect(tools.getAttribute('aria-expanded')).toBe('false');
      expect(container.querySelector('dialog[open]')?.open).toBe(true);
      act(() => container.querySelector<HTMLButtonElement>('[aria-label="Choose Clik"]')!.click());
      expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
      expect(container.querySelector('.landing-hero-pet [data-pet="clik"]')).not.toBeNull();
      expect(panel.querySelector('[aria-label^="Change Build Buddy"]')).toBeNull();
      expect(container.querySelector('dialog[open]')).toBeNull();
      act(() => tools.click());
      expect(container.querySelector('ul[aria-label="Tools"] [aria-label="Change Build Buddy, currently Clik"]')).not.toBeNull();
      expect(generate).not.toHaveBeenCalled();
      const capture = (await import('posthog-js')).default.capture;
      expect(capture).toHaveBeenCalledWith('pet_picker_opened', { source: 'landing_tools' });
      expect(capture).toHaveBeenCalledWith('pet_selected', { pet_id: 'clik', previous_pet_id: 'pip', source: 'landing_tools' });
    } finally { act(() => root.unmount()); container.remove(); }
  });

  it.each([
    { saved: undefined, expected: 'pip' },
    { saved: 'unknown', expected: 'pip' },
    { saved: 'nova', expected: 'pip' },
    { saved: 'llm', expected: 'pip' },
    { saved: '3d', expected: 'pip' },
  ])('restores saved mode $saved as $expected after login', async ({ saved, expected }) => {
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });

    sessionStorage.setItem('pendingLandingState', JSON.stringify({ prompt: 'A red castle', generationMethod: saved }));
    const container = document.createElement('div');
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      const mode = container.querySelector('#landing-builder-mode')!;
      expect(mode.querySelector(`button[value="${expected === '3d' ? 'llm' : expected}"]`)?.getAttribute('aria-pressed')).toBe('true');
      expect(container.querySelector('#all-parts-warning')).toBeNull();
      expect(container.querySelector('#landing-render-model')).toBeNull();
      expect((container.querySelector('[aria-label="Describe your model"]') as HTMLInputElement).value).toBe('A red castle');
      expect(sessionStorage.getItem('pendingLandingState')).toBeNull();
    } finally {
      act(() => root.unmount());
      sessionStorage.removeItem('pendingLandingState');
    }
  });

  it('honors the all-parts image handoff when restoring an older basic-bricks draft', async () => {
    window.history.replaceState({}, '', '/image-to-lego?mode=all_parts');
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });

    sessionStorage.setItem('pendingLandingState', JSON.stringify({ generationMethod: 'llm', prompt: 'Castle' }));
    const container = document.createElement('div');
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage imageLandingPath="image-to-lego" />));
      expect(container.querySelector('button[value="pip"]')?.getAttribute('aria-pressed')).toBe('true');
    } finally {
      act(() => root.unmount());
      sessionStorage.removeItem('pendingLandingState');
      window.history.replaceState({}, '', '/');
    }
  });

  it.each(['gpt-6.1-sol', 'gpt-6-astra', 'claude-opus-5-5', 'claude-opus-5', 'gpt-5.5', 'sam3d', 'trellis'])('restores saved model %s to the Opus default and submits it', async savedModel => {
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });

    const generate = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('Test basic request'));
    sessionStorage.setItem('pendingLandingState', JSON.stringify({ prompt: 'Blue car', generationMethod: 'llm', llmModel: savedModel }));
    const container = document.createElement('div');
    document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      const model = container.querySelector('#landing-render-model') as HTMLSelectElement;
      expect(model).toBeNull();
      const create = container.querySelector<HTMLButtonElement>('button[type="submit"][aria-label="Create"], button[type="submit"][aria-label="Generate"]')!;
      await act(async () => create.click());
      expect(generate).toHaveBeenCalledWith(expect.objectContaining({ model: DEFAULT_LLM_MODEL }), undefined);
    } finally { act(() => root.unmount()); sessionStorage.removeItem('pendingLandingState'); container.remove(); }
  });

  it.each(['accepted', 'failed', 'daily limit'])('submits an image with Enter and clears it only when %s', async outcome => {
    vi.spyOn(GenerationEmailApi, 'status').mockResolvedValue({ subscribed: false, email: null });
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });

    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const BrowserURL = URL;
    vi.stubGlobal('URL', class extends BrowserURL {
      static createObjectURL = vi.fn(() => 'blob:uploaded-image');
      static revokeObjectURL = vi.fn();
    });
    const limitMessage = 'You have reached the daily limit of 30 generations. Please wait until October 21, 2026 at 7:00 PM CDT to generate again.';
    let accept!: (response: { generation_id: string; message: string }) => void;
    let reject!: (error: Error) => void;
    const pending = new Promise<{ generation_id: string; message: string }>((resolve, fail) => {
      accept = resolve;
      reject = fail;
    });
    const start = vi.spyOn(PipAgentApiService, 'generate')
      .mockImplementationOnce(() => pending)
      .mockResolvedValue({ generation_id: 'next', message: 'Started' });
    const container = document.createElement('div');
    document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      const prompt = container.querySelector('[aria-label="Describe your model"]') as HTMLInputElement;
      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(prompt, 'Anime girl');
        prompt.dispatchEvent(new Event('input', { bubbles: true }));
        Object.defineProperty(fileInput, 'files', { configurable: true, value: [new File(['image'], 'girl.png', { type: 'image/png' })] });
        fileInput.dispatchEvent(new Event('change', { bubbles: true }));
      });
      expect(container.querySelector('[alt="Uploaded preview"]')).toBeTruthy();
      await act(async () => {
        prompt.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
      });
      await act(async () => {
        await vi.waitFor(() => expect(start).toHaveBeenCalledTimes(1));
      });
      expect(start).toHaveBeenCalledWith(expect.objectContaining({ prompt: 'Anime girl', imageBase64: expect.any(String) }), undefined);
      expect(container.querySelector('[alt="Uploaded preview"]')).toBeTruthy();
      expect(container.querySelector('[aria-label="Describe your model"]')).toBe(prompt);
      expect(prompt.disabled).toBe(true);
      expect(container.textContent).not.toMatch(/You can safely (?:leave|close)/);
      await act(async () => {
        prompt.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
      });
      expect(start).toHaveBeenCalledTimes(1);
      expect(document.querySelector('[role="dialog"]')).toBeNull();
      await act(async () => {
        if (outcome === 'accepted') accept({ generation_id: 'submitted', message: 'Started' });
        else reject(new Error(outcome === 'daily limit' ? limitMessage : 'Submission failed'));
      });
      if (outcome === 'accepted') {
        expect(container.querySelector('[aria-label="Build buddy conversation"]')?.textContent || '').not.toContain('email');
        expect(container.querySelector('[aria-label="Build progress workspace"] [aria-label="Bricks falling onto a table"]')).not.toBeNull();
        expect(container.querySelector('[alt="Uploaded preview"]')).toBeNull();
        expect(container.querySelector('[aria-label="Remove image"]')).toBeNull();
        expect(fileInput.value).toBe('');
        expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:uploaded-image');
        act(() => Array.from(container.querySelectorAll<HTMLButtonElement>('[aria-label="Generation in progress actions"] button')).find(button => button.textContent === 'Start new')!.click());
        expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
        const nextPrompt = container.querySelector('input[aria-label="Describe your model"]') as HTMLInputElement;
        await act(async () => {
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(nextPrompt, 'Anime girl');
          nextPrompt.dispatchEvent(new Event('input', { bubbles: true }));
        });
        await act(async () => nextPrompt.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })));
        expect(start).toHaveBeenLastCalledWith(expect.objectContaining({ prompt: 'Anime girl' }), undefined);
        expect(start.mock.lastCall?.[0].imageBase64).toBeUndefined();
        expect(start.mock.lastCall?.[0].referencePhotos).toBeUndefined();
      } else {
        expect(document.querySelector('[role="dialog"]')).toBeNull();
        expect(container.querySelector('[alt="Uploaded preview"]')).toBeTruthy();
        const dialogue = container.querySelector('[aria-label="Build buddy conversation"]')!;
        expect(dialogue.querySelector('[role="status"]')?.textContent)
          .toBe(outcome === 'daily limit' ? limitMessage : 'Oops! I couldn’t make your build. Please try again.');
        expect(container.textContent?.split(outcome === 'daily limit' ? limitMessage : 'Oops! I couldn’t make your build. Please try again.')).toHaveLength(2);
        expect(container.textContent).not.toContain('Submission failed');
        expect(container.textContent).not.toContain('Generation Failed');
        expect(container.textContent).not.toContain('Try Again');
        expect(URL.revokeObjectURL).not.toHaveBeenCalled();
      }
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_generate_clicked', expect.objectContaining({ has_image: true, has_prompt: true }));
    } finally {
      act(() => root.unmount());
      container.remove();
      vi.unstubAllGlobals();
    }
  });

  it('ignores Enter during text composition or key repeats, and validates an empty Enter submission', async () => {
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });

    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const start = vi.spyOn(LlmToBricksApiService, 'generate');
    const container = document.createElement('div');
    document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      const prompt = container.querySelector('[aria-label="Describe your model"]') as HTMLInputElement;
      for (const options of [{ isComposing: true }, { repeat: true }, { keyCode: 229 }]) {
        await act(async () => {
          prompt.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, ...options }));
        });
      }
      expect(container.querySelector('#generation-input-help')).toBeNull();
      await act(async () => {
        prompt.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
      });
      expect(container.querySelector('#generation-input-help')?.textContent).toContain('Describe what you’d like to build');
      expect(start).not.toHaveBeenCalled();
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  });

  it('guides empty submissions at the input without showing a generation failure or starting AI', async () => {
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });

    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const generateAi = vi.spyOn(LlmToBricksApiService, 'generate');
    const container = document.createElement('div');
    document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      const generate = container.querySelector<HTMLButtonElement>('button[type="submit"][aria-label="Create"], button[type="submit"][aria-label="Generate"]')!;
      await act(async () => generate.click());
      expect(container.querySelector('#generation-input-help')?.textContent).toContain('Describe what you’d like to build');
      expect(container.textContent).not.toContain('Generation Failed');
      expect(container.textContent).not.toContain('Try Again');
      expect(generateAi).not.toHaveBeenCalled();
      const input = container.querySelector('[aria-label="Describe your model"]') as HTMLInputElement;
      expect(document.activeElement).toBe(input);
      expect(input.getAttribute('aria-describedby')).toBe('generation-input-help');
      await act(async () => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A red cube');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      expect(container.querySelector('#generation-input-help')).toBeNull();
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  });

  it.each([undefined, 'image-to-lego', 'photo-to-lego', 'use-ai-to-edit-ldraw'] as const)('omits the lower sections and community request on %s', async path => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 0 }) } as Response);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    const community = vi.spyOn(GetCommunityGenerationsApiService, 'getCommunityGenerations');
    const container = document.createElement('div');
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage imageLandingPath={path} />));
      expect(Boolean(container.textContent?.includes('The Easiest Way to Make LEGO®'))).toBe(path !== 'use-ai-to-edit-ldraw');
      expect(Boolean(container.querySelector('[aria-label="BrickBuilder generation statistics"]'))).toBe(path !== 'use-ai-to-edit-ldraw');
      if (path !== 'use-ai-to-edit-ldraw') {
        expect(container.querySelector('[aria-label="Build dialogue"]')).not.toBeNull();
        expect(container.querySelector('button[type="submit"][aria-label="Create"], button[type="submit"][aria-label="Generate"]')).not.toBeNull();
        const help = container.querySelector('footer.landing-page-help')!;
        const stats = container.querySelector('.landing-page-stats')!;
        expect(stats.compareDocumentPosition(help) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
        const links = [...help.querySelectorAll<HTMLAnchorElement>('a')];
        expect(links.every(link => link.tabIndex === 0)).toBe(true);
        expect(links[0].getAttribute('href')).toBe('mailto:support@brickbuilder.ai');
        expect(links.at(-1)?.getAttribute('href')).toBe('/blog');
        const socialLinks = [...help.querySelectorAll<HTMLAnchorElement>('nav[aria-label="Social links"] a')];
        expect(socialLinks.map(link => link.getAttribute('aria-label'))).toEqual(['GitHub', 'Instagram', 'YouTube', 'TikTok']);
        expect(socialLinks.every(link => link.target === '_blank' && link.rel === 'noopener noreferrer')).toBe(true);
        const dialogue = container.querySelector('[aria-label="Build dialogue"]')!;
        const gesture = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 80 });
        act(() => dialogue.dispatchEvent(gesture));
        expect(gesture.defaultPrevented).toBe(false);
        expect(stats.getAttribute('aria-hidden')).toBe('false');
        expect(help.hasAttribute('aria-hidden')).toBe(false);
        expect(container.querySelector('h1')?.textContent).toBe('The Easiest Way to Make LEGO®');
        expect(container.querySelector('[aria-label="Build dialogue"]')).toBe(dialogue);
      }
      expect(container.querySelector('[aria-label="Community models"]')).toBeNull();
      expect(container.querySelector('#how-it-works')).toBeNull();
      expect(container.textContent).not.toContain('Build It In Real Life');
      expect(container.querySelector('img[src*="brickworld26"]')).toBeNull();
      expect(Boolean(container.querySelector('footer'))).toBe(path !== 'use-ai-to-edit-ldraw');
      expect(community).not.toHaveBeenCalled();
    } finally { act(() => root.unmount()); }
  });

  it('starts LLM jobs in the background and allows another submission while they run', async () => {
    vi.stubEnv('VITE_ENABLE_BASIC_BRICKS', 'true');
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });
    const start = vi.spyOn(LlmToBricksApiService, 'generate')
      .mockResolvedValueOnce({ generation_id: 'one', message: 'Started' })
      .mockResolvedValueOnce({ generation_id: 'two', message: 'Started' });
    const stream = vi.spyOn(LlmToBricksApiService, 'generateStream');
    const poll = vi.spyOn(GetGenerationApiService, 'pollUntilComplete');
    const cancel = vi.spyOn(GetGenerationApiService, 'cancelGeneration').mockResolvedValue();
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      act(() => container.querySelector<HTMLButtonElement>('#landing-builder-mode button[value="llm"]')!.click());
      await act(async () => container.querySelector<HTMLButtonElement>('button[type="submit"][aria-label="Create"], button[type="submit"][aria-label="Generate"]')!.click());
      expect(start).not.toHaveBeenCalled();
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_generate_clicked', expect.objectContaining({ has_prompt: false, has_image: false }));
      const input = container.querySelector('input:not([type="file"])') as HTMLInputElement;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'Red castle');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      const generate = () => container.querySelector<HTMLButtonElement>('button[type="submit"][aria-label="Create"], button[type="submit"][aria-label="Generate"]')!;
      await act(async () => generate().click());
      expect(container.querySelector('[aria-label="Build progress workspace"] [aria-label="Bricks falling onto a table"]')).not.toBeNull();
      expect(container.querySelector('#landing-build-prompt')).toBeNull();
      expect(container.querySelector('[aria-label="Generation in progress actions"]')?.textContent).toContain('This takes around 2-5 minutes typically. You can safely close this window.');
      act(() => Array.from(container.querySelectorAll<HTMLButtonElement>('[aria-label="Generation in progress actions"] button')).find(button => button.textContent === 'Start new')!.click());
      expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
      const nextInput = container.querySelector('input[aria-label="Describe your model"]') as HTMLInputElement;
      expect(nextInput.value).toBe('');
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(nextInput, 'Blue boat');
        nextInput.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => generate().click());
      expect(container.querySelector('[aria-label="Build progress workspace"] [aria-label="Bricks falling onto a table"]')).not.toBeNull();
      expect(container.querySelector('[aria-label="Your generations"]')).toBeNull();
      expect(start).toHaveBeenCalledTimes(2);
      expect((await import('posthog-js')).default.capture).not.toHaveBeenCalledWith('landing_random_build_started', expect.anything());
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('generation_started', expect.objectContaining({ generation_id: 'two', generation_source: 'composer' }));
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_generate_clicked', {
        generation_method: 'llm', model: DEFAULT_LLM_MODEL, has_prompt: true,
        has_image: false, size: 'big', is_authenticated: false, page: '/', input_type: 'text',
      });
      expect(stream).not.toHaveBeenCalled();
      expect(poll).not.toHaveBeenCalled();
      expect(JSON.parse(localStorage.getItem(`pending_generations:v2:guest:${getGuestSession()}`)!).map((row: { id: string }) => row.id)).toEqual(['two', 'one']);
      await act(async () => Array.from(container.querySelectorAll('[aria-label="Generation in progress actions"] button')).find(button => button.textContent === 'Cancel')!.dispatchEvent(new MouseEvent('click', { bubbles: true })));
      expect(cancel).toHaveBeenCalledWith('two');
      expect(container.querySelector('.landing-page--welcome')).not.toBeNull();
      expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
      expect(container.querySelector('[aria-label="Build buddy conversation"]')).toBeNull();
      expect(container.querySelector<HTMLInputElement>('input[aria-label="Describe your model"]')?.value).toBe('');
      expect(container.textContent).not.toContain('Try something random');
      expect(container.querySelector('footer')).not.toBeNull();
      expect(container.querySelector('[aria-label="Build progress workspace"]')).toBeNull();
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  });

  it.each(['image-to-lego', 'photo-to-lego'] as const)('uses the shared upload and generation flow on /%s', async path => {
    vi.stubEnv('VITE_ENABLE_BASIC_BRICKS', 'true');
    vi.spyOn(LocalProvidersApiService, 'getProviderStatus').mockImplementation(async id => connectedProvider(id));
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });

    const pip = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('Test Nova request'));
    const llm = vi.spyOn(LlmToBricksApiService, 'generate').mockRejectedValue(new Error('Test basic request'));
    const BrowserURL = URL;
    vi.stubGlobal('URL', class extends BrowserURL { static createObjectURL = vi.fn(() => 'blob:reference'); static revokeObjectURL = vi.fn(); });
    const container = document.createElement('div'); document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage imageLandingPath={path} />));
      const upload = container.querySelector('[aria-label="Image upload"]')!;
      const prompt = container.querySelector('[aria-label="Describe your model"]') as HTMLInputElement;
      expect(upload.compareDocumentPosition(prompt) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(prompt.placeholder).toBe('Add optional image instructions');
      expect(container.querySelector('#how-it-works')).toBeNull();
      const picker = container.querySelector('input[type=file]') as HTMLInputElement;
      expect(picker.accept).toContain('.heic');
      const file = new File(['reference'], 'castle.png', { type: 'image/png' });
      await act(async () => {
        Object.defineProperty(picker, 'files', { configurable: true, value: [file] });
        picker.dispatchEvent(new Event('change', { bubbles: true }));
      });
      expect(upload.querySelector('img')?.getAttribute('src')).toBe('blob:reference');
      const create = container.querySelector<HTMLButtonElement>('button[type=submit]')!;
      await act(async () => create.click());
      await act(async () => { await vi.waitFor(() => expect(pip).toHaveBeenCalledTimes(1)); });
      expect(pip).toHaveBeenCalledWith(expect.objectContaining({ imageBase64: btoa('reference'), imageMediaType: 'image/png', model: DEFAULT_LLM_MODEL }), undefined);
      expect(container.querySelector('[aria-label="Build buddy conversation"] [role="status"]')?.textContent)
        .toBe('Oops! I couldn’t make your build. Please try again.');
      expect(container.textContent).not.toContain('Test Nova request');
      expect(container.textContent).not.toContain('Generation Failed');
      act(() => container.querySelector<HTMLButtonElement>('button[value="llm"]')!.click());
      await act(async () => { create.click(); await vi.waitFor(() => expect(llm).toHaveBeenCalledTimes(1)); });
      expect(llm).toHaveBeenCalledWith(expect.objectContaining({ imageBase64: btoa('reference'), model: DEFAULT_LLM_MODEL }), undefined);
      act(() => container.querySelector<HTMLButtonElement>('[aria-label="Remove image"]')!.click());
      expect(upload.querySelector('img')).toBeNull();
      const drop = new Event('drop', { bubbles: true, cancelable: true });
      Object.defineProperty(drop, 'dataTransfer', { value: { files: [file] } });
      await act(async () => container.firstElementChild!.dispatchEvent(drop));
      expect(upload.querySelector('img')).toBeTruthy();
    } finally { act(() => root.unmount()); container.remove(); vi.unstubAllGlobals(); }
  });

  it('defaults to All parts, routes through Pip, and keeps the model when switching to Basic bricks', async () => {
    vi.stubEnv('VITE_ENABLE_BASIC_BRICKS', 'true');
    vi.spyOn(LocalProvidersApiService, 'getProviderStatus').mockImplementation(async id => connectedProvider(id));
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });

    const pip = vi.spyOn(PipAgentApiService, 'generate').mockResolvedValue({ generation_id: 'full-set', message: 'Started' });
    const llm = vi.spyOn(LlmToBricksApiService, 'generate');
    const poll = vi.spyOn(GetGenerationApiService, 'pollUntilComplete');
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    const findButton = (text: string) => Array.from(container.querySelectorAll('button')).find(button => button.getAttribute('aria-label') === text || button.textContent?.includes(text))!;
    try {
      await act(async () => root.render(<LandingPage />));
      const mode = container.querySelector('#landing-builder-mode') as HTMLDivElement;
      const model = container.querySelector('#landing-render-model') as HTMLSelectElement;
      const maximum = container.querySelector<HTMLInputElement>('#generation-max-parts')!;
      expect(maximum.value).toBe('');
      expect(maximum.placeholder).toBe('No limit');
      expect(mode.querySelector('button[value="llm"] .credit-balance')?.textContent).toBe('2credits');
      expect(mode.querySelector('button[value="pip"] .credit-balance')?.textContent).toBe('20credits');
      expect(mode.querySelectorAll('.credit-balance svg')).toHaveLength(2);
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(maximum, '50');
        maximum.dispatchEvent(new Event('input', { bubbles: true }));
      });

      expect(mode.querySelector('button[value="pip"]')?.getAttribute('aria-pressed')).toBe('true');
      expect(mode.querySelector('button[value="llm"]')?.getAttribute('aria-pressed')).toBe('false');
      expect(Array.from(mode.querySelectorAll('button')).map(button => button.getAttribute('aria-label'))).toEqual(['Basic bricks', 'All parts']);
      expect(model).toBeNull();
      expect(container.querySelector('#all-parts-warning')).toBeNull();
      expect(mode.hasAttribute('aria-describedby')).toBe(false);
      const input = container.querySelector('input[aria-label="Describe your model"]') as HTMLInputElement;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'Spaceport with launch tower, rover, and research lab');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => findButton('Generate').click());
      expect(pip).toHaveBeenCalledWith(expect.objectContaining({ ...DEFAULT_PIP_OPTIONS, buildingAgent: 'pip-agent', authMode: 'api_key', model: DEFAULT_LLM_MODEL, maxParts: 50, prompt: 'Spaceport with launch tower, rover, and research lab' }), undefined);
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_generate_clicked', expect.objectContaining({ generation_method: 'pip', model: 'gpt-6.2-sol' }));
      expect(llm).not.toHaveBeenCalled();
      expect(poll).not.toHaveBeenCalled();
      expect(container.querySelector('[aria-label="Build progress workspace"] [aria-label="Bricks falling onto a table"]')).not.toBeNull();
      expect(container.querySelector('#landing-build-prompt')).toBeNull();
      expect(JSON.parse(localStorage.getItem(`pending_generations:v2:guest:${getGuestSession()}`)!)[0]).toMatchObject({ id: 'full-set', endpoint: 'pipModelCall' });
      vi.mocked(llm).mockResolvedValue({ generation_id: 'basic-bricks', message: 'Started' });
      act(() => Array.from(container.querySelectorAll<HTMLButtonElement>('[aria-label="Generation in progress actions"] button')).find(button => button.textContent === 'Start new')!.click());
      expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
      const nextMode = container.querySelector('#landing-builder-mode') as HTMLDivElement;
      act(() => nextMode.querySelector<HTMLButtonElement>('button[value="llm"]')!.click());
      expect(model).toBeNull();
      expect(nextMode.querySelector('button[value="llm"]')?.getAttribute('aria-pressed')).toBe('true');
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_generation_method_selected', { generation_method: 'llm' });
      expect(container.querySelector('#all-parts-warning')).toBeNull();
      act(() => {
        const nextInput = container.querySelector('input[aria-label="Describe your model"]') as HTMLInputElement;
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(nextInput, 'Red rover');
        nextInput.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => findButton('Generate').click());
      expect(llm).toHaveBeenCalledWith(expect.objectContaining({ prompt: 'Red rover', model: DEFAULT_LLM_MODEL, maxParts: 50 }), undefined);
      expect(pip).toHaveBeenCalledTimes(1);

    } finally { act(() => root.unmount()); container.remove(); }
  });

  it.each(['llm', 'pip'])('sends the uploaded reference to the %s workflow from the shared bar', async modeValue => {
    vi.stubEnv('VITE_ENABLE_BASIC_BRICKS', 'true');
    vi.spyOn(GenerationEmailApi, 'status').mockResolvedValue({ subscribed: false, email: null });
    vi.spyOn(LocalProvidersApiService, 'getProviderStatus').mockImplementation(async id => connectedProvider(id));
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });

    const llm = vi.spyOn(LlmToBricksApiService, 'generate').mockResolvedValue({ generation_id: 'image-basic', message: 'Started' });
    const pip = vi.spyOn(PipAgentApiService, 'generate').mockResolvedValue({ generation_id: 'image-pip', message: 'Started' });
    const createUrl = vi.fn(() => 'blob:reference-image');
    Object.defineProperty(URL, 'createObjectURL', { value: createUrl, configurable: true });
    Object.defineProperty(URL, 'revokeObjectURL', { value: vi.fn(), configurable: true });
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<MemoryRouter><LandingPage /></MemoryRouter>));
      const fileInput = container.querySelector('input[type="file"]') as HTMLInputElement;
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_image_upload_control_shown', { page: '/', upload_position: 'landing_upload_card' });
      const choose = vi.spyOn(fileInput, 'click');
      act(() => container.querySelector<HTMLButtonElement>('[aria-label="Upload image"]')!.click());
      expect(choose).toHaveBeenCalledOnce();
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_image_picker_opened', { page: '/', upload_position: 'landing_upload_card' });
      expect(llm).not.toHaveBeenCalled();
      expect(pip).not.toHaveBeenCalled();
      act(() => container.querySelector<HTMLButtonElement>('[aria-label="Tools"]')!.click());
      act(() => container.querySelector<HTMLButtonElement>('ul[aria-label="Tools"] [aria-label="Generation settings"]')!.click());
      expect(container.querySelector<HTMLDivElement>('#landing-generation-settings')!.hidden).toBe(false);
      await act(async () => {
        const mode = container.querySelector('#landing-builder-mode') as HTMLDivElement;
        mode.querySelector<HTMLButtonElement>(`button[value="${modeValue}"]`)!.click();
        Object.defineProperty(fileInput, 'files', { value: [new File(['reference'], 'reference.png', { type: 'image/png' })], configurable: true });
        fileInput.dispatchEvent(new Event('change', { bubbles: true }));
      });
      expect(container.querySelector('img[alt="Uploaded preview"]')).not.toBeNull();
      expect(container.querySelector<HTMLDivElement>('#landing-generation-settings')!.hidden).toBe(true);
      await act(async () => {
        container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
        await new Promise(resolve => setTimeout(resolve, 20));
      });
      const selected = modeValue === 'pip' ? pip : llm;
      const other = modeValue === 'pip' ? llm : pip;
      await act(async () => { await vi.waitFor(() => expect(selected).toHaveBeenCalled()); });
      expect(selected).toHaveBeenCalledWith(expect.objectContaining({
        model: DEFAULT_LLM_MODEL, prompt: undefined, imageBase64: btoa('reference'), imageMediaType: 'image/png',
      }), undefined);
      if (modeValue === 'pip') expect(pip).toHaveBeenCalledWith(expect.objectContaining({buildingAgent:'pip-agent',authMode:'api_key'}),undefined);
      expect(other).not.toHaveBeenCalled();
      expect(container.querySelector('[aria-label="Build buddy conversation"]')?.textContent || '').not.toContain('email');
      expect(container.querySelector('[aria-label="Build progress workspace"] [aria-label="Bricks falling onto a table"]')).not.toBeNull();
    } finally { act(() => root.unmount()); container.remove(); }
  });

  it('keeps the welcome spacing, shows stats, and fades the headline first', () => {
    const css = readFileSync('src/pages/LandingPage.css', 'utf8');
    expect(css).toMatch(/\.landing-page--browse \.landing-page-stats\s*\{\s*position: static;/);
    expect(css).not.toContain('@media (max-height: 950px)');
    expect(css).toContain('min-height: 124px; padding: 24px 48px 16px');
    const container = document.createElement('div');
    container.innerHTML = renderToStaticMarkup(<LandingPage />);
    expect(container.querySelector('h1')?.className).toContain('landing-delay-2');
    expect(container.querySelector('.landing-hero-description')?.className).toContain('landing-delay-5');
    expect(container.querySelector('.landing-page-stats')?.getAttribute('aria-hidden')).toBe('false');
    expect(container.querySelector('footer.landing-page-help')?.hasAttribute('aria-hidden')).toBe(false);
  });

  it('lets the model panel scroll inside the clipped mobile layout and keeps the details toggle visible', () => {
    const css = readFileSync('src/pages/LandingPage.css', 'utf8');
    const mobile = css.slice(css.indexOf('.landing-page:has(.landing-model-layout) .landing-page-intro'));
    expect(mobile).toMatch(/\.landing-model-panel:has\(> \.landing-build-details\)\s*\{[^}]*overflow-y: auto;/);
    expect(mobile).toMatch(/\.landing-build-details > summary\s*\{[^}]*position: sticky;\s*top: 0;/);
  });

  it('centers the welcome and thinking pets against their bubbles', () => {
    const css = readFileSync('src/pages/LandingPage.css', 'utf8');
    expect(css).toMatch(/\.pet-greeting,\s*\.landing-page \.pet-dialogue \.pet-chat-message:has\(\.pet-typing-indicator\)\s*\{ align-items: center;/);
    expect(css).toMatch(/\.pet-greeting > \.pet-avatar,\s*\.landing-page \.pet-dialogue \.pet-chat-message:has\(\.pet-typing-indicator\) > \.pet-avatar\s*\{ top: 50%; bottom: auto; translate: 0 -50%;/);
  });

  it('keeps the welcome bubble styling shared with other pet conversations and uses a gradient headline', () => {
    const css = readFileSync('src/pages/LandingPage.css', 'utf8');
    expect(css).toMatch(/\.landing-hero-title > span\s*\{[^}]*background: linear-gradient/);
    expect(css).toMatch(/\.landing-hero-title > span\s*\{[^}]*background-clip: text/);
    expect(css).not.toMatch(/\.landing-page[^{}]*--welcome[^{}]*\.pet-speech\s*\{/);
    const container = document.createElement('div');
    container.innerHTML = renderToStaticMarkup(<LandingPage />);
    expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
    expect(container.querySelector('.pet-dialogue')).toBeNull();
  });

  it.each([false, true])('centers the headline between equal gutters while reserving the enlarged pet bounds (native iOS: %s)', nativeIos => {
    if (nativeIos) window.__BRICKBUILDER_NATIVE_APP__ = { platform: 'ios', version: '0.2.0' };
    const style = document.createElement('style');
    style.textContent = readFileSync('src/components/PetCompanion.css', 'utf8') + readFileSync('src/pages/LandingPage.css', 'utf8');
    const container = document.createElement('div');
    container.innerHTML = renderToStaticMarkup(<LandingPage />);
    document.head.append(style);
    document.body.append(container);
    try {
      const heading = getComputedStyle(container.querySelector('.landing-hero-heading')!);
      const title = getComputedStyle(container.querySelector('.landing-hero-title')!);
      const pet = getComputedStyle(container.querySelector('.landing-hero-pet')!);
      const image = getComputedStyle(container.querySelector('.landing-hero-pet img')!);
      expect(heading.display).toBe('grid');
      expect(heading.gridTemplateColumns).toBe('var(--hero-pet-space) minmax(0, 1fr) var(--hero-pet-space)');
      expect(heading.getPropertyValue('--hero-pet-space')).toBe('calc(var(--hero-pet-size) * 1.6 + 12px)');
      expect(title.gridColumn).toBe('2');
      expect(title.width).toBe('100%');
      expect(heading.width).toBe('100%');
      expect(pet.position).toBe('relative');
      expect(pet.width).toBe('var(--hero-pet-size)');
      expect(pet.height).toBe(pet.width);
      // The margin must account for the media extending beyond both sides.
      const scale = Number(image.scale);
      const marginFactor = Number(pet.margin.match(/\*\s*([\d.]+)/)?.[1]);
      expect(marginFactor * 2 + 1).toBeGreaterThanOrEqual(scale);
      container.querySelector('.landing-hero-pet .pet-avatar')!.classList.add('pet-avatar--listening-motion');
      expect(getComputedStyle(container.querySelector('.landing-hero-pet img')!).transformOrigin).toBe('center');
    } finally {
      delete window.__BRICKBUILDER_NATIVE_APP__;
      style.remove();
      container.remove();
    }
  });

  it('tracks opening community models from the generation stats', async () => {
    const container = document.createElement('div');
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      const link = container.querySelector<HTMLAnchorElement>('.landing-community-link')!;
      link.addEventListener('click', event => event.preventDefault());
      act(() => link.click());
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith(
        'landing_view_community_clicked', { surface: 'generation_stats' });
    } finally {
      act(() => root.unmount());
      container.remove();
    }
  });

  it('shows the upload-first hero, quiet welcome, and statistics', () => {
    const markup = renderToStaticMarkup(<LandingPage />);

    expect(markup).toContain('The Easiest Way to ');
    expect(markup).toContain('Design from existing parts');
    expect(markup).not.toContain('Design from existing set');
    expect(markup).not.toContain('credit-nudge');
    expect(markup).toContain('landing-header-brand');
    expect(markup).toContain('BRICK</span><span class="text-slate-900">BUILDER</span> <span class="text-[#ff4b4b]">AI</span>');
    expect(markup).not.toContain('Try something random');
    expect(markup).toContain('BrickBuilder is an AI LEGO® generator that turns text or images into ready-to-build LEGO® models in minutes');
    expect(markup).toContain('Upload an image');
    expect(markup).toContain('Describe your idea');
    expect(markup).not.toContain('Show builds');
    expect(markup).not.toContain('Show me community models');
    const container = document.createElement('div');
    container.innerHTML = markup;
    expect(container.querySelector('header nav a[href="/community"][aria-label="Community Models"]')).toBeNull();
    const github = container.querySelector('header nav [aria-label="View BrickBuilder on GitHub"]');
    expect(github?.previousElementSibling?.querySelector('[aria-label="Tools"]')).not.toBeNull();
    expect(container.querySelector('.landing-hero-pet .pet-avatar')).not.toBeNull();
    const form = container.querySelector('form[aria-label="Create a brick model"]')!;
    const stats = container.querySelector('[aria-label="BrickBuilder generation statistics"]')!;
    expect(stats).not.toBeNull();
    const trademark = container.querySelector('.landing-trademark')!;
    expect(trademark.textContent).toContain('LEGO® is a trademark of the LEGO Group');
    expect(trademark.parentElement?.lastElementChild).toBe(trademark);
    expect(stats.querySelector('a[href="/community"]')?.textContent).toBe('View community models');
    expect(stats.previousElementSibling?.tagName).toBe('MAIN');
    expect(stats.querySelector('.tabular-nums')?.className).toContain('text-[14px]');
    expect(stats.querySelector('.tabular-nums')?.className).toContain('sm:text-[16.8px]');
    expect(container.querySelector('h1')?.textContent).toBe('The Easiest Way to Make LEGO®');
    expect(form.closest('[aria-label="Build dialogue"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="Build buddy conversation"]')).toBeNull();
    expect(container.textContent).not.toContain('brick building buddy');
  });

  it('keeps settings collapsed and upload available in the browser and native shell', () => {
    expect(DEFAULT_GENERATION_METHOD).toBe('pip');
    expect(DEFAULT_LLM_MODEL).toBe('claude-opus-5-5');
    const verify = () => {
      const container = document.createElement('div');
      container.innerHTML = renderToStaticMarkup(<LandingPage />);
      const form = container.querySelector('form[aria-label="Create a brick model"]')!;
      const input = form.querySelector('input[aria-label="Describe your model"]')!;
      const create = form.querySelector('button[type="submit"]')!;
      expect(create.textContent?.trim()).toBe('Generate');
      expect(create.getAttribute('aria-label')).toBe('Generate');
      expect(create.classList.contains('landing-generate-button')).toBe(true);
      expect(input.compareDocumentPosition(create) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      const model = form.querySelector('#landing-render-model') as HTMLSelectElement;
      const mode = form.querySelector('#landing-builder-mode') as HTMLDivElement;
      const upload = form.querySelector('[aria-label="Upload image"]')!;
      expect(model).toBeNull();
      expect(mode.querySelector('button[value="pip"]')?.getAttribute('aria-pressed')).toBe('true');
      expect(mode.querySelector('select')).toBeNull();
      expect(upload.closest('#landing-generation-settings')).toBeNull();
      expect(upload.parentElement).toBe(input.parentElement);
      expect(upload.compareDocumentPosition(input) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(upload.textContent?.trim()).toBe('Upload an image');
      expect(input.getAttribute('placeholder')).toBe('Describe your idea');
      expect(upload.getAttribute('type')).toBe('button');
      expect(form.querySelector('[aria-label="Generation settings"]')).not.toBeNull();
      expect(container.querySelector<HTMLDivElement>('#landing-generation-settings')?.hidden).toBe(true);
      expect(container.querySelector('[aria-label="Upload glb"]')).toBeNull();
      expect(container.querySelector('[aria-label="Builder mode"]')).toBeNull();
      expect(model).toBeNull();
    };
    verify();
    window.__BRICKBUILDER_NATIVE_APP__ = Object.freeze({ platform: 'ios', version: '0.1.0' });
    try { verify(); } finally { delete window.__BRICKBUILDER_NATIVE_APP__; }
  });

  it('opens settings without submitting, preserves selections when closed, and dismisses with Escape', async () => {
    vi.stubEnv('VITE_ENABLE_BASIC_BRICKS', 'true');
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 0 }) } as Response);
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });

    const generate = vi.spyOn(LlmToBricksApiService, 'generate').mockResolvedValue({ generation_id: 'settings-build', message: 'Started' });
    const container = document.createElement('div'); document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<MemoryRouter><LandingPage /></MemoryRouter>));
      const tools = container.querySelector<HTMLButtonElement>('[aria-label="Tools"]')!;
      const panel = container.querySelector<HTMLDivElement>('#landing-generation-settings')!;
      const openSettings = () => {
        act(() => tools.click());
        act(() => container.querySelector<HTMLButtonElement>('ul[aria-label="Tools"] [aria-label="Generation settings"]')!.click());
      };
      expect(panel.hidden).toBe(true);
      const gear = container.querySelector<HTMLButtonElement>('form [aria-label="Generation settings"]')!;
      expect(gear).not.toBeNull();
      act(() => gear.click());
      expect(panel.hidden).toBe(false);
      expect(gear.getAttribute('aria-expanded')).toBe('true');
      act(() => panel.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
      expect(panel.hidden).toBe(true);
      expect(document.activeElement).toBe(gear);
      expect(generate).not.toHaveBeenCalled();
      expect(container.querySelector('[aria-label="Upload image"]')?.closest('[hidden]')).toBeNull();
      openSettings();
      expect(panel.hidden).toBe(false);
      expect(panel.querySelector('[aria-label="AI billing settings"]')).toBeNull();
      act(() => panel.querySelector<HTMLButtonElement>('button[value="llm"]')!.click());
      const billing = panel.querySelector('[aria-label="Local Pip API keys"]')!;
      expect(panel.querySelector('[aria-label="Mode"]')!.compareDocumentPosition(billing) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      expect(container.querySelector('[aria-label="Local provider connections"]')).toBeNull();
      expect(panel.querySelector('#landing-render-model')).toBeNull();
      act(() => panel.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })));
      expect(panel.hidden).toBe(true);
      expect(document.activeElement).toBe(tools);
      expect(generate).not.toHaveBeenCalled();
      openSettings();
      expect(panel.querySelector('#landing-render-model')).toBeNull();
      expect(panel.querySelector('button[value="llm"]')?.getAttribute('aria-pressed')).toBe('true');
      act(() => panel.querySelector<HTMLButtonElement>('[aria-label="Dismiss generation settings"]')!.click());
      const input = container.querySelector<HTMLInputElement>('[aria-label="Describe your model"]')!;
      act(() => { Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A red castle'); input.dispatchEvent(new Event('input', { bubbles: true })); });
      await act(async () => input.form!.querySelector<HTMLButtonElement>('button[type="submit"]')!.click());
      expect(generate).toHaveBeenCalledWith(expect.objectContaining({ model: DEFAULT_LLM_MODEL, prompt: 'A red castle' }), undefined);
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_generation_settings_toggled', { expanded: false });
    } finally { act(() => root.unmount()); container.remove(); }
  });

  it('opens mobile settings from the Tools settings section, restores focus on dismissal, and closes when typing', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 0 }) } as Response);
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
    const generate = vi.spyOn(LlmToBricksApiService, 'generate');
    const container = document.createElement('div'); document.body.append(container);
    const root = createRoot(container);
    try {
      await act(async () => root.render(<MemoryRouter><LandingPage /></MemoryRouter>));
      expect(container.querySelector('form [aria-label="Generation settings"]')).not.toBeNull();
      const tools = container.querySelector<HTMLButtonElement>('[aria-label="Tools"]')!;
      const panel = container.querySelector<HTMLDivElement>('#landing-generation-settings')!;
      const openSettings = () => {
        act(() => tools.click());
        const option = container.querySelector<HTMLButtonElement>('ul[aria-label="Tools"] [aria-label="Generation settings"]')!;
        expect(option.textContent).toBe('Generation settings');
        expect(option.closest('li')?.classList.contains('sm:hidden')).toBe(false);
        expect(option.getAttribute('aria-controls')).toContain('landing-generation-settings');
        act(() => option.click());
        expect(panel.hidden).toBe(false);
        expect(container.querySelector('ul[aria-label="Tools"]')).toBeNull();
      };
      openSettings();
      const close = panel.querySelector<HTMLButtonElement>('[aria-label="Dismiss generation settings"]')!;
      expect(document.activeElement).toBe(close);
      expect(panel.querySelector('button[value="llm"]')).toBeNull();
      expect(panel.querySelector('#landing-render-model')).toBeNull();
      act(() => close.click());
      expect(panel.hidden).toBe(true);
      expect(document.activeElement).toBe(tools);
      openSettings();
      expect(panel.querySelector('#landing-render-model')).toBeNull();
      const input = container.querySelector<HTMLInputElement>('#landing-build-prompt')!;
      act(() => {
        input.focus();
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A blue castle');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      expect(panel.hidden).toBe(true);
      expect(input.value).toBe('A blue castle');
      expect(document.activeElement).toBe(input);
      expect(container.querySelector('[aria-label="Local provider connections"]')).toBeNull();
      openSettings();
      act(() => close.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })));
      expect(panel.hidden).toBe(true);
      expect(document.activeElement).toBe(tools);
      expect(generate).not.toHaveBeenCalled();
      expect((await import('posthog-js')).default.capture).toHaveBeenCalledWith('landing_header_tools_item_clicked', expect.objectContaining({ tool: 'Generation settings' }));
    } finally { act(() => root.unmount()); container.remove(); }
  });

  it('model selection ignores unavailable models and disabled controls', async () => {
    const onChange = vi.fn();
    const container = document.createElement('div');
    const root = createRoot(container);
    const capture = (await import('posthog-js')).default.capture;
    try {
      act(() => root.render(<GenerationModelSelector mode="pip" onChange={onChange} />));
      const select = container.querySelector('select')!;
      act(() => {
        select.value = 'gpt-5.6-sol';
        select.dispatchEvent(new Event('change', { bubbles: true }));
      });
      expect(onChange).not.toHaveBeenCalled();
      expect(capture).not.toHaveBeenCalledWith('landing_render_model_selected', expect.anything());
      expect(capture).not.toHaveBeenCalledWith('landing_generation_method_selected', expect.anything());
      onChange.mockClear();
      act(() => root.render(<GenerationModelSelector mode="pip" disabled onChange={onChange} />));
      act(() => {
        select.value = 'gpt-5.5';
        select.dispatchEvent(new Event('change', { bubbles: true }));
      });
      expect(select.disabled).toBe(true);
      expect(onChange).not.toHaveBeenCalled();
    } finally { act(() => root.unmount()); }
  });
});

it('shows local generation totals without simulated increases', async () => {
  vi.stubEnv('VITE_API_MODE', 'local');
  vi.useFakeTimers();
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 10 }) }));
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 340 });

  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter><LandingPage /></MemoryRouter>));
    const totals = () => [...container.querySelectorAll('.landing-stat > span:first-child')].map(node => node.textContent);
    expect(totals()).toEqual(['12', '340']);
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(totals()).toEqual(['12', '340']);
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.useRealTimers();
  }
});

it('orders the hosted header Community Models, Tools, then GitHub', async () => {
  vi.stubEnv('VITE_API_MODE', 'railway');
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 10 }) }));
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });

  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter><LandingPage /></MemoryRouter>));
    const nav = container.querySelector('header nav')!;
    const trigger = nav.querySelector<HTMLButtonElement>('button[aria-label="Tools"]')!;
    expect(trigger.textContent).toBe('Tools');
    expect(nav.querySelector('a[href="/community"][aria-label="Community Models"]')).not.toBeNull();
    expect(container.querySelector('header [aria-label="Dashboard"]')).toBeNull();
    expect(trigger.getAttribute('aria-label')).toBe('Tools');
    expect(trigger.querySelector('span')?.className).toBe('hidden sm:inline');
    expect(trigger.querySelector('.lucide-wrench')).not.toBeNull();
    expect(container.querySelector('header a[href*="apps.apple.com"]')).toBeNull();
    act(() => trigger.click());
    expect(trigger.getAttribute('aria-expanded')).toBe('true');
    const links = Array.from(nav.querySelectorAll('a[href^="/"]'));
    expect(links.map(link => link.getAttribute('href'))).toEqual([
      '/community', '/image-to-lego', '/glb-to-lego', '/lego-instruction-generator', '/obj-to-lego', '/glb-to-voxel', '/obj-to-voxel', '/voxel-to-lego', '/voxel', '/community',
    ]);
    const capture = (await import('posthog-js')).default.capture;
    expect(capture).toHaveBeenCalledWith('landing_header_tools_opened', expect.objectContaining({ navigation_layout: 'tools_dropdown' }));
    const github = nav.querySelector<HTMLAnchorElement>('ul a[href="https://github.com/for-real-labs/brickbuilder-ai"]')!;
    expect(github.textContent).toBe('GitHub');
    expect(github.getAttribute('target')).toBe('_blank');
    const githubBadge = nav.querySelector('[aria-label="View BrickBuilder on GitHub"]');
    const toolsWrapper = githubBadge?.previousElementSibling;
    expect(toolsWrapper?.contains(trigger)).toBe(true);
    expect(toolsWrapper?.previousElementSibling?.getAttribute('href')).toBe('/community');
    expect(githubBadge?.getAttribute('href')).toBe('https://github.com/for-real-labs/brickbuilder-ai');
    expect(githubBadge?.querySelector('.lucide-github')).not.toBeNull();
    expect(githubBadge?.querySelector('[aria-label="10 stars"]')?.textContent).toBe('10');
    expect(fetch).toHaveBeenCalledWith('https://api.github.com/repos/for-real-labs/brickbuilder-ai', expect.anything());
    act(() => github.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })));
    expect(capture).toHaveBeenCalledWith('landing_header_github_clicked', {
      page: '/', navigation_layout: 'tools_dropdown', destination: github.href, tool: 'GitHub',
    });
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    act(() => trigger.click());
    act(() => nav.querySelector('a[href="/image-to-lego"]')!.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })));
    expect(capture).toHaveBeenCalledWith('landing_header_image_to_lego_clicked', expect.objectContaining({ destination: '/image-to-lego', navigation_layout: 'tools_dropdown' }));
    expect(capture).toHaveBeenCalledWith('landing_header_tools_item_clicked', expect.objectContaining({ tool: 'Image to LEGO' }));
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    act(() => trigger.click());
    act(() => nav.querySelector('a[href="/image-to-lego"]')!.focus());
    act(() => nav.querySelector('a[href="/image-to-lego"]')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })));
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(trigger);
    act(() => trigger.click());
    act(() => (nav.querySelector('a[href="/obj-to-lego"]') as HTMLAnchorElement).click());
    expect(capture).toHaveBeenCalledWith('landing_header_obj_to_lego_clicked', expect.objectContaining({ destination: '/obj-to-lego', navigation_layout: 'tools_dropdown' }));
    act(() => trigger.click());
    act(() => document.body.dispatchEvent(new Event('pointerdown', { bubbles: true })));
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
  } finally { act(() => root.unmount()); container.remove(); vi.unstubAllGlobals(); }
});

it('labels the top-right auth action Sign up', async () => {
  authSettings.isSupabaseConfigured = true;
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 10 }) }));
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 12, brick_count: 400 });

  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage />));
    const buttons = Array.from(container.querySelectorAll('header button'));
    expect(buttons.some(button => button.textContent?.trim() === 'Sign up')).toBe(true);
    expect(buttons.some(button => button.textContent?.trim() === 'Login')).toBe(false);
    expect(container.querySelector('header [aria-label^="Notifications"]')).toBeNull();
  } finally { act(() => root.unmount()); authSettings.isSupabaseConfigured = false; vi.unstubAllGlobals(); }
});

it('positions the render-model chevron inside the select without intercepting input', () => {
  const markup = renderToStaticMarkup(<GenerationModelSelector model={DEFAULT_LLM_MODEL} onChange={() => {}} />);
  const container = document.createElement('div');
  container.innerHTML = markup;
  const select = container.querySelector('select')!;
  const chevron = select.parentElement!.querySelector('svg')!;
  expect(select.classList.contains('appearance-none')).toBe(true);
  expect(select.classList.contains('pr-10')).toBe(true);
  expect(select.parentElement!.classList.contains('relative')).toBe(true);
  expect(chevron.getAttribute('aria-hidden')).toBe('true');
  expect(chevron.classList.contains('pointer-events-none')).toBe(true);
  expect(chevron.classList.contains('top-1/2')).toBe(true);
  expect(chevron.classList.contains('right-3')).toBe(true);
});

it.each(['claude-haiku-5-5', 'gpt-6-astra'])('selects %s for either generation mode and records the provider', async model => {
  const onChange = vi.fn();
  const container = document.createElement('div');
  const root = createRoot(container);
  const capture = (await import('posthog-js')).default.capture;
  try {
    act(() => root.render(<GenerationModelSelector model="claude-opus-5-5" mode="pip" onChange={onChange} />));
    const select = container.querySelector('select')!;
    act(() => { select.value = model; select.dispatchEvent(new Event('change', { bubbles: true })); });
    expect(onChange).toHaveBeenCalledWith(model);
    expect(capture).toHaveBeenCalledWith('landing_render_model_selected', {
      generation_method: 'pip', model, provider: model.startsWith('claude-') ? 'anthropic' : 'openai',
    });
  } finally { act(() => root.unmount()); }
});


it('locks new free-trial builds to All parts', async () => {
  billingSettings.enabled = true;
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage />));
    expect(container.querySelector('button[value="pip"]')?.getAttribute('aria-pressed')).toBe('true');
    expect(container.querySelector('.billing-generation-quote')).toBeNull();
    expect([...container.querySelectorAll('header button')].some(button => button.textContent === 'Plans')).toBe(false);
    expect(container.querySelector('button[value="llm"]')).toBeNull();
    expect(container.textContent).not.toContain('Basic bricks');
  } finally { act(() => root.unmount()); }
});


it('places loading credits immediately before Tools, without a GitHub button or plans banner', () => {
  authSettings.user = { id: 'builder' };
  billingSettings.enabled = true;
  const container = document.createElement('div');
  container.innerHTML = renderToStaticMarkup(<LandingPage />);
  expect(container.querySelector('.landing-header-brand .credit-balance')).toBeNull();
  expect(container.querySelector('nav .credit-balance')).not.toBeNull();
  expect(container.querySelector('nav .credit-balance')?.previousElementSibling?.getAttribute('href')).toBe('/pip-lab');
  expect(container.querySelector('nav .credit-balance')?.nextElementSibling?.querySelector('[aria-label="Tools"]')).not.toBeNull();
  expect(container.querySelector('.credit-count')?.textContent).toBe('…');
  expect(container.querySelector('.credit-nudge')).toBeNull();
});


it('positions the stats independently of document flow with room below their center', () => {
  const style = document.createElement('style');
  style.textContent = readFileSync('src/pages/LandingPage.css', 'utf8');
  document.head.append(style);
  const stats = document.createElement('div');
  stats.className = 'landing-page-stats';
  document.body.append(stats);
  try {
    const computed = getComputedStyle(stats);
    expect(computed.position).toBe('absolute');
    expect(computed.display).toBe('grid');
    expect(computed.textAlign).toBe('center');
    expect(computed.gridTemplateColumns).toBe('minmax(0, 140px) 1px minmax(0, 140px)');
    expect(computed.translate).toBe('0 50%');
    expect(computed.paddingBottom).toBe('12px');
    stats.classList.add('landing-page-stats--hidden');
    expect(getComputedStyle(stats).display).toBe('none');
  } finally { stats.remove(); style.remove(); }
});


it('returns from a parts upload to the existing composer and submits its exact inventory to Pip', async () => {
  vi.spyOn(LocalProvidersApiService, 'getProviderStatus').mockImplementation(async id => connectedProvider(id));
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
  const inventory = { name: 'owned.csv', source: 'upload' as const, parts: [{ part_id: '3001', color_id: 4, quantity: 2 }] };
  vi.spyOn(PartsInventoryApi, 'basicCompatibility').mockResolvedValue({ inventory, available_count: 2, unavailable_count: 0, unavailable: [] });
  vi.spyOn(PartsInventoryApi, 'upload').mockResolvedValue({ inventory, unavailable: [] });
  const pip = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('Stop after submission'));
  const container = document.createElement('div'); document.body.append(container); const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage />));
    act(() => container.querySelectorAll<HTMLButtonElement>('.existing-parts-tabs button')[1].click());
    expect(container.textContent).toContain('Design LEGO from your existing sets');
    expect(container.textContent).toContain('Your parts lists');
    expect(container.querySelector('[aria-label="Search LEGO sets"]')).not.toBeNull();
    const picker = container.querySelector<HTMLInputElement>('input[aria-label="Upload parts list"]')!;
    Object.defineProperty(picker, 'files', { value: [new File(['parts'], 'owned.csv')] });
    await act(async () => picker.dispatchEvent(new Event('change', { bubbles: true })));
    expect(container.querySelector('h1')?.textContent).toContain('Build with owned.csv');
    expect(container.textContent).not.toMatch(/Your parts lists|Use a saved parts list/);
    expect(container.querySelector('button[value="llm"]')).toBeNull();
    expect(PartsInventoryApi.basicCompatibility).not.toHaveBeenCalled();
    const click = (selector: string) => act(() => container.querySelector<HTMLButtonElement>(selector)!.click());
    click('[aria-label="More copies of owned.csv"]');
    expect(container.textContent).toContain('4 pieces');
    click('.existing-parts-summary > button');
    const another = container.querySelector<HTMLInputElement>('input[aria-label="Upload parts list"]')!;
    Object.defineProperty(another, 'files', { value: [new File(['parts'], 'more.csv')] });
    await act(async () => another.dispatchEvent(new Event('change', { bubbles: true })));
    expect(container.textContent).toContain('6 pieces');
    click('[aria-label="Remove owned.csv"]');
    expect(container.textContent).toContain('2 pieces');
    const prompt = container.querySelector<HTMLInputElement>('[aria-label="Describe your model"]')!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(prompt, 'A tiny car');
      prompt.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => { container.querySelector<HTMLButtonElement>('button[type=submit]')!.click(); await vi.waitFor(() => expect(pip).toHaveBeenCalled()); });
    expect(pip).toHaveBeenCalledWith(expect.objectContaining({ prompt: 'A tiny car', partsInventory: inventory, buildingAgent: 'pip-agent' }), undefined);
  } finally { act(() => root.unmount()); container.remove(); }
});

it('preserves a saved Basic inventory and opens its draft in All parts', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  const inventory = { name: 'My set', source: 'set', parts: [{ part_id: '3001', color_id: 4, quantity: 2 }] };
  sessionStorage.setItem('pendingLandingState', JSON.stringify({ prompt: 'Car', generationMethod: 'llm', partsInventory: inventory }));
  const container = document.createElement('div'); const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage />));
    expect(container.querySelector('h1')?.textContent).toContain('Build with My set');
    expect(container.querySelector('button[value="pip"]')?.getAttribute('aria-pressed')).toBe('true');
  } finally { act(() => root.unmount()); sessionStorage.removeItem('pendingLandingState'); }
});

describe('generation signup gate', () => {
  it.each(['llm', 'pip'])('blocks guest %s creation, preserves the request, and resumes with the account token', async method => {
    vi.stubEnv('VITE_ENABLE_BASIC_BRICKS', 'true');
    authSettings.isSupabaseConfigured = true;
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
    vi.spyOn(LocalProvidersApiService, 'getProviderStatus').mockImplementation(async id => connectedProvider(id));
    const llm = vi.spyOn(LlmToBricksApiService, 'generate').mockRejectedValue(new Error('stop after submission'));
    const pip = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('stop after submission'));
    sessionStorage.setItem('pendingLandingState', JSON.stringify({ prompt: 'A red dragon', generationMethod: method }));
    const container = document.createElement('div'); document.body.append(container); const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      await act(async () => container.querySelector<HTMLButtonElement>('button[type=submit]')!.click());
      expect(llm).not.toHaveBeenCalled(); expect(pip).not.toHaveBeenCalled();
      expect(container.querySelector('[role=dialog]')?.getAttribute('data-intent')).toBe('claim_credits');
      const button = (label: string) => Array.from(container.querySelectorAll('button')).find(b => b.textContent === label)!;
      await act(async () => button('Save signup draft').click());
      expect(JSON.parse(sessionStorage.getItem('pendingLandingState')!)).toMatchObject({ prompt: 'A red dragon', resumeGeneration: true });
      act(() => button('Dismiss signup').click());
      expect(sessionStorage.getItem('pendingLandingState')).toBeNull();
      expect(container.querySelector<HTMLInputElement>('[aria-label="Describe your model"]')?.value).toBe('A red dragon');
      await act(async () => container.querySelector<HTMLButtonElement>('button[type=submit]')!.click());
      authSettings.session = { access_token: 'new-account-token', user: { id: 'new-builder' } };
      await act(async () => root.render(<LandingPage />));
      await vi.waitFor(() => expect(method === 'llm' ? llm : pip).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ prompt: 'A red dragon' }), 'new-account-token'));
      expect(container.querySelector('[role=dialog]')).toBeNull();
    } finally { act(() => root.unmount()); container.remove(); authSettings.isSupabaseConfigured = false; authSettings.session = null; sessionStorage.clear(); }
  });

  it('restores an older Basic image draft and waits for the user to start the All parts build', async () => {
    authSettings.isSupabaseConfigured = true; authSettings.loading = true;
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: vi.fn(() => 'blob:signup-image') });
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() });
    vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
    vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
    const basic = vi.spyOn(LlmToBricksApiService, 'generate');
    const generate = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('stop after submission'));
    sessionStorage.setItem('pendingLandingState', JSON.stringify({ prompt: 'Blue robot', generationMethod: 'llm', llmModel: 'gpt-6-astra', resumeGeneration: true,
      image: { name: 'robot.png', type: 'image/png', base64: btoa('robot-image') } }));
    const container = document.createElement('div'); document.body.append(container); const root = createRoot(container);
    try {
      await act(async () => root.render(<LandingPage />));
      expect(generate).not.toHaveBeenCalled();
      authSettings.loading = false; authSettings.session = { access_token: 'redirect-token', user: { id: 'returning-builder' } };
      await act(async () => root.render(<LandingPage />));
      expect(generate).not.toHaveBeenCalled();
      expect(basic).not.toHaveBeenCalled();
      expect(container.textContent).toContain('Select Generate to build with All parts for 20 credits');
      await act(async () => container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click());
      await act(async () => { await vi.waitFor(() => expect(generate).toHaveBeenCalledExactlyOnceWith(expect.objectContaining({ prompt: 'Blue robot', model: 'gpt-6-astra', imageBase64: btoa('robot-image') }), 'redirect-token')); });
      expect(sessionStorage.getItem('pendingLandingState')).toBeNull();
    } finally { act(() => root.unmount()); container.remove(); authSettings.isSupabaseConfigured = false; authSettings.session = null; authSettings.loading = false; sessionStorage.clear(); }
  });
});

it.each([0, 1])('shows the dashboard shortcut only with processing generations (%s)', async count => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue({ ok: true, json: async () => ({ stargazers_count: 0 }) } as Response);
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue(count ? [{ id: 'processing-link', prompt: 'Castle', status: 'processing', endpoint: 'textToBricks' }] as never : []);
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<MemoryRouter><PetProvider><LandingPage /></PetProvider></MemoryRouter>));
    const link = [...container.querySelectorAll('button')].find(el => el.textContent === 'View generations in process');
    if (!count) expect(link).toBeUndefined();
    else {
      expect(container.querySelector('[aria-label="Generate"]')!.compareDocumentPosition(link!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      await act(async () => link!.click());
      expect(processingNavigate).toHaveBeenCalledWith('/dashboard?tab=generations');
      const { default: posthog } = await import('posthog-js');
      expect(posthog.capture).toHaveBeenCalledWith('landing_processing_generations_clicked', { processing_count: 1 });
    }
  } finally { act(() => root.unmount()); container.remove(); }
});

it.each(['image', 'text'] as const)('keeps the %s form visible until the server accepts the build', async kind => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
  let accept!: (value: { generation_id: string; message: string }) => void;
  const start = vi.spyOn(PipAgentApiService, 'generate').mockImplementation(() => new Promise(resolve => { accept = resolve; }));
  vi.spyOn(LocalProvidersApiService, 'getProviderStatus').mockImplementation(async id => connectedProvider(id));
  const BrowserURL = URL;
  class PreviewURL extends BrowserURL {}
  Object.defineProperties(PreviewURL, { createObjectURL: { value: vi.fn(() => 'blob:dog') }, revokeObjectURL: { value: vi.fn() } });
  vi.stubGlobal('URL', PreviewURL);
  const container = document.createElement('div'); document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage />));
    const input = container.querySelector<HTMLInputElement>('#landing-build-prompt')!;
    if (kind === 'image') {
      const picker = container.querySelector<HTMLInputElement>('input[type=file]')!;
      await act(async () => {
        Object.defineProperty(picker, 'files', { configurable: true, value: [new File(['dog'], 'dog.png', { type: 'image/png' })] });
        picker.dispatchEvent(new Event('change', { bubbles: true }));
      });
    } else {
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A dog');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
    }
    const form = container.querySelector('form[aria-label="Create a brick model"]');
    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[type=submit]')!.click();
    });
    await act(async () => {
      await vi.waitFor(() => expect(start).toHaveBeenCalledOnce());
    });
    expect(container.querySelector('form[aria-label="Create a brick model"]')).toBe(form);
    expect(container.querySelector('#landing-build-prompt')).toBe(input);
    expect(input.disabled).toBe(true);
    expect(container.querySelector('button[type=submit]')?.textContent).toBe('Preparing…');
    expect(container.querySelector('.landing-page-intro--hidden')).toBeNull();
    expect(container.textContent).toContain(kind === 'image' ? 'Uploading image and starting your build…' : 'Starting your build…');
    expect(container.textContent).toContain('Keep this page open until your build starts.');
    expect(container.textContent).not.toMatch(/You can safely (?:leave|close)/);
    expect(container.querySelector('[aria-label="Build progress workspace"]')).toBeNull();
    if (kind === 'image') expect(container.querySelector('img[alt="Uploaded preview"]')).not.toBeNull();
    else expect(input.value).toBe('A dog');
    await act(async () => accept({ generation_id: 'accepted-dog', message: 'Started' }));
    expect(container.querySelector('form[aria-label="Create a brick model"]')).toBeNull();
    expect(container.querySelector('[aria-label="Build progress workspace"]')).not.toBeNull();
    expect(container.textContent).toContain('This takes around 2-5 minutes typically. You can safely close this window.');
    expect(container.textContent).not.toContain('Keep this page open');
  } finally { act(() => root.unmount()); container.remove(); vi.unstubAllGlobals(); }
});

it.each([2, 0])('uses only %s compatible pieces in Basic bricks mode and retains the full All parts inventory', async available => {
  vi.stubEnv('VITE_ENABLE_BASIC_BRICKS', 'true');
  vi.spyOn(LocalProvidersApiService, 'getProviderStatus').mockImplementation(async id => connectedProvider(id));
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  const inventory = { name: 'Mixed set', source: 'set' as const, parts: [
    ...(available ? [{ part_id: '3001', color_id: 4, quantity: available }] : []),
    { part_id: '3020', color_id: 4, quantity: 5 },
  ] };
  const compatible = available ? { ...inventory, parts: inventory.parts.slice(0, 1) } : null;
  vi.spyOn(PartsInventoryApi, 'basicCompatibility').mockResolvedValue({
    inventory: compatible, available_count: available, unavailable_count: 5, unavailable: [inventory.parts.at(-1)!],
  });
  vi.spyOn(PartsInventoryApi, 'upload').mockResolvedValue({ inventory, unavailable: [] });
  const basic = vi.spyOn(LlmToBricksApiService, 'generate').mockRejectedValue(new Error('Stop after submission'));
  const pip = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('Stop after submission'));
  const container = document.createElement('div'); document.body.append(container); const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage />));
    act(() => container.querySelectorAll<HTMLButtonElement>('.existing-parts-tabs button')[1].click());
    const picker = container.querySelector<HTMLInputElement>('input[aria-label="Upload parts list"]')!;
    Object.defineProperty(picker, 'files', { value: [new File(['parts'], 'mixed.csv')] });
    await act(async () => picker.dispatchEvent(new Event('change', { bubbles: true })));
    await act(async () => container.querySelector<HTMLButtonElement>('button[value="llm"]')!.click());
    expect(container.textContent).toContain(available + ' pieces available in Basic bricks mode · 5 outside its palette.');
    expect(container.textContent).toContain('5 × 3020, LDraw color 4');
    const prompt = container.querySelector<HTMLInputElement>('[aria-label="Describe your model"]')!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(prompt, 'A tiny car');
      prompt.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => container.querySelector<HTMLButtonElement>('button[type=submit]')!.click());
    if (available) {
      await vi.waitFor(() => expect(basic).toHaveBeenCalled());
      expect(basic).toHaveBeenCalledWith(expect.objectContaining({ partsInventory: compatible }), undefined);
    } else {
      expect(basic).not.toHaveBeenCalled();
      expect(container.textContent).toContain('No pieces match the Basic bricks palette');
    }
    expect(pip).not.toHaveBeenCalled();
    await act(async () => container.querySelector<HTMLButtonElement>('button[value="pip"]')!.click());
    await act(async () => container.querySelector<HTMLButtonElement>('button[type=submit]')!.click());
    await vi.waitFor(() => expect(pip).toHaveBeenCalled());
    expect(pip).toHaveBeenCalledWith(expect.objectContaining({ partsInventory: inventory, buildingAgent: 'pip-agent' }), undefined);
  } finally { act(() => root.unmount()); container.remove(); }
});

it.each([undefined, 'photo-to-lego'] as const)('adds four reference photos with a detailed prompt on %s', async path => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationStatsApiService, 'getGenerationStats').mockResolvedValue({ generation_count: 0, brick_count: 0 });
  const classify = vi.mocked(BuildBuddyApi.classify);
  classify.mockClear();
  classify.mockResolvedValue({ intent: 'clarify', confidence: 1 });
  const start = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('Test request'));
  let nextUrl = 0;
  vi.unstubAllGlobals();
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  const BrowserURL = URL;
  class TestURL extends BrowserURL {}
  Object.defineProperties(TestURL, {
    createObjectURL: { value: () => `blob:photo-${++nextUrl}` },
    revokeObjectURL: { value: vi.fn() },
  });
  vi.stubGlobal('URL', TestURL);
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage imageLandingPath={path} />));
    const prompt = container.querySelector<HTMLInputElement>('[aria-label="Describe your model"]')!;
    const picker = container.querySelector<HTMLInputElement>('input[type="file"]')!;
    const upload = container.querySelector<HTMLButtonElement>(path
      ? '[aria-label="Image upload"] button'
      : 'button[aria-label="Upload image"]')!;
    const select = (names: string[]) => act(async () => {
      Object.defineProperty(picker, 'files', { configurable: true, value: names.map(name => new File([name], name, { type: 'image/png' })) });
      picker.dispatchEvent(new Event('change', { bubbles: true }));
    });
    await select(['front.png']);
    expect(upload.disabled).toBe(false);
    await select(['back.png', 'left.png', 'right.png', 'ignored.png']);
    expect(container.querySelectorAll('[alt="Uploaded preview"]')).toHaveLength(4);
    expect(upload.disabled).toBe(true);
    expect(picker.disabled).toBe(true);
    act(() => container.querySelector<HTMLButtonElement>('[aria-label="Remove image left.png"]')!.click());
    expect(upload.disabled).toBe(false);
    expect(container.querySelectorAll('[alt="Uploaded preview"]')).toHaveLength(3);
    await select(['top.png']);
    const text = 'Build the facade from the front photo, put the red door at the back, and make the roof flat.';
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(prompt, text);
      prompt.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => {
      container.querySelector<HTMLButtonElement>('button[type="submit"]')!.click();
    });
    await act(async () => {
      await vi.waitFor(() => expect(start).toHaveBeenCalledOnce());
    });
    expect(classify).not.toHaveBeenCalled();
    expect(start).toHaveBeenCalledWith(expect.objectContaining({
      prompt: text,
      referencePhotos: ['front.png', 'back.png', 'right.png', 'top.png'].map(name => ({
        imageBase64: btoa(name), imageMediaType: 'image/png',
      })),
    }), undefined);
  } finally {
    act(() => root.unmount());
    container.remove();
    vi.unstubAllGlobals();
  }
});


it.each([false, true])('uses the edited suggestion and photo for the build (restricted %s)', async restricted => {
  vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd').mockRejectedValue(new Error('Use still'));
  class PreviewURL extends URL {}
  Object.defineProperties(PreviewURL, { createObjectURL: { value: vi.fn(() => 'blob:photo') }, revokeObjectURL: { value: vi.fn() } });
  vi.stubGlobal('URL', PreviewURL);
  vi.stubEnv('VITE_API_MODE', 'production');
  authSettings.user = { id: 'designer' };
  authSettings.session = {
    user: { ...authSettings.user, email: restricted ? 'designer@example.com' : 'jakejohnson3700@gmail.com' },
    access_token: 'designer-token',
  };
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(PipAgentApiService, 'buildingAgents').mockResolvedValue({ agents: ['pip-agent'], models: {}, examples: ['pip-agent'] });
  const generate = vi.spyOn(PipAgentApiService, 'generate').mockRejectedValue(new Error('Stop after submission'));
  generate.mockClear();
  const text = 'Build a small canal house with a stepped gable, shutters and a flower box.';
  const edited = text + ' Use a red roof.';
  const inventory = { name: 'Test 4', source: 'upload' as const, parts: [{ part_id: '3001', color_id: 4, quantity: 8 }] };
  vi.spyOn(PartsInventoryApi, 'upload').mockResolvedValue({ inventory, unavailable: [] });
  const stream = vi.spyOn(suggestions, 'getIdeas').mockResolvedValue([
    { title: 'Canal house', category: 'building', prompt: text, png: 'image', ldr: 'model' },
  ]);
  const container = document.createElement('div');
  document.body.append(container);
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LandingPage />));
    if (restricted) {
      act(() => container.querySelectorAll<HTMLButtonElement>('.existing-parts-tabs button')[1].click());
      const list = container.querySelector<HTMLInputElement>('input[aria-label="Upload parts list"]')!;
      Object.defineProperty(list, 'files', { value: [new File(['parts'], 'stock.csv')] });
      await act(async () => list.dispatchEvent(new Event('change', { bubbles: true })));
    }
    const dialog = container.querySelector<HTMLDialogElement>('.pip-ideas')!;
    Object.defineProperty(dialog, "showModal", { value: () => { dialog.open = true; } });
    Object.defineProperty(dialog, "close", { value: () => { dialog.open = false; } });
    const suggest = container.querySelector<HTMLButtonElement>('.pip-suggest')!;
    expect(suggest).toBeTruthy();
    if (restricted) {
      await act(async () => suggest.click());
    } else {
      const input = container.querySelector<HTMLInputElement>('#landing-build-prompt')!;
      act(() => {
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'A canal house');
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Generate"]')!.click());
      expect(dialog.open).toBe(true);
      expect(dialog.textContent).toContain('See previews first?');
      expect(generate).not.toHaveBeenCalled();
    }
    await act(async () => container.querySelector<HTMLButtonElement>('.pip-primary')!.click());
    await act(async () => container.querySelector<HTMLButtonElement>('.pip-idea')!.click());
    const edit = dialog.querySelector('textarea')!;
    expect(edit.value).toBe(text);
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value')!.set!.call(edit, edited);
      edit.dispatchEvent(new Event('input', { bubbles: true }));
    });
    const picker = dialog.querySelector<HTMLInputElement>('input[type="file"]')!;
    Object.defineProperty(picker, 'files', { value: [new File(['photo'], 'house.png', { type: 'image/png' })] });
    await act(async () => picker.dispatchEvent(new Event('change', { bubbles: true })));
    await act(async () => dialog.querySelector<HTMLButtonElement>('.pip-primary')!.click());
    expect(generate).not.toHaveBeenCalled();
    expect(container.querySelector<HTMLTextAreaElement>('textarea[aria-label="Describe your model"]')!.value).toBe(edited);
    expect(container.querySelector('[alt="Uploaded preview"]')).toBeTruthy();
    await act(async () => container.querySelector<HTMLButtonElement>('[aria-label="Generate"]')!.click());
    await vi.waitFor(() => expect(generate).toHaveBeenCalledOnce());
    expect(generate).toHaveBeenCalledWith(expect.objectContaining({ prompt: edited, buildingAgent: 'pip-agent',
      imageBase64: btoa('photo'), ...(restricted ? { partsInventory: inventory } : {}) }), 'designer-token');
    expect(stream).toHaveBeenCalledOnce();
  } finally {
    stream.mockRestore();
    vi.unstubAllGlobals();
    act(() => root.unmount());
    container.remove();
  }
});
