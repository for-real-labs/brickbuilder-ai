"""Start a paid instruction job for an immutable Studio or LDraw upload."""
import asyncio
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from pathlib import PurePosixPath
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import HTTPException, UploadFile
from postgrest.exceptions import APIError

from .uploadLdraw import read_upload_bytes, save_profile_upload, store_original
from ..utils.ldraw_upload import normalize_ldraw_upload
from ..utils import billing
from ..utils.auth import handle_auth_and_tracking
from ..utils.generation_storage import generation_storage
from ..utils.generation_tasks import start_generation_task
from ..utils.instruction_generator import add_directions, describe_steps, plan_instructions
from ..utils.llm_output import run_with_output
from ..utils.pip_source_model import flat_view

logger = logging.getLogger(__name__)
_planners = ThreadPoolExecutor(max_workers=2, thread_name_prefix="instruction-planner")


async def _generate(job_id, model, title, key, on_thinking, on_progress, *, allow_approximate=False):
    try:
        await generation_storage.update_status(job_id, "processing")
        await on_progress("Checking part connections and planning the build order")
        planner = partial(plan_instructions, allow_approximate=True) if allow_approximate else plan_instructions
        future = asyncio.get_running_loop().run_in_executor(_planners, planner, model, title)
        try:
            while not future.done():
                await asyncio.wait([future], timeout=30)
                await generation_storage.heartbeat(job_id)
            ldraw, steps = future.result()
        finally:
            future.cancel()

        async def progress(step):
            await generation_storage.heartbeat(job_id)
            await on_progress(f"Writing directions for step {step} of {len(steps)}")

        content = ldraw if steps is None else add_directions(ldraw, await describe_steps(steps, key, progress))
        await generation_storage.store_model_file(job_id, content, "ldr", raise_on_error=True)
        await generation_storage.store_parts_list_csv(job_id, flat_view(content) if steps is None else content, raise_on_error=True)
        await generation_storage.update_status(job_id, "completed")
    except Exception as exc:
        logger.exception("Instruction generation failed for %s", job_id)
        reason = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError) else "Unable to generate instructions for this model."
        await generation_storage.record_failure(job_id, reason, f"{type(exc).__name__}: {exc}")
        return reason


async def generate_instructions(file: UploadFile, request_id: UUID, identity: dict, *, allow_approximate=False):
    owner = billing.account_id(identity)
    await billing.require_enabled()
    await billing.require_generation_subscription(identity)
    key = os.getenv("OPENAI_API_KEY")
    if generation_storage is None or not key:
        raise HTTPException(503, "Instruction generation is temporarily unavailable.")
    filename, data = await read_upload_bytes(file)

    async def retain_rejected(reason: str):
        await save_profile_upload(generation_storage, filename=filename, data=data, request_id=request_id,
            owner=owner, user_type='authenticated', entry_page='/lego-instruction-generator', rejection=reason)

    try:
        model = await asyncio.to_thread(normalize_ldraw_upload, filename, data, inventory_only=True, instructions=True)
    except (ValueError, UnicodeError) as exc:
        await retain_rejected(str(exc))
        raise HTTPException(400, str(exc)) from None
    path = PurePosixPath(filename.replace("\\", "/"))
    title = " ".join(path.stem.split())[:100] or "Uploaded model"
    job_id = str(uuid5(NAMESPACE_URL, f"instructions:{owner}:{request_id}:{sha256(model.encode()).hexdigest()}"))
    result = {"generation_id": job_id}
    if await generation_storage.get_generation(job_id):
        return result
    handle_auth_and_tracking(identity, "/generateInstructions", {"format": path.suffix.lower()}, required_credits=20)
    try:
        await generation_storage.create_generation(generation_id=job_id, user_id=owner, user_type="authenticated",
            prompt=f"Building instructions for {title}", detail_level=40, endpoint="generateInstructions",
            input_type="ldraw", input_format=path.suffix.lower()[1:], entry_page="/lego-instruction-generator")
    except HTTPException as exc:
        if exc.status_code in {402, 403, 429}:
            await retain_rejected(str(exc.detail))
        raise
    except APIError as exc:
        if exc.code == "23505" and await generation_storage.get_generation(job_id):
            return result
        raise
    try:
        await store_original(generation_storage, job_id, filename, data)
    except Exception:
        await generation_storage.record_failure(job_id, 'Unable to save the original upload.', 'Source upload failed')
        raise HTTPException(503, 'Unable to save the original upload. Please try again.') from None
    generate = partial(_generate, allow_approximate=allow_approximate)
    start_generation_task(job_id, run_with_output(job_id, generate, model, title, key, native_progress=True))
    return result
