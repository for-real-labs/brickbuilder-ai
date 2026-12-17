import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Check, Save, X } from 'lucide-react';
import posthog from 'posthog-js';
import { GetGenerationApiService, type RecolorEditor } from '../services/getGenerationApi';
import { parseLDrawColors } from '../utils/colorParser';
import ldrawColorNames from '../utils/ldrawColorNames.json';

const AUTOSAVE_DELAY = 10_000;
const STATUS_DURATION = 3_000;

export function useManualRecolor(id: string | undefined, onSaved: ((id: string) => void) | undefined) {
  const [source, setSource] = useState<string>();
  const [committed, setCommitted] = useState(new Map<number, number>());
  const [editor, setEditor] = useState<RecolorEditor>();
  const [selected, setSelected] = useState<number | null>(null);
  const [changes, setChanges] = useState(new Map<number, number>());
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const currentId = useRef(id);
  currentId.current = id;
  const savedRevision = useRef<string>();
  const sessionRevisions = useRef(new Set<string>());
  const active = Boolean(source && id && (source === id || sessionRevisions.current.has(id)));
  const dirty = changes.size > 0;
  const saveInFlight = useRef(false);

  const toggle = () => {
    if (!id || dirty || saveInFlight.current) return;
    setError('');
    setStatus('');
    setEditor(undefined);
    setSelected(null);
    setCommitted(new Map());
    savedRevision.current = undefined;
    sessionRevisions.current.clear();
    setSource(active ? undefined : id);
    if (!active) posthog.capture('landing_model_recolor_opened', { generation_id: id });
  };

  useEffect(() => {
    if (!source) return;
    const controller = new AbortController();
    GetGenerationApiService.getRecolorEditor(source, controller.signal)
      .then(result => { if (!controller.signal.aborted) setEditor(result); })
      .catch(() => { if (!controller.signal.aborted) setError('Could not load colors for this version.'); });
    return () => controller.abort();
  }, [source]);

  useEffect(() => {
    if (active || !source) return;
    setSource(undefined);
    setEditor(undefined);
    setChanges(new Map());
    setCommitted(new Map());
    setSelected(null);
    setError('');
    setStatus('');
    savedRevision.current = undefined;
    sessionRevisions.current.clear();
  }, [active, source]);

  const save = async (automatic: boolean) => {
    if (!active || !id || !editor || !dirty || !onSaved || saveInFlight.current) return;
    const parent = savedRevision.current ?? id;
    saveInFlight.current = true;
    setSaving(true);
    setError('');
    try {
      const newId = await GetGenerationApiService.recolor(parent, [...changes].map(([placement, replacement]) => ({ placement, replacement })));
      posthog.capture('landing_model_recolor_saved', {
        generation_id: parent, new_generation_id: newId, placement_count: changes.size, automatic,
      });
      if (currentId.current !== id && currentId.current !== parent) return;
      setCommitted(current => new Map([...current, ...changes]));
      setChanges(new Map());
      savedRevision.current = newId;
      sessionRevisions.current.add(newId);
      setStatus(automatic ? 'Auto-saved' : 'Saved');
      onSaved(newId);
    } catch (cause) {
      if (currentId.current === id || currentId.current === parent) {
        setError(cause instanceof Error ? cause.message : 'Could not save the recolored version.');
      }
    } finally {
      saveInFlight.current = false;
      setSaving(false);
    }
  };
  const saveRef = useRef(save);
  saveRef.current = save;

  useEffect(() => {
    if (!active || !dirty) return;
    const timer = window.setInterval(() => void saveRef.current(true), AUTOSAVE_DELAY);
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('beforeunload', warn);
    };
  }, [active, dirty]);

  useEffect(() => {
    if (!status) return;
    const timer = window.setTimeout(() => setStatus(''), STATUS_DURATION);
    return () => window.clearTimeout(timer);
  }, [status]);

  const colors = useMemo(() => parseLDrawColors(editor?.content ?? ''), [editor]);
  const overrides = useMemo(() => new Map([...committed, ...changes]), [committed, changes]);
  const select = useCallback((index: number | null) => setSelected(index), []);
  const piece = selected === null ? undefined : editor?.pieces[selected];
  const currentColor = selected === null ? undefined : overrides.get(selected) ?? piece?.color;
  const available = (piece && editor?.palette[piece.part]) || [];
  const groups = [
    { name: 'Solid', codes: available.filter(code => (colors.get(code)?.alpha ?? 255) === 255) },
    { name: 'Transparent', codes: available.filter(code => (colors.get(code)?.alpha ?? 255) < 255) },
  ];

  const controls = active && <div className="landing-recolor-controls">
    <div className="landing-recolor-mode">
      <span>Recolor Mode</span>
      <button type="button" aria-label="Exit recolor mode" disabled={dirty || saving} onClick={toggle}>
        <X size={16} aria-hidden="true" />
      </button>
    </div>
    {(dirty || status) && <div className="landing-recolor-save">
      {dirty && <button type="button" disabled={saving} onClick={() => void save(false)}>
        <Save size={16} aria-hidden="true" />
        {saving ? 'Saving…' : 'Save'}
      </button>}
      <span role="status">{status || (!saving && 'Unsaved changes')}</span>
    </div>}
  </div>;

  const palette = active && <aside className="landing-recolor-palette" aria-label="Piece colors">
    {error && <p role="alert">{error}</p>}
    {piece && selected !== null ? <>
      <strong className="landing-recolor-piece">Piece {piece.part}</strong>
      {available.length ? groups.filter(group => group.codes.length).map(group => <section key={group.name} aria-label={group.name}>
        <h3>{group.name}</h3>
        <div className="landing-recolor-swatches">
          {group.codes.map(code => {
            const color = colors.get(code);
            const name = color?.name ?? (ldrawColorNames as Record<string, string>)[code] ?? `Color ${code}`;
            const translucent = color && color.alpha < 255;
            return <button key={code} type="button" aria-label={name} title={name} aria-pressed={code === currentColor}
              disabled={saving} data-transparent={translucent || undefined}
              style={{ '--swatch': color?.value, '--swatch-opacity': translucent ? Math.max(0.35, color.alpha / 255) : 1 } as React.CSSProperties}
              onClick={() => {
                setStatus('');
                setChanges(current => {
                  const next = new Map(current);
                  if (code === (committed.get(selected) ?? piece.color)) next.delete(selected);
                  else next.set(selected, code);
                  return next;
                });
                posthog.capture('landing_model_recolor_color_selected', { generation_id: savedRevision.current ?? id, part: piece.part, color: code });
              }}>{code === currentColor && <Check size={16} aria-hidden="true" />}</button>;
          })}
        </div>
      </section>) : <p>No Brickwith colors available.</p>}
    </> : !error && <p>{editor ? 'Click a piece to select it' : 'Loading colors…'}</p>}
  </aside>;

  return { active, dirty, saving, controls, palette, toggle, select, selected, source, overrides, partCount: editor?.pieces.length, content: editor?.content };
}
