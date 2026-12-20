"""Queue an admin-reviewed model email for the customer who owns the source draft."""

import logging
import os

from fastapi import HTTPException
from postgrest.exceptions import APIError

from ..utils.authorization import owns_generation
from ..utils.database import execute_query
from ..utils.generation_email import notification_origin, sender
from ..utils.generation_storage import generation_storage
from ..utils.pip_drafts import can_repeat_validation

logger = logging.getLogger(__name__)


async def validation_review_state(storage, generation, auth_info, *, queue=False):
    if (not generation or not can_repeat_validation(auth_info)
            or not owns_generation(generation, auth_info) or not generation.get('admin_validation')
            or generation.get('status') != 'completed' or generation.get('deleted_at')):
        return None
    try:
        result = await execute_query(storage.client.rpc('validation_review_email', {
            'p_id': generation['id'], 'p_admin_id': auth_info['user_id'],
            'p_origin': notification_origin(), 'p_queue': queue,
        }))
    except APIError as exc:
        if not queue and exc.code == 'PGRST202':
            # Ready-email functionality can deploy before this migration in previews.
            return None
        raise
    return result.data


async def validation_review_email(generation_id, auth_info, *, queue=False):
    if not can_repeat_validation(auth_info):
        raise HTTPException(404, 'Validation email is unavailable.')
    generation = await generation_storage.get_generation(generation_id) if generation_storage else None
    try:
        state = await validation_review_state(generation_storage, generation, auth_info)
        if state == 'ready' and queue:
            if not sender() or not os.getenv('RESEND_API_KEY'):
                raise HTTPException(503, 'Email delivery is temporarily unavailable.')
            state = await validation_review_state(generation_storage, generation, auth_info, queue=True)
            if state == 'preview_missing':
                await generation_storage.ensure_generation_preview(generation)
                state = await validation_review_state(generation_storage, generation, auth_info, queue=True)
    except APIError as exc:
        logger.warning('Could not read or queue a validation review email (%s)', exc.code)
        raise HTTPException(503, 'Email delivery is temporarily unavailable.') from None
    if state == 'preview_missing':
        raise HTTPException(409, 'The model preview is unavailable. Try again once it is ready.')
    if not state:
        raise HTTPException(404, 'Validation email is unavailable.')
    return {'status': state}
