import { prepareImageUpload } from './prepareImageUpload';

export const MAX_REFERENCE_PHOTOS = 4;

export interface ReferencePhoto {
  imageBase64: string;
  imageMediaType: string;
}

export interface PhotoPreview {
  url: string;
  name: string;
}

export function prepareReferencePhoto(file: File): Promise<File> {
  // Four photos plus base64 overhead must fit in the sign-in draft.
  return prepareImageUpload(file, { maxDimension: 1152, maxBytes: 900 * 1024 });
}

export function encodeReferencePhoto(file: File): Promise<ReferencePhoto> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result !== 'string') {
        reject(new Error('Unable to read this image.'));
        return;
      }
      resolve({ imageBase64: reader.result.split(',')[1], imageMediaType: file.type });
    };
    reader.onerror = () => reject(new Error('Unable to read this image.'));
    reader.readAsDataURL(file);
  });
}

export function referencePhotoPayload(referencePhotos?: ReferencePhoto[]) {
  return referencePhotos?.length ? referencePhotos.map(photo => ({
    image_base64: photo.imageBase64,
    image_media_type: photo.imageMediaType,
  })) : undefined;
}

export function buildPhotoOptions(photos: ReferencePhoto[]) {
  return photos.length > 1 ? { referencePhotos: photos } : photos[0];
}
