import { apiFetch } from './apiFetch';
import type { PartsInventory } from './partsInventoryApi';
import { BUILDER_API_BASE_URL } from './pipAgentApi';
import { encodeReferencePhoto, referencePhotoPayload } from '../utils/referencePhotos';

export class SuggestionLimitError extends Error {}

export type PipIdea = {
  category: 'building' | 'vehicle' | 'animal' | 'variation';
  title: string;
  prompt: string;
};
export type SuggestionInput = {
  prompt: string;
  photos: File[];
  inventory: PartsInventory | null;
  token?: string;
};

export async function streamIdeas({ prompt, photos, inventory, token }: SuggestionInput, recent: string[],
  signal: AbortSignal, onPage: (page: PipIdea[]) => void) {
  const images = await Promise.all(photos.map(encodeReferencePhoto));
  signal.throwIfAborted();
  const response = await apiFetch(`${BUILDER_API_BASE_URL}/build-buddy/suggestions`, {
    method: 'POST', signal, cache: 'no-store',
    headers: { 'Content-Type': 'application/json', ...(token && { Authorization: `Bearer ${token}` }) },
    body: JSON.stringify({
      prompt: prompt.trim(), recent, reference_images: referencePhotoPayload(images),
      parts_inventory: inventory ? { name: inventory.name, source: inventory.source, parts: inventory.parts } : undefined,
    }),
  });
  if (response.status === 429) throw new SuggestionLimitError();
  if (!response.ok || !response.body) throw new Error('Couldn’t load ideas. Please try again.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let pages = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const rows = buffer.split('\n');
      buffer = done ? '' : rows.pop()!;
      for (const row of rows) {
        if (!row.trim()) continue;
        const page = JSON.parse(row);
        if (!Array.isArray(page) || page.length !== 3 || !page.every(idea =>
          ['building', 'vehicle', 'animal', 'variation'].includes(idea?.category)
          && typeof idea.title === 'string' && typeof idea.prompt === 'string')) continue;
        onPage(page);
        pages++;
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
  if (!pages) throw new Error('Couldn’t load ideas. Please try again.');
}
