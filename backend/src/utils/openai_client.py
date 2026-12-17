"""Async OpenAI client for direct Responses API calls."""
import httpx


def open_client(key):
    transport = httpx.AsyncHTTPTransport(
        http2=True, retries=2, limits=httpx.Limits(max_keepalive_connections=0)
    )
    return httpx.AsyncClient(
        headers={"Authorization": f"Bearer {key}"}, timeout=180, transport=transport
    )
