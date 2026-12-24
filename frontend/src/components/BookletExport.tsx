import React, { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { CheckCircle2, Download, Loader2, X } from 'lucide-react';
import posthog from 'posthog-js';
import { downloadModel } from '../utils/modelExport';
import { instructionsUrl } from '../utils/instructionLinks';
import type { BookletInput } from '../utils/booklet/createBooklet';

interface Props extends Pick<BookletInput, 'model' | 'names' | 'colors'> {
  content: string | null;
  ldrContent: string | null;
  generationId: string | null;
  localKey: string | null;
  embedded: boolean;
}
type Status = { phase: 'creating'; seconds: number; percent: number } | { phase: 'complete' | 'error' };

export function BookletExport({ model, content, ldrContent, names, colors, generationId, localKey, embedded }: Props) {
  const [status, setStatus] = useState<Status | null>(null);
  const formats = useRef<HTMLDialogElement>(null);
  const properties = { generation_id: generationId, total_steps: model.steps.length, total_parts: model.parts.length, source: embedded ? 'landing' : 'instructions' };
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

  async function downloadPdf() {
    formats.current?.close();
    if (!content || controller.current) return;
    const job = new AbortController();
    controller.current = job;
    const start = performance.now();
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
        premium: /^(?:0 FILE premium\.ldr\r?\n)?0 Pip Premium\r?\n/.test(ldrContent ?? ''),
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
    <button type="button" className="instructions-heading-button booklet-export-button" title="Export instructions" aria-haspopup="dialog"
      disabled={(!content && !ldrContent) || status?.phase === 'creating'} onClick={() => {
        formats.current?.showModal();
        posthog.capture('instructions_export_options_opened', properties);
      }}>
      <Download size={15} aria-hidden="true" />Export
    </button>
    <dialog ref={formats} aria-label="Export instructions" onCancel={() => posthog.capture('instructions_export_options_dismissed', properties)}
      className="m-auto w-[min(24rem,calc(100%-2rem))] rounded-2xl border border-slate-200 bg-white p-5 text-slate-900 shadow-xl backdrop:bg-slate-900/40">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">Export instructions</h2>
        <button type="button" aria-label="Close export options" className="rounded-lg p-2 hover:bg-slate-100"
          onClick={() => {
            formats.current?.close();
            posthog.capture('instructions_export_options_dismissed', properties);
          }}><X size={18} aria-hidden="true" /></button>
      </div>
      <div className="grid gap-2 text-left">
        <button type="button" className="rounded-xl border border-slate-200 p-3 text-left hover:bg-slate-50" disabled={!content} onClick={downloadPdf}>
          <strong>PDF booklet (.pdf)</strong><span className="block text-sm text-slate-600">Print or share the illustrated steps.</span>
        </button>
        <button type="button" className="rounded-xl border border-slate-200 p-3 text-left hover:bg-slate-50" disabled={!ldrContent} onClick={() => {
          if (!ldrContent) return;
          downloadModel(ldrContent, model.name, 'ldraw');
          formats.current?.close();
          posthog.capture('instructions_editable_ldraw_downloaded', properties);
        }}>
          <strong>Editable steps (.ldr)</strong><span className="block text-sm text-slate-600">Open in BrickLink Studio to rearrange steps and move parts between them.</span>
        </button>
      </div>
    </dialog>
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
