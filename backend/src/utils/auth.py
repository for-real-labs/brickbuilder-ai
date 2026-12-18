"""
Authentication and authorization middleware for the Mesh2Brick API
"""
import os
import asyncio
import jwt
from typing import Optional, Dict, Any
from fastapi import HTTPException, Header, Depends, Request
from supabase import Client
from .database import create_database_client, execute_query
import logging
import hashlib
import time
import re

logger = logging.getLogger(__name__)

def _get_int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default

    try:
        parsed_value = int(value)
    except ValueError:
        logger.warning(f"Invalid {name} value '{value}'. Using default of {default}.")
        return default

    if parsed_value < 0:
        logger.warning(f"Invalid {name} value '{value}'. Using default of {default}.")
        return default

    return parsed_value

# Initialize Supabase client
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET")
DEVELOPER_API_KEY = os.getenv("DEVELOPER_API_KEY")

# Asymmetric Supabase signing keys are verified through the project's JWKS;
# the legacy JWT secret is only needed for HS256 tokens.
SUPABASE_ENABLED = bool(SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY)
SUPABASE_ISSUER = SUPABASE_URL.rstrip('/') + '/auth/v1' if SUPABASE_URL else None
supabase_jwks_client = jwt.PyJWKClient(
    SUPABASE_ISSUER + '/.well-known/jwks.json', timeout=5
) if SUPABASE_ISSUER else None
supabase_client: Optional[Client] = None
# When True, storage is backed by a local embedded Postgres instead of Supabase.
LOCAL_DB_ENABLED = False

if SUPABASE_ENABLED:
    try:
        supabase_client = create_database_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
        # Supabase client initialized
    except Exception as e:
        logger.error(f"CRITICAL: Failed to initialize Supabase client: {e}")
        supabase_client = None
        SUPABASE_ENABLED = False
else:
    # No Supabase configured: fall back to a local embedded Postgres + file
    # store so the app is fully functional without any external services.
    try:
        from .local_db import init_local_supabase

        supabase_client = init_local_supabase()
        LOCAL_DB_ENABLED = True
        logger.info(
            "Supabase is not configured. Using a local embedded Postgres + file "
            "store for storage (anonymous mode, no authentication)."
        )
    except Exception as e:
        logger.warning(
            "Supabase is not configured and the local storage fallback failed to "
            "start (%s). Running without persistent storage.",
            e,
        )
        supabase_client = None

class AuthError(Exception):
    """Custom exception for authentication errors"""
    def __init__(self, message: str, status_code: int = 401):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)

