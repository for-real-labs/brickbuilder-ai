import { startPolling } from '../utils/polling';
import { getGuestSession } from '../utils/guestSession';
import { inProcessAgent, type InProcessAgent } from '../utils/buildingAgents';
import { useCallback, useEffect, useRef, useState } from 'react';
import { GetGenerationApiService } from '../services/getGenerationApi';
import { GetUserGenerationsApiService } from '../services/getUserGenerationsApi';

export interface GenerationActivity {
  id: string;
  prompt: string;
  name?: string | null;
  status: string;
  endpoint?: string;
  buildingAgent?: InProcessAgent | null;
  createdAt?: string;
  durationSeconds?: number | null;
  imageUrl?: string;
  errorMessage?: string;
  isUnverifiedDraft?: boolean;
  isValidation?: boolean;
  previewWaitUntil?: number;
}

export const isPreviewPending = (row: GenerationActivity) =>
  row.status === 'completed' && !!row.previewWaitUntil && row.previewWaitUntil > Date.now();

const PREVIEW_WAIT_MS = 60_000;

export const isGenerationActive = (status: string) =>
  ['queued', 'started', 'processing', 'ldr_processing', 'resizing'].includes(status);

const storageKey = (owner: string) => `pending_generations:${owner}`;
const dismissedKey = (owner: string) => `dismissed_generations:${owner}`;
function restoreDismissed(owner: string): Set<string> {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(dismissedKey(owner)) || '[]');
    return new Set(Array.isArray(value) ? value.filter((id): id is string => typeof id === 'string') : []);
  } catch { return new Set(); }
}
const keepActivity = (row: GenerationActivity) => isGenerationActive(row.status) || isPreviewPending(row)
  || row.isUnverifiedDraft || (row.endpoint === 'novaToBricks' && !inProcessAgent(row.buildingAgent) && ['failed', 'cancelled'].includes(row.status));

function restore(owner: string): GenerationActivity[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(storageKey(owner)) || '[]');
    return Array.isArray(value) ? value.filter((row): row is GenerationActivity =>
      row && typeof row.id === 'string' && typeof row.prompt === 'string' && keepActivity(row),
    ) : [];
  } catch {
    return [];
  }
}

function persist(owner: string, rows: GenerationActivity[]) {
  try {
    localStorage.setItem(storageKey(owner), JSON.stringify(rows.filter(keepActivity)));
  } catch { /* Status recovery through the API still works without browser storage. */ }
}

