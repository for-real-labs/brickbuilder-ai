import React from 'react';
import { act } from 'react-dom/test-utils';
import { createRoot } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useGenerationActivity, GenerationActivity } from '../src/hooks/useGenerationActivity';
import { GenerationActivityList } from '../src/components/GenerationActivityList';
import { GetUserGenerationsApiService } from '../src/services/getUserGenerationsApi';
import { GetGenerationApiService } from '../src/services/getGenerationApi';
import posthog from 'posthog-js';
import { LlmToBricksApiService } from '../src/services/llmToBricksApi';
import { NovaToBricksApiService } from '../src/services/novaToBricksApi';
import { GenerationEmailApi } from '../src/services/generationEmailApi';

vi.mock('posthog-js', () => ({ default: { capture: vi.fn() } }));
vi.mock('../src/contexts/AuthContext', () => ({ useAuth: () => ({ session: null }) }));
vi.mock('../src/services/generationEmailApi', () => ({ GenerationEmailApi: { status: vi.fn().mockResolvedValue({ subscribed: false }), subscribe: vi.fn() } }));

let container: HTMLDivElement;
let root: ReturnType<typeof createRoot>;
let activity: ReturnType<typeof useGenerationActivity>;
const open = vi.fn();
function Harness({ owner = 'user', enabled = true }: { owner?: string; enabled?: boolean }) {
  activity = useGenerationActivity(owner, owner === 'user' ? 'token' : undefined, enabled);
  return <GenerationActivityList {...activity} onOpen={open} onDismiss={activity.dismissGeneration} onResumed={(sourceId, newId) => {
    const row = activity.generations.find(row => row.id === sourceId);
    if (row) activity.trackGeneration({ ...row, id: newId, status: 'started', errorMessage: undefined }, sourceId);
  }} onCancelled={id => {
    const row = activity.generations.find(row => row.id === id);
    if (row) activity.trackGeneration({ ...row, status: 'cancelled' });
  }} />;
}
const job = (id: string) => ({ id, prompt: `Build ${id}`, status: 'processing', endpoint: 'llmToBricks' });
const page = (generations: unknown[], has_more = false) => ({ generations, has_more, total_count: generations.length });

it('restores the server start timestamp and persists it across leaving and returning', async () => {
  vi.setSystemTime(new Date('2026-10-01T18:00:30Z'));
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([
    { ...job('timed'), created_at: '2026-10-01T18:00:00+00:00' },
  ] as never);
  await act(async () => root.render(<Harness />));
  expect(container.textContent).toContain('Building for 30s');
  expect(activity.generations[0].createdAt).toBe('2026-10-01T18:00:00+00:00');
  expect(JSON.parse(localStorage.getItem('pending_generations:v2:user')!)[0].createdAt).toBe('2026-10-01T18:00:00+00:00');
  act(() => root.unmount());
  vi.setSystemTime(new Date('2026-10-01T18:01:30Z'));
  root = createRoot(container);
  await act(async () => root.render(<Harness />));
  expect(container.textContent).toContain('Building for 1m 30s');
});

beforeEach(() => {
  vi.stubEnv('VITE_API_MODE', 'railway');
  vi.mocked(GenerationEmailApi.status).mockResolvedValue({ subscribed: false, email: null });
  vi.useFakeTimers();
  open.mockReset();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  vi.spyOn(GetUserGenerationsApiService, 'getResumableNovaGenerations').mockResolvedValue([]);
});

it('shows the saved notification recipient inside the landing generation card conversation', async () => {
  vi.mocked(GenerationEmailApi.status).mockResolvedValue({subscribed: true, email: 'landing-builder@example.com'});
  await act(async () => root.render(<GenerationActivityList generations={[job('email-build')]} error={null} onOpen={open} />));
  expect(container.querySelector('article')!.textContent).toContain("You will receive an email when it's ready.");
  expect(document.querySelector('[role="dialog"]')).toBeNull();
  expect(open).not.toHaveBeenCalled();
});

