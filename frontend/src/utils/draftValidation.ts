import type { DraftValidationStatus } from '../services/getGenerationApi';

export const draftValidationMessages: Record<DraftValidationStatus, string> = {
  in_progress: 'Validation is already in progress.',
  completed: 'Validation has already completed for this draft.',
  cancelled: 'Validation attempt cancelled. You get one free validation attempt before BrickBuilder AI is notified. The team will take a look. If you don’t hear back within 24 hours, reach out at support@brickbuilder.ai.',
  failed: 'Validation failed. The BrickBuilder AI team will review this model within 24 hours. If you haven’t heard back by then, reach out at support@brickbuilder.ai.',
};
