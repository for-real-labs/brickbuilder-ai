import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { CheckCircle2, Download, Loader2 } from 'lucide-react';
import posthog from 'posthog-js';
import { instructionsUrl } from '../utils/instructionLinks';
import type { BookletInput } from '../utils/booklet/createBooklet';

interface Props extends Pick<BookletInput, 'model' | 'names' | 'colors'> {
  content: string | null;
  generationId: string | null;
  localKey: string | null;
  embedded: boolean;
}
type Status = { phase: 'creating'; seconds: number; percent: number } | { phase: 'complete' | 'error' };

export function BookletExport({ model, content, names, colors, generationId, localKey, embedded }: Props) {
  const [status, setStatus] = useState<Status | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => {
    setStatus(null);
    return () => { controller.current?.abort(); controller.current = null; };
  }, [model]);
  useEffect(() => {
    if (status?.phase !== 'complete') return;
    const timer = window.setTimeout(() => setStatus(null), 15000);
    return () => window.clearTimeout(timer);
  }, [status?.phase]);

  async function download() {
    if (!content || controller.current) return;
    const job = new AbortController();
    controller.current = job;
    const start = performance.now();
    const properties = { generation_id: generationId, total_steps: model.steps.length, total_parts: model.parts.length, source: embedded ? 'landing' : 'instructions' };
    const initial = Math.ceil(3 + model.parts.length * 0.008 + model.steps.length * 0.22);
    setStatus({ phase: 'creating', percent: 0, seconds: initial });
    posthog.capture('instructions_download_full_pdf_clicked', properties);
    try {
      const url = generationId ? new URL(instructionsUrl(generationId, window.location.origin))
        : new URL('/instructions', window.location.origin);
      if (!generationId && localKey) url.searchParams.set('local', localKey);
      const { createBooklet } = await import('../utils/booklet/createBooklet');
      job.signal.throwIfAborted();
      let last = performance.now();
      let perItem = 0.22;
      await createBooklet({
        model, content, colors, names, url: url.href, signal: job.signal,
        progress(done, total) {
          if (job.signal.aborted) return;
          const now = performance.now();
          if (done > 1) perItem = perItem * 0.8 + ((now - last) / 1000) * 0.2;
          last = now;
          const seconds = done > 1 ? Math.max(1, Math.ceil(perItem * (total - done))) : initial;
          setStatus({ phase: 'creating', percent: Math.round(100 * done / total), seconds });
        },
      });
      if (job.signal.aborted) return;
      setStatus({ phase: 'complete' });
      posthog.capture('instructions_booklet_downloaded', { ...properties, duration_ms: Math.round(performance.now() - start) });
    } catch {
      if (job.signal.aborted) return;
      setStatus({ phase: 'error' });
      posthog.capture('instructions_booklet_export_failed', properties);
    } finally {
      if (controller.current === job) controller.current = null;
    }
  }

  return <>
    <button type="button" className="instructions-heading-button booklet-export-button" title="Export instructions as a PDF booklet"
      disabled={!content || status?.phase === 'creating'} onClick={download}>
      <Download size={15} aria-hidden="true" />Export
    </button>
    {status && createPortal(<div className="booklet-status" role={status.phase === 'error' ? 'alert' : 'status'}>
      {status.phase === 'creating' ? <>
        <Loader2 size={21} aria-hidden="true" className="booklet-spinner" />
        <div><strong>Creating booklet</strong>
          <p>About {status.seconds >= 90 ? Math.ceil(status.seconds / 60) + ' min' : status.seconds + ' sec'} remaining. Please keep your browser open.</p>
          <progress aria-label="Booklet progress" value={status.percent} max={100} />
        </div>
      </> : status.phase === 'complete' ? <><CheckCircle2 size={20} aria-hidden="true" /><strong>Download complete</strong></>
        : <div><strong>Booklet export failed</strong><p>Check that 3D graphics are available, then select Export to try again.</p></div>}
    </div>, document.body)}
  </>;
}
