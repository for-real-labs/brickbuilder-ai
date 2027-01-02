vi.mock('../src/services/providerKeysApi', () => ({ prepareAiBilling: async (body: string) => body }));
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { DEFAULT_PIP_OPTIONS, PipAgentApiService } from '../src/services/pipAgentApi';
import { LocalProvidersApiService, safeProviderLoginUrl } from '../src/services/localProvidersApi';
import { isAgentGeneration } from '../src/utils/agentGeneration';

it('sends the saved list ID alongside a compatible inventory snapshot, and lets an edit select a list', async () => {
  const savedListId = '48dbf91d-1411-4c90-a610-26894b523a02';
  const inventory = { name: 'My bricks', source: 'upload' as const,
    parts: [{ part_id: '3005', color_id: 4, quantity: 2 }] };
  vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'set' }));
  await PipAgentApiService.generate({ ...DEFAULT_PIP_OPTIONS, prompt: 'Build a house',
    partsInventory: { ...inventory, savedListId } }, 'owner-token');
  await PipAgentApiService.edit('source', 'Use the updated pieces', 'owner-token', undefined,
    { ...DEFAULT_PIP_OPTIONS, savedPartsListId: savedListId });
  const payloads = vi.mocked(fetch).mock.calls.map(([, options]) => JSON.parse(String(options?.body)));
  expect(payloads[0]).toMatchObject({ parts_inventory: inventory, saved_parts_list_id: savedListId });
  expect(payloads[0].parts_inventory).not.toHaveProperty('savedListId');
  expect(payloads[1]).toMatchObject({ source_generation_id: 'source', saved_parts_list_id: savedListId });
});
const response = (data: unknown, status = 200) => ({
  ok: status < 400, status, json: vi.fn().mockResolvedValue(data),
}) as unknown as Response;
vi.mock('../src/lib/supabase', () => ({ supabase: { auth: { getSession: async () => ({ data: { session: { access_token: 'owner-token' } } }) } } }));

beforeEach(() => vi.stubGlobal('fetch', vi.fn()));

describe('Pip agent API', () => {
  it('sends optional repair guidance and reference photos to validation on the selected draft', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'checked' }));
    const photo = { imageBase64: 'pixels', imageMediaType: 'image/png' };
    await PipAgentApiService.validateDraft('draft', 'Keep the roof', [photo]);
    await PipAgentApiService.validateDraft('draft', '', [photo]);
    await PipAgentApiService.validateDraft('draft', 'Keep the roof');
    await PipAgentApiService.validateDraft('draft');
    const calls = vi.mocked(fetch).mock.calls;
    expect(calls[0][0]).toContain('/generation/draft/validate');
    const reference_images = [{ image_base64: 'pixels', image_media_type: 'image/png' }];
    expect(calls.map(([, init]) => init?.body && JSON.parse(String(init.body)))).toEqual([
      { guidance: 'Keep the roof', reference_images }, { guidance: '', reference_images },
      { guidance: 'Keep the roof' }, undefined,
    ]);
  });

  it('starts Pip with owner credentials', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'set', message: 'Started' }));
    await expect(PipAgentApiService.generate({ ...DEFAULT_PIP_OPTIONS, prompt: '  orbital launch site  ', buildingAgent: 'pip-agent', imageBase64: 'pixels' }, 'token')).resolves.toMatchObject({ generation_id: 'set' });
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toContain('/pipModelCall');
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer token');
    expect(new Headers(init?.headers).has('X-Guest-Session')).toBe(true);
    expect(JSON.parse(init?.body as string)).toEqual({
      prompt: 'orbital launch site', image_base64: 'pixels', image_media_type: 'image/png', detail_level: 40, entry_page: '/',
      building_agent: 'pip-agent',
    });
  });

  it.each([
    { prompt: '', error: 'prompt or image' },
  ])('validates input before starting a job: $error', async ({ error, ...options }) => {
    await expect(PipAgentApiService.generate({ ...DEFAULT_PIP_OPTIONS, prompt: 'castle', ...options } as never)).rejects.toThrow(error);
    expect(fetch).not.toHaveBeenCalled();
  });

  it('sends follow-up edits to Pip by default with the source generation identity', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'revision', message: 'Started' }));
    await PipAgentApiService.edit('original', 'Make the roof red', 'owner-token', { imageBase64: 'pixels', imageMediaType: 'image/jpeg' });
    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).toMatchObject({
      building_agent: 'pip-agent', source_generation_id: 'original', prompt: 'Make the roof red', image_base64: 'pixels', image_media_type: 'image/jpeg',
    });
    expect(vi.mocked(fetch).mock.calls[0][0]).toContain('/pipModelCall');
    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).not.toHaveProperty('model');
  });

  it('allows image-only references and reports startup errors', async () => {
    vi.mocked(fetch).mockResolvedValueOnce(response({ detail: 'Connect Claude before starting an agent' }, 400));
    await expect(PipAgentApiService.generate({ ...DEFAULT_PIP_OPTIONS, imageBase64: 'pixels' })).rejects.toThrow('Connect Claude');
    vi.mocked(fetch).mockResolvedValueOnce(response({ message: 'Started' }));
    await expect(PipAgentApiService.generate({ ...DEFAULT_PIP_OPTIONS, prompt: 'castle' })).rejects.toThrow('generation ID');
  });

  it('recognizes both agent endpoints for reusable output viewers', () => {
    expect(isAgentGeneration('novaToBricks')).toBe(true);
    expect(isAgentGeneration('pipModelCall')).toBe(true);
    expect(isAgentGeneration('llmToBricks')).toBe(true);
    expect(isAgentGeneration('imageToBricks')).toBe(false);
    expect(isAgentGeneration()).toBe(false);
  });

  it('downloads source with owner authorization and reports forbidden or missing archives', async () => {
    const archive = new Blob(['archive'], { type: 'application/zip' });
    vi.mocked(fetch).mockResolvedValueOnce({ ok: true, blob: async () => archive } as Response);
    expect(await PipAgentApiService.downloadDraft('set/id')).toBe(archive);
    expect(vi.mocked(fetch).mock.calls[0][0]).toContain('/generation/set%2Fid/draft-archive');
    expect(new Headers(vi.mocked(fetch).mock.calls[0][1]?.headers).get('Authorization')).toBe('Bearer owner-token');
    vi.mocked(fetch).mockResolvedValueOnce(response({}, 403));
    await expect(PipAgentApiService.downloadDraft('set')).rejects.toThrow('Only the owner');
    vi.mocked(fetch).mockResolvedValueOnce(response({}, 404));
    await expect(PipAgentApiService.downloadDraft('set')).rejects.toThrow('unavailable');
  });
});

