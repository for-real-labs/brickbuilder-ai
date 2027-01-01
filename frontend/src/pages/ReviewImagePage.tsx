import React from 'react';
import { useParams } from 'react-router-dom';
import { useReviewImage } from './useReviewImage';

/** Resolve a permanent review link with the current session, without a public storage URL. */
export default function ReviewImagePage() {
  const { generationId, image } = useParams();
  const view = useReviewImage(generationId, image);
  return (
    <main className="flex min-h-screen items-center justify-center bg-neutral-950 p-4 text-white">
      {!view ? <p>Loading review image…</p> : view.url
        ? <img src={view.url} className="max-h-[95vh] max-w-full object-contain" alt="Generation review" />
        : <p>This image is unavailable. Sign in as the model owner and reopen the link.</p>}
    </main>
  );
}
