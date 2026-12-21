import React, { useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, ImagePlus, X } from 'lucide-react';
import posthog from 'posthog-js';
import { usePhotoPreviews } from '../hooks/usePhotoPreviews';
import { IMAGE_UPLOAD_ACCEPT } from '../utils/prepareImageUpload';
import { MAX_REFERENCE_PHOTOS, prepareReferencePhoto } from '../utils/referencePhotos';

type Props = {
  validation?: boolean;
  children?: React.ReactNode;
  prompt: string;
  photos: File[];
  onBack: () => void;
  onChoose: (text: string, photos: File[]) => void;
};

// Keep edits local so that the main composer stays untouched.
export function PromptPhotoEditor({ prompt, photos, onBack, onChoose, children, validation = false }: Props) {
  const eventPrefix = validation ? 'pip_validation' : 'landing_idea';
  const [text, setText] = useState(prompt);
  const [files, setFiles] = useState(photos);
  const previews = usePhotoPreviews(files);
  const picker = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function addPhotos(selected: File[]) {
    if (busy || !selected.length) return;
    const available = MAX_REFERENCE_PHOTOS - files.length;
    setBusy(true);
    const results = await Promise.allSettled(selected.slice(0, available).map(prepareReferencePhoto));
    const added = results.flatMap(result => result.status === 'fulfilled' ? [result.value] : []);
    const failure = results.find(result => result.status === 'rejected');
    setError(failure ? (failure.reason instanceof Error ? failure.reason.message : 'Unable to read this image.')
      : selected.length > available ? `You can use up to ${MAX_REFERENCE_PHOTOS} photos.` : '');
    setFiles(current => [...current, ...added]);
    setBusy(false);
    posthog.capture(`${eventPrefix}_photos_added`, { count: added.length, has_error: !!failure });
  }

  return <>
    <div className="pip-idea-editor" onDragEnter={event => event.stopPropagation()}
      onDragOver={event => { event.preventDefault(); event.stopPropagation(); }}
      onDrop={event => {
        event.preventDefault();
        event.stopPropagation();
        void addPhotos(Array.from(event.dataTransfer.files));
      }}>
      <textarea aria-label={validation ? 'Validation guidance' : 'Edit build prompt'} rows={3} maxLength={2000} value={text}
        placeholder={validation ? 'For example, keep the roof shape and reinforce the loose corners.' : 'Describe your build'}
        onPaste={event => {
          const images = Array.from(event.clipboardData.files).filter(file => file.type.startsWith('image/'));
          if (images.length) {
            event.preventDefault();
            event.stopPropagation();
            void addPhotos(images);
          }
        }} onChange={event => setText(event.target.value)}
        onBlur={() => {
          if (text !== prompt) posthog.capture(`${eventPrefix}_prompt_edited`, { prompt_length: text.length });
        }} />
      <div className="pip-idea-photos">
        <input hidden type="file" multiple accept={IMAGE_UPLOAD_ACCEPT} ref={picker} aria-label="Add reference photos"
          onChange={event => {
            void addPhotos(Array.from(event.target.files ?? []));
            event.target.value = '';
          }} />
        {previews.map(({ url, name }, index) => <button key={url} type="button" className="pip-idea-photo"
          aria-label={`Remove photo ${name}`} disabled={busy} onClick={() => {
            setFiles(current => current.filter((_, i) => i !== index));
            setError('');
            posthog.capture(`${eventPrefix}_photo_removed`, { position: index + 1 });
          }}>
          <img src={url} alt="" /><X size={16} aria-hidden="true" />
        </button>)}
        {files.length < MAX_REFERENCE_PHOTOS && <button type="button" className="pip-idea-add" disabled={busy}
          onClick={() => {
            posthog.capture(`${eventPrefix}_photo_picker_opened`);
            picker.current?.click();
          }}>
          <ImagePlus size={18} aria-hidden="true" />{busy ? 'Preparing…' : 'Add photo'}
        </button>}
      </div>
    </div>
    {error && <div className="pip-idea-error" role="alert">{error}</div>}
    {children}
    <div className="pip-idea-actions">
      <button type="button" onClick={onBack}>{validation ? 'Cancel' : <><ArrowLeft size={16} />Back</>}</button>
      <button type="button" className="pip-primary" disabled={busy || (!validation && !text.trim() && !files.length)}
        onClick={() => onChoose(text.trim(), files)}>{validation ? 'Start validation' : <>Choose this<ArrowRight size={16} /></>}</button>
    </div>
  </>;
}