describe('local provider API', () => {
  it('attaches keys only to the local server and never persists them in browser storage', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ id: 'fal', api_key_configured: true }));
    await LocalProvidersApiService.saveApiKey('fal', '  private-key  ');
    const [url, init] = vi.mocked(fetch).mock.calls[0];
    expect(url).toBe('http://127.0.0.1:8002/local/providers/fal/credentials');
    expect(init?.method).toBe('POST');
    expect(init?.cache).toBe('no-store');
    expect(JSON.parse(init?.body as string)).toEqual({ api_key: 'private-key' });
    expect(JSON.stringify(localStorage)).not.toContain('private-key');
    expect(JSON.stringify(sessionStorage)).not.toContain('private-key');
  });

  it('starts and cancels login, removes keys, and supports abortable status polling', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ id: 'openai' }));
    await LocalProvidersApiService.login('openai');
    expect(vi.mocked(fetch).mock.calls[0][1]).toMatchObject({ method: 'POST', body: '{}' });
    await LocalProvidersApiService.cancelLogin('openai');
    expect(vi.mocked(fetch).mock.calls[1][0]).toContain('/openai/login');
    expect(vi.mocked(fetch).mock.calls[1][1]?.method).toBe('DELETE');
    await LocalProvidersApiService.removeApiKey('anthropic');
    expect(vi.mocked(fetch).mock.calls[2][0]).toContain('/anthropic/credentials');
    expect(vi.mocked(fetch).mock.calls[2][1]?.method).toBe('DELETE');
    const controller = new AbortController();
    await LocalProvidersApiService.getStatus(controller.signal);
    expect(vi.mocked(fetch).mock.calls[3][1]?.signal).toBe(controller.signal);
  });

  it('does not reflect rejected credentials into errors', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ detail: 'private-key was rejected' }, 400));
    await expect(LocalProvidersApiService.saveApiKey('fal', 'private-key')).rejects.toThrow('Unable to update');
    vi.mocked(fetch).mockResolvedValue(response({}, 404));
    await expect(LocalProvidersApiService.getStatus()).rejects.toThrow('disabled');
    await expect(LocalProvidersApiService.saveApiKey('fal', ' ')).rejects.toThrow('Enter an API key');
  });

  it('sends a manual Claude authorization code only to the local authentication endpoint', async () => {
    vi.mocked(fetch).mockResolvedValue(response({ id: 'anthropic' }));
    await LocalProvidersApiService.submitClaudeCode('  private-code  ');
    expect(vi.mocked(fetch).mock.calls[0][0]).toContain('/local/providers/anthropic/login/code');
    expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).toEqual({ code: 'private-code' });
    await expect(LocalProvidersApiService.submitClaudeCode(' ')).rejects.toThrow('Enter the Claude');
  });

  it.each(['https://attacker.example/signin', 'http://auth.openai.com/login', 'https://auth.openai.com.attacker.example', 'javascript:alert(1)', 'https://user:pass@auth.openai.com'])('rejects unsafe browser login URL %s', value => {
    expect(safeProviderLoginUrl('openai', value)).toBeUndefined();
  });

  it('allows only the selected provider authentication domains', () => {
    expect(safeProviderLoginUrl('openai', 'https://auth.openai.com/device')).toBe('https://auth.openai.com/device');
    expect(safeProviderLoginUrl('anthropic', 'https://claude.ai/oauth/authorize')).toContain('claude.ai');
    expect(safeProviderLoginUrl('anthropic', 'https://claude.com/oauth/authorize')).toBe('https://claude.com/oauth/authorize');
    expect(safeProviderLoginUrl('anthropic', 'https://platform.claude.com/oauth/authorize')).toBe('https://platform.claude.com/oauth/authorize');
    expect(safeProviderLoginUrl('anthropic', 'https://console.anthropic.com/oauth/authorize')).toBe('https://console.anthropic.com/oauth/authorize');
    expect(safeProviderLoginUrl('anthropic', 'https://claude.com.attacker.example/oauth')).toBeUndefined();
    expect(safeProviderLoginUrl('fal', 'https://fal.ai/auth')).toContain('fal.ai');
    expect(safeProviderLoginUrl('fal', 'https://claude.ai')).toBeUndefined();
  });
});


