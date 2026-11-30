import React, { useEffect } from 'react';
import posthog from 'posthog-js';
import { isLocalDevelopment } from '../services/localProvidersApi';
import { PetChatMessage } from './PetCompanion';

export const BUILD_DURATION_NOTICE = 'This may take up to 30 minutes to generate.';
export const CLOSE_WINDOW_NOTICE = 'You can safely close this window.';

export function GetNotifiedButton({ generationId, promptOnStart = false, onPromptShown, showLocalDuration = true }: {
  generationId: string; promptOnStart?: boolean; onPromptShown?: () => void;
  showLocalDuration?: boolean;
}) {
  const local = isLocalDevelopment();
  useEffect(() => {
    if (promptOnStart) onPromptShown?.();
    if (local) return;
    posthog.capture('generation_email_notification_notice_shown', { generation_id: generationId });
  }, [generationId, local]);
  const localNotice = showLocalDuration ? `${BUILD_DURATION_NOTICE} ${CLOSE_WINDOW_NOTICE}` : CLOSE_WINDOW_NOTICE;
  return <div className="pet-notification-conversation"><PetChatMessage><p role="status">{local
    ? localNotice
    : "You will receive an email when it's ready. You can safely leave this window"}</p></PetChatMessage></div>;
}