def extract_user_from_token(token: str) -> Dict[str, Any]:
    """
    Extract user information from Supabase JWT token
    """
    try:
        algorithm = jwt.get_unverified_header(token).get('alg')
        if algorithm == 'HS256' and SUPABASE_JWT_SECRET:
            key = SUPABASE_JWT_SECRET
        elif algorithm in {'ES256', 'RS256'} and supabase_jwks_client:
            # The key endpoint comes only from configured SUPABASE_URL, never
            # an untrusted token's jku/issuer header.
            key = supabase_jwks_client.get_signing_key_from_jwt(token).key
        else:
            raise AuthError('Unsupported authentication token', 401)
        if not SUPABASE_ISSUER:
            raise AuthError('Authentication is not configured', 401)
        decoded_token = jwt.decode(
            token, key, algorithms=[algorithm], audience="authenticated",
            issuer=SUPABASE_ISSUER,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
        if (not isinstance(decoded_token['sub'], str) or not decoded_token['sub'].strip()
                or decoded_token.get('role') != 'authenticated'
                or decoded_token.get('is_anonymous') is True):
            raise AuthError('Invalid account identity', 401)
        
        return {
            "user_id": decoded_token.get("sub"),
            "email": decoded_token.get("email"),
            "role": decoded_token.get("role", "authenticated"),
            "exp": decoded_token.get("exp"),
            "aal": decoded_token.get("aal")
        }
    except jwt.ExpiredSignatureError:
        raise AuthError("Token has expired", 401)
    except (jwt.PyJWTError, ValueError, TypeError) as e:
        raise AuthError("Invalid authentication token", 401) from e

async def require_account_mfa(user_info: Dict[str, Any], *, required: bool = False) -> None:
    if (user_info.get("aal") == "aal2"
            or (not required and os.getenv("AUTH_MFA_ENFORCEMENT_ENABLED") != "true")):
        return
    try:
        result = await execute_query(supabase_client.rpc(
            "account_requires_mfa", {"p_user_id": user_info["user_id"]}
        ))
        if not isinstance(result.data, bool):
            raise ValueError("Unexpected MFA status")
    except Exception:
        logger.exception("Account MFA status could not be checked")
        raise HTTPException(503, "Could not verify your sign-in. Try again.") from None
    if result.data:
        raise HTTPException(403, "Verify your sign-in with your authenticator app.")


async def verify_authentication(
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None)
) -> Dict[str, Any]:
    """
    Verify user authentication via Supabase JWT token or developer API key
    """
    # Check for developer API key first (works regardless of Supabase)
    if x_api_key and DEVELOPER_API_KEY and x_api_key == DEVELOPER_API_KEY:
        logger.info("Request authenticated with developer API key")
        return {
            "authenticated": True, 
            "user_email": "developer@brickai.com",
            "auth_method": "api_key",
            "is_developer": True
        }

    # If Supabase is not configured, run in anonymous mode and allow the request
    if not SUPABASE_ENABLED or not supabase_client:
        return {
            "authenticated": True,
            "user_email": None,
            "user_id": None,
            "auth_method": "anonymous",
            "is_anonymous": True,
            "is_developer": False,
        }

    # Check for Supabase JWT token
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid authorization header. Expected 'Bearer <token>'"
        )
    
    token = authorization.replace("Bearer ", "")
    
    try:
        user_info = await asyncio.to_thread(extract_user_from_token, token)
        await require_account_mfa(user_info)
        logger.info(f"Request authenticated for user: {user_info['email']}")
        
        return {
            "authenticated": True,
            "user_email": user_info["email"],
            "user_id": user_info["user_id"],
            "auth_method": "jwt",
            "is_developer": False
        }
    except AuthError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)

async def verify_and_deduct_credits(user_email: str, credits_needed: int = 1) -> Dict[str, Any]:
    """
    Verify user has enough credits and deduct them
    """
    if not supabase_client:
        logger.warning("No Supabase configuration. Skipping credit check.")
        return {"success": True, "remaining_credits": 999}
    
    try:
        # First, get the current user profile
        result = supabase_client.table("user_profiles").select("*").eq("email", user_email).execute()
        
        if not result.data:
            raise HTTPException(
                status_code=404,
                detail="User profile not found"
            )
        
        user_profile = result.data[0]
        current_credits = user_profile.get("credits", 0)
        
        if current_credits < credits_needed:
            raise HTTPException(
                status_code=402,  # Payment Required
                detail=f"Insufficient credits. Required: {credits_needed}, Available: {current_credits}"
            )
        
        # Deduct the credits and increment total_credits_used
        new_credits = current_credits - credits_needed
        current_total_used = user_profile.get("total_credits_used", 0)
        new_total_used = current_total_used + credits_needed
        
        update_result = supabase_client.table("user_profiles").update({
            "credits": new_credits,
            "total_credits_used": new_total_used,
            "updated_at": "now()"
        }).eq("email", user_email).execute()
        
        if update_result.data:
            logger.info(f"Deducted {credits_needed} credits from {user_email}. Remaining: {new_credits}, Total used: {new_total_used}")
            return {"success": True, "remaining_credits": new_credits, "total_credits_used": new_total_used}
        else:
            raise HTTPException(
                status_code=500,
                detail="Failed to update credits"
            )
            
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error checking/deducting credits for {user_email}: {str(e)}")
        raise HTTPException(
            status_code=500,
            detail=f"Credit system error: {str(e)}"
        )

def subscription_required() -> HTTPException:
    return HTTPException(402, detail={"code": "BB_SUBSCRIPTION_REQUIRED",
                                     "message": "Subscribe to generate models with BrickBuilder AI."})


