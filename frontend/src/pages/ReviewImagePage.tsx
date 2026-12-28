import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';

/** Resolve a permanent review link with the current session, without a public storage URL. */
export default function ReviewImagePage() {
  const { generationId, image } = useParams();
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

  return (
    <main className="flex min-h-screen items-center justify-center bg-neutral-950 p-4 text-white">
      {view?.key !== key ? <p>Loading review image…</p> : view.url
        ? <img src={view.url} className="max-h-[95vh] max-w-full object-contain" alt="Generation review" />
        : <p>This image is unavailable. Sign in as the model owner and reopen the link.</p>}
    </main>
  );
}
