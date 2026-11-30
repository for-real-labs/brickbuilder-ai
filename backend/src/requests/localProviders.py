"""Opt-in localhost-only routes for project provider connections."""
import asyncio
import os
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, SecretStr

from ..utils.local_provider_connections import (
    PROVIDERS, attach_api_key, local_provider_connections, require_local_development,
)

from ..utils.nova_provider_connections import nova_provider_connections, use_nova_connection


def connections(provider):
    return nova_provider_connections if use_nova_connection(provider) else local_provider_connections


ProviderId = Literal["openai", "anthropic", "fal", "jev"]


class PrivateProviderRoute(APIRoute):
    def get_route_handler(self):
        original_handler = super().get_route_handler()

        async def handler(request):
            try:
                return await original_handler(request)
            except RequestValidationError:
                # Default validation responses echo raw input, including
                # malformed API-key and authorization-code request bodies.
                raise HTTPException(status_code=422, detail="Invalid provider request") from None
        return handler


router = APIRouter(prefix="/local/providers", tags=["Local development"],
                   dependencies=[Depends(require_local_development)], route_class=PrivateProviderRoute)


class ProviderLoginRequest(BaseModel):
    restart: bool = False
    connection: Literal["google", "github"] = "google"


class ProviderCredentialRequest(BaseModel):
    api_key: SecretStr


class ProviderCodeRequest(BaseModel):
    code: SecretStr


@router.get("")
async def local_providers(response: Response):
    response.headers["Cache-Control"] = "no-store"
    statuses = await asyncio.gather(*(connections(provider).status(provider) for provider in PROVIDERS))
    return {"enabled": True, "providers": statuses}


@router.get("/{provider}")
async def local_provider_status(provider: ProviderId, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await connections(provider).status(provider)


@router.post("/{provider}/login")
async def local_provider_login(provider: ProviderId, body: ProviderLoginRequest = ProviderLoginRequest()):
    try:
        return await connections(provider).start(provider, restart=body.restart, connection=body.connection)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


@router.delete("/{provider}/login")
async def cancel_local_provider_login(provider: ProviderId):
    await connections(provider).cancel(provider)
    return await connections(provider).status(provider)


@router.post("/{provider}/login/code")
async def local_provider_login_code(provider: ProviderId, body: ProviderCodeRequest):
    try:
        await connections(provider).submit_code(provider, body.code.get_secret_value())
        return await connections(provider).status(provider)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None


async def _openai_rejects_key(key: str) -> bool:
    """Check for an invalid credential without a generation or a model permission requirement."""
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"})
        # Restricted keys may lack permission to list models. Only reject a definitive invalid-key response.
        if response.status_code != 401:
            return False
        payload = response.json()
        error = payload.get("error") if isinstance(payload, dict) else None
        return isinstance(error, dict) and error.get("code") == "invalid_api_key"
    except (httpx.HTTPError, ValueError):
        return False


@router.get("/{provider}/credentials")
async def local_provider_credentials_status(provider: ProviderId, response: Response, validate: bool = False):
    response.headers["Cache-Control"] = "no-store"
    key = os.getenv(PROVIDERS[provider].env_key, "").strip()
    status = {"api_key_configured": bool(key)}
    if validate and provider == "openai":
        status["api_key_rejected"] = bool(key) and await _openai_rejects_key(key)
    return status


@router.post("/{provider}/credentials")
async def local_provider_credentials(provider: ProviderId, body: ProviderCredentialRequest, validate: bool = False):
    key = body.api_key.get_secret_value().strip()
    if validate and provider == "openai" and await _openai_rejects_key(key):
        raise HTTPException(status_code=422, detail={"code": "invalid_openai_key"})
    try:
        attach_api_key(provider, key)
        return await connections(provider).status(provider)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except OSError:
        raise HTTPException(status_code=500, detail="Could not save the project API key") from None


@router.delete("/{provider}/credentials")
async def remove_local_provider_credentials(provider: ProviderId):
    try:
        attach_api_key(provider, None)
        return await connections(provider).status(provider)
    except (OSError, ValueError):
        raise HTTPException(status_code=500, detail="Could not remove the project API key") from None