export function useGenerationActivity(owner: string, authToken: string | undefined, enabled: boolean) {
  // Version the cache so IDs previously leaked into guest storage are discarded.
  owner = `v2:${authToken ? owner : `guest:${getGuestSession()}`}`;
  const [generations, setGenerations] = useState<GenerationActivity[]>([]);
  const [error, setError] = useState<string | null>(null);
  const rows = useRef<GenerationActivity[]>([]);
  const refreshPolling = useRef<(() => void) | null>(null);
  const currentOwner = useRef(owner);
  const dismissed = useRef(restoreDismissed(owner));

  const dismissGeneration = useCallback((id: string) => {
    if (currentOwner.current !== owner) return;
    const row = rows.current.find(row => row.id === id);
    if (!row || isGenerationActive(row.status)) return;
    dismissed.current.add(id);
    try { localStorage.setItem(dismissedKey(owner), JSON.stringify([...dismissed.current])); } catch { /* Keep dismissal for this visit. */ }
    rows.current = rows.current.filter(row => row.id !== id);
    persist(owner, rows.current);
    setGenerations(rows.current);
  }, [owner]);

  useEffect(() => {
    if (!enabled) return;
    const deadlines = generations.filter(isPreviewPending).map(row => row.previewWaitUntil!);
    if (!deadlines.length) return;
    // This timer is independent of network requests, which may themselves stall.
    const timeout = setTimeout(() => {
      persist(owner, rows.current);
      setGenerations([...rows.current]);
    }, Math.max(0, Math.min(...deadlines) - Date.now()));
    return () => clearTimeout(timeout);
  }, [generations, owner, enabled]);

  const trackGeneration = useCallback((generation: GenerationActivity, replacesId?: string) => {
    if (currentOwner.current !== owner) return;
    rows.current = [generation, ...rows.current.filter(row => row.id !== generation.id && row.id !== replacesId)];
    persist(owner, rows.current);
    setGenerations(rows.current);
    refreshPolling.current?.();
  }, [owner]);

  useEffect(() => {
    let recoveredResumable = false;
    if (currentOwner.current !== owner || rows.current.length === 0) {
      dismissed.current = restoreDismissed(owner);
      rows.current = restore(owner).filter(row => !dismissed.current.has(row.id));
      currentOwner.current = owner;
    }
    setGenerations(rows.current);
    setError(null);
    if (!enabled) return;

    const refresh = async (signal: AbortSignal) => {
      try {
        const recovery = !recoveredResumable
          ? GetUserGenerationsApiService.getResumableNovaGenerations(authToken, signal).catch(() => [])
          : Promise.resolve([]);
        recoveredResumable = true;
        const [active, resumable] = await Promise.all([
          GetUserGenerationsApiService.getProcessingGenerations(authToken, signal), recovery,
        ]);
        if (signal.aborted) return;
        const activeIds = new Set(active.map(row => row.id));
        // Jobs absent from the active list may have completed while this page
        // was closed. Keep their result cards so the user can open each model.
        const missing = rows.current.filter(row => (isGenerationActive(row.status) || isPreviewPending(row)) && !activeIds.has(row.id));
        const settled = await Promise.allSettled(missing.map(async row => {
          const status = await GetGenerationApiService.getGeneration(row.id, signal);
          const previewWaitUntil = status.status === 'completed' && !status.preview_image_url
            ? row.previewWaitUntil ?? Date.now() + PREVIEW_WAIT_MS : undefined;
          return { ...row, status: status.status, prompt: status.prompt || row.prompt, name: status.name || row.name,
            createdAt: status.created_at || row.createdAt,
            durationSeconds: status.generation_duration_seconds ?? row.durationSeconds,
            previewWaitUntil,
            imageUrl: status.preview_image_url || status.processed_image_url || status.external_image_url || row.imageUrl,
            buildingAgent: status.building_agent ?? row.buildingAgent,
            isUnverifiedDraft: status.is_unverified_draft,
            isValidation: Boolean(status.validation_source_id),
            errorMessage: status.error_message || undefined };
        }));
        if (signal.aborted) return;
        const updates = new Map<string, GenerationActivity>([...resumable, ...active].map(row => [row.id, {
          durationSeconds: row.generation_duration_seconds,
          id: row.id, prompt: row.prompt, name: row.name, status: row.status, endpoint: row.endpoint,
          buildingAgent: inProcessAgent(row.model_used_3d),
          createdAt: row.created_at || rows.current.find(saved => saved.id === row.id)?.createdAt,
          imageUrl: row.preview_image_url || row.processed_image_url || row.external_image_url,
          errorMessage: row.error_message,
          isUnverifiedDraft: row.is_unverified_draft,
          isValidation: Boolean(row.validation_source_id),
        }]));
        for (const result of settled) {
          if (result.status === 'fulfilled') updates.set(result.value.id, result.value);
        }
        // A refresh started before cancellation must not revive a stopped card.
        for (const row of rows.current) {
          if (row.status === 'cancelled') updates.set(row.id, row);
        }
        // Read the latest rows here so a job submitted during a refresh isn't lost.
        rows.current = [...updates.values(), ...rows.current.filter(row => !updates.has(row.id))]
          .filter(row => !dismissed.current.has(row.id));
        persist(owner, rows.current);
        setGenerations(rows.current);
        setError(settled.some(result => result.status === 'rejected')
          ? 'Some statuses could not be refreshed. Retrying…' : null);
        return rows.current.some(row => isGenerationActive(row.status) || isPreviewPending(row)) ? 5_000 : 60_000;
      } catch (error) {
        if (!signal.aborted) setError('Unable to refresh generations. Retrying…');
        throw error;
      }
    };
    const polling = startPolling(refresh, { intervalMs: 5_000 });
    refreshPolling.current = polling.refresh;
    return () => {
      refreshPolling.current = null;
      polling.stop();
    };
  }, [owner, authToken, enabled]);

  return { generations: enabled && currentOwner.current === owner ? generations : [], error, trackGeneration, dismissGeneration };
}