async def get_authenticated_user(
    auth_info: Dict[str, Any] = Depends(verify_authentication)
) -> Dict[str, Any]:
    """
    Dependency to get authenticated user information
    """
    return auth_info


async def require_paid_auth(
    auth_info: Dict[str, Any] = Depends(get_authenticated_user)
) -> Dict[str, Any]:
    """
    Dependency for cost-bearing endpoints. Anonymous users are not allowed.
    """
    return {**auth_info, "is_anonymous": False}

# Anonymous user tracking system
ANONYMOUS_WINDOW_CALL_LIMIT = _get_int_env("ANONYMOUS_WINDOW_CALL_LIMIT", 20)
ANONYMOUS_WINDOW_SECONDS = _get_int_env("ANONYMOUS_WINDOW_SECONDS", 60)
anonymous_window_calls: Dict[str, list[float]] = {}

def check_anonymous_short_window_limit(anonymous_id: str) -> Dict[str, Any]:
    now = time.monotonic()
    window_start = now - ANONYMOUS_WINDOW_SECONDS
    recent_calls = [call_time for call_time in anonymous_window_calls.get(anonymous_id, []) if call_time > window_start]

    if len(recent_calls) >= ANONYMOUS_WINDOW_CALL_LIMIT:
        anonymous_window_calls[anonymous_id] = recent_calls
        raise HTTPException(
            status_code=429,
            detail="Too many anonymous requests. Please wait before trying again."
        )

    recent_calls.append(now)
    anonymous_window_calls[anonymous_id] = recent_calls

    return {
        "limit": ANONYMOUS_WINDOW_CALL_LIMIT,
        "remaining": max(0, ANONYMOUS_WINDOW_CALL_LIMIT - len(recent_calls)),
        "window_seconds": ANONYMOUS_WINDOW_SECONDS
    }

def get_anonymous_user_id(request: Request) -> str:
    from .guest_ip import guest_ip_hash
    return guest_ip_hash(request, local=LOCAL_DB_ENABLED)


def get_guest_user_id(request: Request) -> Optional[str]:
    """A browser-generated 256-bit bearer secret proves guest ownership.

    Store only its hash. Never fall back to IP, User-Agent, or a generation ID.
    """
    secret = request.headers.get("x-guest-session")
    if secret is None:
        return None
    if not re.fullmatch(r"[0-9a-f]{64}", secret):
        raise HTTPException(status_code=401, detail="Invalid guest session")
    return "guest_" + hashlib.sha256(secret.encode()).hexdigest()


async def get_optional_identity(
    request: Request,
    authorization: Optional[str] = Header(None),
    x_api_key: Optional[str] = Header(None)
) -> Dict[str, Any]:
    """
    Resolve account or guest ownership without charging read/poll requests.
    """
    guest_user_id = get_guest_user_id(request)
    # Check for developer API key first
    if x_api_key and x_api_key == DEVELOPER_API_KEY:
        logger.info("Request authenticated with developer API key")
        return {
            "authenticated": True, 
            "user_email": "developer@brickai.com",
            "user_id": "developer",
            "guest_user_id": guest_user_id,
            "auth_method": "api_key",
            "is_developer": True,
            "is_anonymous": False
        }
    
    # Invalid credentials must not silently turn an account request into a guest.
    if authorization and (not authorization.startswith("Bearer ") or not supabase_client):
        raise HTTPException(status_code=401, detail="Invalid authentication token")
    # Check for Supabase JWT token
    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "")
        
        try:
            if supabase_client:
                user_info = await asyncio.to_thread(extract_user_from_token, token)
                await require_account_mfa(user_info)
                logger.info(f"Request authenticated for user: {user_info['email']}")
                
                return {
                    "authenticated": True,
                    "user_email": user_info["email"],
                    "user_id": user_info["user_id"],
                    "guest_user_id": guest_user_id,
                    "aal": user_info.get("aal"),
                    "auth_method": "jwt",
                    "is_developer": False,
                    "is_anonymous": False
                }
        except AuthError as e:
            raise HTTPException(status_code=401, detail="Invalid authentication token") from e
    
    return {
        "authenticated": False,
        "user_email": "anonymous",
        "user_id": guest_user_id,
        "guest_user_id": guest_user_id,
        "auth_method": "anonymous",
        "is_developer": False,
        "is_anonymous": True,
    }


