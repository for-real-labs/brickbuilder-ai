import { useRef, useState } from 'react';
import posthog from 'posthog-js';
import { GetGenerationApiService } from '../services/getGenerationApi';
import { isLocalDevelopment } from '../services/localProvidersApi';

type Destination = 'view' | 'order';
const MODEL_TRANSFER_URL = 'https://brickai-backend-production.up.railway.app/local-order/model';

export function useLocalModelTransfer(generationId: string | null | undefined) {
  const local = isLocalDevelopment();
  const current = useRef(generationId);
  current.current = generationId;
  const inFlight = useRef<string | null>(null);
  const [pending, setPending] = useState<{ id: string; destination: Destination } | null>(null);
  const [failure, setFailure] = useState<{ id: string; message: string } | null>(null);

  async function openHostedModel(destination: Destination, name: string, geometry?: string | null) {
    if (!local || !generationId || inFlight.current === generationId) return;
    inFlight.current = generationId;
    setPending({ id: generationId, destination });
    setFailure(null);
    posthog.capture('local_model_handoff_clicked', { generation_id: generationId, destination });
    try {
      const model = geometry || (await GetGenerationApiService.getGeneration(generationId)).ldr_content;
      if (!model) throw new Error('The model is unavailable. Reload it and try again.');
      const body = new FormData();
      body.set('source_id', generationId);
      body.set('name', name.slice(0, 120));
      body.set('file', new Blob([model], { type: 'text/plain' }), 'model.ldr');
      const response = await fetch(MODEL_TRANSFER_URL, { method: 'POST', body, credentials: 'omit' });
      const data = await response.json().catch(() => null);
      if (!response.ok || !/^[a-f0-9-]{36}$/i.test(data?.generation_id ?? '')) {
        throw new Error(response.status === 409 ? 'The model is being transferred. Try again in a moment.'
          : 'Could not open the model on BrickBuilder.ai. Please try again.');
      }
      if (current.current !== generationId) return;
      const url = new URL(destination === 'order' ? '/order' : '/', 'https://brickbuilder.ai');
      url.searchParams.set('id', data.generation_id);
      if (destination === 'view') url.searchParams.set('exact', '1');
      window.location.assign(url);
    } catch (cause) {
      if (current.current === generationId) {
        setFailure({ id: generationId, message: cause instanceof Error ? cause.message : 'Could not open BrickBuilder.ai.' });
        posthog.capture('local_model_handoff_failed', { generation_id: generationId, destination });
      }
    } finally {
      if (inFlight.current === generationId) inFlight.current = null;
      setPending(previous => previous?.id === generationId ? null : previous);
    }
  }

  return { local, openHostedModel, pending: pending && pending.id === generationId ? pending.destination : null,
    error: failure && failure.id === generationId ? failure.message : null };
}
