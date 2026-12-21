import React, { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, ChevronRight, Expand, Loader2, RefreshCw, Sparkles, TriangleAlert, X } from 'lucide-react';
import posthog from 'posthog-js';
import { getIdeas, ideaPrice, SuggestionError, type PipIdea, type SuggestionInput } from '../services/pipSuggestions';
import { ensureAiConsent, hasAiConsent, requiresAiConsent } from '../utils/aiConsent';
import { openGenerationCreditOffer, openGenerationSubscription } from '../utils/generationSubscription';
import { useMediaQuery } from '../hooks/useMediaQuery';
import { PipIdeaViewer } from './PipIdeaViewer';
import { PromptPhotoEditor } from './PromptPhotoEditor';
import './PipSuggestions.css';

export type PipOffer = { open: () => boolean };
type Props = { input: SuggestionInput; busy: boolean; onSelect: (prompt: string, photos: File[]) => void; onBuild: () => void };
type Stage = 'offer' | 'loading' | 'ready' | 'retry' | 'limited';

export const PipSuggestions = forwardRef<PipOffer, Props>(function PipSuggestions({ input, busy, onSelect, onBuild }, ref) {
  const { prompt, photos, inventory, token } = input;
  const dialog = useRef<HTMLDialogElement>(null);
  const operation = useRef<AbortController | null>(null);
  const requestId = useRef<string>();
  const selected = useRef<{ idea: PipIdea; prompt: string; photos: File[] }>();
  const swipe = useRef<{ x: number; y: number }>();
  const [ideas, setIdeas] = useState<PipIdea[]>([]);
  const [stage, setStage] = useState<Stage>('offer');
  const [index, setIndex] = useState(0);
  const [expanded, setExpanded] = useState<PipIdea>();
  const [fromGenerate, setFromGenerate] = useState(false);
  const context = { has_image: !!photos.length, has_prompt: !!prompt.trim(), has_inventory: !!inventory };
  const variations = !inventory && (context.has_image || context.has_prompt);
  const mobile = useMediaQuery('(max-width: 600px)');
  const size = mobile && !inventory ? 1 : 3;
  const page = Math.floor(index / size);
  const pageCount = Math.ceil(ideas.length / size);
  const count = inventory ? 9 : 3;
  const successful = ideas.filter(idea => !idea.preview_failed).length;
  const price = ideaPrice(inventory);
  const ready = stage === 'ready';

  useEffect(() => {
    selected.current = undefined;
  }, [inventory, token]);

  useEffect(() => {
    if (selected.current?.prompt !== prompt || selected.current.photos !== photos) {
      selected.current = undefined;
      setIdeas([]);
      setStage('offer');
      setIndex(0);
      setExpanded(undefined);
      requestId.current = undefined;
    }
    return () => {
      operation.current?.abort();
      operation.current = null;
      if (dialog.current?.open) dialog.current.close();
    };
  }, [prompt, photos, inventory, token]);

  function open(generate: boolean) {
    if (!dialog.current?.showModal || dialog.current.open || (!generate && busy)) return false;
    setFromGenerate(generate);
    posthog.capture(generate ? 'landing_idea_offer_shown' : 'landing_suggest_ideas_clicked', context);
    dialog.current.showModal();
    return true;
  }
  useImperativeHandle(ref, () => ({ open: () => open(true) }));

  function close() {
    setExpanded(undefined);
    dialog.current?.close();
  }
  function dismiss() {
    posthog.capture('landing_ideas_dismissed', context);
    if (stage === 'offer' && ideas.length) setStage('ready');
    close();
  }

  async function load() {
    if (operation.current) return;
    const controller = new AbortController();
    operation.current = controller;
    // A native dialog makes the underlying privacy prompt inert.
    const consent = requiresAiConsent('/build-buddy/suggestions', 'POST') && !hasAiConsent();
    if (consent) dialog.current?.close();
    try {
      await ensureAiConsent();
    } catch {
      if (!controller.signal.aborted) operation.current = null;
      return;
    }
    if (controller.signal.aborted) return;
    if (consent) dialog.current?.showModal();
    requestId.current ??= crypto.randomUUID();
    setStage('loading');
    posthog.capture('landing_ideas_requested', { ...context, count, credits: price });
    try {
      const result = await getIdeas(input, ideas.map(i => i.title), requestId.current, controller.signal);
      if (controller.signal.aborted) return;
      // Group the entire set before paging, keeping Pip's order within each group.
      setIdeas([...result.filter(idea => !idea.preview_failed), ...result.filter(idea => idea.preview_failed)]);
      setIndex(0);
      setStage('ready');
      requestId.current = undefined;
    } catch (err) {
      if (controller.signal.aborted) return;
      const status = err instanceof SuggestionError ? err.status : 0;
      if (status === 401 || status === 402) {
        setStage('offer');
        close();
        if (status === 401) openGenerationSubscription();
        else openGenerationCreditOffer();
      } else {
        if (status === 410) requestId.current = undefined;
        setStage(status === 429 ? 'limited' : 'retry');
      }
      posthog.capture('landing_ideas_failed', { ...context, status });
    } finally {
      if (!controller.signal.aborted) operation.current = null;
    }
  }

  function choose(idea: PipIdea, text: string, references: File[]) {
    posthog.capture('landing_idea_selected', { ...context, category: idea.category, position: ideas.indexOf(idea) + 1,
      expanded: true, edited: idea.prompt !== text, photo_count: references.length });
    close();
    selected.current = { idea, prompt: text, photos: references };
    onSelect(text, references);
  }
  function back() {
    posthog.capture('landing_idea_preview_back', context);
    const position = expanded && ideas.indexOf(expanded);
    setExpanded(undefined);
    requestAnimationFrame(() => dialog.current?.querySelector<HTMLButtonElement>(`[data-preview="${position}"]`)?.focus());
  }
  function move(delta: number, source: 'swipe' | 'button') {
    const next = (page + delta) * size;
    if (next < 0 || next >= ideas.length) return;
    setIndex(next);
    posthog.capture(delta > 0 ? 'landing_ideas_more_clicked' : 'landing_ideas_previous_clicked', { ...context, source });
  }
  function build() {
    posthog.capture('landing_ideas_skipped', context);
    close();
    onBuild();
  }
  const title = inventory ? 'Ideas for your parts' : variations ? 'Ways to build it' : 'Build ideas';
  const offer = stage === 'offer';
  const loading = stage === 'loading';
  return <>
    <button type="button" className="pip-suggest" disabled={busy} aria-haspopup="dialog" onClick={() => open(false)}>
      <Sparkles size={17} aria-hidden="true" />{ideas.length || loading ? 'View ideas' : 'Suggest ideas'}
    </button>
    <dialog className={`pip-ideas${expanded ? ' pip-ideas-expanded' : ''}`} ref={dialog} aria-labelledby="pip-ideas-title"
      onCancel={event => { event.preventDefault(); if (expanded) back(); else dismiss(); }}
      onClick={event => { if (event.target === event.currentTarget) dismiss(); }}>
      <section>
        <header>
          <h2 id="pip-ideas-title">{expanded?.title ?? (offer && variations ? 'See previews first?' : title)}</h2>
          <button type="button" aria-label="Close ideas" onClick={dismiss}><X size={21} /></button>
        </header>
        {expanded ? <>
          <PipIdeaViewer key={expanded.title} idea={expanded} token={token} />
          <PromptPhotoEditor prompt={selected.current?.idea === expanded ? prompt : expanded.prompt}
            photos={photos} onBack={back} onChoose={(text, files) => choose(expanded, text, files)} />
        </> : ready ? <>
          {successful < count && <div className="pip-idea-brief" role="status">
            {successful ? `${successful} of ${count} previews ready` : 'No previews ready. No credits charged.'}
          </div>}
          <div className="pip-ideas-list" aria-live="polite"
            onTouchStart={e => {
              const touch = e.touches[0];
              swipe.current = e.touches.length === 1 ? { x: touch.clientX, y: touch.clientY } : undefined;
            }}
            onTouchCancel={() => { swipe.current = undefined; }}
            onTouchEnd={e => {
              const start = swipe.current;
              swipe.current = undefined;
              if (!start || e.touches.length || !e.changedTouches.length) return;
              const { clientX, clientY } = e.changedTouches[0];
              const dx = clientX - start.x;
              if (Math.abs(dx) > Math.max(42, 1.5 * Math.abs(clientY - start.y))) move(dx < 0 ? 1 : -1, 'swipe');
            }}>
            {ideas.slice(page * size, (page + 1) * size).map(idea =>
              <button type="button" className="pip-idea-row" key={idea.title} data-preview={ideas.indexOf(idea)}
                aria-label={`Preview and edit ${idea.title}${idea.preview_failed ? ', incomplete preview' : ''}`} onClick={() => {
                  setExpanded(idea);
                  if (dialog.current) dialog.current.scrollTop = 0;
                  posthog.capture('landing_idea_preview_opened', { ...context, position: ideas.indexOf(idea) + 1,
                    preview_failed: !!idea.preview_failed });
                }}>
                {idea.png && <span className="pip-idea-thumb">
                  <img src={`data:image/png;base64,${idea.png}`} alt="" draggable={false} />
                  {idea.ldr && <span><Expand size={13} />3D</span>}
                </span>}
                <span className="pip-idea">
                  <span><strong>{idea.title}{idea.preview_failed && <TriangleAlert className="pip-warning-icon"
                    size={17} aria-label="Incomplete preview" />}</strong><span>{idea.prompt}</span></span>
                  <ChevronRight size={17} aria-hidden="true" />
                </span>
              </button>)}
          </div>
          <footer>
            {size < ideas.length && <>
              <button type="button" disabled={!page} onClick={() => move(-1, 'button')}><ArrowLeft size={16} />Back</button>
              <span aria-label={`Page ${page+1} of ${pageCount}`}>{Array.from({ length: pageCount }, (_, i) =>
                <i key={i} data-current={i === page} />)}</span>
            </>}
            {(page + 1) * size < ideas.length
              ? <button type="button" onClick={() => move(1, 'button')}>Next<ArrowRight size={16} /></button>
              : <button type="button" onClick={() => {
                posthog.capture('landing_ideas_refresh_clicked', context);
                setStage('offer');
              }}><RefreshCw size={15} />New ideas</button>}
          </footer>
          {fromGenerate && <button type="button" className="pip-original" onClick={build}>Build my original idea</button>}
        </> : loading ? <p role="status"><Loader2 className="animate-spin" size={20} />Sketching {count} ideas…</p> : <>
          <div className="pip-idea-description" role="status">
            {offer ? (inventory ? 'Preview three buildings, three vehicles and three animals using your parts.'
              : variations ? 'Compare three 3D variations before building.' : 'Preview a building, a vehicle and an animal in 3D.')
              : stage === 'limited' ? 'Please wait a minute before trying again.' : 'Couldn’t load previews. Please try again.'}
            <small>Full price if at least one preview is ready. The build is separate.</small>
          </div>
          <div className="pip-idea-actions">
            {ideas.length > 0 && <button type="button" onClick={() => {
              posthog.capture('landing_ideas_returned_to_set', context);
              setStage('ready');
            }}>Back</button>}
            {!ideas.length && fromGenerate && <button type="button" onClick={build}>Build now</button>}
            <button type="button" className="pip-primary" onClick={() => void load()}>
              <Sparkles size={16} />{offer ? 'See previews' : 'Try again'} · {price} credits
            </button>
          </div>
        </>}
      </section>
    </dialog>
  </>;
});
