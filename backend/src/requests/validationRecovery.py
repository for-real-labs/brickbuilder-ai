"""Validate idle drafts and resume failed customer validations from the durable production queue."""

import asyncio
import logging

from .pipModelCall import PipModelCallRequest
from .pipToBricks import pip_to_bricks
from .validationReviewEmail import validation_review_email
from ..utils import owner_alerts
from ..utils.database import execute_query
from ..utils.pip_drafts import VALIDATION_ADMIN_EMAIL, is_pip_draft
from ..utils.saved_parts_inventory import load_inventory

logger = logging.getLogger(__name__)


async def advance(storage, job):
    """Take at most one action per lease. True means the incident is resolved."""
    customer_id = job["validation_id"]

    async def escalate(message, model_id=customer_id):
        return await owner_alerts.report(
            "Pip validation needs review",
            f"{message}\nModel: https://brickbuilder.ai/?id={model_id}&exact=1\n"
            f"Customer model: https://brickbuilder.ai/?id={customer_id}&exact=1",
            f"validation-recovery/{customer_id}",
        )

    ids = [customer_id, job["first_id"], job["second_id"]]
    result = await execute_query(storage.client.table("generations").select("*").in_("id", ids))
    rows = {row["id"]: row for row in result.data}
    source = rows.get(customer_id)
    if not source or source.get("deleted_at") or source["status"] != "failed":
        return True
    if not job["admin_id"] or source.get("admin_validation") or not is_pip_draft(source):
        return await escalate("Automatic validation is unavailable.")
    admin = {"authenticated": True, "is_anonymous": False, "user_id": job["admin_id"],
             "user_email": VALIDATION_ADMIN_EMAIL}

    for attempt_id in ids[1:]:
        attempt = rows.get(attempt_id)
        if not attempt:
            if job["expired"]:
                return await escalate("Automatic validation could not start in time.", source["id"])
            request = PipModelCallRequest(source_generation_id=source["id"], prompt="Validate and repair this model",
                                          detail_level=source.get("detail_level") or 40)
            # Preserve the customer's parts limits without granting access to their saved lists.
            # Pip automatically reloads the inventory for same-owner revisions.
            inherits_inventory = source["id"] != customer_id and source.get("has_parts_inventory")
            if rows[customer_id].get("has_parts_inventory") and not inherits_inventory:
                request.parts_inventory = await load_inventory(storage, customer_id)
            await pip_to_bricks(request, admin, source, validate=True, recovery_id=attempt_id)
            return False
        if (not attempt.get("admin_validation") or attempt["user_id"] != admin["user_id"]
                or attempt["validation_source_id"] != source["id"] or attempt.get("deleted_at")):
            return await escalate("The automatic validation revision is unavailable.")
        if attempt["status"] == "completed":
            try:
                delivery = await validation_review_email(attempt_id, admin, queue=True)
            except Exception:
                if not job["expired"]:
                    raise
                return await escalate("Validation passed but the customer email could not be queued.", attempt_id)
            if delivery["status"] == "sent":
                return True
            if delivery["status"] == "failed" or job["expired"]:
                return await escalate("Validation passed but customer email delivery is unconfirmed.", attempt_id)
            return False
        if attempt["status"] == "cancelled":
            return await escalate("Automatic validation was cancelled.", attempt_id)
        if attempt["status"] != "failed":
            if job["expired"]:
                return await escalate("Automatic validation has not finished.", attempt_id)
            return False
        source = attempt
    return await escalate("Both automatic validation attempts failed.", source["id"])


async def process_one(storage):
    result = await execute_query(storage.client.rpc("claim_validation_recovery", {}))
    job = result.data
    if not job:
        return False
    if await advance(storage, job):
        await execute_query(storage.client.table("validation_recoveries").update({"available_at": None})
                            .eq("validation_id", job["validation_id"]).eq("lease", job["lease"]))
    return True


def start_validation_recovery(storage):
    if not storage or not owner_alerts.production():
        return None

    async def run():
        while True:
            try:
                if await process_one(storage):
                    continue
            except Exception as exc:
                logger.warning("Validation recovery deferred (%s)", type(exc).__name__)
            await asyncio.sleep(15)

    return asyncio.create_task(run())
