"""Minimal server-side telemetry for rejected generation admissions only."""
import logging
import os
import re
from functools import lru_cache

from posthog import Posthog

from .generation_retry_guard import retry_guard_limit

logger = logging.getLogger(__name__)
LIMITS = {
    'BB_GENERATION_RETRY_LIMIT': ('generation_retry_cooldown', None, 429),
    'BB_GENERATION_RETRY_PENDING': ('generation_retry_pending', None, 429),
    'BB_GUEST_CREDITS_EXHAUSTED': ('guest_lifetime_credits', 75, 403),
    'BB_GENERATION_GUEST_LIMIT': ('guest_lifetime', 3, 403),
    'BB_GENERATION_DAILY_LIMIT': ('daily', 10, 429),
    'BB_GENERATION_CONCURRENCY_LIMIT': ('concurrent', 3, 429),
    'BB_SUBSCRIPTION_REQUIRED': ('subscription', None, 402),
    'BB_CREDITS_EXHAUSTED': ('credits', 0, 402),
    'BB_SIGN_IN_REQUIRED': ('sign_in', None, 403),
    'BB_AI_CAPACITY': ('ai_capacity', None, 503),
}


def daily_limit_value(error: Exception) -> int:
    match = re.search(r'BB_GENERATION_DAILY_LIMIT:(\d+)\b', str(error))
    value = int(match.group(1)) if match else 10
    return value if 1 <= value <= 30 else 10


@lru_cache(maxsize=1)
def _client():
    key = os.getenv('POSTHOG_API_KEY')
    if not key:
        return None
    return Posthog(project_api_key=key, host=os.getenv('POSTHOG_HOST', 'https://us.i.posthog.com'),
                   enable_exception_autocapture=False)


def track_request_limit(error: Exception, *, user_id: str, user_type: str, endpoint: str):
    """One event per rejected admission, never prompts, email, IP or network hashes.

    Separate from legacy tracking (which is disabled) to avoid enabling unrelated
    payloads. Analytics failures must not alter the response or admit a request.
    """
    limit = next((value for code, value in LIMITS.items() if code in str(error)), None)
    if limit is None:
        return
    try:
        client = _client()
        if client is None:
            return
        kind, value, status = limit
        if kind == 'guest_lifetime' and 'BB_GENERATION_GUEST_LIMIT:1' in str(error):
            value = 1
        if kind in {'generation_retry_cooldown', 'generation_retry_pending'}:
            value = retry_guard_limit(error)
        if kind == 'daily':
            value = daily_limit_value(error)
        client.capture(distinct_id=user_id, event='request_limit_hit', properties={
            'service': 'brickai-api',
            'environment': os.getenv('RAILWAY_ENVIRONMENT_NAME') or os.getenv('ENVIRONMENT', 'development'),
            'limit_type': kind, 'limit_value': value, 'http_status': status,
            'user_type': user_type, 'endpoint': endpoint,
            'metric_version': 1, '$geoip_disable': True,
        })
    except Exception:
        logger.warning('Request-limit analytics could not be queued')


def shutdown_request_limit_analytics():
    if not _client.cache_info().currsize:
        return
    try:
        client = _client()
        if client is not None:
            client.shutdown()
    except Exception:
        logger.warning('Request-limit analytics could not be flushed')
    finally:
        _client.cache_clear()
