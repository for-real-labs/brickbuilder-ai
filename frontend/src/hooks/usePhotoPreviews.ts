import { useEffect, useState } from 'react';
import type { PhotoPreview } from '../utils/referencePhotos';

export function usePhotoPreviews(photos: File[]) {
  const [previews, setPreviews] = useState<PhotoPreview[]>([]);
  useEffect(() => {
    const urls = photos.map(file => ({ url: URL.createObjectURL(file), name: file.name }));
    setPreviews(urls);
    return () => urls.forEach(photo => URL.revokeObjectURL(photo.url));
  }, [photos]);
  return previews;
}
