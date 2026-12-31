"""Admin-only review queue. Never accept geometry from the approval client."""

from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from ..utils.auth import get_optional_identity
from ..utils.database import execute_query
from ..utils.generation_storage import generation_storage
from ..utils.pip_drafts import can_repeat_validation

TABLE = "pip_assembly_reviews"
SOURCES = "pip_assembly_sources"
SUMMARY = "id,title,status,revision,created_at,reviewed_at,note,fingerprint"
State = Literal["pending", "approved", "needs_work", "rejected", "disabled"]
router = APIRouter(prefix="/admin/assembly-reviews")


async def admin(
    response: Response, identity: Annotated[dict, Depends(get_optional_identity)]
):
    response.headers["Cache-Control"] = "private, no-store"
    if (
        identity.get("auth_method") != "jwt"
        or not identity.get("user_id")
        or not can_repeat_validation(identity)
    ):
        raise HTTPException(403, "Administrator access required")
    return identity["user_id"]


Reviewer = Annotated[str, Depends(admin)]


class Decision(BaseModel):
    status: Literal["approved", "needs_work", "rejected", "disabled"]
    revision: int = Field(ge=0)
    fingerprint: str = Field(pattern="^[a-f0-9]{64}$")
    note: str = Field(default="", max_length=500)


@router.get("")
async def list_reviews(
    user: Reviewer, status: State = "pending", offset: int = Query(0, ge=0)
):
    query = (
        generation_storage.client.table(TABLE)
        .select(SUMMARY, count="exact")
        .eq("status", status)
    )
    result = await execute_query(
        query.order("created_at", desc=True).order("id").range(offset, offset + 19)
    )
    return {"items": result.data, "total": result.count}


@router.get("/{candidate}")
async def detail(candidate: UUID, user: Reviewer):
    db = generation_storage.client
    result = await execute_query(
        db.table(TABLE)
        .select(f"{SUMMARY},recipe,generation_id,indices")
        .eq("id", str(candidate))
        .limit(1)
    )
    if not result.data:
        raise HTTPException(404, "Assembly no longer available")
    row = result.data[0]
    if row["generation_id"]:
        source = await execute_query(
            db.table(SOURCES)
            .select("drawing")
            .eq("generation_id", row["generation_id"])
            .limit(1)
        )
        if source.data:
            row["source"] = source.data[0]["drawing"]
    return row


@router.post("/{candidate}")
async def decide(candidate: UUID, decision: Decision, user: Reviewer):
    previous = {
        "approved": ["pending", "needs_work", "disabled"],
        "disabled": ["approved"],
        "rejected": ["pending", "needs_work", "disabled"],
        "needs_work": ["pending", "rejected", "disabled"],
    }
    update = {
        "status": decision.status,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
        "reviewed_by": user,
        "revision": decision.revision + 1,
        "note": decision.note.strip(),
    }
    query = (
        generation_storage.client.table(TABLE)
        .update(update)
        .eq("id", str(candidate))
        .eq("fingerprint", decision.fingerprint)
        .eq("revision", decision.revision)
        .in_("status", previous[decision.status])
    )
    if not (await execute_query(query)).data:
        raise HTTPException(409, "This review changed. Reload it before deciding.")
    return {"status": decision.status}


async def save_candidates(client, generation_id, batch):
    rows = batch.get("items", [])
    if not rows:
        return
    existing = await execute_query(
        client.table(TABLE)
        .select("fingerprint")
        .in_("fingerprint", [row["fingerprint"] for row in rows])
    )
    known = {row["fingerprint"] for row in existing.data}
    rows = [row for row in rows if row["fingerprint"] not in known]
    if not rows:
        return
    await execute_query(
        client.table(SOURCES).upsert(
            {"generation_id": generation_id, "drawing": batch["source"]},
            on_conflict="generation_id",
            ignore_duplicates=True,
        )
    )
    await execute_query(
        client.table(TABLE).upsert(
            [dict(item, generation_id=generation_id) for item in rows],
            on_conflict="fingerprint",
            ignore_duplicates=True,
        )
    )


async def approved(client):
    # Fetch only the approved fragments. Private source drawings, notes and user IDs stay here.
    entries = []
    while True:
        query = (
            client.table(TABLE)
            .select("fingerprint,recipe")
            .eq("status", "approved")
            .order("id")
            .range(len(entries), len(entries) + 99)
        )
        rows = (await execute_query(query)).data
        entries.extend(rows)
        if len(rows) < 100:
            return entries
