"""Owner-only, single-use decisions for a waiting Premium worker."""
import base64
import time
from functools import lru_cache
from typing import Literal
from zipfile import ZipFile

from fastapi import HTTPException
from pydantic import BaseModel, Field

from ..utils.authorization import owns_generation
from ..utils.database import execute_query

WAIT_SECONDS = 15 * 60


class Decision(BaseModel):
    review_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    action: Literal["more", "build"]
    selected: list[str] = Field(max_length=40)


@lru_cache(maxsize=128)
def card(key):
    from pip_premium_chatgpt.engine.portfolio import REF, catalog

    row = catalog()[key]
    parent = catalog().get(row.get("parent"), {})
    with ZipFile(REF / "portfolio" / row["book"]) as book:
        image = base64.b64encode(book.read(key + ".webp")).decode()
    return dict(id=key, kind=row["kind"], title=row.get("section") or row["feature"],
                parent=parent.get("feature"), author=row["author"], pieces=row.get("count"),
                image="data:image/webp;base64," + image)


async def current(storage, generation_id, auth):
    row = await storage.get_generation(generation_id)
    if not row or not owns_generation(row, auth):
        raise HTTPException(404, "Generation not found")
    return (row.get("example_selection") or {}) if row["status"] == "processing" else {}


async def read(storage, generation_id, auth):
    offer = await current(storage, generation_id, auth)
    if offer.get("review_id") and time.time() >= offer["expires"]:
        return {"done": True}
    if not offer.get("review_id"):
        return {"done": offer.get("action") == "build"}
    return {**offer, "cards": [card(key) for key in offer["ids"]]}


async def decide(storage, generation_id, auth, decision):
    offer = await current(storage, generation_id, auth)
    if offer.get("review_id") != decision.review_id or time.time() >= offer["expires"]:
        raise HTTPException(409, "This review has changed. Refresh the selection.")
    if not set(decision.selected) <= set(offer["ids"]) or (
        offer["exhausted"] and decision.action == "more"
    ):
        raise HTTPException(422, "Choose from the current references.")
    answer = {"answered": decision.review_id, "action": decision.action, "selected": decision.selected}
    query = (
        storage.client.table("generations").update({"example_selection": answer})
        .eq("id", generation_id).eq("status", "processing")
        .eq("example_selection->>review_id", decision.review_id)
    )
    result = await execute_query(query)
    if not result.data:
        raise HTTPException(409, "This review has already been answered.")
    return {"accepted": True}


class Review:
    def __init__(self):
        self.token = None
        self.expires = None

    async def poll(self, storage, generation_id, offer, progress):
        if self.expires is None:
            self.expires = time.time() + WAIT_SECONDS
        if time.time() >= self.expires:
            raise ValueError("The example review expired before building began. Please start a new build.")
        token = offer["review_id"]
        if self.token != token:
            await storage.save_example_selection(generation_id, dict(offer, expires=self.expires))
            self.token = token
            await progress("Waiting for you to review Pip’s examples")
            return None
        result = await execute_query(storage.client.table("generations")
                                     .select("example_selection,status").eq("id", generation_id))
        if not result.data or result.data[0]["status"] != "processing":
            raise ValueError("This build is no longer active.")
        answer = result.data[0].get("example_selection") or {}
        if answer.get("answered") == self.token:
            await progress("Finding more examples" if answer["action"] == "more" else "Designing your model")
            return answer