it('shows the duration estimate once and lets local users close the window', async () => {
  vi.stubEnv('VITE_API_MODE', 'local');
  await act(async () => root.render(<GenerationActivityList generations={[job('local-build')]} error={null} onOpen={open} />));
  const text = container.querySelector('article')!.textContent!;
  expect(text.match(/This may take up to 30 minutes to generate\./g)).toHaveLength(1);
  expect(text).toContain('You can safely close this window.');
  expect(text).not.toMatch(/email/i);
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it('loads all pages of active generations and forwards auth and cancellation', async () => {
  const fetch = vi.fn()
    .mockResolvedValueOnce({ ok: true, json: async () => page([job('one')], true) })
    .mockResolvedValueOnce({ ok: true, json: async () => page([job('two')]) });
  vi.stubGlobal('fetch', fetch);
  const controller = new AbortController();
  const jobs = await GetUserGenerationsApiService.getProcessingGenerations('token', controller.signal);
  expect(jobs.map(row => row.id)).toEqual(['one', 'two']);
  expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ processing: true, limit: 50, offset: 1, include_details: false });
  expect(fetch.mock.calls[0][1]).toMatchObject({ headers: { authorization: 'Bearer token' }, signal: controller.signal });
});

it('uses live agent output for Nova full set jobs', async () => {
  const output = vi.spyOn(LlmToBricksApiService, 'watchOutput').mockImplementation(async (_id, onOutput) => {
    onOutput({ text: 'Searching LDraw parts and validating the launch tower', status: 'processing' });
    return true;
  });
  await act(async () => root.render(<GenerationActivityList generations={[
    { id: 'nova', prompt: 'Spaceport', status: 'processing', endpoint: 'novaToBricks' },
  ]} error={null} onOpen={open} />));
  expect(container.querySelector('article')!.textContent).toContain('This may take up to 30 minutes to generate.');
  expect(output).toHaveBeenCalledWith('nova', expect.any(Function), expect.any(AbortSignal));
  expect(container.textContent).toContain('I’m searching LDraw parts and validating the launch tower…');
  expect(container.querySelector('.brick-build-scene')).not.toBeNull();
});

it('prompts only for the newly started card and keeps all active cards clear about the wait', async () => {
  const onNotificationPromptShown = vi.fn();
  await act(async () => root.render(<GenerationActivityList generations={[job('new-build'), job('older-build')]}
    error={null} onOpen={open} notificationPromptId="new-build" onNotificationPromptShown={onNotificationPromptShown} />));
  expect(onNotificationPromptShown).toHaveBeenCalledTimes(1);
  expect(document.querySelectorAll('[role="dialog"]')).toHaveLength(0);
  expect(container.querySelectorAll('.pet-notification-conversation')).toHaveLength(2);
  expect(Array.from(container.querySelectorAll('article')).every(card =>
    card.textContent?.includes('This may take up to 30 minutes to generate.'))).toBe(true);
  expect(posthog.capture).toHaveBeenCalledWith('generation_email_notification_notice_shown', { generation_id: 'new-build' });
  expect(open).not.toHaveBeenCalled();
});

it('restores every active job and shows completed outcomes while hiding failed cards', async () => {
  const fetchJobs = vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations')
    .mockResolvedValueOnce([job('one'), job('two')] as never).mockResolvedValue([]);
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration').mockImplementation(async id => ({
    generation_id: id, status: id === 'one' ? 'completed' : 'failed', prompt: `Build ${id}`, error_message: 'Provider failed',
  } as never));
  await act(async () => root.render(<Harness />));
  expect(container.querySelectorAll('article')).toHaveLength(2);
  expect(container.textContent).toContain('2 in progress');
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
  expect(get).toHaveBeenCalledTimes(2);
  expect(container.textContent).toContain('Ready to build');
  expect(container.textContent).not.toContain('Provider failed');
  expect(container.querySelectorAll('article')).toHaveLength(1);
  expect(open).not.toHaveBeenCalled();
  act(() => Array.from(container.querySelectorAll('button')).find(button => button.textContent === 'View model')!.click());
  expect(open).toHaveBeenCalledWith('one');
  expect(posthog.capture).toHaveBeenCalledWith('landing_generation_opened', { generation_id: 'one', status: 'completed' });
  expect(fetchJobs).toHaveBeenCalledTimes(2);
});

it('recovers a job that completed while the page was closed', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ status: 'completed', prompt: 'Castle' } as never);
  localStorage.setItem('pending_generations:v2:user', JSON.stringify([job('saved')]));
  await act(async () => root.render(<Harness />));
  expect(container.textContent).toContain('Castle');
  expect(container.textContent).toContain('View model');
});

