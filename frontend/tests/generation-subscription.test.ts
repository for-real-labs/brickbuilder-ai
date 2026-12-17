import { afterEach, expect, it, vi } from 'vitest';
import { apiFetch } from '../src/services/apiFetch';
import { LlmToBricksApiService } from '../src/services/llmToBricksApi';
import { buildFailureMessage } from '../src/utils/buildProgress';
import { GENERATION_SUBSCRIPTION_EVENT } from '../src/utils/generationSubscription';

afterEach(() => vi.restoreAllMocks());

it('shows a subscription rejection in the build chat as well as opening the subscription offer', async () => {
  const dispatch = vi.spyOn(window, 'dispatchEvent');
  const message = 'Subscribe to generate models with BrickBuilder AI.';
  vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(Response.json({
    detail: { code: 'BB_SUBSCRIPTION_REQUIRED', message },
  }, { status: 402 }));

  await expect(
    LlmToBricksApiService.generate({ prompt: 'White cat' }, 'auth-token').catch(buildFailureMessage),
  ).resolves.toBe(message);
  expect(dispatch).toHaveBeenCalledWith(expect.objectContaining({ type: GENERATION_SUBSCRIPTION_EVENT }));
});

it('opens the subscription popup only for a subscription rejection, not for a credit shortage or a file tool', async () => {
  const dispatch = vi.spyOn(window, 'dispatchEvent');
  const detail = { code: 'BB_SUBSCRIPTION_REQUIRED' };
  vi.spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(Response.json({ detail }, { status: 402 }))
    .mockResolvedValueOnce(Response.json({ detail: 'You have used your available credits.' }, { status: 402 }))
    .mockResolvedValueOnce(Response.json({ ok: true }));
  const submit = (path: string) => apiFetch(`https://example.test/${path}`, { method: 'POST' });

  await expect(submit('llmToBricks/stream')).rejects.toThrow('Subscribe to generate');
  await expect(submit('novaToBricks')).resolves.toMatchObject({ status: 402 });
  await expect(submit('objToBricks')).resolves.toMatchObject({ status: 200 });
  expect(dispatch.mock.calls.map(([event]) => event.type)).toEqual([
    GENERATION_SUBSCRIPTION_EVENT, 'brickbuilder:credits-required',
  ]);
});
