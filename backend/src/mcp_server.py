"""Authenticated remote MCP tools backed by the normal LLM brick pipeline."""

import asyncio
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID

import jwt
from fastapi import HTTPException
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, Tool, ToolAnnotations
from pydantic import AnyHttpUrl, BaseModel, Field

from .requests.pipModelCall import PipModelCallRequest, pip_model_call
from .utils.building_agents import PIP_CONFIGS, PIP_AGENT, PIP_MODELS
from .utils.generation_mode import IMPORTED_MODEL_ENDPOINTS
from .utils.pip_drafts import is_pip_draft
from .utils.mcp_photos import ChatFile, chat_photo
from .utils.reference_photos import ReferencePhoto, MAX_REFERENCE_PHOTOS
from .utils.authorization import require_generation_access
from .utils.generation_storage import generation_storage
from .utils.posthog_client import track_api_call
from .utils import auth, billing

logger = logging.getLogger(__name__)
Model = Enum("Model", {key.replace("-", "_"): key for key in PIP_MODELS}, type=str)
DEFAULT_MODEL = PIP_CONFIGS[PIP_AGENT].model
Photos = Annotated[list[ReferencePhoto], Field(max_length=MAX_REFERENCE_PHOTOS)]
Prompt = Annotated[str, Field(min_length=1, max_length=2000, description="Describe the subject, colors, and desired shape.")]
PartRequirements = Annotated[list[Annotated[str, Field(min_length=1, max_length=120)]], Field(
    max_length=12, description="Named or numbered specialty LEGO parts and colors the design should use.")]
Detail = Annotated[float, Field(ge=12, le=64, description="Approximate longest dimension in studs; 40 is the default.")]
SECURITY_SCHEMES = [{"type": "oauth2", "scopes": ["email"]}]


class ModelResult(BaseModel):
    generation_id: str
    status: str
    instructions_url: str | None = None
    order_parts_url: str | None = None
    model_url: str
    message: str
    poll_after_seconds: int | None = None
    next_tool: str | None = None
    name: str | None = None
    model: str | None = None
    brick_count: int | None = None
    ldr_url: str | None = None
    parts_list_csv_url: str | None = None
    preview_image_url: str | None = None
    build_notes: dict | None = None


class AccountResult(BaseModel):
    id: str
    email: str
    credits: int
    dashboard_url: str


class BrickBuilderMcp(FastMCP):
    async def list_tools(self) -> list[Tool]:
        tools = await super().list_tools()
        for tool in tools:
            tool.annotations = tool.annotations.model_copy(update={"title": tool.title})
            model_parameter = tool.inputSchema.get("properties", {}).get("model")
            if model_parameter is not None:
                # Directory scanners require the primitive type on the parameter,
                # even though the enum's $ref already constrains it to a string.
                model_parameter["type"] = "string"
            # OpenAI's auth declaration is an MCP extension. Advertise it at
            # the top level and in _meta for clients using the compatibility form.
            tool.securitySchemes = SECURITY_SCHEMES
            tool.outputSchema = (AccountResult if tool.name == "get_brick_builder_account" else ModelResult).model_json_schema()
        return tools


@dataclass(frozen=True)
class McpSettings:
    public_url: str
    website_url: str
    issuer: str
    client_ids: frozenset[str]
    jwt_secret: str | None = None

    @classmethod
    def from_env(cls) -> "McpSettings":
        settings = cls(
            public_url=os.environ["MCP_PUBLIC_URL"].rstrip("/"),
            website_url=os.getenv("MCP_WEBSITE_URL", "https://brickbuilder.ai").rstrip("/"),
            issuer=os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1",
            client_ids=frozenset(value.strip() for value in os.environ["MCP_OAUTH_CLIENT_IDS"].split(",") if value.strip()),
            jwt_secret=os.getenv("SUPABASE_JWT_SECRET"),
        )
        for value in (settings.public_url, settings.website_url, settings.issuer):
            parsed = urlsplit(value)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("MCP URLs must be absolute HTTPS URLs without credentials, queries, or fragments")
        if urlsplit(settings.public_url).path != "/mcp" or urlsplit(settings.website_url).path:
            raise ValueError("MCP_PUBLIC_URL must end in /mcp and MCP_WEBSITE_URL must be an origin")
        if not settings.client_ids:
            raise ValueError("MCP_OAUTH_CLIENT_IDS must contain the registered connector client IDs")
        return settings


