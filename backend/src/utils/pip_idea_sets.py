"""A set is sold once, only when all requested previews are ready."""

import asyncio
import json
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import model_validator
from postgrest.exceptions import APIError

from . import billing
from .pip_idea_preview import IdeaPreviewRequest, idea_preview
from .pip_suggestions import SuggestionRequest, suggestions

_ACTIVE: set[str] = set()
_PREVIEW_SLOTS = asyncio.Semaphore(12)


class IdeaSetRequest(SuggestionRequest):
    request_id: UUID
    # Older clients never showed a price. They must not initiate a paid request.
    credits: int

    @model_validator(mode='after')
    def confirm_price(self):
        if self.credits != (10 if self.parts_inventory else 5):
            raise ValueError('Refresh the page to confirm the price.')
        return self


async def _preview(idea: dict, request: IdeaSetRequest) -> dict:
    async with _PREVIEW_SLOTS:
        spec = IdeaPreviewRequest(prompt=idea['prompt'], parts_inventory=request.parts_inventory)
        for attempt in range(2):
            try:
                return {**idea, **await idea_preview(spec)}
            except HTTPException as exc:
                if attempt or exc.status_code != 503:
                    raise


async def generate_set(request: IdeaSetRequest) -> list[dict]:
    jobs = []
    try:
        async with asyncio.timeout(55):
            async for page in await suggestions(request):
                for idea in json.loads(page):
                    jobs.append(asyncio.create_task(_preview(idea, request)))
            if len(jobs) != request.count:
                raise HTTPException(503, 'Could not finish your ideas. No credits were charged.')
            return await asyncio.gather(*jobs)
    except TimeoutError:
        raise HTTPException(503, 'Could not finish previews. No credits were charged.') from None
    finally:
        for job in jobs:
            if not job.done():
                job.cancel()
        if jobs:
            await asyncio.gather(*jobs, return_exceptions=True)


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