it.each(['Repair disconnected parts before opening instructions.',
  'Repair disconnected or blocked parts before opening instructions.'])('reports instruction repair guidance for %s', async detail => {
  vi.mocked(fetch).mockResolvedValue(response({ detail }, 409));
  await expect(PipAgentApiService.instructions('model')).rejects.toThrow('Edit the model to repair');
});


it('sends Pip edits without old provider settings', async () => {
  vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'revision' }));
  await PipAgentApiService.edit('original', 'Red roof', 'owner-token', undefined, { model: 'gpt-5.5', authMode: 'api_key', buildingAgent: 'nova' });
  expect(JSON.parse(vi.mocked(fetch).mock.calls[0][1]?.body as string)).toMatchObject({ building_agent: 'pip-agent', source_generation_id: 'original' });
});

it.each([undefined, 50])('sends the optional maximum %s to both generation modes and Nova edits', async maxParts => {
  const { LlmToBricksApiService } = await import('../src/services/llmToBricksApi');
  vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'build', message: 'Started' }));
  await PipAgentApiService.generate({ ...DEFAULT_PIP_OPTIONS, prompt: 'castle', maxParts });
  await LlmToBricksApiService.generate({ prompt: 'castle', maxParts });
  await PipAgentApiService.edit('original', 'small castle', undefined, undefined, { ...DEFAULT_PIP_OPTIONS, maxParts });
  for (const [, init] of vi.mocked(fetch).mock.calls) {
    expect(JSON.parse(init!.body as string).max_parts).toBe(maxParts);
  }
});

it.each([0, -1, 1.5, NaN, 100001])('rejects an invalid parts limit %s before either API request', async maxParts => {
  const { LlmToBricksApiService } = await import('../src/services/llmToBricksApi');
  await expect(PipAgentApiService.generate({ ...DEFAULT_PIP_OPTIONS, prompt: 'castle', maxParts })).rejects.toThrow('Maximum parts');
  await expect(LlmToBricksApiService.generate({ prompt: 'castle', maxParts })).rejects.toThrow('Maximum parts');
  expect(fetch).not.toHaveBeenCalled();
});

it('requests reference approval only for a new interactive Premium workshop build', async () => {
  const options = { ...DEFAULT_PIP_OPTIONS, agentModel: 'claude-opus-5-6-premium' as const, reviewReferences: true };
  vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'new' }));
  await PipAgentApiService.generate({ ...options, prompt: 'Android' }, 'owner');
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)![1]?.body)).review_references).toBe(true);
  vi.mocked(fetch).mockResolvedValue(response({ generation_id: 'edit' }));
  await PipAgentApiService.edit('new', 'Add a hat', 'owner', undefined, options);
  expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)![1]?.body)).review_references).toBeUndefined();
});