it('cancels a card and preserves cancellation when an older refresh finishes', async () => {
  let finish!: (rows: never[]) => void;
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations')
    .mockResolvedValueOnce([job('stop')] as never)
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  vi.spyOn(GetGenerationApiService, 'cancelGeneration').mockResolvedValue();
  await act(async () => root.render(<Harness />));
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
  await act(async () => Array.from(container.querySelectorAll('button')).find(button => button.textContent?.includes('Cancel generation'))!.click());
  expect(container.textContent).toContain('Generation cancelled');
  expect(Array.from(container.querySelectorAll('button')).some(button => button.textContent?.includes('Cancel generation'))).toBe(false);
  await act(async () => finish([job('stop')] as never));
  expect(activity.generations[0].status).toBe('cancelled');
  expect(container.querySelector('.brick-build-scene')).toBeNull();
});

it.each([
  { preview_image_url: '/preview.png', processed_image_url: '/processed.png', external_image_url: '/reference.png', expected: '/preview.png' },
  { preview_image_url: '/preview.png', processed_image_url: null, external_image_url: null, expected: '/preview.png' },
  { preview_image_url: null, processed_image_url: '/processed.png', external_image_url: '/reference.png', expected: '/processed.png' },
  { preview_image_url: null, processed_image_url: null, external_image_url: '/reference.png', expected: '/reference.png' },
  { preview_image_url: null, processed_image_url: null, external_image_url: null, expected: '/existing.png' },
])('shows the best available image when a generation completes: $expected', async ({ expected, ...images }) => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations')
    .mockResolvedValueOnce([{ ...job('preview'), external_image_url: '/existing.png' }] as never)
    .mockResolvedValue([]);
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    generation_id: 'preview', status: 'completed', prompt: 'A limo', ...images,
  } as never);
  await act(async () => root.render(<Harness />));
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
  if (!images.preview_image_url) {
    expect(container.querySelector('[aria-label="Loading model preview"]')).not.toBeNull();
    await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  }
  expect(container.textContent).toContain('Ready to build');
  expect(container.querySelector('article img')?.getAttribute('src')).toBe(expected);
});

it('polls a completed generation until its delayed preview arrives', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration')
    .mockResolvedValueOnce({ status: 'completed', prompt: 'A limo', preview_image_url: null } as never)
    .mockResolvedValue({ status: 'completed', prompt: 'A limo', preview_image_url: '/limo.png' } as never);
  localStorage.setItem('pending_generations:v2:user', JSON.stringify([job('delayed')]));
  await act(async () => root.render(<Harness />));
  expect(container.querySelector('[aria-label="Loading model preview"]')).not.toBeNull();
  expect(container.textContent).toContain('View model');
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
  expect(container.querySelector('article img')?.getAttribute('src')).toBe('/limo.png');
  expect(container.querySelector('[aria-label="Loading model preview"]')).toBeNull();
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  expect(get).toHaveBeenCalledTimes(2);
});

it('stops waiting after 60 seconds even when preview requests fail', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  const get = vi.spyOn(GetGenerationApiService, 'getGeneration')
    .mockResolvedValueOnce({ status: 'completed', prompt: 'A limo' } as never)
    .mockRejectedValue(new Error('offline'));
  localStorage.setItem('pending_generations:v2:user', JSON.stringify([job('timeout')]));
  await act(async () => root.render(<Harness />));
  await act(async () => { await vi.advanceTimersByTimeAsync(60_000); });
  expect(container.querySelector('[aria-label="Loading model preview"]')).toBeNull();
  expect(container.textContent).toContain('Preview unavailable');
  expect(container.textContent).toContain('View model');
  const calls = get.mock.calls.length;
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  expect(get).toHaveBeenCalledTimes(calls);
});

it('keeps submitted jobs during refresh, retries network errors, and cancels on unmount', async () => {
  let finish!: (rows: never[]) => void;
  const fetchJobs = vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations')
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockRejectedValueOnce(new Error('offline')).mockResolvedValue([]);
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({ status: 'processing' } as never);
  await act(async () => root.render(<Harness />));
  act(() => activity.trackGeneration(job('new')));
  await act(async () => finish([]));
  expect(container.textContent).toContain('Build new');
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
  expect(container.textContent).toContain('Retrying');
  expect(container.textContent).toContain('Build new');
  let finishPending!: (rows: never[]) => void;
  fetchJobs.mockImplementationOnce(() => new Promise(resolve => { finishPending = resolve; }));
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  const signal = fetchJobs.mock.calls[2][1]!;
  expect(signal.aborted).toBe(false);
  act(() => root.unmount());
  expect(signal.aborted).toBe(true);
  await act(async () => finishPending([]));
  await vi.advanceTimersByTimeAsync(10_000);
  expect(fetchJobs).toHaveBeenCalledTimes(3);
  root = createRoot(container);
});

