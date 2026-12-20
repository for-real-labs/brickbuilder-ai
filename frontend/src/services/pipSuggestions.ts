import { apiFetch } from './apiFetch';
import type { PartsInventory } from './partsInventoryApi';
import { BUILDER_API_BASE_URL } from './pipAgentApi';
import { encodeReferencePhoto, referencePhotoPayload } from '../utils/referencePhotos';

export class SuggestionError extends Error {
  constructor(readonly status: number) { super('Couldn’t load ideas.'); }
}

export type PipIdea = {
  category: 'building' | 'vehicle' | 'animal' | 'variation';
  title: string;
  prompt: string;
  preview_failed?: true;
  png?: string;
  ldr?: string;
};
export type SuggestionInput = {
  prompt: string;
  photos: File[];
  inventory: PartsInventory | null;
  token?: string;
};

export const ideaPrice = (inventory: SuggestionInput['inventory']) => inventory ? 10 : 5;

export async function getIdeas({ prompt, photos, inventory, token }: SuggestionInput, recent: string[],
  requestId: string, signal: AbortSignal): Promise<PipIdea[]> {
  const images = await Promise.all(photos.map(encodeReferencePhoto));
  signal.throwIfAborted();
  const response = await apiFetch(`${BUILDER_API_BASE_URL}/build-buddy/suggestions`, {
    method: 'POST', signal, cache: 'no-store',
    headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) },
    body: JSON.stringify({
      request_id: requestId, credits: ideaPrice(inventory), accept_partial: true,
      prompt: prompt.trim(), recent, reference_images: referencePhotoPayload(images),
      parts_inventory: inventory ? { name: inventory.name, source: inventory.source, parts: inventory.parts } : undefined,
    }),
  });
  if (!response.ok) throw new SuggestionError(response.status);
  const { ideas, credits } = await response.json();
  if (!Array.isArray(ideas) || ideas.length < 1 || ideas.length > (inventory ? 9 : 3) || !ideas.every(idea =>
    ['building', 'vehicle', 'animal', 'variation'].includes(idea?.category)
    && (idea.preview_failed === undefined || idea.preview_failed === true)
    && [idea.title, idea.prompt].every(value => typeof value === 'string' && value)
    && [idea.png, idea.ldr].every(value => (idea.preview_failed === true && value === undefined)
      || (typeof value === 'string' && value)))) {
    throw new SuggestionError(502);
  }
  if (credits) window.dispatchEvent(new Event('brickbuilder:credits-changed'));
  return ideas;
}
