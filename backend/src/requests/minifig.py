"""Generate printable sticker artwork and commit each paid edit once."""
import asyncio
import base64
import io
import json
import os
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image, ImageDraw
from postgrest.exceptions import APIError
from pydantic import BaseModel, Field, StringConstraints, model_validator

from ..utils.openai_client import open_client
from ..utils import billing
from ..utils.auth import get_optional_identity
from ..utils.database import execute_query
from ..utils.llm_tool_conversation import OPENAI_URL
from .buildBuddy import limit_buddy_requests

router = APIRouter(prefix="/minifig")
MODEL = "gpt-6.2-sol"
Panel = Literal["chest", "face", "back", "helmetBack", "rightSleeve", "leftSleeve", "leftLeg", "rightLeg", "leftLegBack", "rightLegBack"]
SIZES = {"chest": (11, 11), "back": (11, 11), "face": (9, 6), "helmetBack": (9, 6),
         "rightSleeve": (4, 7), "leftSleeve": (4, 7), "leftLeg": (6, 8), "rightLeg": (6, 8),
         "leftLegBack": (6, 8), "rightLegBack": (6, 8)}
PNG = Annotated[str, StringConstraints(pattern=r"^data:image/png;base64,[A-Za-z0-9+/]+=*$", max_length=1_600_000)]
Coord = Annotated[float, Field(ge=0, le=100)]


class Edit(BaseModel):
    parent: UUID | None = None
    request_id: UUID
    prompt: str = Field(max_length=2000)
    reference: PNG | None = None
    artwork: dict[Panel, PNG]
    panel: Panel

    @model_validator(mode="after")
    def has_input(self):
        if not self.prompt.strip() and not self.reference:
            raise ValueError("Add a prompt or reference image.")
        return self


class Mark(BaseModel):
    shape: Literal["polygon", "line", "ellipse"]
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    points: list[tuple[Coord, Coord]] = Field(min_length=2, max_length=100)
    width: float = Field(ge=.3, le=30)


class Sticker(BaseModel):
    panel: Panel
    mode: Literal["overlay", "replace"]
    marks: list[Mark] = Field(max_length=100)


class Design(BaseModel):
    stickers: list[Sticker] = Field(min_length=1, max_length=len(SIZES))


def decode(src):
    with Image.open(io.BytesIO(base64.b64decode(src.split(",", 1)[1], validate=True))) as image:
        if image.format != "PNG" or max(image.size) > 1024:
            raise ValueError("Choose a PNG image up to 1024 pixels wide and tall.")
        return image.convert("RGBA")


def paint(plan, current):
    result = dict(current)
    for sticker in plan.stickers:
        w, h = (n * 48 for n in SIZES[sticker.panel])
        surface = (decode(result[sticker.panel]).resize((w, h))
                   if sticker.mode == "overlay" and sticker.panel in result else Image.new("RGBA", (w, h)))
        draw = ImageDraw.Draw(surface)
        for mark in sticker.marks:
            points = [(round(x * (w-1) / 100), round(y * (h-1) / 100)) for x, y in mark.points]
            if mark.shape == "line":
                draw.line(points, fill=mark.color, width=max(1, round(w * mark.width / 100)), joint="curve")
            elif mark.shape == "ellipse":
                (x1, y1), (x2, y2) = points[:2]
                draw.ellipse((min(x1,x2), min(y1,y2), max(x1,x2), max(y1,y2)), fill=mark.color)
            else:
                draw.polygon(points, fill=mark.color)
        buf = io.BytesIO()
        surface.save(buf, format="PNG")
        result[sticker.panel] = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    return result


