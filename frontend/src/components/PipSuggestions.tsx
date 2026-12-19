import React, { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, ArrowUpLeft, Car, House, Loader2, PawPrint, RefreshCw, Sparkles, X } from 'lucide-react';
import posthog from 'posthog-js';
import { SuggestionLimitError, streamIdeas, type PipIdea, type SuggestionInput } from '../services/pipSuggestions';
import { ensureAiConsent } from '../utils/aiConsent';
import './PipSuggestions.css';

const icons = { building: House, vehicle: Car, animal: PawPrint, variation: Sparkles };

export function PipSuggestions({ input, busy, onSelect }: {
  input: SuggestionInput; busy: boolean; onSelect: (prompt: string) => void;
}) {
  const { prompt, photos, inventory, token } = input;
  const dialog = useRef<HTMLDialogElement>(null);
  const operation = useRef<AbortController | null>(null);
  const recent = useRef<string[]>([]);
  const [pages, setPages] = useState<PipIdea[][]>([]);
  const [index, setIndex] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const [limited, setLimited] = useState(false);
  const context = { has_image: !!photos.length, has_prompt: !!prompt.trim(), has_inventory: !!inventory };
  const page = pages[index];

  useEffect(() => {
    recent.current = [];
    return () => {
      operation.current?.abort();
      if (dialog.current?.open) dialog.current.close();
    };
  }, [prompt, photos, inventory, token]);

  const load = async () => {
    operation.current?.abort();
    const controller = new AbortController();
    operation.current = controller;
    setLoading(true);
    setIndex(0);
    setPages([]);
    setError(false);
    setLimited(false);
    try {
      await streamIdeas(input, recent.current, controller.signal, group => {
        if (controller.signal.aborted) return;
        recent.current = [...recent.current, ...group.map(idea => idea.title)].slice(-18);
        setPages(current => [...current, group]);
      });
    } catch (err) {
      if (controller.signal.aborted) return;
      setError(true);
      setLimited(err instanceof SuggestionLimitError);
      posthog.capture('landing_ideas_failed', context);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  };

  const close = () => {
    operation.current?.abort();
    if (dialog.current?.open) dialog.current.close();
  };
  const dismiss = () => {
    posthog.capture('landing_ideas_dismissed', context);
    close();
  };
  const next = index + 1 < pages.length;
  const waiting = loading && !next;
  return <>
    <button type="button" className="pip-suggest" disabled={busy} aria-haspopup="dialog" onClick={async () => {
      posthog.capture('landing_suggest_ideas_clicked', context);
      // Let the native shell show consent before opening a modal that makes the page inert.
      try { await ensureAiConsent(); } catch { return; }
      if (!dialog.current || dialog.current.open) return;
      dialog.current.showModal();
      void load();
    }}><Sparkles size={17} aria-hidden="true" />Suggest ideas</button>
    <dialog className="pip-ideas" ref={dialog} aria-labelledby="pip-ideas-title"
      onCancel={event => { event.preventDefault(); dismiss(); }}
      onClick={event => { if (event.target === event.currentTarget) dismiss(); }}>
      <section>
        <header>
          <h2 id="pip-ideas-title">{inventory ? 'Ideas for your parts' : photos.length ? (photos.length === 1 ? 'Ideas from your photo' : 'Ideas from your photos') : prompt.trim() ? 'Ways to build it' : 'Build ideas'}</h2>
          <button type="button" aria-label="Close ideas" onClick={dismiss}><X size={21} /></button>
        </header>
        <div className="pip-ideas-list" aria-live="polite" aria-atomic="true">
          {page ? page.map(({ title, category, prompt: brief }, position) => {
            const Icon = icons[category];
            return <button key={title} type="button" className="pip-idea" onClick={() => {
              posthog.capture('landing_idea_selected', { ...context, category, position: index * 3 + position + 1 });
              close();
              onSelect(brief);
            }}>
              <span className="pip-idea-icon"><Icon size={19} aria-hidden="true" /></span>
              <span><strong>{title}</strong><span>{brief}</span></span>
              <ArrowUpLeft size={17} aria-hidden="true" />
            </button>;
          }) : <p role="status">{error ? limited ? 'Please wait a minute before trying again.' : 'Couldn’t load ideas. Please try again.'
            : <><Loader2 className="animate-spin" size={20} aria-hidden="true" />Finding ideas…</>}</p>}
        </div>
        {(page || (error && !limited)) && <footer>
          {page && <button type="button" disabled={!index} onClick={() => {
            posthog.capture('landing_ideas_previous_clicked', context);
            setIndex(index - 1);
          }}><ArrowLeft size={16} aria-hidden="true" />Back</button>}
          {page && <span aria-label={`Page ${index + 1}`}>{[0, 1, 2].map(i => <i key={i} data-current={i === index} />)}</span>}
          <button type="button" disabled={waiting} onClick={() => {
            posthog.capture('landing_ideas_more_clicked', { ...context, refresh: !next });
            if (next) setIndex(index + 1);
            else void load();
          }}>
            {page ? 'More ideas' : 'Try again'}
            {waiting ? <Loader2 size={16} aria-hidden="true" className="animate-spin" /> : next ? <ArrowRight size={16} aria-hidden="true" /> : <RefreshCw size={16} aria-hidden="true" />}
          </button>
        </footer>}
      </section>
    </dialog>
  </>;
}
