import { useEffect, useState } from 'react';
import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';

export function useReviewImage(generationId?: string, image?: string) {
  const [view, setView] = useState<{ key: string, url?: string }>();
  const key = `${generationId}/${image}`;

  useEffect(() => {
    let url: string | undefined;
    const controller = new AbortController();
    const { signal } = controller;
    async function load() {
      if (!generationId || !image) return;
      const path = `/generation/${encodeURIComponent(generationId)}/review-images/${encodeURIComponent(image)}`;
      const response = await authenticatedApiFetch(BUILDER_API_BASE_URL + path, { signal, cache: 'no-store' });
      if (!response.ok) throw new Error('Unavailable');
      const data = await response.blob();
      if (!signal.aborted) {
        url = URL.createObjectURL(data);
        setView({ key, url });
      }
    }
    void load().catch(() => {
      if (!signal.aborted) setView({ key });
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [generationId, image, key]);

  return view?.key === key ? view : undefined;
}