async def design(edit, key):
    content = [{"type": "input_text", "text": f"Selected panel: {edit.panel}. Request: {edit.prompt}"}]
    for label, src in [*edit.artwork.items(), ("Reference photo", edit.reference)]:
        if src:
            content.extend([{"type": "input_text", "text": label}, {"type": "input_image", "image_url": src}])
    instructions = ("Design crisp printable minifigure stickers. Compose original illustrations using colored "
        "polygons, ellipses and lines. Match references. Select the appropriate panels, prioritizing the "
        "selected panel for ambiguous edits. Use overlay to add to existing art or replace to redraw. "
        "Return one JSON object matching the schema. Coordinates and stroke widths are percentages "
        "of panel dimensions, origin upper left. Ellipse points are opposite corners. "
        + json.dumps(Design.model_json_schema()))
    async with open_client(key) as client:
        response = await client.post(OPENAI_URL, json={"model": MODEL, "store": False,
            "max_output_tokens": 9000, "text":{"format":{"type":"json_object"}},
            "input":[{"role":"developer","content":instructions},{"role":"user","content":content}]})
        response.raise_for_status()
        data = response.json()
    parts = [chunk["text"] for message in data["output"] for chunk in message.get("content", [])
             if chunk.get("type") == "output_text"]
    return paint(Design.model_validate_json("".join(parts)), edit.artwork)


@router.post("/edit")
async def edit_stickers(edit: Edit, request: Request, identity: dict = Depends(get_optional_identity)):
    local = billing.local_unmetered() and request.client and request.client.host in ("127.0.0.1", "::1")
    user = None if local else billing.account_id(identity)
    limit_buddy_requests(request, identity)
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "The minifig design agent needs an OpenAI connection.")
    if user:
        previous = await execute_query(billing.client().table("minifig_edits").select("artwork")
            .eq("user_id", user).eq("livemode", billing.live_mode()).eq("id", str(edit.request_id)).limit(1))
        if previous.data:
            return {"artwork": previous.data[0]["artwork"], "credits": 10}
        wallet = await billing.wallet(user)
        available = billing.public_wallet(wallet)
        if available["monthly_remaining"] + available["apple_remaining"] < 10:
            raise HTTPException(402, "This edit needs 10 BrickBuilder credits.")
    try:
        for src in [*edit.artwork.values(), edit.reference]:
            if src:
                await asyncio.to_thread(decode, src)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Choose a valid sticker image.") from None
    try:
        artwork = await design(edit, key)
    except (httpx.HTTPError, ValueError, KeyError):
        raise HTTPException(502, "Sol could not finish this edit. No credits were charged.") from None
    if user:
        try:
            artwork = await billing.rpc("commit_minifig_edit", p_user=user, p_live=billing.live_mode(),
                                        p_id=str(edit.request_id), p_artwork=artwork, p_title=edit.prompt.strip() or "Image reference",
                                        p_parent=str(edit.parent) if edit.parent else None)
        except APIError as exc:
            if "BB_CREDITS_EXHAUSTED" in str(exc):
                raise HTTPException(402, "This edit needs 10 BrickBuilder credits.") from None
            raise
    return {"artwork": artwork, "credits": 10 if user else 0}

class ManualRevision(BaseModel):
    id: UUID
    parent: UUID | None = None
    title: str = Field(min_length=1, max_length=100)
    artwork: dict[Panel, PNG]


def revisions(identity, columns):
    return (billing.client().table("minifig_edits").select(columns)
            .eq("user_id", billing.account_id(identity)).eq("livemode", billing.live_mode()))


@router.get("/revisions")
async def list_revisions(identity: dict = Depends(get_optional_identity)):
    rows = await execute_query(revisions(identity, "id,parent,title,created_at")
                               .order("created_at", desc=True).limit(200))
    return rows.data


@router.get("/revisions/{revision_id}")
async def read_revision(revision_id: UUID, identity: dict = Depends(get_optional_identity)):
    rows = await execute_query(revisions(identity, "artwork").eq("id", str(revision_id)).limit(1))
    if not rows.data:
        raise HTTPException(404, "Revision unavailable.")
    return rows.data[0]


@router.post("/revisions")
async def manual_revision(revision: ManualRevision, request: Request, identity: dict = Depends(get_optional_identity)):
    user = billing.account_id(identity)
    limit_buddy_requests(request, identity)
    try:
        for src in revision.artwork.values():
            await asyncio.to_thread(decode, src)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Invalid sticker artwork.") from None
    await execute_query(billing.client().table("minifig_edits").upsert(
        {**revision.model_dump(mode="json"), "user_id": user, "livemode": billing.live_mode()},
        on_conflict="user_id,livemode,id", ignore_duplicates=True))
    return {"id": revision.id}
