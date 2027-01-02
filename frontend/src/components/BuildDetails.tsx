import React, { useEffect, useState } from 'react';
import { Loader2 } from 'lucide-react';
import posthog from 'posthog-js';
import type { GetGenerationResponse } from '../services/getGenerationApi';
import { authenticatedApiFetch } from '../services/apiFetch';
import { BUILDER_API_BASE_URL } from '../services/pipAgentApi';
import { useReviewImage } from '../pages/useReviewImage';

type Version = {
  id: string; selected: boolean; valid?: boolean; parts?: number;
  problem?: string; review?: string; views: Record<string, string>;
};
type Action = {
  turn: number; tool: string; version?: string; decision?: string; target?: string;
  fit?: string; views?: string[]; failed?: boolean; reverted?: boolean;
};
type Notes = { versions: Version[]; history: Action[] };

function Loading({ label }: { label: string }) {
  return <div role="status" className="flex items-center gap-2 py-3 text-sm">
    <Loader2 className="animate-spin" size={16} aria-hidden="true" />{label}
  </div>;
}

function VersionPicture({ id, version }: { id: string; version: Version }) {
  const [angle, setAngle] = useState(() => version.views.angle ? 'angle' : Object.keys(version.views)[0]);
  const path = version.views[angle];
  const view = useReviewImage(id, path?.split('/').pop());
  if (!path) return null;
  return <div className="min-w-0">
    <div className="flex h-44 items-center justify-center overflow-hidden rounded-xl bg-slate-100">
      {!view ? <Loading label="Loading picture…" /> : view.url
        ? <a href={path} target="_blank" rel="noopener noreferrer" className="h-full"
            onClick={() => posthog.capture('build_notes_picture_opened', { generation_id: id, version: version.id })}>
            <img className="h-full w-full object-contain" src={view.url} alt={version.id + ' ' + angle + ' view'} />
          </a>
        : <span>Picture unavailable</span>}
    </div>
    <label className="mt-2 flex items-center gap-2 text-xs">View
      <select value={angle} className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white p-2"
        onChange={event => {
          setAngle(event.target.value);
          posthog.capture('build_notes_view_changed', { generation_id: id, version: version.id });
        }}>
        {Object.keys(version.views).map(name => <option key={name} value={name}>{name.replaceAll('-', ' ')}</option>)}
      </select>
    </label>
  </div>;
}

function IllustratedNotes({ id, notes }: { id: string; notes: Notes }) {
  const [active, setActive] = useState(() => notes.versions.find(v => v.selected) ?? notes.versions[0]);
  if (!active) return <p>No saved versions.</p>;
  const calls = notes.history.filter(item => item.version === active.id);
  return <section className="mt-3 border-t border-slate-200 pt-3" aria-label="Pip build notes">
    <div className="flex flex-wrap items-center gap-2">
      <strong className="mr-auto">Pip build notes</strong>
      {notes.versions.map(v => <button key={v.id} type="button" aria-pressed={v.id === active.id}
        className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium aria-pressed:bg-slate-800 aria-pressed:text-white"
        onClick={() => {
          setActive(v);
          posthog.capture('build_notes_version_selected', { generation_id: id, version: v.id });
        }}>{v.id}{v.selected && ' · Selected'}</button>)}
    </div>
    <div className="mt-3 grid gap-3 sm:grid-cols-2">
      <VersionPicture key={active.id} id={id} version={active} />
      <div className="min-w-0 space-y-2 [overflow-wrap:anywhere]">
        <p className="font-medium">{active.parts != null && active.parts + ' pieces · '}
          {active.valid == null ? 'Unchecked' : active.valid ? 'Passed validation' : 'Failed validation'}</p>
        {active.problem && <p className="text-amber-800">{active.problem}</p>}
        {calls.map((call, index) => call.decision && <p key={index}><b>Builder · Turn {call.turn}</b><br />{call.decision}</p>)}
        {active.review && <p><b>Review</b><br />{active.review}</p>}
      </div>
    </div>
    {notes.history.length > 0 && <details className="mt-3" onToggle={event => {
      if (event.currentTarget.open) posthog.capture('build_notes_history_opened', { generation_id: id });
    }}>
      <summary className="cursor-pointer font-medium">Tool history · All versions ({notes.history.length})</summary>
      <ol className="mt-2 md:max-h-64 md:overflow-y-auto text-xs [overflow-wrap:anywhere]">
        {notes.history.map((call, idx) => <li key={idx} className={'border-t border-slate-100 p-2 ' + (call.version === active.id ? 'bg-slate-100' : '')}>
          Turn {call.turn} · {call.version ?? 'Workspace'} · <code>{call.tool}</code>
          {call.failed ? ' · Failed' : call.reverted ? ' · Reverted' : ''}
          <div>{call.decision ?? call.target ?? call.fit ?? call.views?.join(', ')}</div>
        </li>)}
      </ol>
    </details>}
  </section>;
}

export function BuildDetails({ id, details }: { id: string; details: NonNullable<GetGenerationResponse['build_details']> }) {
  const [open, setOpen] = useState(false);
  const [notes, setNotes] = useState<Notes>();
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!open || !details.has_notes || notes || error) return;
    const controller = new AbortController();
    const { signal } = controller;
    void authenticatedApiFetch(BUILDER_API_BASE_URL + '/generation/' + encodeURIComponent(id) + '/build-notes',
      { signal, cache: 'no-store' }).then(async response => {
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!signal.aborted) setNotes(data);
    }).catch(() => { if (!signal.aborted) setError(true); });
    return () => controller.abort();
  }, [id, open, details.has_notes, notes, error]);

  return <details className="landing-build-details mx-3 mt-2 rounded-lg border border-slate-200 bg-white p-3 text-sm text-slate-700"
    onToggle={event => {
      if (event.target !== event.currentTarget) return;
      setOpen(event.currentTarget.open);
      if (event.currentTarget.open) posthog.capture('landing_model_build_details_opened', { generation_id: id });
    }}>
    <summary className="cursor-pointer font-medium">Build details</summary>
    <dl className="mt-2 grid min-w-0 gap-2 [overflow-wrap:anywhere] sm:grid-cols-[max-content_minmax(0,1fr)]">
      <dt className="font-medium">Prompt</dt><dd className="whitespace-pre-wrap">{details.prompt || 'Unavailable'}</dd>
      <dt className="font-medium">AI model</dt><dd>{details.ai_model || 'Unavailable'}</dd>
      <dt className="font-medium">Piece limit</dt><dd>{details.piece_limit ?? 'No limit recorded'}</dd>
    </dl>
    {open && details.has_notes && (notes ? <IllustratedNotes id={id} notes={notes} /> : error
      ? <p role="alert">Couldn’t load build notes. <button type="button" className="underline" onClick={() => {
          posthog.capture('build_notes_retry', { generation_id: id });
          setError(false);
        }}>Try again</button></p>
      : <Loading label="Loading build notes…" />)}
  </details>;
}