class SupabaseMcpTokenVerifier(TokenVerifier):
    """Accept only resource-bound tokens for approved OAuth clients, never web JWTs."""

    def __init__(self, settings: McpSettings):
        self.settings = settings
        self.jwks = jwt.PyJWKClient(settings.issuer + "/.well-known/jwks.json", timeout=5)

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            algorithm = jwt.get_unverified_header(token).get("alg")
            if algorithm == "HS256" and self.settings.jwt_secret:
                key = self.settings.jwt_secret
            elif algorithm in {"RS256", "ES256"}:
                key = (await asyncio.to_thread(self.jwks.get_signing_key_from_jwt, token)).key
            else:
                return None
            claims = jwt.decode(
                token, key, algorithms=[algorithm], audience=self.settings.public_url,
                issuer=self.settings.issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub", "email", "client_id"]},
            )
            UUID(claims["sub"])
            if (not isinstance(claims["client_id"], str) or claims["client_id"] not in self.settings.client_ids
                    or not isinstance(claims["email"], str) or not claims["email"].strip()
                    or claims.get("role") != "authenticated" or claims.get("is_anonymous")):
                return None
            scopes = claims.get("scope", "").split()
            if "email" not in scopes:
                return None
            await auth.require_account_mfa({"user_id": claims["sub"], "aal": claims.get("aal")})
            return AccessToken(
                token=token, client_id=claims["client_id"], scopes=scopes,
                expires_at=claims["exp"], resource=self.settings.public_url,
                subject=claims["sub"], claims=claims,
            )
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError, HTTPException):
            return None


def _identity() -> dict:
    token = get_access_token()
    if not token or not token.claims or not token.subject:
        raise HTTPException(status_code=401, detail="Connect your BrickBuilder account first")
    return {
        "authenticated": True, "user_id": token.subject,
        "user_email": token.claims["email"], "auth_method": "mcp_oauth",
        "is_anonymous": False, "is_developer": False,
    }


def _error(exc: Exception) -> CallToolResult:
    # Provider/storage errors can contain credentials or private request data.
    messages = {
        401: "Connect your BrickBuilder account first.",
        402: "You need 20 eligible BrickBuilder credits to generate or edit a model.",
        403: "This option is unavailable for your account. Try the default Pip model.",
        422: "Check the build inputs. For a photo, use a JPEG, PNG, GIF or WebP up to 10 MB, or upload it in the BrickBuilder web app.",
        409: "Open the saved model in BrickBuilder to continue editing.",
        404: "Model not found or unavailable to this account.",
        400: "Pip could not use these build inputs.",
    }
    status = exc.status_code if isinstance(exc, HTTPException) else 500
    logger.warning("MCP tool failed (%s, status=%s)", type(exc).__name__, status)
    return CallToolResult(isError=True, content=[TextContent(
        type="text", text=messages.get(status, "BrickBuilder could not complete this request. Please try again."),
    )])


def _result(data: dict) -> CallToolResult:
    return CallToolResult(content=[TextContent(type="text", text=json.dumps(data))], structuredContent=data)


def _build_notes(row: dict) -> dict:
    """Only the saved workshop review. Never expose the selection envelope or provider logs."""
    selection = row.get("example_selection")
    notes = selection.get("visual_review") if isinstance(selection, dict) else None
    if not isinstance(notes, dict):
        return {}
    fields = (
        "version", "subject", "selected", "targets", "example", "sections", "catalog_by_target",
        "construction_studies", "section_sources", "construction_comparison", "revision_studies", "geometry", "techniques", "offered",
        "checks", "part_gaps", "candidates", "reviews", "final_review", "verified_applications", "stop",
        "images", "missing_images", "mechanism_decisions", "bearing_plan", "reserved_bearings", "section_plan", "section_fits",
    )
    result = {key: notes[key] for key in fields if key in notes}
    retrieval = notes.get("retrieval")
    stages = retrieval.get("stages") if isinstance(retrieval, dict) else None
    if isinstance(stages, dict):
        picks = {phase: stage["opus"] for phase, stage in stages.items()
                 if isinstance(stage, dict) and stage.get("opus")}
        if picks:
            result["technique_choices"] = picks
    return result