async def verify_authentication_optional(
    request: Request,
    auth_info: Dict[str, Any] = Depends(get_optional_identity),
) -> Dict[str, Any]:
    if not auth_info.get("is_anonymous"):
        return auth_info
    if not auth_info.get("user_id"):
        raise HTTPException(status_code=401, detail="Guest session required")
    # IP fingerprints are abuse controls only, never proof of ownership.
    rate_limit_id = get_anonymous_user_id(request)
    short_window_status = check_anonymous_short_window_limit(rate_limit_id)
    # Read/poll requests never consume trials. Generation insertion reserves
    # browser and IP allowances together in one database transaction.
    return {**auth_info, "rate_limit_id": rate_limit_id, "rate_limit": {"short_window": short_window_status}}


async def get_user_with_optional_auth(
    auth_info: Dict[str, Any] = Depends(verify_authentication_optional)
) -> Dict[str, Any]:
    """
    Dependency to get user information (authenticated or anonymous)
    Guest trials are reserved atomically when a generation is inserted.
    """
    return auth_info


def require_generation_account(auth_info: dict) -> None:
    # Hosted generation requires a subscription. Guest identities remain valid for
    # reading existing builds and free tools; offline local checkouts keep working.
    if not LOCAL_DB_ENABLED and (not auth_info.get("authenticated") or auth_info.get("is_anonymous")):
        raise subscription_required()


def handle_auth_and_tracking(
    auth_info: dict,
    endpoint: str,
    track_properties: dict,
    required_credits: int = 1
) -> dict:
    """
    Handle authentication, tracking, and credit verification for API endpoints.
    
    Args:
        auth_info: Authentication information from the auth dependency
        endpoint: The endpoint name for tracking (e.g., "/imageToBricks")
        track_properties: Endpoint-specific properties to track
        required_credits: Number of credits required for this endpoint
    
    Returns:
        Dict containing extracted user information
        
    Raises:
        HTTPException: If user has insufficient credits
    """
    if required_credits > 0:
        require_generation_account(auth_info)

    from .posthog_client import track_api_call
    
    # Extract user info for tracking
    user_email = auth_info.get('user_email', 'anonymous')
    is_developer = auth_info.get('is_developer', False)
    auth_method = auth_info.get('auth_method', 'unknown')
    is_anonymous = auth_info.get('is_anonymous', False)
    
    # Add common tracking properties
    common_track_properties = {
        "is_developer": is_developer,
        "auth_method": auth_method,
        "is_anonymous": is_anonymous,
    }
    
    # Merge endpoint-specific properties with common properties
    full_track_properties = {**common_track_properties, **track_properties}
    
    # Anonymous requests carry short-window limits; lifetime credit admission
    # is handled by the database and is not part of this request's telemetry.
    short_window = auth_info.get("rate_limit", {}).get("short_window")
    if is_anonymous and short_window:
        full_track_properties.update({
            "anonymous_window_calls_remaining": short_window.get("remaining"),
            "anonymous_window_call_limit": short_window.get("limit"),
        })

    # Track API call
    track_api_call(
        endpoint=endpoint,
        user_id=user_email,
        **full_track_properties
    )
    
    # Credit admission is atomic with generation creation in PostgreSQL.
    # A browser's legacy profile balance is not an authorization boundary.

    # Return user information for use in the endpoint
    return {
        "user_email": user_email,
        "is_developer": is_developer,
        "auth_method": auth_method,
        "is_anonymous": is_anonymous
    }


async def deduct_credits(
    user_info: dict,
    auth_info: dict,
    credits_to_deduct: int = 1,
    operation_description: str = "operation"
) -> dict:
    """Compatibility hook: all credit and guest admission happens at creation."""
    return auth_info
