// @vitest-environment jsdom
import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { afterEach, expect, it, vi } from 'vitest';
import { LocalOpenAiSetup } from '../src/components/LocalOpenAiSetup';
import { LocalPipKeySettings } from '../src/components/LocalPipKeySettings';
import { InvalidLocalOpenAiKeyError, LocalProvidersApiService } from '../src/services/localProvidersApi';

vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
afterEach(() => vi.restoreAllMocks());

it.each([false, true])('saves the OpenAI key with Jev supplied: %s', async withJev => {
  vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus').mockResolvedValue({ api_key_configured: false });
  const save = vi.spyOn(LocalProvidersApiService, 'saveApiKey').mockResolvedValue({
    id: 'openai', label: 'OpenAI', api_key_configured: true, cli_available: false,
    cli_connected: false, login: { status: 'disconnected' }, capabilities: [],
  });
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LocalOpenAiSetup />));
    expect(container.textContent).toContain('Pip (the brick building agent) needs an OpenAI project key.');
    expect(container.textContent).toContain('backend/.env');
    expect(container.textContent).not.toContain('Anthropic');
    expect(container.textContent).toContain('Leave it blank to use keyword search');
    expect([...container.querySelectorAll('a')].map(link => link.href)).toEqual([
      'https://platform.openai.com/api-keys', 'https://console.typesafe.ai/api-keys',
    ]);
    const input = container.querySelector<HTMLInputElement>('input[type="password"]')!;
    expect(input).not.toBeNull();
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'sk-test-project-key');
      input.dispatchEvent(new Event('input', { bubbles: true }));
      if (withJev) {
        const jev = container.querySelector<HTMLInputElement>('#local-jev-key')!;
        Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(jev, 'jev-test-private-key');
        jev.dispatchEvent(new Event('input', { bubbles: true }));
      }
    });
    await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true })));
    expect(save).toHaveBeenCalledWith('openai', 'sk-test-project-key', true);
    expect(save).toHaveBeenCalledTimes(withJev ? 2 : 1);
    if (withJev) expect(save).toHaveBeenCalledWith('jev', 'jev-test-private-key');
    expect(container.querySelector('input')).toBeNull();
  } finally { act(() => root.unmount()); }
});

it.each(['jev', 'anthropic'] as const)('saves the local %s key independently of OpenAI', async provider => {
  vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus').mockImplementation(async provider => ({ api_key_configured: provider === 'openai' }));
  const save = vi.spyOn(LocalProvidersApiService, 'saveApiKey').mockResolvedValue({
    id: provider, label: provider, api_key_configured: true, cli_available: false,
    cli_connected: false, login: { status: 'disconnected' }, capabilities: ['api_key'],
  });
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LocalPipKeySettings />));
    expect([...container.querySelectorAll('label')].map(label => label.textContent)).toEqual(['OpenAI API key', 'Anthropic API key', 'Jev API key (optional)']);
    expect([...container.querySelectorAll('a')].map(link => link.href)).toEqual([
      'https://platform.openai.com/api-keys', 'https://console.anthropic.com/settings/keys', 'https://console.typesafe.ai/api-keys',
    ]);
    const [openai, anthropic, jev] = container.querySelectorAll<HTMLInputElement>('input');
    const input = provider === 'jev' ? jev : anthropic;
    expect(openai.placeholder).toBe('Saved on this computer');
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'test-private-key');
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => input.form!.dispatchEvent(new Event('submit', { bubbles: true })));
    expect(save).toHaveBeenCalledExactlyOnceWith(provider, 'test-private-key', false);
    expect(input.value).toBe('');
    expect(input.placeholder).toBe('Saved on this computer');
  } finally { act(() => root.unmount()); }
});

it('offers to replace a saved key rejected by OpenAI and keeps the form open on rejection', async () => {
  vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus')
    .mockResolvedValue({ api_key_configured: true, api_key_rejected: true });
  vi.spyOn(LocalProvidersApiService, 'saveApiKey').mockRejectedValue(new InvalidLocalOpenAiKeyError());
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LocalOpenAiSetup />));
    const error = () => container.querySelector('[role="alert"]')?.textContent;
    expect(error()).toContain('OpenAI rejected this API key');
    const input = container.querySelector<HTMLInputElement>('input[type="password"]')!;
    act(() => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(input, 'sk-bad-project-key');
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await act(async () => container.querySelector('form')!.dispatchEvent(new Event('submit', { bubbles: true })));
    expect(error()).toContain('OpenAI rejected this API key');
    expect(container.querySelector('input')).not.toBeNull();
  } finally { act(() => root.unmount()); }
});

it('keeps setup hidden with an existing OpenAI key', async () => {
  vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus').mockResolvedValue({ api_key_configured: true });
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LocalOpenAiSetup />));
    expect(container.textContent).toBe('');
  } finally { act(() => root.unmount()); }
});

it('waits for a cold local backend before checking whether a key is required', async () => {
  vi.useFakeTimers();
  const status = vi.spyOn(LocalProvidersApiService, 'getApiKeyStatus')
    .mockRejectedValueOnce(new TypeError('Failed to fetch'))
    .mockResolvedValue({ api_key_configured: false });
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<LocalOpenAiSetup />));
    expect(container.textContent).toBe('');
    await act(async () => vi.advanceTimersByTimeAsync(2_000));
    expect(status).toHaveBeenCalledTimes(2);
    expect(container.textContent).toContain('Add your OpenAI API key');
  } finally {
    act(() => root.unmount());
    vi.useRealTimers();
  }
});
