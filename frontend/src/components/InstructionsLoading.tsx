import React, { type ReactNode } from 'react';
import { ViewerLoading } from './ViewerLoading';
import '../pages/InstructionsViewer.css';

export function InstructionsLoading({ embedded, mobileBackButton, backToModelButton, error, onRetry }: {
  embedded?: boolean;
  mobileBackButton?: ReactNode;
  backToModelButton?: ReactNode;
  error?: string;
  onRetry?: () => void;
}) {
  const content = (
    <div className={embedded ? 'instructions-step' : 'rounded-xl border border-slate-200 p-4 sm:p-6'}>
      <div className="instructions-step-heading mb-4 flex items-center justify-between">
        {mobileBackButton}
        <h4 className="text-lg font-semibold text-[#f44336]">Building Instructions</h4>
        {!mobileBackButton && backToModelButton}
      </div>
      <div className={embedded ? 'instructions-canvas' : 'instructions-canvas mb-4 h-[380px] sm:h-[460px]'}>
        {error ? (
          <div className="instructions-inline-message" role="alert">
            <p>{error}</p>
            <button type="button" className="instructions-retry" onClick={onRetry}>Try again</button>
          </div>
        ) : <ViewerLoading label="Loading building instructions" />}
      </div>
      <div className="instructions-navigation mb-4 rounded-xl bg-slate-50 p-3 sm:p-4">
        <div className="flex items-center justify-center gap-2 sm:gap-4">
          <button type="button" disabled className="rounded-full bg-slate-200 px-3 py-2 text-xs font-medium text-slate-500 sm:px-6 sm:text-sm">Previous</button>
          <span className="text-xs text-slate-600 sm:text-base">Step</span>
          <button type="button" disabled className="rounded-full bg-slate-200 px-3 py-2 text-xs font-medium text-slate-500 sm:px-6 sm:text-sm">Next</button>
        </div>
      </div>
    </div>
  );
  return embedded ? <div className="instructions-embedded" aria-label="Building instructions">{content}</div> : content;
}
