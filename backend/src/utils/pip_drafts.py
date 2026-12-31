"""Read saved build drafts and track Pip validation attempts."""

import asyncio
import io
import json
from collections import Counter
import logging
import zipfile

from .authorization import owns_generation
from .building_agents import PIP_AGENTS, PIP_ADMIN_EMAIL as VALIDATION_ADMIN_EMAIL
from .database import execute_query

DRAFT_ARCHIVE = "pip-draft.zip"
DRAFT_MODEL = "model.ldr"
MAX_DRAFT_FILE_BYTES = 16 * 1024 * 1024
# Persisted discriminator used by existing Supabase migrations.
DRAFT_ERROR = ("Fable could not finish a model that passes its checks. "
               "Download the unverified draft and its failed checks.")

LEGACY_DRAFT_ERROR = "Instruction verification failed. Download the unverified draft and its failed checks."

VALIDATION_FAILED = ("Validation failed. The BrickBuilder AI team will review this model within 24 hours. "
                     "If you haven’t heard back by then, reach out at support@brickbuilder.ai.")
VALIDATION_CANCELLED = ("Validation attempt cancelled. You get one free validation attempt before BrickBuilder AI is "
                        "notified. The team will take a look. If you don’t hear back within 24 hours, "
                        "reach out at support@brickbuilder.ai.")
VALIDATION_MESSAGES = {
    "failed": VALIDATION_FAILED,
    "in_progress": "Validation is already in progress.",
    "completed": "Validation has already completed for this draft.",
    "cancelled": VALIDATION_CANCELLED,
}


def can_repeat_validation(auth_info: dict) -> bool:
    return bool(auth_info.get("authenticated") and not auth_info.get("is_anonymous")
                and (auth_info.get("user_email") or "").lower() == VALIDATION_ADMIN_EMAIL)


async def validation_attempt(storage, draft: dict) -> dict | None:
    if draft.get("validation_source_id"):
        return draft
    rows = await execute_query(storage.client.table("generations")
        .select("id,status,user_id,user_type,billing_livemode,admin_validation")
        .eq("validation_source_id", draft["id"]).order("admin_validation").order("created_at").order("id").limit(1))
    attempt = next(iter(rows.data), None)
    if not attempt or not attempt.get("admin_validation"):
        return attempt
    # Only a scheduled repair consumes the idle draft's validation slot.
    # Manual admin work leaves the customer's own attempt available.
    if not attempt.get("billing_livemode"):
        return None
    timers = await execute_query(storage.client.table("validation_recoveries")
        .select("second_id,available_at").eq("validation_id", draft["id"]).eq("first_id", attempt["id"]))
    if not timers.data:
        return None
    if attempt["status"] != "failed":
        return attempt
    timer = timers.data[0]
    second = await execute_query(storage.client.table("generations")
        .select("id,status,user_id,user_type,billing_livemode").eq("id", timer["second_id"]))
    if second.data:
        return second.data[0]
    return {**attempt, "status": "queued"} if timer["available_at"] else attempt


def validation_status(attempt: dict) -> str:
    status = attempt["status"]
    return status if status in {"failed", "completed", "cancelled"} else "in_progress"


async def draft_credit_refunded(storage, row: dict) -> bool:
    if row.get("user_type") != "authenticated" or row.get("personal_billing"):
        return False
    result = await execute_query(storage.client.table("billing_credit_history").select("id")
        .eq("reference", row["id"]).eq("user_id", row["user_id"])
        .eq("livemode", row.get("billing_livemode", True)).eq("kind", "refund").limit(1))
    return bool(result.data)


def validation_findings(archive: bytes) -> tuple[str, frozenset[str]]:
    """Supply the checker messages, including part IDs, coordinates and section names."""
    with zipfile.ZipFile(io.BytesIO(archive)) as draft:
        info = draft.getinfo("verification.json")
        if info.file_size > MAX_DRAFT_FILE_BYTES:
            raise ValueError("Oversized verification report")
        report = json.loads(draft.read(info))
    errors = report["errors"]
    if not isinstance(errors, list):
        raise ValueError("Invalid verification report")
    details = [f"- {issue['kind']}: {issue['message']}" for issue in errors]
    sections = set(report.get("modules") or {})
    touched = set()
    for issue in errors:
        named = {name for name in sections if f"[{name}]" in issue["message"]}
        if not named:
            # A global failure, e.g. a piece limit, can require work across sections.
            touched = sections
            break
        touched.update(named)
    prompt = ("Use the selected draft as your starting model. Re-run the physical checks. "
            "Repair the named parts in place or replace them and their necessary connections. Keep each modeled feature. "
            "Preserve the other sections, appearance, and piece limit. If the model already "
            "passes, finish with the existing geometry. Recheck the entire model before finishing.\n"
            + ("\n".join(details)[:14000] or "The saved report lists no physical errors."))

    return prompt, frozenset(sections - touched)


