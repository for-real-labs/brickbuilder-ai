import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import posthog from 'posthog-js';
import { GetGenerationApiService, type RecolorGroup } from '../services/getGenerationApi';
import { parseLDrawColors } from '../utils/colorParser';
import ldrawColorNames from '../utils/ldrawColorNames.json';

const field = 'mt-1 w-full rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm';

export function ManualRecolor({ id, content, onSaved, disabled }: {
  id: string; content: string; onSaved: (id: string) => void; disabled: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const [open, setOpen] = useState(false);
  const [groups, setGroups] = useState<RecolorGroup[]>();
  const [groupIndex, setGroupIndex] = useState(0);
  const [placement, setPlacement] = useState('');
  const [replacement, setReplacement] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const colors = useMemo(() => parseLDrawColors(content), [content]);
  const name = (code: number) => code === 16 ? 'Inherited color'
    : colors.get(code)?.name ?? (ldrawColorNames as Record<string, string>)[code] ?? `Color ${code}`;
  const group = groups?.[groupIndex];

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    GetGenerationApiService.getRecolorOptions(id, controller.signal)
      .then(rows => { if (!controller.signal.aborted) setGroups(rows); })
      .catch(() => { if (!controller.signal.aborted) setError('Could not load colors for this version.'); });
    return () => controller.abort();
  }, [id, open]);

  return <>
    <button type="button" className="landing-action-button" disabled={disabled} aria-haspopup="dialog" onClick={() => {
      setGroups(undefined);
      setGroupIndex(0);
      setPlacement('');
      setReplacement('');
      setError('');
      dialog.current?.showModal();
      setOpen(true);
      posthog.capture('landing_model_recolor_opened', { generation_id: id });
    }}>Recolor pieces</button>
    <dialog ref={dialog} aria-labelledby={title}
      className="m-auto max-h-[85dvh] w-[min(30rem,calc(100%-1.5rem))] overflow-y-auto rounded-2xl bg-white p-4 shadow-xl backdrop:bg-slate-900/40 sm:p-6"
      onClose={() => setOpen(false)} onCancel={event => { event.stopPropagation(); if (saving) event.preventDefault(); }}>
      <h2 id={title} className="mb-3 text-lg font-semibold">Recolor pieces</h2>
      <form className="space-y-3" onSubmit={async event => {
        event.preventDefault();
        if (!group || saving || replacement === '') return;
        setSaving(true);
        setError('');
        try {
          const generationId = await GetGenerationApiService.recolor(id, {
            part: group.part, group: group.group, color: group.color,
            placement: placement === '' ? null : Number(placement), replacement: Number(replacement),
          });
          posthog.capture('landing_model_recolor_saved', { generation_id: id, new_generation_id: generationId, single_placement: placement !== '' });
          dialog.current?.close();
          onSaved(generationId);
        } catch (cause) {
          setError(cause instanceof Error ? cause.message : 'Could not save the recolored version.');
        } finally {
          setSaving(false);
        }
      }}>
        {group ? <fieldset disabled={saving} className="min-w-0 space-y-3">
          <label className="block text-sm font-medium">Piece group
            <select value={groupIndex} className={field} onChange={event => {
              setGroupIndex(Number(event.currentTarget.value));
              setPlacement('');
              setReplacement('');
            }}>
              {groups?.map((row, index) => <option key={index} value={index}>
                {row.group} · {row.name} ({row.part}) · {name(row.color)} × {row.placements.length}
              </option>)}
            </select>
          </label>
          <label className="block text-sm font-medium">Apply to
            <select className={field} value={placement} onChange={event => setPlacement(event.currentTarget.value)}>
              <option value="">All matching placements in this group</option>
              {group.placements.map((line, index) => <option key={line} value={line}>Placement {index + 1}</option>)}
            </select>
          </label>
          <label className="block text-sm font-medium">New color
            <select className={field} value={replacement} onChange={event => setReplacement(event.currentTarget.value)}>
              <option value="">Choose an available color</option>
              {group.colors.map(code => <option key={code} value={code}>{name(code)}</option>)}
            </select>
          </label>
        </fieldset> : !error && <p role="status" className="text-sm text-slate-600">{groups ? 'There are no supported color swaps for this version.' : 'Loading available colors…'}</p>}
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          <button type="button" className="landing-action-button" disabled={saving} onClick={() => dialog.current?.close()}>Cancel</button>
          <button type="submit" className="landing-action-button" disabled={saving || !group || replacement === ''}>
            {saving ? 'Saving…' : 'Save new version · Free'}
          </button>
        </div>
      </form>
    </dialog>
  </>;
}
