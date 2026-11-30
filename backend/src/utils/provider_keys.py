"""Account-scoped encrypted credentials. Never change process-wide provider keys."""
import functools
import os
from contextvars import ContextVar
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException

from . import auth, billing
from .database import execute_query

_credentials = ContextVar("generation_provider_credentials", default=None)


def owner(identity):
    if identity.get("is_anonymous") or identity.get("is_developer") or not identity.get("authenticated"):
        raise HTTPException(401, "Sign in to manage your AI keys.")
    try:
        return str(UUID(identity["user_id"]))
    except (ValueError, KeyError, TypeError):
        raise HTTPException(401, "Sign in to manage your AI keys.") from None


def cipher():
    try:
        return Fernet(os.environ["PROVIDER_KEYS_ENCRYPTION_KEY"].encode())
    except (KeyError, ValueError):
        raise HTTPException(503, "Personal API key storage is not configured.") from None


def table(name):
    if not auth.supabase_client:
        raise HTTPException(503, "AI key settings are unavailable.")
    return auth.supabase_client.table(name)


async def preferences(user_id):
    result = await execute_query(table("user_ai_preferences").select("billing_source,skip_confirmation").eq("user_id", user_id))
    return result.data[0] if result.data else {"billing_source": "brickbuilder", "skip_confirmation": False}


async def status(identity):
    user_id = owner(identity)
    prefs = await preferences(user_id)
    result = await execute_query(table("user_provider_keys").select("provider").eq("user_id", user_id))
    return {**prefs, "providers": [row["provider"] for row in result.data]}


async def require_subscription(user_id):
    row = await billing.wallet(user_id)
    if not billing.public_wallet(row)["has_subscription"]:
        raise HTTPException(403, "You must be on a subscription plan to use your own API keys.")


async def save(identity, provider, key):
    user_id = owner(identity)
    if provider not in {"openai", "jev"}:
        raise HTTPException(400, "Only OpenAI and Jev personal API keys are supported.")
    await require_subscription(user_id)
    # Bind ciphertext to its owner and provider to prevent row substitution.
    encrypted = cipher().encrypt(f"{user_id}:{provider}:{key}".encode()).decode()
    await execute_query(table("user_provider_keys").upsert({"user_id": user_id, "provider": provider, "encrypted_key": encrypted}, on_conflict="user_id,provider"))
    return await status(identity)


async def saved_key(user_id, provider):
    result = await execute_query(table("user_provider_keys").select("encrypted_key").eq("user_id", user_id).eq("provider", provider))
    if not result.data:
        return None
    try:
        plaintext = cipher().decrypt(result.data[0]["encrypted_key"].encode()).decode()
        prefix = f"{user_id}:{provider}:"
        if not plaintext.startswith(prefix):
            raise ValueError("Credential owner mismatch")
        return plaintext[len(prefix):]
    except (InvalidToken, ValueError, UnicodeError):
        raise HTTPException(503, "Your saved API key could not be read. Please replace it in settings.") from None


async def pip_keys(identity):
    user_id = owner(identity)
    await require_subscription(user_id)
    openai_key = await saved_key(user_id, "openai")
    if not openai_key:
        raise HTTPException(400, "Add your OpenAI API key in Settings or choose BrickBuilder credits.")
    return openai_key, await saved_key(user_id, "jev") or ""


async def remove(identity, provider):
    await execute_query(table("user_provider_keys").delete().eq("user_id", owner(identity)).eq("provider", provider))
    return await status(identity)


async def update_preferences(identity, values):
    await execute_query(table("user_ai_preferences").upsert({"user_id": owner(identity), **values}, on_conflict="user_id"))
    return await status(identity)


async def resolve(request, identity, provider):
    """Resolve before admission. A missing/invalid personal key never falls back."""
    request._provider_api_key = None
    if identity.get("is_anonymous") or identity.get("is_developer") or not identity.get("authenticated"):
        if request.billing_source == "personal":
            owner(identity)
        return
    if provider != "anthropic":
        return
    source = request.billing_source or "brickbuilder"
    if source != "personal":
        return
    if getattr(request, "auth_mode", "api_key") != "api_key":
        raise HTTPException(400, "Select API key authentication to use personal billing.")
    user_id = owner(identity)
    await require_subscription(user_id)
    request._provider_api_key = await saved_key(user_id, provider)
    if not request._provider_api_key:
        raise HTTPException(400, f"Add your {provider} API key in AI billing settings, or select BrickBuilder credits.")


def personal_billing_active():
    return _credentials.get() is not None


def provider_env(name):
    credentials = _credentials.get()
    if credentials is not None and name in {"ANTHROPIC_API_KEY", "ANTHROPIC_WORKSPACE_ID"}:
        return credentials.get(name)
    return os.getenv(name)


def personal_billing_task(function):
    @functools.wraps(function)
    async def scoped(generation_id, request, *args, **kwargs):
        key = getattr(request, "_provider_api_key", None)
        credentials = {"ANTHROPIC_API_KEY": key} if key and request.model.startswith("claude-") else None
        token = _credentials.set(credentials)
        try:
            return await function(generation_id, request, *args, **kwargs)
        finally:
            _credentials.reset(token)
    return scoped
