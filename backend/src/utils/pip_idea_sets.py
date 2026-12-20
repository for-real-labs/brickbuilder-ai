"""A set is sold once if at least one preview is ready."""

import asyncio
import base64
import json
import logging
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import model_validator
from postgrest.exceptions import APIError

from . import billing, owner_alerts
from .pip_idea_preview import IdeaPreviewRequest, PreviewUnavailable, idea_preview
from .pip_suggestions import SuggestionRequest, suggestions

_ACTIVE: set[str] = set()
_PREVIEW_SLOTS = asyncio.Semaphore(12)
_SET_TIMEOUT = 55


class IdeaSetRequest(SuggestionRequest):
    request_id: UUID
    # Older clients never showed a price. They must not initiate a paid request.
    credits: int
    # Clients predating partial results reject short sets. Don't bill them for unusable results.
    accept_partial: bool = False

    @model_validator(mode='after')
    def confirm_price(self):
        if self.credits != (10 if self.parts_inventory else 5):
            raise ValueError('Refresh the page to confirm the price.')
        return self


async def _preview(idea: dict, request: IdeaSetRequest) -> dict:
    async with _PREVIEW_SLOTS:
        spec = IdeaPreviewRequest(prompt=idea['prompt'], parts_inventory=request.parts_inventory)
        previous = None
        for attempt in range(2):
            try:
                preview = await idea_preview(spec)
                if not preview.get('png') or not preview.get('ldr'):
                    raise PreviewUnavailable('Incomplete preview', preview.get('ldr'), preview.get('png'))
                return {**idea, **preview}
            except HTTPException as exc:
                if isinstance(exc, PreviewUnavailable):
                    if previous and not exc.png and (previous.png or previous.model and not exc.model):
                        raise previous from exc
                    previous = exc
                if attempt or exc.status_code != 503:
                    raise


def preview_count(ideas: list[dict]) -> int:
    return sum(not idea.get('preview_failed') for idea in ideas)


def _failed_idea(brief: dict, failure: BaseException) -> dict:
    # An idea can be used as a build prompt even when it has no usable sketch.
    idea = {**brief, 'preview_failed': True}
    if isinstance(failure, PreviewUnavailable):
        if failure.model:
            idea['ldr'] = failure.model
        if failure.png:
            idea['png'] = failure.png
    return idea


async def _report_failure(request, ideas, results, reason):
    ready = preview_count(ideas)
    mode = 'existing parts' if request.parts_inventory else 'regular'
    lines = [f'{ready} of {request.count} previews succeeded ({mode}).',
             f'Request: {request.request_id}', f'Prompt: {request.prompt.strip() or "(none)"}',
             f'Reference photos: {len(request.image_inputs)}']
    if len(ideas) < request.count:
        lines.append(f'{request.count - len(ideas)} missing ideas. {reason or "Too few valid suggestions."}')
    attachments = []
    for index, (brief, result) in enumerate(zip(ideas, results, strict=True), 1):
        label = f'preview-{index}'
        if isinstance(result, dict):
            status = 'Ready'
        elif isinstance(result, PreviewUnavailable):
            status = result.reason
        else:
            status = 'Timed out' if isinstance(result, asyncio.CancelledError) else f'Failed ({type(result).__name__})'
        if brief.get('png'):
            attachments.append({'filename': label + '.png', 'content': brief['png']})
        if model := brief.get('ldr'):
            attachments.append({'filename': label + '.ldr', 'content': base64.b64encode(model.encode()).decode()})
        lines.append(f'\n{index}. {brief["title"]} — {status}\n{brief["prompt"]}')
    detail = owner_alerts.redact('\n'.join(lines).replace('\x00', ''))
    await owner_alerts.report(owner_alerts.PIP_PREVIEW_FAILURE, detail,
                              f'pip-suggestions/{request.request_id}', attachments=attachments)


async def generate_set(request: IdeaSetRequest) -> list[dict]:
    briefs, jobs = [], []
    reason = None
    try:
        async with asyncio.timeout(_SET_TIMEOUT):
            try:
                async for page in await suggestions(request):
                    for idea in json.loads(page):
                        briefs.append(idea)
                        jobs.append(asyncio.create_task(_preview(idea, request)))
            except Exception as exc:
                reason = f'Idea generation failed ({type(exc).__name__}).'
            if jobs:
                # An individual failure must not cancel its siblings.
                await asyncio.wait(jobs)
    except TimeoutError:
        reason = 'Idea generation timed out.'
    finally:
        for job in jobs:
            if not job.done():
                job.cancel()
        results = await asyncio.gather(*jobs, return_exceptions=True)
    ideas = [result if isinstance(result, dict) else _failed_idea(brief, result)
             for brief, result in zip(briefs, results, strict=True)]
    if preview_count(ideas) < request.count:
        try:
            await _report_failure(request, ideas, results, reason)
        except Exception as exc:
            logging.getLogger(__name__).warning('Preview failure alert unavailable (%s)', type(exc).__name__)
    if not ideas:
        raise HTTPException(503, 'No suggestions were ready. No credits were charged.')
    return ideas


async def paid_set(request: IdeaSetRequest, user: str, http_request: Request) -> list[dict]:
    if user in _ACTIVE:
        raise HTTPException(409, 'Your ideas are still loading.')
    _ACTIVE.add(user)
    params = dict(p_user=user, p_live=billing.live_mode(), p_id=str(request.request_id), p_count=request.count)
    try:
        saved = await billing.rpc('billing_pip_ideas', **params, p_ideas=None)
        if saved:
            return saved
        ideas = await generate_set(request)
        ready = preview_count(ideas)
        if ready < request.count and not request.accept_partial:
            raise HTTPException(409, 'Refresh to see partial sets. No credits were charged.')
        if not ready:
            return ideas
        if await http_request.is_disconnected():
            raise HTTPException(499, 'Cancelled.')
        return await billing.rpc('billing_pip_ideas', **params, p_ideas=ideas)
    except APIError as exc:
        if 'BB_CREDITS_EXHAUSTED' in str(exc):
            raise HTTPException(402, f'This set costs {request.credits} credits.') from None
        if 'BB_IDEAS_EXPIRED' in str(exc):
            raise HTTPException(410, 'This set has expired.') from None
        raise HTTPException(503, 'Could not load your ideas.') from None
    finally:
        _ACTIVE.discard(user)
