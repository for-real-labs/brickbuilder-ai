"""Read the model from Pip's private archive of a rejected build."""

import asyncio
import io
import logging
import zipfile

from .building_agents import PIP_AGENTS

DRAFT_ARCHIVE = "nova-draft.zip"
DRAFT_MODEL = "model.ldr"
MAX_DRAFT_FILE_BYTES = 16 * 1024 * 1024
DRAFT_ERROR = ("Fable could not finish a model that passes its checks. "
               "Download the unverified draft and its failed checks.")

logger = logging.getLogger(__name__)


def is_pip_draft(generation: dict) -> bool:
    # The worker records this message after saving the private archive.
    return (generation.get("status") == "failed"
            and generation.get("model_used_3d") in PIP_AGENTS
            and generation.get("error_message") == DRAFT_ERROR)


def _read_model(archive: bytes) -> str | None:
    with zipfile.ZipFile(io.BytesIO(archive)) as draft:
        model = draft.getinfo(DRAFT_MODEL)
        if model.file_size > MAX_DRAFT_FILE_BYTES:
            return None
        content = draft.read(model).decode("utf-8")
        if any(line.split(maxsplit=1)[:1] == ["1"] for line in content.splitlines()):
            return content
        return None


async def read_pip_draft(storage, generation_id: str) -> str | None:
    """Callers must verify ownership before requesting draft content."""
    try:
        bucket = storage.client.storage.from_("generation-output")
        archive = await asyncio.to_thread(bucket.download, f"{generation_id}/{DRAFT_ARCHIVE}")
        return await asyncio.to_thread(_read_model, archive)
    except Exception:
        logger.warning("Could not read Pip draft for %s", generation_id, exc_info=True)
        return None
