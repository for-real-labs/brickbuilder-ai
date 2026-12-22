import React, { useEffect } from 'react';
import posthog from 'posthog-js';
import { isLocalDevelopment } from '../services/localProvidersApi';
import { PetChatMessage } from './PetCompanion';

export function buildDurationNotice(premium = false) {
  return premium ? 'This typically takes 5-20 minutes.' : 'This takes around 2-5 minutes typically.';
}
export const CLOSE_WINDOW_NOTICE = 'You can safely close this window.';

export function progressNotice(premium: boolean, local: boolean, showDuration = true) {
  const message = local ? CLOSE_WINDOW_NOTICE : "You will receive an email when it's ready. You can safely leave this window";
  return showDuration && (local || premium) ? `${buildDurationNotice(premium)} ${message}` : message;
}

export function GetNotifiedButton({ generationId, premium = false, promptOnStart = false, onPromptShown, showLocalDuration = true }: {
  generationId: string; promptOnStart?: boolean; onPromptShown?: () => void;
  premium?: boolean;
  showLocalDuration?: boolean;
}) {
  const local = isLocalDevelopment();
  useEffect(() => {
    if (promptOnStart) onPromptShown?.();
    if (local) return;
    posthog.capture('generation_email_notification_notice_shown', { generation_id: generationId });
  }, [generationId, local]);
  return <div className="pet-notification-conversation"><PetChatMessage><p role="status">
    {progressNotice(premium, local, showLocalDuration)}
  </p></PetChatMessage></div>;
}
