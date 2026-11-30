import React from 'react';
import { X } from 'lucide-react';
import type { PhotoPreview } from '../utils/referencePhotos';

export function AdditionalPhotoPreviews({ photos, busy, onRemove }: {
  photos: PhotoPreview[];
  busy: boolean;
  onRemove: (index: number) => void;
}) {
  if (!photos.length) return null;
  return <div className="flex flex-wrap gap-2 px-3 pb-3">
    {photos.map(({ url, name }, index) => <div key={url} className="relative w-20 max-w-full">
      <img src={url} alt="Uploaded preview" className="h-20 w-full rounded-md object-cover" />
      <button type="button" aria-label={`Remove image ${name}`} onClick={() => onRemove(index)} disabled={busy}
        className="absolute right-0 top-0 inline-flex h-9 w-9 items-center justify-center rounded-full border border-slate-200 bg-white text-slate-500 hover:text-red-500 disabled:opacity-50">
        <X size={16} aria-hidden="true" />
      </button>
    </div>)}
  </div>;
}