def validate_preserved_sections(before: str, after: str, sections: frozenset[str]) -> None:
    def placements(text):
        current = "model"
        result = Counter()
        for line in text.splitlines():
            if line.startswith("0 // "):
                current = line[5:].strip()
            elif line.startswith("1 "):
                fields = line.split()
                result[(current, fields[1], *map(float, fields[2:14]), fields[14].lower())] += 1
        return result

    original, repaired = placements(before), placements(after)
    if {part[0] for part in original} - {part[0] for part in repaired}:
        raise ValueError("The repair removed an entire original section.")
    if ({p: n for p, n in original.items() if p[0] in sections}
            != {p: n for p, n in repaired.items() if p[0] in sections}):
        raise ValueError("The repair changed geometry outside the reported sections.")


logger = logging.getLogger(__name__)


def is_pip_draft(generation: dict) -> bool:
    # The worker records this message after saving the private archive.
    if generation.get("model_used_3d") not in PIP_AGENTS:
        return False
    status = generation.get("status")
    if generation.get("validation_source_id"):
        return status in {"failed", "cancelled"}
    return status == "failed" and generation.get("error_message") == DRAFT_ERROR


def is_model_draft(row: dict) -> bool:
    return is_pip_draft(row) or (
        row.get("endpoint") == "novaToBricks" and row.get("status") == "failed"
        and row.get("error_message") in (DRAFT_ERROR, LEGACY_DRAFT_ERROR)
    )


def can_read_draft(row: dict, auth_info: dict) -> bool:
    # Pip geometry is shared by link. Other agents' draft archives are owner-only.
    return is_pip_draft(row) or (is_model_draft(row) and owns_generation(row, auth_info))


def _read_model(archive: bytes) -> str | None:
    with zipfile.ZipFile(io.BytesIO(archive)) as draft:
        model = draft.getinfo(DRAFT_MODEL)
        if model.file_size > MAX_DRAFT_FILE_BYTES:
            return None
        content = draft.read(model).decode("utf-8")
        if any(line.split(maxsplit=1)[:1] == ["1"] for line in content.splitlines()):
            return content
        return None


def download_archive(bucket, artifact_id, endpoint):
    if endpoint != "novaToBricks":
        try:
            return bucket.download(f"{artifact_id}/{DRAFT_ARCHIVE}")
        except Exception:
            pass
    return bucket.download(f"{artifact_id}/nova-draft.zip")


async def draft_archive(storage, row: dict) -> bytes:
    """A failed validation can be interrupted before it writes its own archive."""
    bucket = storage.client.storage.from_("generation-output")
    seen = set()
    while row["id"] not in seen:
        seen.add(row["id"])
        try:
            return await asyncio.to_thread(download_archive, bucket, row["id"], row.get("endpoint"))
        except Exception:
            parent = row.get("validation_source_id")
            previous = await storage.get_generation(parent, include_deleted=True) if parent else None
            if not previous:
                raise
            if any(row.get(key) != previous.get(key) for key in ("user_id", "user_type")):
                # A fork whose snapshot upload failed can fall back to the exact draft while its link is still live.
                if row.get("generation_id") != row["id"] or previous.get("deleted_at") or not is_pip_draft(previous):
                    raise
            row = previous
    raise ValueError("Invalid validation source chain")


async def read_draft_model(storage, row: dict, *, expected: bool = True) -> str | None:
    """Extract display geometry from a saved draft archive."""
    try:
        archive = await draft_archive(storage, row)
        return await asyncio.to_thread(_read_model, archive)
    except Exception:
        log_missing = logger.warning if expected else logger.debug
        log_missing("Could not read draft for %s", row["id"], exc_info=True)
        return None
