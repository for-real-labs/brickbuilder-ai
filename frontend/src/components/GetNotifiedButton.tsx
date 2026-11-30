import React, { useEffect } from 'react';
import posthog from 'posthog-js';
import { isLocalDevelopment } from '../services/localProvidersApi';
import { PetChatMessage } from './PetCompanion';

export function GetNotifiedButton({ generationId, promptOnStart = false, onPromptShown }: {
  generationId: string; promptOnStart?: boolean; onPromptShown?: () => void;
}) {
  const local = isLocalDevelopment();
  useEffect(() => {
    if (promptOnStart) onPromptShown?.();
    if (local) return;
    posthog.capture('generation_email_notification_notice_shown', { generation_id: generationId });
  }, [generationId, local]);
  return <div className="pet-notification-conversation"><PetChatMessage><p role="status">{local
    ? 'Keep BrickBuilder running while your build finishes.'
    : "You will receive an email when it's ready. You can safely leave this window"}</p></PetChatMessage></div>;
}
