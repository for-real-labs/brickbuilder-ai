"""Import short-lived ChatGPT file references into Pip's bounded photo input."""

import asyncio
import base64
from urllib.parse import urlsplit
from typing import NotRequired

import httpx
from fastapi import HTTPException
from typing_extensions import TypedDict

from .reference_photos import MAX_IMAGE_BYTES, ReferencePhoto, SUPPORTED_IMAGE_TYPES


class ChatFile(TypedDict):
    download_url: str
    file_id: str
    mime_type: NotRequired[str]
    file_name: NotRequired[str]


async def chat_photo(file: ChatFile) -> ReferencePhoto:
    try:
        url = urlsplit(file["download_url"])
        host = url.hostname or ""
        if (url.scheme != "https" or url.port not in (None, 443) or url.username is not None
                or not (host == "files.oaiusercontent.com" or host.endswith(".oaiusercontent.com"))):
            raise ValueError("Unsupported file host")
        async with asyncio.timeout(25), httpx.AsyncClient(follow_redirects=False, trust_env=False) as client:
            async with client.stream("GET", file["download_url"], headers={"Accept-Encoding": "identity"}) as response:
                response.raise_for_status()
                media_type = file.get("mime_type") or response.headers.get("content-type", "").split(";")[0]
                if media_type not in SUPPORTED_IMAGE_TYPES or response.headers.get("content-encoding", "identity") != "identity":
                    raise ValueError("Unsupported image")
                data = bytearray()
                async for chunk in response.aiter_raw():
                    if len(data) + len(chunk) > MAX_IMAGE_BYTES:
                        raise ValueError("File too large")
                    data.extend(chunk)
        return ReferencePhoto(image_base64=base64.b64encode(data).decode("ascii"), image_media_type=media_type)
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise HTTPException(422, "The reference photo could not be imported.") from None
