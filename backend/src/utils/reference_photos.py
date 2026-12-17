"""Bounded photo input shared by the AI build and mesh endpoints."""

import asyncio
import io
import base64
import binascii

from fastapi import HTTPException
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, field_validator, model_validator

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_REFERENCE_PHOTOS = 4
SUPPORTED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp"}


class ReferencePhoto(BaseModel):
    image_base64: str
    image_media_type: str = "image/png"

    @field_validator("image_media_type")
    @classmethod
    def validate_image_media_type(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized == "image/jpg":
            normalized = "image/jpeg"
        if normalized not in SUPPORTED_IMAGE_TYPES:
            raise ValueError("image_media_type must be JPEG, PNG, GIF, or WebP")
        return normalized

    @field_validator("image_base64")
    @classmethod
    def validate_image_base64(cls, value: str) -> str:
        value = value.strip()
        if value.startswith("data:"):
            _, separator, value = value.partition(",")
            if not separator:
                raise ValueError("Invalid image data URL")
        if len(value) > ((MAX_IMAGE_BYTES + 2) // 3) * 4:
            raise ValueError("Image must be 10 MB or smaller")
        try:
            decoded = base64.b64decode(value, validate=True)
        except binascii.Error as exc:
            raise ValueError("Invalid base64 image data") from exc
        if not decoded:
            raise ValueError("Image cannot be empty")
        if len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError("Image must be 10 MB or smaller")
        return value

    @property
    def data_url(self) -> str:
        return f"data:{self.image_media_type};base64,{self.image_base64}"


class ReferencePhotoRequest(BaseModel):
    image_base64: str | None = None
    image_media_type: str = "image/png"
    reference_images: list[ReferencePhoto] = Field(default_factory=list, max_length=MAX_REFERENCE_PHOTOS)

    @field_validator("image_base64")
    @classmethod
    def validate_image_base64(cls, value):
        return ReferencePhoto.validate_image_base64(value) if value is not None else None

    @field_validator("image_media_type")
    @classmethod
    def validate_image_media_type(cls, value):
        return ReferencePhoto.validate_image_media_type(value)

    @model_validator(mode="after")
    def check_photo_input(self) -> "ReferencePhotoRequest":
        if self.image_base64 and self.reference_images:
            raise ValueError("Provide either image_base64 or reference_images")
        return self

    @property
    def image_inputs(self) -> list[ReferencePhoto]:
        if self.image_base64:
            return [ReferencePhoto.model_construct(image_base64=self.image_base64, image_media_type=self.image_media_type)]
        return self.reference_images


def prepare_reference(data):
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 32_000_000:
            raise ValueError("Reference image exceeds 32 megapixels")
        rgba = ImageOps.exif_transpose(im).convert("RGBA")
        rgba.thumbnail((1152, 1152), Image.Resampling.LANCZOS)
        white = Image.new("RGB", rgba.size, "white")
        white.paste(rgba, mask=rgba.getchannel("A"))
        buffer = io.BytesIO()
        white.save(buffer, "JPEG", quality=82, optimize=True)
        return buffer.getvalue()


async def prepare_reference_photos(photos: list[ReferencePhoto]) -> list[bytes]:

    # Process serially in a worker so multiple large source images are not decoded at once.
    def prepare():
        return [prepare_reference(base64.b64decode(photo.image_base64)) for photo in photos]

    try:
        return await asyncio.to_thread(prepare) if photos else []
    except (OSError, ValueError, Image.DecompressionBombError):
        raise HTTPException(422, "Choose valid reference images within the supported size.") from None
