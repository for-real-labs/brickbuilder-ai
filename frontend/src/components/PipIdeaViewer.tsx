import React, { lazy, Suspense, useEffect, useState } from 'react';
import posthog from 'posthog-js';
import { TriangleAlert } from 'lucide-react';
import { LdrToMpdApiService } from '../services/ldrToMpdApi';
import type { PipIdea } from '../services/pipSuggestions';

const Viewer = lazy(() => import('./ThreeLDRViewer').then(module => ({ default: module.ThreeLDRViewer })));

// Keep the much larger packed geometry in memory only for ideas actually opened.
const packed = new WeakMap<PipIdea, string>();

export function PipIdeaViewer({ idea, token }: { idea: PipIdea; token?: string }) {
  const [content, setContent] = useState(() => packed.get(idea));
  const [error, setError] = useState(false);
  useEffect(() => {
    if (content || !idea.ldr) return;
    const controller = new AbortController();
    const { signal } = controller;
    void LdrToMpdApiService.convertLdrToMpd(idea.ldr, 'Pip concept', token, signal).then(result => {
      if (signal.aborted) return;
      packed.set(idea, result.mpd_content);
      setContent(result.mpd_content);
    }).catch(() => {
      if (signal.aborted) return;
      setError(true);
      posthog.capture('landing_idea_viewer_failed', { category: idea.category });
    });
    return () => controller.abort();
  }, [idea, content, token]);
  const still = idea.png && <img className="pip-idea-still" src={`data:image/png;base64,${idea.png}`} alt={idea.title} />;
  const hasPreview = !!idea.png || (!!idea.ldr && !error);
  return <>
    {hasPreview && <div className="pip-idea-stage" aria-label="3D model preview">
      {content ? <Suspense fallback={still}>
        <Viewer modelContent={content} modelName={idea.title} showModelControls
          onViewInteractionEnd={() => posthog.capture('landing_idea_viewer_moved', { category: idea.category })} />
      </Suspense> : still}
    </div>}
    {idea.preview_failed ? <div className="pip-idea-warning" role="status">
      <TriangleAlert size={18} aria-hidden="true" />
      {hasPreview ? 'This preview may be incomplete. Pip will try to fix it during the full build.'
        : 'Preview unavailable. Pip can still use your prompt for the full build.'}
    </div> : <div className="pip-idea-caption" role="status">
      {error ? '3D unavailable. Showing the preview image.' : content ? 'Concept preview · Final build may vary' : 'Opening 3D preview…'}
    </div>}
  </>;
}
