import React, { lazy, Suspense, useEffect, useState } from 'react';
import posthog from 'posthog-js';
import { LdrToMpdApiService } from '../services/ldrToMpdApi';
import type { PipIdea } from '../services/pipSuggestions';

const Viewer = lazy(() => import('./ThreeLDRViewer').then(module => ({ default: module.ThreeLDRViewer })));

// Keep the much larger packed geometry in memory only for ideas actually opened.
const packed = new WeakMap<PipIdea, string>();

export function PipIdeaViewer({ idea, token }: { idea: PipIdea; token?: string }) {
  const [content, setContent] = useState(() => packed.get(idea));
  const [error, setError] = useState(false);
  useEffect(() => {
    if (content) return;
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
  const still = <img className="pip-idea-still" src={`data:image/png;base64,${idea.png}`} alt={idea.title} />;
  return <>
    <div className="pip-idea-stage" aria-label="3D model preview">
      {content ? <Suspense fallback={still}>
        <Viewer modelContent={content} modelName={idea.title} showModelControls
          onViewInteractionEnd={() => posthog.capture('landing_idea_viewer_moved', { category: idea.category })} />
      </Suspense> : still}
    </div>
    <div className="pip-idea-caption" role="status">
      {error ? '3D unavailable. Showing the preview image.' : content ? 'Concept preview · Final build may vary' : 'Opening 3D preview…'}
    </div>
    <div className="pip-idea-brief">{idea.prompt}</div>
  </>;
}
