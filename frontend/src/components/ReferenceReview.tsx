import React, { useEffect, useRef, useState } from 'react';
import { Check, Search, X } from 'lucide-react';
import posthog from 'posthog-js';
import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';

type Card = {
  id: string; kind: 'model' | 'section'; title: string; parent?: string;
  author: string; pieces?: number; image: string;
};
type Offer = {
  review_id: string; selected: string[]; cards: Card[]; exhausted: boolean; expires: number;
};

export function ReferenceReview({ generationId }: { generationId: string }) {
  const url = `${BUILDER_API_BASE_URL}/generation/${encodeURIComponent(generationId)}/reference-review`;
  const dialog = useRef<HTMLDialogElement>(null);
  const [offer, setOffer] = useState<Offer>();
  const [chosen, setChosen] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [waiting, setWaiting] = useState(true);
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (!waiting || done) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const response = await authenticatedApiFetch(url, { signal: controller.signal });
        if (!response.ok) throw new Error();
        const data = await response.json();
        if (controller.signal.aborted) return;
        setError('');
        if (data.done) { setDone(true); return; }
        if (data.review_id) {
          setOffer(data);
          setChosen(data.selected);
          setWaiting(false);
          posthog.capture('pip_reference_review_shown', { count: data.cards.length });
          return;
        }
      } catch {
        if (!controller.signal.aborted) setError('Reconnecting to Pip…');
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 3000);
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [url, waiting, done]);

  useEffect(() => {
    if (offer && !dialog.current?.open) dialog.current?.showModal();
  }, [offer]);

  if (done) return null;
  if (!offer) return error ? <p role="status">{error}</p> : null;
  const busy = saving || waiting;
  const decide = async (action: 'build' | 'more') => {
    setSaving(true);
    setError('');
    try {
      const response = await authenticatedApiFetch(url, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action, review_id: offer.review_id, selected: chosen }),
      });
      if (response.status === 409) { setWaiting(true); return; }
      if (!response.ok) throw new Error();
      posthog.capture('pip_reference_review_submitted', { action, selected: chosen.length, count: offer.cards.length });
      if (action === 'more') setWaiting(true);
      else setDone(true);
    } catch {
      setError('Couldn’t save your choices. Please try again.');
    } finally { setSaving(false); }
  };
  const button = 'rounded-full px-4 py-3 text-sm font-semibold disabled:opacity-50';
  return <>
    <button type="button" className={button + ' mb-3 bg-slate-900 text-white'} onClick={() => {
      posthog.capture('pip_reference_review_reopened');
      dialog.current?.showModal();
    }}>Review Pip’s picks</button>
    <dialog ref={dialog} aria-labelledby="reference-review-title" onClose={() => posthog.capture('pip_reference_review_minimized')}
      className="m-auto w-[min(94vw,680px)] max-w-none rounded-3xl bg-white p-0 text-left text-slate-900 shadow-xl backdrop:bg-slate-950/50">
      <div className="flex max-h-[88dvh] flex-col">
        <header className="p-5 pb-3">
          <button type="button" aria-label="Review later" className="float-right rounded-full p-2 hover:bg-slate-100" onClick={() => dialog.current?.close()}><X size={20} /></button>
          <p className="text-xs font-bold uppercase tracking-widest text-teal-700">Pip Premium · Paused</p>
          <h2 id="reference-review-title" className="mt-1 text-xl font-bold">Choose what Pip can use</h2>
          <p className="mt-1 text-sm text-slate-600">Whole builds include all their parts. Select sections separately to use them as references. Pip will wait for you to start.</p>
        </header>
        <div className="overflow-y-auto px-5 pb-4">
          {(['model', 'section'] as const).map(kind => {
            const cards = offer.cards.filter(card => card.kind === kind);
            return cards.length > 0 && <section key={kind}>
              <h3 className="my-2 text-sm font-bold">{kind === 'model' ? 'Example builds' : 'Sections'}</h3>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {cards.map(card => {
                  const active = chosen.includes(card.id);
                  return <button type="button" key={card.id} aria-pressed={active} disabled={busy}
                    className={'relative flex flex-col rounded-2xl border-2 p-2 text-left ' + (active ? 'border-teal-700 bg-teal-50' : 'border-slate-200')}
                    onClick={() => {
                      setChosen(active ? chosen.filter(id => id !== card.id) : [...chosen, card.id]);
                      posthog.capture('pip_reference_toggled', { kind, selected: !active });
                    }}>
                    <span className={'absolute right-2 top-2 grid h-6 w-6 place-items-center rounded-full border ' + (active ? 'bg-teal-700 text-white' : 'bg-white')}>{active && <Check size={16} />}</span>
                    <img className="h-28 w-full rounded-xl bg-white object-contain" src={card.image} alt="" />
                    <strong className="mt-2 text-sm capitalize">{card.title}</strong>
                    <span className="text-xs text-slate-600">{card.parent || card.author}{card.pieces ? ` · ${card.pieces} parts` : ''}</span>
                  </button>;
                })}
              </div>
            </section>;
          })}
          {!offer.cards.length && <p>No matching examples yet.</p>}
        </div>
        <footer className="border-t border-slate-200 p-4">
          <p role="status" className="mb-2 text-xs text-slate-600">{error || (waiting ? 'Searching for more matches…' : `${offer.exhausted ? 'No more matches available. ' : ''}Review by ${new Date(offer.expires * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}`)}</p>
          <div className="flex flex-wrap justify-end gap-2">
            <button type="button" disabled={busy || offer.exhausted} className={button + ' flex items-center gap-2 border border-slate-300'} onClick={() => decide('more')}><Search size={16} />Find more like these</button>
            <button type="button" disabled={busy} className={button + ' bg-slate-900 text-white'} onClick={() => decide('build')}>{chosen.length ? `Start build with ${chosen.length} selected` : 'Build without examples'}</button>
          </div>
        </footer>
      </div>
    </dialog>
  </>;
}
