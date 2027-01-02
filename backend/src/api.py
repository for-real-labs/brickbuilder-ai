import asyncio
import os
import re
import logging
from typing import Annotated
from urllib.parse import urlparse

import httpx
from uuid import UUID
from contextlib import asynccontextmanager

# Configure headless mode for Open3D before any imports
os.environ["DISPLAY"] = ":99"
os.environ["OPEN3D_HEADLESS"] = "1" 
os.environ["PYOPENGL_PLATFORM"] = "egl"

from fastapi import FastAPI, Depends, Request, Response, HTTPException, UploadFile, File, Form, Header
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware

from dotenv import load_dotenv

from .utils.generation_mode import IMPORTED_MODEL_ENDPOINTS
from .utils.auth import check_anonymous_short_window_limit, get_anonymous_user_id, get_optional_identity
from .utils.authorization import require_generation_access

from .requests.imageToBricks import image_to_bricks, image_to_bricks_stream, ImageToBricksRequest, ImageToBricksResponse
from .requests.glbToBricks import glb_to_bricks, GlbToBricksResponse
from .requests.voxelWorkspace import process_grid
from .requests.meshToVoxels import mesh_to_voxels
from .requests.textToBricks import text_to_bricks, text_to_bricks_stream, TextToBricksRequest
from .requests.ldrToBrickOwl import ldr_to_brickowl, LdrToBrickOwlRequest, LdrToBrickOwlResponse
from .requests.estimatePrice import estimate_price, EstimatePriceRequest, EstimatePriceResponse
from .requests.getPrice import get_price, GetPriceRequest, GetPriceResponse, LocalOrderQuoteRequest, local_order_quote
from .requests.partToMpd import part_to_mpd, PartToMpdRequest, PartToMpdResponse
from .requests.ldrToMpd import ldr_to_mpd, LdrToMpdRequest, LdrToMpdResponse
from .requests.resizeModel import resize_model, ResizeModelRequest, ResizeModelResponse
from .requests.promptEditModel import prompt_edit_model, PromptEditModelRequest
from .requests.llmRender import llm_render, llm_render_stream, LlmRenderRequest, LlmRenderResponse
from .requests.llmToBricks import llm_to_bricks, llm_to_bricks_stream, LlmToBricksRequest
from .requests.buildInstructions import get_build_instructions
from .requests.generationEmail import NotificationEmailRequest, save_notification_email, notification_status
from .utils.owner_alerts import start_owner_alert_worker
from .requests.assembly_reviews import router as assembly_reviews_router
from .utils.mypostcard import start_postcard_worker, start_postage_monitor
from .requests.validationReviewEmail import validation_review_email
from .utils.generation_email import start_email_worker
from .utils.generation_recovery import start_recovery_worker
from .utils.generation_tasks import drain_generation_tasks
from .requests.generateInstructions import generate_instructions
from .requests.uploadLdraw import download_original, transfer_local_model, upload_ldraw, UploadLdrawResponse
from .requests.agentSource import get_draft_archive
from .requests.pipModelCall import PipModelCallRequest, ValidationGuidance, pip_model_call
from .utils.building_agents import PIP_AGENT, PREMIUM, premium_versions, selectable_models
from .requests.localProviders import router as local_providers_router
from .requests.buildBuddy import router as build_buddy_router
from .requests.supportEmail import router as support_email_router
from .requests.billing import router as billing_router
from .requests.accountDeletion import router as account_deletion_router
from .requests.providerKeys import router as provider_keys_router
from .requests.orderReceipt import router as order_receipt_router
from .requests.minifigCheckout import router as minifig_checkout_router
from .requests.minifig import router as minifig_router
from .requests.partsInventory import router as parts_inventory_router
from .requests.photoScanner import router as photo_scanner_router
from .utils.local_provider_connections import local_provider_connections
from .requests.createCheckoutSession import create_checkout_session, kit_checkout_result, CreateCheckoutSessionRequest, CreateCheckoutSessionResponse
from .requests.brickwith import router as brickwith_router
from .requests.stripeWebhook import stripe_webhook, StripeWebhookRequest, StripeWebhookResponse
from .requests.getGeneration import get_generation, GetGenerationRequest, GetGenerationResponse
from .requests.getGenerationStats import get_generation_stats, GetGenerationStatsResponse
from .requests.getUserGenerations import get_user_generations, GetUserGenerationsRequest, GetUserGenerationsResponse
from .requests.getGenerationsByImage import get_generations_by_image, GetGenerationsByImageRequest, GetGenerationsByImageResponse
from .requests.getCommunityGenerations import get_community_generations, GetCommunityGenerationsRequest, GetCommunityGenerationsResponse
from .requests.getGenerationLikeStatus import get_generation_like_status, GetGenerationLikeStatusRequest, GetGenerationLikeStatusResponse
from .requests.updateModel import update_model, UpdateModelRequest, UpdateModelResponse
from .requests.recolorModel import (RecolorBatch, RecolorEditor, RecolorGroup, RecolorRequest, RecolorResult,
                                    get_recolor_editor, get_recolor_options, recolor_model)
