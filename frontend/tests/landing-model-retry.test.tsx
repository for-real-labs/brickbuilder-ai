import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { expect, it, vi } from 'vitest';
import { useLandingModel } from '../src/hooks/useLandingModel';
import { GetGenerationApiService } from '../src/services/getGenerationApi';
vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
it('retains a waiting build after a status API error and recovers its completed model', async () => {
  vi.useFakeTimers();
  vi.spyOn(GetGenerationApiService, 'getGeneration')
    .mockRejectedValueOnce(new Error('API request failed: 503'))
    .mockResolvedValue({ generation_id: 'job', status: 'completed', mpd_url: '/ready.mpd' } as never);
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, text: async () => 'ready geometry' }));
  let state: ReturnType<typeof useLandingModel>;
  function Harness() { state = useLandingModel('owner', 'token', 'job'); return null; }
  const container = document.createElement('div'); document.body.append(container); const root = createRoot(container);
  try {
    await act(async () => root.render(<Harness />));
    expect(state!.busy).toBe(true); expect(state!.error).toBeNull();
    await act(async () => vi.advanceTimersByTimeAsync(10000));
    expect(state!.busy).toBe(false); expect(state!.model?.content).toBe('ready geometry'); expect(state!.error).toBeNull();
  } finally { act(() => root.unmount()); container.remove(); vi.useRealTimers(); vi.unstubAllGlobals(); }
});

it('replaces the retained pre-edit model with the exact rejected edit when it finishes', async () => {
  const { LdrToMpdApiService } = await import('../src/services/ldrToMpdApi');
  vi.useFakeTimers();
  const read = vi.spyOn(GetGenerationApiService, 'getGeneration')
    .mockResolvedValueOnce({ generation_id: 'before', status: 'completed', ldr_content: 'old model' } as never)
    .mockResolvedValueOnce({ generation_id: 'after', status: 'processing', previous_completed_generation_id: 'before' } as never)
    .mockResolvedValue({ generation_id: 'after', status: 'failed', is_unverified_draft: true,
      previous_completed_generation_id: 'before', ldr_content: 'new draft' } as never);
  const convert = vi.spyOn(LdrToMpdApiService, 'convertLdrToMpd')
    .mockImplementation(async data => ({ mpd_content: data }) as never);
  let state: ReturnType<typeof useLandingModel>;
  function Harness() { state = useLandingModel('owner', 'token', 'before'); return null; }
  const container = document.createElement('div');
  const root = createRoot(container);
  try {
    await act(async () => root.render(<Harness />));
    expect(state!.model?.content).toBe('old model');
    await act(async () => state!.open('after', true));
    expect(state!.busy).toBe(true);
    expect(state!.model?.content).toBe('old model');
    await act(async () => vi.advanceTimersByTimeAsync(5000));
    expect(state!.model?.content).toBe('new draft');
    expect(state!.model?.generation.generation_id).toBe('after');
    expect(state!.busy).toBe(false);
  } finally {
    act(() => root.unmount());
    read.mockRestore();
    convert.mockRestore();
    vi.useRealTimers();
  }
});