it('waits for auth and clears another account’s cards', async () => {
  const fetchJobs = vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations')
    .mockResolvedValueOnce([job('private')] as never).mockResolvedValue([]);
  await act(async () => root.render(<Harness enabled={false} />));
  expect(fetchJobs).not.toHaveBeenCalled();
  await act(async () => root.render(<Harness />));
  expect(container.textContent).toContain('Build private');
  await act(async () => root.render(<Harness owner="other" />));
  expect(container.textContent).not.toContain('Build private');
});

it('never restores legacy guest rows that may belong to another visitor', async () => {
  localStorage.setItem('pending_generations:anonymous', JSON.stringify([job('leaked')]));
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  const status = vi.spyOn(GetGenerationApiService, 'getGeneration');
  await act(async () => root.render(<Harness owner="anonymous" />));
  expect(container.textContent).not.toContain('leaked');
  expect(activity.generations).toEqual([]);
  expect(status).not.toHaveBeenCalled();
});

it('uses the saved title in preview cards when a processing job completes', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations')
    .mockResolvedValueOnce([job('named')] as never).mockResolvedValue([]);
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({
    generation_id: 'named', status: 'completed', prompt: 'a dachshund in sunglasses, standing on a lawn',
    name: 'Sunny Dachshund', preview_image_url: '/preview.png',
  } as never);
  await act(async () => root.render(<Harness />));
  await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
  expect(container.querySelector('h3')?.textContent).toBe('Sunny Dachshund');
  expect(activity.generations[0].prompt).toContain('standing on a lawn');
});

it('recovers a cancelled Nova build and resumes the saved session without keeping a duplicate card', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.mocked(GetUserGenerationsApiService.getResumableNovaGenerations).mockResolvedValue([
    { ...job('cottage'), endpoint: 'novaToBricks', status: 'cancelled' },
  ] as never);
  const resume = vi.spyOn(NovaToBricksApiService, 'edit').mockResolvedValue({ generation_id: 'continued' } as never);
  await act(async () => root.render(<Harness />));
  expect(container.textContent).toContain('Generation cancelled');
  const button = [...container.querySelectorAll('button')].find(b => b.textContent === 'Resume build')!;
  await act(async () => button.click());
  expect(resume).toHaveBeenCalledWith('cottage', expect.stringContaining('saved conversation and workspace'),
    undefined, undefined, expect.objectContaining({ buildingAgent: 'nova' }));
  expect(activity.generations.map(row => row.id)).toEqual(['continued']);
  expect(activity.generations[0].status).toBe('started');
});

it('keeps resumable Nova failures in the owner cache when leaving and returning', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  await act(async () => root.render(<Harness />));
  act(() => activity.trackGeneration({ id: 'cottage', prompt: 'Cottage', endpoint: 'novaToBricks', status: 'failed' }));
  expect(JSON.parse(localStorage.getItem('pending_generations:v2:user')!)[0].id).toBe('cottage');
  act(() => root.unmount());
  root = createRoot(container);
  await act(async () => root.render(<Harness />));
  expect(container.querySelector('section')).toBeNull();
});

it('hides failed cards and the empty landing section, including restored Nova failures', async () => {
  await act(async () => root.render(<GenerationActivityList generations={[
    { ...job('failed-nova'), status: 'failed', endpoint: 'novaToBricks',
      errorMessage: 'Nova session or artifact is unavailable. Check the runtime data volume.' },
  ]} error={null} onOpen={open} onResumed={vi.fn()} />));
  expect(container.querySelector('section')).toBeNull();
});

it.each(['processing', 'completed'])('opens the %s model from the card link and records the interaction', async status => {
  await act(async () => root.render(<GenerationActivityList generations={[
    {id: 'card/id', name: 'Sunny Dog', prompt: 'Dog', status, imageUrl: '/dog.png'},
  ]} error={null} onOpen={open} />));
  const link = container.querySelector('article a') as HTMLAnchorElement;
  expect(link.textContent).toBe('Sunny Dog');
  expect(link.getAttribute('href')).toBe('/?id=card%2Fid');
  expect(link.className).toContain('after:inset-0');
  act(() => link.click());
  expect(open).toHaveBeenCalledOnce();
  expect(open).toHaveBeenCalledWith('card/id');
  expect(posthog.capture).toHaveBeenCalledWith('landing_generation_opened', {generation_id: 'card/id', status});
});