from .requests.updateLdrAndPartsList import update_ldr_and_parts_list, UpdateLdrAndPartsListRequest, UpdateLdrAndPartsListResponse
from .requests.sendWaitlistEmail import send_waitlist_email, SendWaitlistEmailRequest, SendWaitlistEmailResponse
from .requests.toggleIsCommunity import toggle_is_community, ToggleIsCommunityRequest, ToggleIsCommunityResponse
from .requests.toggleGenerationLike import toggle_generation_like, ToggleGenerationLikeRequest, ToggleGenerationLikeResponse
from .requests.claimGeneration import claim_generation, ClaimGenerationRequest, ClaimGenerationResponse
from .requests.updateGenerationName import update_generation_name, UpdateGenerationNameRequest, UpdateGenerationNameResponse
from .requests.updateImagePreview import update_image_preview, UpdateImagePreviewRequest, UpdateImagePreviewResponse
from .requests.updateUsername import update_username, UpdateUsernameRequest, UpdateUsernameResponse

from .requests.generationNotifications import list_generation_notifications, mark_generation_viewed, latest_generation_edit, MarkNotificationsReadRequest, mark_notifications_read
from .requests.cancelGeneration import cancel_generation
from .requests.deleteGeneration import DeleteGenerationRequest, DeleteGenerationResponse, delete_generation
from .requests.restoreGeneration import RestoreGenerationRequest, RestoreGenerationResponse, restore_generation
from .requests.saveGeneration import ProfileSaveStatus, get_profile_save_status, save_generation

# Import utilities
from .utils.pack_ldraw_model import LDrawPacker
from .utils.posthog_client import track_api_call
from .utils.request_limit_analytics import shutdown_request_limit_analytics
from .utils.verified_signup_analytics import start_verified_signup_worker
from .utils.anthropic_reconciliation import start_anthropic_reconciliation
from .utils.llm_output import output_events
from .utils.generation_storage import generation_storage
from .requests import reference_review
from .utils.share_card import render_share_card
from .utils.instruction_links import has_instruction_key
from .utils.auth import get_user_with_optional_auth, require_paid_auth

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Suppress verbose httpx logs from fal.ai API requests
logging.getLogger("httpx").setLevel(logging.WARNING)

brick_mcp = None
mcp_app = None
if os.getenv("MCP_ENABLED", "false").lower() == "true":
    from .mcp_server import McpSettings, create_mcp_server

    brick_mcp = create_mcp_server(McpSettings.from_env())
    mcp_app = brick_mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .requests.validationRecovery import start_validation_recovery

    validation_task = start_validation_recovery(generation_storage)
    alert_task = start_owner_alert_worker(generation_storage.client if generation_storage else None)
    postage_task = start_postage_monitor(generation_storage.client if generation_storage else None)
    postcard_task = start_postcard_worker(generation_storage.client if generation_storage else None)
    email_task = start_email_worker(generation_storage.client if generation_storage else None)
    recovery_task = start_recovery_worker(generation_storage)
    reconciliation_task = start_anthropic_reconciliation(generation_storage.client if generation_storage else None)
    signup_task = start_verified_signup_worker(generation_storage.client if generation_storage else None)
    try:
        if brick_mcp:
            async with brick_mcp.session_manager.run():
                yield
        else:
            yield
    finally:
        if validation_task:
            validation_task.cancel()
            await asyncio.gather(validation_task, return_exceptions=True)
        if not getattr(app.state, "generation_drain_attempted", False):
            await drain_generation_tasks()
        if postage_task:
            postage_task.cancel()
            await asyncio.gather(postage_task, return_exceptions=True)
        if alert_task:
            alert_task.cancel()
            await asyncio.gather(alert_task, return_exceptions=True)
        if postcard_task:
            postcard_task.cancel()
            await asyncio.gather(postcard_task, return_exceptions=True)
        if reconciliation_task:
            reconciliation_task.cancel()
            await asyncio.gather(reconciliation_task, return_exceptions=True)
        if signup_task:
            signup_task.cancel()
            await asyncio.gather(signup_task, return_exceptions=True)
        if recovery_task:
            recovery_task.cancel()
            await asyncio.gather(recovery_task, return_exceptions=True)
        if email_task:
            email_task.cancel()
            await asyncio.gather(email_task, return_exceptions=True)
        await local_provider_connections.shutdown()
        shutdown_request_limit_analytics()


app = FastAPI(
    title="Image2Brick API",
    description="Convert text or images to brick building instructions",
    version="1.0.0",
    lifespan=lifespan,
)
app.include_router(assembly_reviews_router)
app.include_router(local_providers_router)
app.include_router(build_buddy_router)
app.include_router(support_email_router)
app.include_router(billing_router)
app.include_router(account_deletion_router)
app.include_router(provider_keys_router)
app.include_router(minifig_router)
app.include_router(minifig_checkout_router)
app.include_router(parts_inventory_router)
app.include_router(order_receipt_router)
app.include_router(brickwith_router)
app.include_router(photo_scanner_router)