def _generation_status(row: dict) -> str:
    status = row.get("status", "started")
    timestamp = row.get("updated_at") or row.get("created_at")
    if status in {"started", "queued", "processing", "ldr_processing"} and timestamp:
        try:
            heartbeat = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if heartbeat.tzinfo is None:
                heartbeat = heartbeat.replace(tzinfo=timezone.utc)
            # Match /generation's heartbeat timeout without mutating the row
            # from this read-only tool or downloading the entire LDraw model.
            if datetime.now(timezone.utc) - heartbeat > timedelta(seconds=30):
                return "failed"
        except (ValueError, TypeError, AttributeError):
            pass
    return status


def part_brief(prompt: str, requirements: list[str] | None) -> str:
    parts = [" ".join(requirement.split()) for requirement in requirements or [] if requirement.strip()]
    if not parts:
        return prompt
    return prompt + "\n\nUse these specific LEGO parts where requested. If a requested part cannot be used, explain the substitution:\n- " + "\n- ".join(parts)


def create_mcp_server(settings: McpSettings) -> FastMCP:
    server = BrickBuilderMcp(
        "BrickBuilder AI", website_url=settings.website_url,
        instructions=(
            "Use BrickBuilder when the user wants to build, generate, or edit a LEGO or brick model. "
            "Hosted Pip designs, renders and checks the build, with previews "
            "and downloadable LDraw and parts lists. Start with generate_lego_model. Builds are asynchronous: "
            "save the generation_id and use get_lego_model after the suggested delay. Never claim a queued "
            "model is complete or create another job just to check progress. Use edit_lego_model for changes "
            "to an existing build. Pass requested specialty elements as part_requirements and the user's model choice as model. "
            "Tell the user a build or edit reserves 20 BrickBuilder credits before starting. Reading progress is free. "
            "Show the preview and available viewer, instructions and order links on completion. Geometry checks are automated diagnostics, not a guarantee of physical buildability."
        ),
        stateless_http=True, json_response=True,
        token_verifier=SupabaseMcpTokenVerifier(settings),
        auth=AuthSettings(issuer_url=AnyHttpUrl(settings.issuer),
                          resource_server_url=AnyHttpUrl(settings.public_url),
                          required_scopes=["email"], validate_token_resource=True),
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[urlsplit(settings.public_url).netloc],
            allowed_origins=[settings.website_url, "https://chatgpt.com", "https://claude.ai"],
        ),
    )
    security = {"securitySchemes": SECURITY_SCHEMES}
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    async def start(request: PipModelCallRequest, photos: list[ChatFile]) -> CallToolResult:
        try:
            identity = _identity()
            if len(photos) + len(request.reference_images) > MAX_REFERENCE_PHOTOS:
                raise HTTPException(422)
            track_api_call(endpoint="mcp/generate_lego_model" if not request.generation_id else "mcp/edit_lego_model",
                           user_id=identity["user_id"], model=request.model)
            if request.generation_id:
                source = await generation_storage.get_generation(request.generation_id)
                if not source or source.get("deleted_at"):
                    raise HTTPException(404)
                require_generation_access(source, identity)
            for photo in photos:
                request.reference_images.append(await chat_photo(photo))
            result = await pip_model_call(request, identity)
            return _result({
                "generation_id": result.generation_id, "status": "started",
                "model": request.agent_model or (request.model if not request.generation_id else None),
                "model_url": f"{settings.website_url}/?id={result.generation_id}&exact=1",
                "poll_after_seconds": 10, "next_tool": "get_lego_model",
                "message": "Build started. Check this generation's progress; do not start a duplicate build.",
            })
        except Exception as exc:
            return _error(exc)

    @server.tool(title="Generate a LEGO model", annotations=write, meta={**security, "openai/fileParams": ["photos"]})
    async def generate_lego_model(
        prompt: Prompt, detail_level: Detail = 40, model: Model = Model(DEFAULT_MODEL),
        photos: Annotated[list[ChatFile], Field(max_length=MAX_REFERENCE_PHOTOS)] = [],
        reference_images: Photos | None = None, max_parts: Annotated[int, Field(ge=1, le=100_000)] | None = None,
        use_examples: bool = True,
        part_requirements: PartRequirements | None = None,
    ) -> CallToolResult:
        """Build a LEGO model with hosted Pip from text and optional reference photos.
        Reserves 20 BrickBuilder credits. Returns the build ID and viewer link immediately.
        """
        return await start(PipModelCallRequest(prompt=part_brief(prompt, part_requirements), detail_level=detail_level, model=model.value,
                                               reference_images=reference_images or [], max_parts=max_parts,
                                               use_examples=use_examples, billing_source="brickbuilder"), photos)

    @server.tool(title="Edit a LEGO model", annotations=write, meta={**security, "openai/fileParams": ["photos"]})
    async def edit_lego_model(
        generation_id: UUID, prompt: Prompt, model: Model | None = None,
        photos: Annotated[list[ChatFile], Field(max_length=MAX_REFERENCE_PHOTOS)] = [],
        reference_images: Photos | None = None,
        part_requirements: PartRequirements | None = None,
    ) -> CallToolResult:
        """Revise your saved LEGO model with hosted Pip using text and optional reference photos.
        Creates a separate version and reserves 20 BrickBuilder credits.
        """
        return await start(PipModelCallRequest(
            generation_id=str(generation_id), prompt=part_brief(prompt, part_requirements),
            reference_images=reference_images or [], billing_source="brickbuilder",
            **({"model": model.value} if model else {}),
        ), photos)

    @server.tool(title="Get LEGO model progress and files", annotations=read, meta=security)
    async def get_lego_model(generation_id: UUID, include_build_notes: bool = False) -> CallToolResult:
        """Check a BrickBuilder generation for this account. Returns status; once completed, returns
        the preview image, brick count, LDraw download and parts-list CSV. No generation or credit charge.
        The model URL links to the interactive 3D viewer, editing and instructions.
        Optional include_build_notes returns the owner's saved examples, sections, techniques,
        review decisions and evidence links when available.
        """
        try:
            row = await generation_storage.get_generation(str(generation_id))
            if not row or row.get("deleted_at"):
                raise HTTPException(status_code=404)
            require_generation_access(row, _identity())
            status = _generation_status(row)
            result = {
                "generation_id": str(generation_id), "status": status,
                "model_url": f"{settings.website_url}/?id={generation_id}&exact=1",
            }
            if include_build_notes and (status == "completed" or is_pip_draft(row)):
                result["build_notes"] = _build_notes(row)
            if status == "completed":
                result.update({key: row.get(key) for key in (
                    "name", "brick_count", "ldr_url", "parts_list_csv_url", "preview_image_url",
                )})
                result["instructions_url"] = result["model_url"] + "&instructions=1"
                if row.get("endpoint") not in IMPORTED_MODEL_ENDPOINTS:
                    result["order_parts_url"] = f"{settings.website_url}/order?id={generation_id}"
                result["message"] = "Model complete. Open the viewer or download the LDraw model and parts list."
            elif is_pip_draft(row):
                result["message"] = "Pip saved an unverified draft. Open the model to inspect or revise it."
            elif status in {"cancelled", "canceled"}:
                result["message"] = "The build was cancelled."
            elif status == "failed":
                result["message"] = "The build failed. Open the model page for details or request another build."
            else:
                result.update(poll_after_seconds=10, next_tool="get_lego_model", message="Build is still processing.")
            return _result(result)
        except Exception as exc:
            return _error(exc)

    @server.tool(title="BrickBuilder account", annotations=read, meta=security)
    async def get_brick_builder_account() -> CallToolResult:
        """Identify the connected BrickBuilder account and its available generation credits."""
        try:
            identity = _identity()
            result = billing.public_wallet(await billing.wallet(identity["user_id"]))
            return _result({"id": identity["user_id"], "email": identity["user_email"],
                            "credits": result["credits_remaining"], "dashboard_url": settings.website_url + "/dashboard"})
        except Exception as exc:
            return _error(exc)

    return server
