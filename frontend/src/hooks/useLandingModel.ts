import { useCallback, useEffect, useRef, useState } from 'react';
import posthog from 'posthog-js';
import { GenerationNotFoundError, GetGenerationApiService, type GetGenerationResponse } from '../services/getGenerationApi';
import { LdrToMpdApiService } from '../services/ldrToMpdApi';
import { startPolling } from '../utils/polling';

export interface LandingModel {
  generation: GetGenerationResponse;
  content: string;
}

export async function loadLandingModelContent(generation: GetGenerationResponse, authToken: string | undefined, signal: AbortSignal) {
  if (generation.mpd_url && (!generation.is_unverified_draft || !generation.ldr_content)) {
    try {
      const response = await fetch(generation.mpd_url, { signal });
      if (response.ok) {
        const content = await response.text();
        if (content) return content;
      }
    } catch (error) { if (signal.aborted) throw error; }
  }
  if (generation.ldr_content) {
    const converted = await LdrToMpdApiService.convertLdrToMpd(generation.ldr_content, generation.name || generation.prompt || 'My model', authToken, signal);
    if (converted.mpd_content) return converted.mpd_content;
  }
  throw new Error('The model could not be loaded. Retrying…');
}

/** Loads a selected build while retaining the previous geometry during an edit. */
export function useLandingModel(owner: string, authToken?: string, requestedId?: string | null) {
  const storageKey = `brickbuilder.landing-model:${owner}`;
  const [targetId, setTargetId] = useState<string | null>(null);
  const [loadVersion, setLoadVersion] = useState(0);
  const [model, setModel] = useState<LandingModel | null>(null);
  const [pending, setPending] = useState(false);
  const [pendingValidation, setPendingValidation] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const revision = useRef(0);
  const selection = useRef<{ storageKey: string; id: string | null } | null>(null);
  const open = useCallback((id: string, retainModel = false, silent = false) => {
    selection.current = { storageKey, id };
    try { sessionStorage.setItem(storageKey, id); } catch { /* The viewer works without storage. */ }
    revision.current++;
    if (!retainModel) setModel(null);
    setError(null);
    setPending(false);
    setPendingValidation(false);
    setBusy(!silent);
    setTargetId(id);
    setLoadVersion(current => current + 1);
  }, [storageKey]);
  const reset = useCallback(() => {
    selection.current = { storageKey, id: null };
    try { sessionStorage.removeItem(storageKey); } catch { /* Keep the reset for this visit. */ }
    revision.current++;
    setPending(false);
    setPendingValidation(false);
    setTargetId(null);
    setModel(null);
    setBusy(false);
    setError(null);
  }, [storageKey]);
  const rename = useCallback((id: string, name: string) => {
    setModel(current => current?.generation.generation_id === id
      ? { ...current, generation: { ...current.generation, name } } : current);
  }, []);
  useEffect(() => {
    // A plain landing visit starts fresh. Only explicit model links restore a viewer.
    const id = requestedId || null;
    if (selection.current?.storageKey === storageKey && selection.current.id === id) return;
    selection.current = { storageKey, id };
    if (requestedId) {
      try { sessionStorage.setItem(storageKey, requestedId); } catch { /* Deep links work without storage. */ }
    } else {
      try { sessionStorage.removeItem(storageKey); } catch { /* Ignore a stale workspace when storage is unavailable. */ }
    }
    revision.current++;
    setTargetId(id);
    setModel(null);
    setPending(false);
    setPendingValidation(false);
    setBusy(Boolean(id));
    setError(null);
    setLoadVersion(current => current + 1);
  }, [storageKey, requestedId]);

  useEffect(() => {
    if (!targetId) return;
    const currentRevision = revision.current;
    let settled = false;
    const polling = startPolling(async signal => {
      if (settled) return;
      try {
        const generation = await GetGenerationApiService.getGeneration(targetId, signal);
        if (signal.aborted || revision.current !== currentRevision) return;
        const active = ['queued', 'started', 'processing', 'ldr_processing', 'resizing'].includes(generation.status);
        setPending(active);
        setPendingValidation(active && Boolean(generation.validation_source_id));
        if ((generation.status === 'failed' || generation.status === 'cancelled') && !generation.is_unverified_draft) {
          settled = true;
          polling.stop();
          setBusy(false);
          setError(generation.error_message || (generation.status === 'cancelled'
            ? 'This build was cancelled.' : 'Unable to finish this build.'));
          return;
        }
        if (generation.status !== 'completed' && !generation.is_unverified_draft) return;
        const content = await loadLandingModelContent(generation, authToken, signal);
        if (signal.aborted || revision.current !== currentRevision) return;
        settled = true;
        polling.stop();
        setModel({ generation, content });
        setBusy(false);
        setError(null);
        posthog.capture('landing_model_viewed', { generation_id: targetId, endpoint: generation.endpoint });
      } catch (error) {
        if (signal.aborted || revision.current !== currentRevision) return;
        if (error instanceof GenerationNotFoundError) {
          settled = true;
          polling.stop();
          setBusy(false);
          setPending(false);
          setPendingValidation(false);
          setError(error.message);
          return;
        }
        setError(null); // A temporary read failure must not replace an active build with a failure message.
        throw error;
      }
    }, { intervalMs: 5000 });
    return polling.stop;
  }, [targetId, authToken, loadVersion]);

  return { targetId, model, busy, pending, pendingValidation, error, open, reset, rename };
}