@app.get('/generation/{generation_id}/notification-email')
async def generation_notification_status(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await notification_status(str(generation_id), auth_info)


@app.post('/generation/{generation_id}/notification-email')
async def generation_notification_email(generation_id: UUID, request: NotificationEmailRequest,
                                        auth_info: dict = Depends(get_optional_identity)):
    return await save_notification_email(str(generation_id), request, auth_info)


@app.get('/generation/{generation_id}/validation-review-email')
async def get_validation_review_email(generation_id: UUID, response: Response,
                                      auth_info: dict = Depends(get_optional_identity)):
    response.headers['Cache-Control'] = 'private, no-store'
    return await validation_review_email(str(generation_id), auth_info)


@app.post('/generation/{generation_id}/validation-review-email')
async def queue_validation_review_email(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await validation_review_email(str(generation_id), auth_info, queue=True)


@app.post('/generateInstructions')
async def generate_instructions_endpoint(file: UploadFile = File(...), request_id: UUID = Form(...),
                                         allow_approximate: bool = Form(False),
                                         auth_info: dict = Depends(get_optional_identity)):
    return await generate_instructions(file, request_id, auth_info, allow_approximate=allow_approximate)


@app.get('/generation/{generation_id}/original-model')
async def original_model_endpoint(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await download_original(str(generation_id), auth_info)


@app.post('/uploadLdraw', response_model=UploadLdrawResponse)
async def upload_ldraw_endpoint(file: UploadFile = File(...), auth_info: dict = Depends(get_user_with_optional_auth), entry_page: str | None = Form(None, max_length=128), request_id: UUID | None = Form(None)):
    return await upload_ldraw(file, auth_info, entry_page, request_id)


@app.post('/local-order/quote', response_model=GetPriceResponse)
async def local_order_quote_endpoint(request: LocalOrderQuoteRequest, http_request: Request):
    check_anonymous_short_window_limit(f"local-order-quote:{get_anonymous_user_id(http_request)}")
    return await local_order_quote(request)


@app.post('/local-order/model', response_model=UploadLdrawResponse)
async def local_order_model_endpoint(request: Request, file: UploadFile = File(...),
                                     source_id: UUID = Form(...), name: str = Form('', max_length=120)):
    ip_hash = get_anonymous_user_id(request)
    check_anonymous_short_window_limit(f"local-order-model:{ip_hash}")
    return await transfer_local_model(file, source_id, name, ip_hash)


@app.get("/generation-settings/building-agents")
async def building_agents(http_request: Request, response: Response, auth_info: dict = Depends(get_optional_identity)):
    response.headers["Cache-Control"] = "private, no-store"
    models = selectable_models(auth_info, http_request)
    if not models:
        return {"agents": [PIP_AGENT], "models": {}, "examples": [PIP_AGENT]}
    versions = premium_versions(auth_info) if PREMIUM in models else ()
    return {"agents": [PIP_AGENT], "models": {PIP_AGENT: list(models)}, "examples": [PIP_AGENT],
            **({"premium_versions": list(versions)} if versions else {})}


@app.post("/pipModelCall", response_model=ImageToBricksResponse)
async def pip_model_call_endpoint(request: PipModelCallRequest, http_request: Request, auth_info: dict = Depends(get_user_with_optional_auth)):
    return await pip_model_call(request, auth_info, http_request)


@app.get("/generation/{generation_id}/reference-review")
async def pending_references(generation_id: UUID, response: Response,
                             auth_info: dict = Depends(get_user_with_optional_auth)):
    response.headers["Cache-Control"] = "private, no-store"
    return await reference_review.read(generation_storage, str(generation_id), auth_info)


@app.post("/generation/{generation_id}/reference-review")
async def decide_references(generation_id: UUID, decision: reference_review.Decision,
                            auth_info: dict = Depends(get_user_with_optional_auth)):
    return await reference_review.decide(generation_storage, str(generation_id), auth_info, decision)


@app.post("/generation/{generation_id}/validate", response_model=ImageToBricksResponse)
async def validate_pip_endpoint(generation_id: UUID, auth_info: dict = Depends(get_user_with_optional_auth),
                                body: ValidationGuidance | None = None):
    from .requests import pipToBricks as pip
    if pip.generation_storage is None:
        raise HTTPException(503, "Generation storage is unavailable")
    source = await pip.generation_storage.get_generation(str(generation_id))
    if not source:
        raise HTTPException(404, "Generation not found")
    body = body or ValidationGuidance()
    request = PipModelCallRequest(source_generation_id=str(generation_id), prompt="Validate and repair this model",
                                  reference_images=body.image_inputs,
                                  detail_level=source.get("detail_level") or 40)
    return await pip.pip_to_bricks(request, auth_info, source, validate=True, validation_guidance=body.guidance.strip())


@app.get("/generation/{generation_id}/build-notes")
async def build_notes_endpoint(generation_id: UUID, response: Response,
                               auth_info: dict = Depends(get_optional_identity)):
    from .utils.visual_review import viewer_notes

    response.headers["Cache-Control"] = "private, no-store"
    return await viewer_notes(generation_storage, str(generation_id), auth_info)


@app.get("/generation/{generation_id}/review-images/{image}")
async def review_image_endpoint(generation_id: UUID, image: str, auth_info: dict = Depends(get_optional_identity)):
    from .utils.visual_review import review_image

    return await review_image(generation_storage, str(generation_id), image, auth_info)


@app.get("/generation/{generation_id}/draft-archive")
async def draft_archive_endpoint(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await get_draft_archive(str(generation_id), auth_info)


@app.get("/generation/{generation_id}/build-instructions.ldr")
async def build_instructions_endpoint(generation_id: UUID, x_instruction_key: Annotated[str | None, Header(max_length=128)] = None):
    revision_id = str(generation_id)
    if x_instruction_key and await has_instruction_key(revision_id, x_instruction_key):
        return await get_build_instructions(revision_id, instruction_access=True)
    return await get_build_instructions(revision_id)


@app.get('/generation/{generation_id}/instruction-access')
async def instruction_link_access(generation_id: UUID, response: Response,
                                  x_instruction_key: str | None = Header(default=None, max_length=128)):
    response.headers['Cache-Control'] = 'private, no-store'
    return {'allowed': await has_instruction_key(str(generation_id), x_instruction_key)}


@app.get("/.well-known/openai-apps-challenge", include_in_schema=False)
async def openai_apps_challenge():
    token = os.getenv("OPENAI_APPS_CHALLENGE", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", token):
        raise HTTPException(status_code=404, detail="Not found")
    return Response(content=token, media_type="text/plain", headers={"Cache-Control": "no-store"})


@app.post("/generation/{generation_id}/cancel")
async def cancel_generation_endpoint(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await cancel_generation(str(generation_id), auth_info)

ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:5173",  # Vite dev server
    "http://127.0.0.1:5173",
    "http://localhost:5174",  # Vite dev server (fallback port)
    "http://127.0.0.1:5174",
    "http://localhost:4173",  # Vite preview
    "http://127.0.0.1:4173",
    "https://brickai.frlabs.dev",  # Production Vercel domain
    "https://brickai-backend-production.up.railway.app",  # Railway production domain
    "https://brickai-backend-staging.up.railway.app",  # Railway staging domain
    "https://image2brick.com",  # New domain
    "https://img2brick.com",  # New domain
    "https://imagetobrick.com",  # New domain
    "https://prompt2brick.com",  # New domain
    "https://brickai-generations-viewer.vercel.app",  # Vercel viewer app
    "https://prompt2bricks.com",  # New domain
    "https://brickai-new-ui.vercel.app",  # New UI domain
    "https://brickbuilder.ai",
    "https://brickai-frontend.vercel.app",  # New UI domain
    "https://brickbuilderai-staging.vercel.app",
    "https://trybrickbuilder.com",
]

ALLOWED_ORIGIN_REGEX = (
    r"https://(?:.*\.ngrok-free\.app|"
    r"brickbuilderai-git-[a-z0-9-]+-jjohnson3700team\.vercel\.app)"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=ALLOWED_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

FAL_KEY = os.getenv("FAL_KEY")
if not FAL_KEY:
    logger.warning(
        "FAL_KEY environment variable is not set. Image and text generation "
        "endpoints will return errors until FAL_KEY is configured."
    )
else:
    # Set the FAL API key
    os.environ["FAL_KEY"] = FAL_KEY

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    logger.warning(
        "OPENAI_API_KEY environment variable is not set. /llmRender will return "
        "errors until OPENAI_API_KEY is configured."
    )


def require_fal_key():
    """Dependency that checks if FAL_KEY is configured."""
    if not os.getenv("FAL_KEY"):
        raise HTTPException(
            status_code=503,
            detail="Connect fal.ai in Local providers, or set FAL_KEY in the backend environment."
        )

# Validate authentication configuration at startup
from .utils.auth import supabase_client, SUPABASE_ENABLED
if not SUPABASE_ENABLED:
    logger.warning(
        "Supabase is not configured. Running in anonymous mode without "
        "authentication. Set SUPABASE_URL and keys to enable it."
    )
else:
    pass  # Authentication system validated


@app.get("/")
async def health_check():
    """Health check endpoint"""
    track_api_call(endpoint="/", user_id="anonymous")
    return {"message": "brickai API is running"}


@app.get("/local-storage/{bucket}/{file_path:path}")
async def serve_local_storage(bucket: str, file_path: str):
    """Serve files stored by the local embedded storage fallback.

    Only relevant when Supabase is not configured (LOCAL_DB_ENABLED). Returns
    404 when local storage is not in use or the file does not exist.
    """
    from .utils import local_db

    root = local_db.STORAGE_ROOT
    if root is None:
        raise HTTPException(status_code=404, detail="Local storage not enabled")

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", bucket):
        raise HTTPException(status_code=404, detail="File not found")
    root = root.resolve()
    safe = os.path.normpath(file_path).lstrip("/")
    bucket_root = (root / bucket).resolve()
    target = (bucket_root / safe).resolve()
    if (not bucket_root.is_relative_to(root) or not target.is_relative_to(bucket_root)
            or not target.is_file()):
        raise HTTPException(status_code=404, detail="File not found")

    if target.is_relative_to((root / "generation-output").resolve()) or target.name == "llm-output.json":
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(target)

@app.post("/imageToBricks")
async def imageToBricks_endpoint(
    request: ImageToBricksRequest = ImageToBricksRequest(),
    auth_info: dict = Depends(get_user_with_optional_auth),
    _fal: None = Depends(require_fal_key)
):
    """
    Start image to brick conversion.
    If stream=True, returns an SSE stream with real-time SAM3D events + brick pipeline.
    Otherwise returns generation_id immediately for polling.
    """
    if request.stream:
        return await image_to_bricks_stream(request, auth_info)
    return await image_to_bricks(request, auth_info)


@app.post("/textToBricks")
async def textToBricks_endpoint(
    request: TextToBricksRequest,
    auth_info: dict = Depends(get_user_with_optional_auth),
    _fal: None = Depends(require_fal_key)
):
    """
    Start text to brick conversion.
    If stream=True, returns an SSE stream with real-time SAM3D events + brick pipeline.
    Otherwise returns generation_id immediately for polling.
    """
    if request.stream:
        return await text_to_bricks_stream(request, auth_info)
    return await text_to_bricks(request, auth_info)


@app.post("/llmToBricks", response_model=ImageToBricksResponse)
async def llm_to_bricks_endpoint(
    request: LlmToBricksRequest,
    auth_info: dict = Depends(get_user_with_optional_auth),
) -> ImageToBricksResponse:
    """Have a Claude or OpenAI model design a brick model directly, then store normal artifacts."""
    return await llm_to_bricks(request, auth_info)


@app.post("/llmToBricks/stream")
async def llm_to_bricks_stream_endpoint(
    request: LlmToBricksRequest,
    auth_info: dict = Depends(get_user_with_optional_auth),
) -> StreamingResponse:
    """Stream LLM design notes while the brick model is generated."""
    return StreamingResponse(
        await llm_to_bricks_stream(request, auth_info),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.get("/generation/{generation_id}/output")
async def generation_output_endpoint(
    generation_id: UUID, auth_info: dict = Depends(get_optional_identity)
) -> StreamingResponse:
    """Observe a job; disconnecting only stops observation, never generation."""
    generation_id = str(generation_id)
    generation = await generation_storage.get_generation(generation_id)
    if not generation:
        raise HTTPException(status_code=404, detail="Generation not found")
    require_generation_access(generation, auth_info)
    return StreamingResponse(
        output_events(generation_id, auth_info), media_type="text/event-stream",
        headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"},
    )


@app.post("/exportVoxelGrid")
async def export_voxel_grid(file: UploadFile = File(...), auth_info: dict = Depends(get_user_with_optional_auth)):
    return await process_grid(file, auth_info, export_only=True)


@app.post("/voxelsToBricks")
async def voxels_to_bricks(file: UploadFile = File(...), auth_info: dict = Depends(get_user_with_optional_auth)):
    return await process_grid(file, auth_info, export_only=False)


@app.post("/meshToVoxels")
async def mesh_to_voxels_endpoint(
    file: UploadFile = File(...),
    input_format: str = Form(...),
    output_format: str = Form("vox"),
    resolution: int = Form(40),
    auth_info: dict = Depends(get_user_with_optional_auth),
) -> Response:
    return await mesh_to_voxels(file, input_format, output_format, resolution, auth_info)


@app.post("/glbToBricks", response_model=GlbToBricksResponse)
async def glbToBricks_endpoint(
    file: UploadFile = File(...),
    voxelizer: str = Form("trimesh"),
    detail_level: float = Form(40.0),
    entry_page: str | None = Form(None, max_length=128),
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> GlbToBricksResponse:
    """
    Upload a GLB file and convert it to a brick structure via glb2brick.
    Choose the voxelizer with the `voxelizer` form field ("trimesh" or "obj2voxel").
    Returns generation_id immediately for polling.
    """
    return await glb_to_bricks(file, voxelizer, detail_level, auth_info, entry_page)


@app.post("/objToBricks", response_model=GlbToBricksResponse)
async def obj_to_bricks_endpoint(
    file: UploadFile = File(...),
    detail_level: float = Form(40.0),
    entry_page: str | None = Form(None, max_length=128),
    auth_info: dict = Depends(get_user_with_optional_auth),
) -> GlbToBricksResponse:
    """Convert a standalone OBJ through the same voxel pipeline as GLB."""
    return await glb_to_bricks(file, "trimesh", detail_level, auth_info, entry_page, "obj")


@app.post("/ldrToMpd", response_model=LdrToMpdResponse)
async def ldr_to_mpd_endpoint(
    request: LdrToMpdRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> LdrToMpdResponse:
    """Convert an LDR file to MPD format with all dependencies packed"""
    return await ldr_to_mpd(request, auth_info)


@app.post("/partToMpd", response_model=PartToMpdResponse)
async def part_to_mpd_endpoint(
    request: PartToMpdRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> PartToMpdResponse:
    """Convert an LDraw part number to MPD format with all dependencies packed"""
    return await part_to_mpd(request, auth_info)


@app.post("/ldrToBrickOwl", response_model=LdrToBrickOwlResponse)
async def ldr_to_brickowl_endpoint(
    request: LdrToBrickOwlRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
):
    """Create a BrickOwl wishlist from an LDR file"""
    return await ldr_to_brickowl(request, auth_info)


@app.post("/estimatePrice", response_model=EstimatePriceResponse)
async def estimate_price_endpoint(
    request: EstimatePriceRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
):
    """Estimate price for an LDR file using the Brickwith supplier catalog"""
    return await estimate_price(request, auth_info)


@app.post("/getPrice", response_model=GetPriceResponse)
async def get_price_endpoint(
    request: GetPriceRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> GetPriceResponse:
    """Get price for a generation based on its parts list CSV"""
    return await get_price(request, auth_info)


@app.post("/resizeModel", response_model=ResizeModelResponse)
async def resize_model_endpoint(
    request: ResizeModelRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> ResizeModelResponse:
    """Resize an existing model by changing its voxel size"""
    return await resize_model(request, auth_info)


@app.post("/promptEditModel", response_model=ImageToBricksResponse)
async def prompt_edit_model_endpoint(
    request: PromptEditModelRequest,
    auth_info: dict = Depends(require_paid_auth),
    _fal: None = Depends(require_fal_key)
) -> ImageToBricksResponse:
    """
    Start editing a model with a prompt. Returns new generation_id immediately.
    Poll GET /generation/{generation_id} for status and results.
    """
    return await prompt_edit_model(request, auth_info)


@app.post("/llmRender", response_model=LlmRenderResponse)
async def llm_render_endpoint(
    request: LlmRenderRequest,
    auth_info: dict = Depends(get_user_with_optional_auth),
) -> LlmRenderResponse:
    """
    Recolor an xyzrgb voxel model to better match a reference image.

    The endpoint fills any missing directional references with Nano Banana Lite,
    stores them on the generation, fetches xyzrgb_url, summarizes the voxel shape,
    sends the summary and references to OpenAI, applies the returned semantic
    recoloring rules, and returns updated xyzrgb content.
    """
    from .utils.billing import require_generation_subscription
    await require_generation_subscription(auth_info)
    return await llm_render(request, auth_info)


@app.post("/llmRender/stream")
async def llm_render_stream_endpoint(
    request: LlmRenderRequest,
    auth_info: dict = Depends(get_user_with_optional_auth),
) -> StreamingResponse:
    """Stream brick-design reasoning summaries and the recolored model."""
    from .utils.billing import require_generation_subscription
    await require_generation_subscription(auth_info)
    return StreamingResponse(
        llm_render_stream(request, auth_info),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.post("/createCheckoutSession", response_model=CreateCheckoutSessionResponse)
async def create_checkout_session_endpoint(
    request: CreateCheckoutSessionRequest,
    auth_info: dict = Depends(get_user_with_optional_auth),
) -> CreateCheckoutSessionResponse:
    """Create a Stripe Checkout Session (mirrors api/create-checkout-session.js)

    This delegates to the `create_checkout_session` handler implemented in
    `src/components/requests/create_checkout_session.py` so you can drop that
    file into your backend and avoid running the Node server for checkout.
    """
    return await create_checkout_session(request, auth_info)


@app.get("/kit/checkout/{session_id}")
async def kit_checkout_status(session_id: str, response: Response, identity: dict = Depends(get_optional_identity)):
    if not re.fullmatch(r"cs_(?:test|live)_[A-Za-z0-9]{1,240}", session_id):
        raise HTTPException(400, "Invalid checkout session.")
    response.headers["Cache-Control"] = "private, no-store"
    return await kit_checkout_result(session_id, identity)


@app.post("/stripeWebhook", response_model=StripeWebhookResponse)
async def stripe_webhook_endpoint(
    request: Request,
    # Note: Stripe webhooks don't use authentication, they use signature verification
) -> StripeWebhookResponse:
    """Handle Stripe webhook events
    
    This endpoint receives webhook events from Stripe and processes them.
    No authentication is required as Stripe uses signature verification.
    """
    # Pass empty auth_info since webhooks don't use user authentication
    return await stripe_webhook(request, {})


@app.post("/getGeneration", response_model=GetGenerationResponse)
async def get_generation_endpoint(
    request: GetGenerationRequest, auth_info: dict = Depends(get_optional_identity)
) -> GetGenerationResponse:
    """Get generation status and data by generation ID (POST version)"""
    return await get_generation(request, auth_info)


@app.get("/generation/{generation_id}", response_model=GetGenerationResponse)
async def get_generation_by_id_endpoint(
    generation_id: str, auth_info: dict = Depends(get_optional_identity), response: Response = None,
    x_instruction_key: Annotated[str | None, Header(max_length=128)] = None,
) -> GetGenerationResponse:
    """Get generation status and data by generation ID (GET version for polling)"""
    if response is not None:
        response.headers["Cache-Control"] = "private, no-store"
    request = GetGenerationRequest(generation_id=generation_id)
    if x_instruction_key and await has_instruction_key(generation_id, x_instruction_key):
        return await get_generation(request, auth_info, instruction_access=True)
    return await get_generation(request, auth_info)


async def _shareable_generation(generation_id: str):
    try:
        UUID(generation_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Model not found") from None
    if generation_storage is None:
        raise HTTPException(status_code=404, detail="Model not found")
    generation = await generation_storage.get_generation(generation_id)
    if not generation or generation.get("status") != "completed" or generation.get("endpoint") in IMPORTED_MODEL_ENDPOINTS:
        raise HTTPException(status_code=404, detail="Model not found")
    return generation


@app.get("/generation/{generation_id}/share-preview")
async def get_generation_share_preview(generation_id: str, response: Response):
    """Public card data for finished, shareable models only."""
    generation = await _shareable_generation(generation_id)
    response.headers["Cache-Control"] = "public, max-age=60"
    return {
        "name": generation.get("name"),
        "preview_image_url": generation.get("preview_image_url"),
    }


@app.get("/generation/{generation_id}/share-card.png")
async def get_generation_share_card(generation_id: str):
    """Return the branded PNG used by link previews."""
    generation = await _shareable_generation(generation_id)
    preview_url = generation.get("preview_image_url")
    parsed = urlparse(preview_url or "")
    if parsed.scheme != "https" or parsed.hostname != "smzdytfghwslpbqnwdov.supabase.co" or not parsed.path.endswith(".png"):
        raise HTTPException(status_code=404, detail="Preview image not found")
    try:
        async with httpx.AsyncClient(timeout=8, follow_redirects=False) as client:
            async with client.stream("GET", preview_url) as upstream:
                upstream.raise_for_status()
                if upstream.headers.get("content-type", "").split(";")[0] != "image/png":
                    raise ValueError("Invalid preview image type")
                chunks = []
                size = 0
                async for chunk in upstream.aiter_bytes():
                    size += len(chunk)
                    if size > 8_000_000:
                        raise ValueError("Preview image too large")
                    chunks.append(chunk)
        image = render_share_card(generation.get("name") or "My model", b"".join(chunks))
    except (httpx.HTTPError, ValueError) as error:
        logger.warning("Failed to render share card for %s: %s", generation_id, type(error).__name__)
        raise HTTPException(status_code=502, detail="Preview card unavailable") from None
    return Response(image, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.get("/generation-stats", response_model=GetGenerationStatsResponse)
async def get_generation_stats_endpoint() -> GetGenerationStatsResponse:
    """Return aggregate counts for the public landing-page tracker."""
    return await get_generation_stats()


@app.post("/getUserGenerations", response_model=GetUserGenerationsResponse)
async def get_user_generations_endpoint(
    request_body: GetUserGenerationsRequest = GetUserGenerationsRequest(),
    request: Request = None,
    auth_info: dict = Depends(get_optional_identity)
) -> GetUserGenerationsResponse:
    """Get all generations for the authenticated or anonymous user
    
    This endpoint retrieves all generations for the authenticated or anonymous user
    along with any associated orders from the orders table.
    
    Guest generations are claimed explicitly using proof of guest ownership.
    """
    return await get_user_generations(request_body, auth_info, request)


@app.post("/getGenerationsByImage", response_model=GetGenerationsByImageResponse)
async def get_generations_by_image_endpoint(
    request_body: GetGenerationsByImageRequest,
    auth_info: dict = Depends(get_optional_identity)
) -> GetGenerationsByImageResponse:
    """Get all generations for a specific processed_image_url and user_id
    
    This endpoint retrieves all edit iterations for a specific model by finding
    all generations that share the same processed_image_url.
    
    Useful for viewing edit history of a model.
    """
    return await get_generations_by_image(request_body, auth_info)


@app.post("/getCommunityGenerations", response_model=GetCommunityGenerationsResponse)
async def get_community_generations_endpoint(
    request_body: GetCommunityGenerationsRequest = GetCommunityGenerationsRequest(),
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> GetCommunityGenerationsResponse:
    """Get all generations flagged as community (is_community = true)

    Mirrors the pagination behavior of /getUserGenerations: results are
    deduplicated by processed_image_url (keeping the most recent per image),
    and support `limit`, `offset`, and `has_more` for paging.
    """
    return await get_community_generations(request_body, auth_info)


@app.post("/getGenerationLikeStatus", response_model=GetGenerationLikeStatusResponse)
async def get_generation_like_status_endpoint(
    request: GetGenerationLikeStatusRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> GetGenerationLikeStatusResponse:
    """Get like count and viewer like status for a generation."""
    return await get_generation_like_status(request, auth_info)


@app.get("/generation/{generation_id}/recolor", response_model=list[RecolorGroup])
async def recolor_options_endpoint(generation_id: UUID, auth_info: dict = Depends(get_user_with_optional_auth)):
    return await get_recolor_options(generation_id, auth_info)


@app.get("/generation/{generation_id}/recolor-editor", response_model=RecolorEditor)
async def recolor_editor_endpoint(generation_id: UUID, auth_info: dict = Depends(get_user_with_optional_auth)):
    return await get_recolor_editor(generation_id, auth_info)


@app.post("/generation/{generation_id}/recolor", response_model=RecolorResult)
async def recolor_model_endpoint(generation_id: UUID, request: RecolorRequest | RecolorBatch,
                                 auth_info: dict = Depends(get_user_with_optional_auth)):
    return await recolor_model(generation_id, request, auth_info)


@app.post("/updateModel", response_model=UpdateModelResponse)
async def update_model_endpoint(
    request: UpdateModelRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> UpdateModelResponse:
    """Update a generation's xyzrgb file
    
    This endpoint uploads new xyzrgb content to Supabase storage
    and updates the xyzrgb_url for the given generation ID.
    """
    return await update_model(request, auth_info)


@app.post("/updateLdrAndPartsList", response_model=UpdateLdrAndPartsListResponse)
async def update_ldr_and_parts_list_endpoint(
    request: UpdateLdrAndPartsListRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> UpdateLdrAndPartsListResponse:
    """Update a generation's LDR file and parts list CSV
    
    This endpoint uploads new LDR content to Supabase storage,
    updates the ldr_url, generates a new parts list CSV,
    and updates the parts_list_csv_url for the given generation ID.
    """
    return await update_ldr_and_parts_list(request, auth_info)


@app.post("/sendWaitlistEmail", response_model=SendWaitlistEmailResponse)
async def send_waitlist_email_endpoint(
    request: SendWaitlistEmailRequest
) -> SendWaitlistEmailResponse:
    """Send a welcome email to a waitlist subscriber
    
    This endpoint sends a welcome email using Resend to users who join the waitlist.
    No authentication required.
    """
    return await send_waitlist_email(request)


@app.post("/toggleIsCommunity", response_model=ToggleIsCommunityResponse)
async def toggle_is_community_endpoint(
    request: ToggleIsCommunityRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> ToggleIsCommunityResponse:
    """Toggle the is_community flag for a generation

    Reads the current is_community value for the given generation_id from
    Supabase and flips it (true <-> false). A null/missing value is treated
    as false, so the first toggle will set it to true.
    """
    return await toggle_is_community(request, auth_info)


@app.post("/toggleGenerationLike", response_model=ToggleGenerationLikeResponse)
async def toggle_generation_like_endpoint(
    request: ToggleGenerationLikeRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> ToggleGenerationLikeResponse:
    """Toggle the current user's like for a community generation."""
    return await toggle_generation_like(request, auth_info)


@app.post("/claimGeneration", response_model=ClaimGenerationResponse)
async def claim_generation_endpoint(
    request: ClaimGenerationRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> ClaimGenerationResponse:
    """Claim ownership of an anonymous generation for the authenticated user.

    Used after a logged-out visitor signs in to take ownership of a generation
    they created while anonymous (identified by generation_id), without relying
    on a fragile IP-hash match. Already-owned generations are a no-op; rows
    owned by a different authenticated user return 403.
    """
    return await claim_generation(request, auth_info)


@app.post("/updateGenerationName", response_model=UpdateGenerationNameResponse)
async def update_generation_name_endpoint(
    request: UpdateGenerationNameRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> UpdateGenerationNameResponse:
    """Update the name of a generation

    Requires the authenticated user to be the owner (user_id) of the
    generation row. Anonymous users are rejected with 401, and users who
    do not own the row receive 403.
    """
    return await update_generation_name(request, auth_info)


@app.post("/updateImagePreview", response_model=UpdateImagePreviewResponse)
async def update_image_preview_endpoint(
    request: UpdateImagePreviewRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> UpdateImagePreviewResponse:
    """Upload a preview image for a generation

    Stores the provided base64 image in Supabase Storage (same bucket as
    processed_image_url) and saves the resulting URL into the
    `preview_image_url` column on the generation row.

    Requires the authenticated user to be the owner (user_id) of the
    generation row. Anonymous users are rejected with 401, and users who
    do not own the row receive 403.
    """
    return await update_image_preview(request, auth_info)


@app.post("/updateUsername", response_model=UpdateUsernameResponse)
async def update_username_endpoint(
    request: UpdateUsernameRequest,
    auth_info: dict = Depends(get_user_with_optional_auth)
) -> UpdateUsernameResponse:
    """Update the username for the authenticated user

    Updates the `username` column on the authenticated user's row in the
    `user_profiles` table. Rejects anonymous users (401) and rejects
    usernames already taken by another user (409).
    """
    return await update_username(request, auth_info)


def main():
    """Main entry point for running the API server"""
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")

@app.get("/generation-notifications")
async def generation_notifications_endpoint(auth_info: dict = Depends(get_optional_identity)):
    return await list_generation_notifications(auth_info)


@app.post("/generation-notifications/read")
async def notifications_read_endpoint(request: MarkNotificationsReadRequest, auth_info: dict = Depends(get_optional_identity)):
    return await mark_notifications_read(request, auth_info)


@app.post("/generation/{generation_id}/viewed")
async def generation_viewed_endpoint(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await mark_generation_viewed(str(generation_id), auth_info)


@app.get("/generation/{generation_id}/latest-edit")
async def generation_latest_edit_endpoint(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await latest_generation_edit(str(generation_id), auth_info)


@app.post("/generation/{generation_id}/restore", response_model=RestoreGenerationResponse)
async def restore_generation_endpoint(
    generation_id: UUID, request: RestoreGenerationRequest, auth_info: dict = Depends(get_optional_identity),
) -> RestoreGenerationResponse:
    return await restore_generation(str(generation_id), request, auth_info)


@app.get("/generation/{generation_id}/save", response_model=ProfileSaveStatus)
async def profile_save_status_endpoint(generation_id: UUID, response: Response,
                                       auth_info: dict = Depends(get_optional_identity)):
    response.headers["Cache-Control"] = "private, no-store"
    return await get_profile_save_status(str(generation_id), auth_info)


@app.post("/generation/{generation_id}/save", response_model=RestoreGenerationResponse)
async def save_generation_endpoint(generation_id: UUID, auth_info: dict = Depends(get_optional_identity)):
    return await save_generation(str(generation_id), auth_info)


@app.post("/generation/{generation_id}/delete", response_model=DeleteGenerationResponse)
async def delete_generation_endpoint(
    generation_id: UUID, request: DeleteGenerationRequest, auth_info: dict = Depends(get_optional_identity),
) -> DeleteGenerationResponse:
    return await delete_generation(str(generation_id), request, auth_info)


if mcp_app is not None:
    # Mount last so normal API routes take precedence. Keeping the child at the
    # root preserves the SDK's RFC 9728 discovery URL as well as /mcp.
    app.mount("/", mcp_app)
else:
    @app.api_route("/mcp", methods=["GET", "POST", "DELETE"])
    async def mcp_unavailable():
        raise HTTPException(status_code=503, detail="BrickBuilder MCP is not configured")


if __name__ == "__main__":
    main()