it('keeps the pulsing View model button usable without opening the model twice', async () => {
  await act(async () => root.render(<GenerationActivityList generations={[
    {id: 'ready', prompt: 'Sunny Dog', status: 'completed'},
  ]} error={null} onOpen={open} />));
  const button = container.querySelector('button')!;
  expect(button.textContent).toBe('View model');
  expect(button.classList.contains('generation-view-model-pulse')).toBe(true);
  act(() => button.click());
  expect(open).toHaveBeenCalledOnce();
});

it('cancels an active card without navigating to its model', async () => {
  const cancelled = vi.fn();
  const cancel = vi.spyOn(GetGenerationApiService, 'cancelGeneration').mockResolvedValue();
  await act(async () => root.render(<GenerationActivityList generations={[
    {id: 'cancel-card', prompt: 'Sunny Dog', status: 'processing'},
  ]} error={null} onOpen={open} onCancelled={cancelled} />));
  await act(async () => Array.from(container.querySelectorAll('button')).find(button => button.textContent?.includes('Cancel generation'))!.click());
  expect(cancel).toHaveBeenCalledWith('cancel-card');
  expect(cancelled).toHaveBeenCalledWith('cancel-card');
  expect(open).not.toHaveBeenCalled();
});

it.each(['failed', 'cancelled'])('does not link a %s card to an unavailable model', async status => {
  await act(async () => root.render(<GenerationActivityList generations={[
    {id: 'unavailable', prompt: 'Sunny Dog', status},
  ]} error={null} onOpen={open} />));
  expect(container.querySelector('a')).toBeNull();
  expect(container.querySelector('button')).toBeNull();
});

it('carries the final stored duration from polling to the completed landing card', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  vi.spyOn(GetGenerationApiService, 'getGeneration').mockResolvedValue({generation_id: 'timed', status: 'completed',
    preview_image_url: '/fish.png', generation_duration_seconds: 125} as never);
  await act(async () => root.render(<Harness />));
  act(() => activity.trackGeneration({...job('timed'), createdAt: '2026-10-01'}));
  await act(async () => vi.advanceTimersByTimeAsync(5000));
  expect(container.querySelector('article')?.textContent).toContain('Generation time: 2m 5s');
  expect(container.textContent).not.toContain('Building for');
});


it('dismisses cancelled cards across refreshes and return visits without deleting the generation', async () => {
  vi.spyOn(GetUserGenerationsApiService, 'getProcessingGenerations').mockResolvedValue([]);
  const cancelled = { ...job('old'), status: 'cancelled', endpoint: 'novaToBricks' };
  vi.spyOn(GetUserGenerationsApiService, 'getResumableNovaGenerations').mockResolvedValue([cancelled] as any);
  await act(async () => root.render(<Harness />));
  const dismiss = container.querySelector('[aria-label="Dismiss Build old"]') as HTMLButtonElement;
  expect(dismiss).not.toBeNull();
  await act(async () => dismiss.click());
  expect(container.textContent).not.toContain('Build old');
  expect(posthog.capture).toHaveBeenCalledWith('landing_generation_dismissed', { generation_id: 'old', status: 'cancelled' });
  await act(async () => root.unmount());
  root = createRoot(container);
  await act(async () => root.render(<Harness />));
  expect(container.textContent).not.toContain('Build old');
});

it('does not dismiss a running generation', async () => {
  await act(async () => root.render(<Harness />));
  await act(async () => activity.trackGeneration(job('running')));
  expect(container.querySelector('[aria-label="Dismiss Build running"]')).toBeNull();
  await act(async () => activity.dismissGeneration('running'));
  expect(activity.generations.some(row => row.id === 'running')).toBe(true);
});

it('opens recoverable Nova drafts and offers their failed checks', async () => {
  await act(async () => root.render(<GenerationActivityList generations={[
    { ...job('draft'), status: 'failed', endpoint: 'novaToBricks', isUnverifiedDraft: true,
      errorMessage: 'Instruction verification failed. Download the unverified draft and its failed checks.' },
  ]} error={null} onOpen={open} />));
  expect(container.textContent).toContain('Download draft and failed checks');
  expect(container.textContent).toContain('its parts list, and the checks that failed');
  const view = Array.from(container.querySelectorAll('button')).find(button => button.textContent === 'View model');
  expect(view).toBeDefined();
  await act(async () => view!.click());
  expect(open).toHaveBeenCalledWith('draft');
});
