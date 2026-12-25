"""
Clean and elegant generation storage system for Supabase
Stores all generation data using Supabase Storage for files and database for metadata
"""
import asyncio
import os
import uuid
import time
import logging
import requests
import tempfile
import base64
from typing import Optional, Dict, Any, Union, List
from datetime import datetime, timezone, timedelta
from email.utils import format_datetime
from urllib.parse import unquote, urlparse
from supabase import Client
from fastapi import HTTPException
from .database import execute_query
from .inventory_routing import InventorySource, design_fields
from .local_db import LocalSupabaseClient
from .buyer_orders import buyer_order_rows
from .prompt_parts_limit import saved_parts_limit, tighter_parts_limit
from .request_limit_analytics import track_request_limit, daily_limit_value
from .generation_retry_guard import retry_guard_error
from .auth import subscription_required, supabase_client
from .storage_upload import upload_artifact
from .supplier_catalog import brickwith_csv, get_supplier_catalog
from .parts_catalog import flat_model_inventory, parts_csv_inventory
from .community_likes import is_community_likes_schema_error
from .image_processing import convert_base64_to_png
from .brickowl_utils import parse_ldr_file, generate_parts_list_csv
from .generation_titles import fallback_edit_prompt, fallback_title, generate_title_details
from .generation_previews import render_generation_preview
from .generation_mode import generation_mode, INHERITED_MODE_ENDPOINTS
from .generation_attribution import INPUT_TYPES, infer_input_type, normalize_entry_page
from .pip_drafts import is_pip_draft

logger = logging.getLogger(__name__)


# Generation columns holding voxel sources that derived (resized/edited) generations must keep so
# they can be resized again.
RESIZE_SOURCE_KEYS = ("sam3d_voxel_data_url", "design_voxels_url")

# List and polling responses never need private email fields or full generation
# configuration. Keep projections explicit instead of transferring every column.
GENERATION_LIST_COLUMNS = ",".join(
    (
        "id",
        "generation_id",
        "version",
        "user_id",
        "user_type",
        "prompt",
        "name",
        "generation_duration_seconds",
        "detail_level",
        "endpoint",
        "mode",
        "created_at",
        "status",
        "error_message",
        "validation_source_id",
        "uploaded_filename",
        "ldr_url",
        "xyzrgb_url",
        "parts_list_csv_url",
        "original_image_url",
        "processed_image_url",
        "preview_image_url",
        "external_image_url",
        "external_glb_url",
        "model_used_image",
        "model_used_3d",
        "ordered",
        "updated_at",
        "is_community",
    )
)
GENERATION_ACTIVITY_COLUMNS = ",".join(
    (
        "id",
        "generation_id",
        "version",
        "user_id",
        "user_type",
        "prompt",
        "name",
        "generation_duration_seconds",
        "detail_level",
        "endpoint",
        "mode",
        "created_at",
        "status",
        "error_message",
        "validation_source_id",
        "model_used_3d",
        "processed_image_url",
        "preview_image_url",
        "external_image_url",
    )
)

class GenerationStorage:
    """Handles storing and retrieving generation data in Supabase Storage + Database"""
    
    def __init__(self):
        self.client: Client = supabase_client
        if not self.client:
            raise ValueError("Supabase client not initialized")
        self.bucket_name = "generations"  # Supabase storage bucket
    
    async def create_generation(
        self,
        user_id: str,
        user_type: str,  # "authenticated" or "anonymous"
        prompt: str,
        detail_level: float,
        endpoint: str = "textToBricks",
        image_model: Optional[str] = None,
        model_3d: Optional[str] = None,
        edit_generation_id: Optional[str] = None,
        input_type: Optional[str] = None,
        input_format: Optional[str] = None,
        entry_page: Optional[str] = None,
        guest_ip_hash: Optional[str] = None,
        validation_source_id: Optional[str] = None,
        personal_billing: bool = False,
        max_parts: Optional[int] = None,
        generation_id: Optional[str] = None,
        local_recolor: bool = False,
        admin_validation: bool = False,
        pip_premium: bool = False,
        selected_sources: list[InventorySource] | None = None,
        pip_sources: list[InventorySource] | None = None,
    ) -> str:
        """
        Create a new generation record and return the generation ID
        
        Args:
            user_id: User ID (either supabase user ID or anonymous hash)
            user_type: "authenticated" or "anonymous" 
            prompt: The text prompt used
            detail_level: Detail level for brick generation
            endpoint: API endpoint used
            image_model: Model used for image generation (e.g., "flux-schnell", "nano-banana")
            model_3d: Model used for 3D generation (e.g., "trellis", "sam3d")
            
        Returns:
            generation_id: UUID string for this generation
        """
        if input_type is not None and input_type not in INPUT_TYPES:
            raise ValueError("Unsupported generation input type")
        if input_format is not None and input_format not in {'io', 'ldr', 'mpd', 'glb', 'obj'}:
            raise ValueError("Unsupported generation input format")
        generation_id = generation_id or str(uuid.uuid4())
        
        try:
            generation_data = {
                "id": generation_id,
                "notification_seen": False,
                "generation_id": generation_id,
                "user_id": user_id,
                "user_type": user_type,
                "prompt": prompt,
                "detail_level": detail_level,
                "endpoint": endpoint,
                "mode": generation_mode(endpoint),
                "max_parts": max_parts,
                "input_type": input_type or infer_input_type(endpoint),
                "input_format": input_format,
                "entry_page": normalize_entry_page(entry_page),
                "created_at": datetime.utcnow().isoformat(),
                "status": "started",
                "billing_policy_version": 2,
                "billing_livemode": os.getenv("API_MODE", "local") == "production"
            }
            if selected_sources is not None:
                generation_data.update(design_fields(selected_sources, pip_sources))
            if pip_premium:
                generation_data["pip_premium"] = True
            if local_recolor:
                generation_data["local_recolor"] = True
            if user_type == 'authenticated':
                from .generation_email import notification_origin
                generation_data['notification_origin'] = notification_origin()
            if validation_source_id:
                if validation_source_id != edit_generation_id or endpoint != 'pipModelCall':
                    raise ValueError('Invalid validation source')
                generation_data['validation_source_id'] = validation_source_id
                if admin_validation:
                    generation_data['admin_validation'] = True
            if personal_billing:
                if user_type != 'authenticated' or endpoint not in {'llmToBricks', 'pipModelCall'}:
                    raise ValueError('Invalid personal billing generation')
                generation_data['personal_billing'] = True
            if user_type == 'anonymous':
                # Admission-only field: the database consumes and clears it.
                generation_data['guest_ip_hash'] = guest_ip_hash
            # Edits stay in the owner's model. A cross-owner edit starts a new
            # model and records the exact source on that fork's first revision.
            if edit_generation_id:
                source = await self.get_generation(edit_generation_id)
                if not source:
                    raise ValueError("Source generation not found")
                if validation_source_id and not is_pip_draft(source):
                    raise ValueError("Validation source must be an unverified Pip draft")
                source_name = (source.get("name") or "").strip()
                owned_source = (source.get("user_id"), source.get("user_type")) == (user_id, user_type)
                if owned_source:
                    model_id = source.get("generation_id") or source["id"]
                    generation_data["generation_id"] = model_id
                    if not source_name:
                        if model_id == source["id"]:
                            source_name = fallback_title(source.get("prompt"))
                        else:
                            titles = await self.get_original_model_titles(user_id, user_type, [model_id])
                            source_name = titles.get(model_id)
                elif source.get("status") == "completed":
                    generation_data["forked_from_id"] = source["id"]
                elif endpoint == "pipModelCall" and is_pip_draft(source):
                    # Only the public geometry follows a draft fork.
                    if not validation_source_id:
                        generation_data["forked_from_id"] = source["id"]
                    source_name = ""
                else:
                    raise ValueError("Source generation belongs to another owner")
                generation_data["max_parts"] = tighter_parts_limit(max_parts, saved_parts_limit(source))
                if endpoint in INHERITED_MODE_ENDPOINTS:
                    generation_data["mode"] = generation_mode(source.get("endpoint"), source.get("mode"))
                # AI/manual edits keep the original model's input origin.
                generation_data["input_type"] = source.get("input_type") or infer_input_type(source.get("endpoint"))
                generation_data["input_format"] = source.get("input_format")
                if source_name:
                    generation_data["name"] = source_name
                if source.get("example_edit_prompt") and (owned_source or source.get("status") == "completed"):
                    generation_data["example_edit_prompt"] = source["example_edit_prompt"]

            # Add model information if provided
            if image_model:
                generation_data["model_used_image"] = image_model
            if generation_data["max_parts"] == 1000:
                generation_data["max_parts_configured"] = True
            if model_3d:
                generation_data["model_used_3d"] = model_3d
                
            result = await execute_query(
                self.client.table("generations").insert(generation_data)
            )
            
            logger.info(f"Created generation record: {generation_id}")
            return generation_id
            
        except Exception as e:
            if (validation_source_id or endpoint in {"generateInstructions", "uploadLdraw"}) and getattr(e, "code", "") == "23505":
                raise  # Concurrent admission is resolved by the validation caller.
            track_request_limit(e, user_id=user_id, user_type=user_type, endpoint=endpoint)
            retry_error = retry_guard_error(e)
            if retry_error is not None:
                raise retry_error from None
            if 'BB_AI_CAPACITY' in str(e):
                raise HTTPException(status_code=503, detail='New AI builds are temporarily at capacity. Your credits have not been charged. Please try again later; saved models and cancellation remain available.') from None
            if 'BB_BILLING_VERSION' in str(e):
                raise HTTPException(status_code=503, detail='Building is being updated. Please try again shortly.') from None
            if 'BB_SIGN_IN_REQUIRED' in str(e):
                raise HTTPException(status_code=403, detail='Sign in for 75 free monthly credits. All parts builds and AI mesh conversions use 20 credits; Basic builds use 2 credits.') from None
            if 'BB_SUBSCRIPTION_REQUIRED' in str(e):
                raise subscription_required() from None
            if 'BB_CREDITS_EXHAUSTED' in str(e):
                raise HTTPException(status_code=402, detail='You have used your available credits. Choose a monthly plan to keep building, or wait for your credits to reset.') from None
            if 'BB_GUEST_CREDITS_EXHAUSTED' in str(e):
                raise HTTPException(status_code=403, detail='Not enough lifetime guest credits for this build. Your free allowance is 75 credits: 3 All parts builds or 37 Basic builds, or a mix. Sign in for 75 free monthly credits.') from None
            if 'BB_GENERATION_GUEST_IP_REQUIRED' in str(e):
                raise HTTPException(status_code=503, detail='Guest access is temporarily unavailable. Please sign in to keep building.') from None
            if 'BB_GENERATION_GUEST_LIMIT' in str(e):
                raise HTTPException(status_code=403, detail=('You have used your free Basic guest trial. Sign in for your remaining monthly credits, usable for Basic or All parts builds.' if 'BB_GENERATION_GUEST_LIMIT:1' in str(e) else 'You have used your 3 free guest generations. Sign in to keep building.')) from None
            if 'BB_GENERATION_DAILY_LIMIT' in str(e):
                reset_at = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
                    hour=0, minute=0, second=0, microsecond=0)
                raise HTTPException(
                    status_code=429,
                    detail=f'You have reached the daily limit of {daily_limit_value(e)} generations. Please wait until {reset_at:%B %d, %Y at %H:%M} UTC to generate again.',
                    headers={'Retry-After': format_datetime(reset_at, usegmt=True)},
                ) from None
            if 'BB_GENERATION_CONCURRENCY_LIMIT' in str(e):
                raise HTTPException(status_code=429, detail='You can have up to 3 generations running at a time. Wait for one to finish or cancel one before starting another.') from None
            if not isinstance(e, ValueError):
                from . import owner_alerts
                await owner_alerts.report('Generation could not start',
                    f'Could not create generation {generation_id} ({type(e).__name__}).',
                    f'generation-start/{generation_id}')
            logger.error("Failed to create generation record")
            raise
    
    async def _upload_file_to_storage(
        self,
        file_content: Union[str, bytes],
        file_path: str,
        content_type: str = "application/octet-stream"
    ) -> str:
        """
        Upload a file to Supabase Storage and return the public URL
        
        Args:
            file_content: File content as string or bytes
            file_path: Path within the bucket (e.g., "generations/uuid/file.png")
            content_type: MIME type of the file
            
        Returns:
            Public URL to the uploaded file
        """
        try:
            # Convert string content to bytes if needed
            if isinstance(file_content, str):
                file_content = file_content.encode('utf-8')
            
            # Upload to Supabase Storage with upsert to allow overwriting existing files
            result = await upload_artifact(self.client.storage.from_(self.bucket_name),
                path=file_path, file=file_content, content_type=content_type)
            
            # Check if upload failed
            if hasattr(result, 'error') and result.error:
                logger.error(f"Supabase storage upload failed: {result.error}")
                raise Exception(f"Storage upload failed: {result.error}")
            
            # Also check for error in response path (newer supabase-py versions)
            if hasattr(result, 'path') and result.path is None:
                error_msg = getattr(result, 'message', 'Unknown upload error')
                logger.error(f"Supabase storage upload failed: {error_msg}")
                raise Exception(f"Storage upload failed: {error_msg}")
            
            # Get public URL
            public_url = self.client.storage.from_(self.bucket_name).get_public_url(file_path)
            logger.info(f"Uploaded file to storage: {public_url}")
            return public_url
            
        except Exception as e:
            logger.error(f"Failed to upload file to storage")
            raise
    
    async def _download_and_upload_from_url(
        self,
        source_url: str,
        file_path: str,
        content_type: str = "application/octet-stream"
    ) -> str:
        """
        Download a file from external URL and upload to Supabase Storage
        
        Args:
            source_url: External URL to download from
            file_path: Path within the bucket
            content_type: MIME type of the file
            
        Returns:
            Public URL to the uploaded file in Supabase Storage
        """
        try:
            # Handle data: URIs by decoding the base64 payload inline
            if source_url.startswith("data:"):
                import base64 as _b64
                logger.info("Source is a data: URI — decoding inline for Supabase upload")
                _header, b64_data = source_url.split(",", 1)
                file_content = _b64.b64decode(b64_data)
            else:
                # Download file from external URL
                response = requests.get(source_url, timeout=30)
                response.raise_for_status()
                file_content = response.content
            
            # Upload to Supabase Storage
            return await self._upload_file_to_storage(
                file_content=file_content,
                file_path=file_path,
                content_type=content_type
            )
            
        except Exception as e:
            logger.error(f"Failed to download and upload file from {source_url[:80]}")
            raise

    async def download_file_from_storage(self, storage_url: str) -> bytes:
        """
        Download a file from a storage URL.

        When using the local embedded storage fallback, the URL points back at
        this same server (``/local-storage/...``). Fetching it over HTTP would
        deadlock the event loop (the server can't serve its own request while
        blocked on it), so we read those files directly from disk instead.

        Args:
            storage_url: Full storage URL

        Returns:
            File content as bytes
        """
        try:
            # Local storage: read straight from disk to avoid a self-HTTP call.
            if "/local-storage/" in storage_url:
                rel = storage_url.split("/local-storage/", 1)[1]
                bucket, _, path = rel.partition("/")
                return self.client.storage.from_(bucket).download(path)

            response = requests.get(storage_url, timeout=30)
            response.raise_for_status()
            return response.content
        except Exception as e:
            logger.error(f"Failed to download file from storage URL {storage_url}")
            raise

    async def _upload_base64_image(
        self,
        base64_data: str,
        generation_id: str,
        filename: str = "input-image.png"
    ) -> Optional[str]:
        """
        Upload a base64 encoded image to Supabase Storage as PNG
        
        Args:
            base64_data: Base64 encoded image data
            generation_id: The generation ID for file organization
            filename: Name of the file (default: "input-image.png")
            
        Returns:
            Public URL to the uploaded file, or None if upload failed
        """
        temp_png_path = None
        try:
            # Create temporary PNG file from base64
            temp_png_path = f"/tmp/{generation_id}_{filename}"
            convert_base64_to_png(base64_data, temp_png_path)
            
            # Read the PNG file and upload to Supabase Storage
            with open(temp_png_path, 'rb') as f:
                png_data = f.read()
            
            file_path = f"generations/{generation_id}/{filename}"
            result = self.client.storage.from_("generations").upload(
                path=file_path,
                file=png_data,
                file_options={"content-type": "image/png"}
            )
            
            if hasattr(result, 'error') and result.error:
                logger.error(f"Failed to upload PNG image: {result.error}")
                return None
            else:
                # Get public URL
                public_url_response = self.client.storage.from_("generations").get_public_url(file_path)
                logger.info(f"Successfully uploaded base64 image as PNG to: {public_url_response}")
                return public_url_response
                
        except Exception as e:
            logger.error(f"Failed to process base64 image")
            return None
        finally:
            # Clean up temporary PNG file
            if temp_png_path and os.path.exists(temp_png_path):
                try:
                    os.unlink(temp_png_path)
                except Exception as e:
                    logger.warning(f"Failed to clean up temp PNG file")

    async def store_images(
        self,
        generation_id: str,
        original_image_url: Optional[str] = None,
        processed_image_url: Optional[str] = None,
        input_image_name: Optional[str] = None
    ) -> None:
        """
        Download images from external URLs and store in Supabase Storage
        
        Args:
            generation_id: The generation ID to update
            original_image_url: External URL of the original generated image
            processed_image_url: External URL of the processed image
            input_image_name: Name of input image if provided by user
        """
        # First, save external URLs to database immediately (before attempting storage uploads)
        external_data = {}
        # Don't update external_image_url here - it's already set during the pipeline
        # if original_image_url:
        #     external_data["external_image_url"] = original_image_url
        if input_image_name:
            external_data["input_image_name"] = input_image_name
        
        if external_data:
            try:
                (
                    await execute_query(
                        self.client.table("generations")
                        .update(external_data)
                        .eq("id", generation_id)
                    )
                )
                logger.info(f"Saved external image URL for generation {generation_id}")
            except Exception as e:
                logger.error(f"Failed to save external image URL for generation {generation_id}")
        
        # Now attempt to download and upload images to Supabase Storage
        try:
            update_data = {}
            
            # Download and upload original image to Supabase Storage (timestamp for unique URL to bust CDN cache)
            timestamp = int(time.time())
            if original_image_url:
                storage_url = await self._download_and_upload_from_url(
                    source_url=original_image_url,
                    file_path=f"generations/{generation_id}/original_image_{timestamp}.png",
                    content_type="image/png"
                )
                update_data["original_image_url"] = storage_url
            
            # Download and upload processed image to Supabase Storage  
            if processed_image_url:
                storage_url = await self._download_and_upload_from_url(
                    source_url=processed_image_url,
                    file_path=f"generations/{generation_id}/processed_image_{timestamp}.png",
                    content_type="image/png"
                )
                update_data["processed_image_url"] = storage_url
                
            if update_data:
                result = await execute_query(
                    self.client.table("generations")
                    .update(update_data)
                    .eq("id", generation_id)
                )
                logger.info(f"Updated generation {generation_id} with image data")
                
        except Exception as e:
            logger.error(f"Failed to store image data for generation {generation_id}")
            # Don't raise - this shouldn't break the main flow

    async def store_preview_image(self, generation_id: str, png: bytes, *, only_if_missing: bool = False) -> str:
        """Upload a PNG preview and save it as the generation's preview_image_url."""
        # Same path pattern as /updateImagePreview (timestamp busts CDN cache)
        file_path = f"generations/{generation_id}/preview_image_{time.time_ns()}.png"
        preview_image_url = await self._upload_file_to_storage(png, file_path, "image/png")
        query = self.client.table("generations").update({"preview_image_url": preview_image_url}).eq("id", generation_id)
        if only_if_missing:
            query = query.is_("preview_image_url", "null").is_("deleted_at", "null").neq("status", "cancelled")
        await execute_query(query)
        return preview_image_url

    async def ensure_generation_preview(self, row: dict) -> None:
        if row.get("preview_image_url") or row.get("deleted_at") or row.get("status") == "cancelled":
            return
        model_url = row.get("ldr_url") or row.get("mpd_url")
        if not model_url:
            return
        generation_id = row["id"]
        artifact_id = row.get("restored_from_id") or generation_id
        path = unquote(urlparse(model_url).path)
        markers = ("/storage/v1/object/public/generations/", "/local-storage/generations/")
        relative = next((path.split(marker, 1)[1] for marker in markers if marker in path), "")
        if not relative.startswith(f"generations/{artifact_id}/") or ".." in relative.split("/"):
            return
        try:
            model = await asyncio.to_thread(self.client.storage.from_(self.bucket_name).download, relative)
            png = await asyncio.to_thread(render_generation_preview, model)
            await self.store_preview_image(generation_id, png, only_if_missing=True)
        except Exception:
            logger.warning("Unable to save model preview for %s", generation_id, exc_info=True)

    async def store_reference_images(
        self,
        generation_id: str,
        reference_images: Dict[str, str],
    ) -> Dict[str, str]:
        """Copy directional references into generation storage and persist their URLs."""
        timestamp = int(time.time())
        stored_images: Dict[str, str] = {}
        for view_name, source_url in reference_images.items():
            stored_images[view_name] = await self._download_and_upload_from_url(
                source_url=source_url,
                file_path=(
                    f"generations/{generation_id}/reference_"
                    f"{view_name}_{timestamp}.png"
                ),
                content_type="image/png",
            )

        generation = await self.get_generation(generation_id)
        if not generation:
            raise ValueError(f"Generation {generation_id} was not found")
        merged_images = {
            **(generation.get("reference_images") or {}),
            **stored_images,
        }
        result = await execute_query(
            self.client.table("generations")
            .update({"reference_images": merged_images})
            .eq("id", generation_id)
        )
        if not result.data:
            raise ValueError(f"Generation {generation_id} was not found")
        logger.info("Stored %d reference views for generation %s", len(stored_images), generation_id)
        return stored_images
    
    async def store_model_file(
        self,
        generation_id: str,
        file_content: Union[str, bytes],
        file_type: str,  # "glb", "ldr", "mpd"
        external_url: Optional[str] = None,
        raise_on_error: bool = False,
        use_external_url: bool = False
    ) -> Optional[str]:
        """
        Store model file in Supabase Storage and save URL to database
        
        Args:
            generation_id: The generation ID to update
            file_content: File content (string for text files, bytes for binary)
            file_type: Type of file ("glb", "ldr", "mpd")
            external_url: Optional external URL (e.g., from fal.ai)
            raise_on_error: If True, raise exceptions instead of swallowing them
            use_external_url: If True, save the external_url as the main URL instead of uploading to Supabase storage
            
        Returns:
            The storage URL if successful, None if failed (when raise_on_error=False)
        """
        try:
            update_data = {}
            
            # Store external URL for reference (e.g., fal.ai GLB URL)
            if external_url:
                update_data[f"external_{file_type}_url"] = external_url
            
            # If use_external_url is True, skip Supabase upload and use external URL directly
            if use_external_url and external_url:
                update_data[f"{file_type}_url"] = external_url
                result = await execute_query(
                    self.client.table("generations")
                    .update(update_data)
                    .eq("id", generation_id)
                )
                logger.info(f"Updated generation {generation_id} with external {file_type} URL (skipped Supabase upload)")
                return external_url
            
            # Determine file extension and content type
            file_extensions = {
                "glb": ".glb",
                "ldr": ".ldr", 
                "mpd": ".mpd",
                "ply": ".ply",
                "ply_ldr_colors": ".ply",
                "vox": ".vox",
                "xyzrgb": ".xyzrgb",
                "unconverted_xyzrgb": ".xyzrgb",
                "problematic_xyzrgb": ".xyzrgb",
                "design_voxels": ".xyzrgb",
                "sam3d_voxel_data": ".json"
            }
            
            content_types = {
                "glb": "model/gltf-binary",
                "ldr": "text/plain",
                "mpd": "text/plain",
                "ply": "model/ply",
                "ply_ldr_colors": "model/ply",
                "vox": "application/octet-stream",
                "xyzrgb": "text/plain",
                "unconverted_xyzrgb": "text/plain",
                "problematic_xyzrgb": "text/plain",
                "design_voxels": "text/plain",
                "sam3d_voxel_data": "application/json"
            }
            
            file_extension = file_extensions.get(file_type, f".{file_type}")
            content_type = content_types.get(file_type, "application/octet-stream")
            
            # Upload file to Supabase Storage (timestamp for unique URL to bust CDN cache)
            timestamp = int(time.time())
            file_path = f"generations/{generation_id}/{file_type}_model_{timestamp}{file_extension}"
            storage_url = await self._upload_file_to_storage(
                file_content=file_content,
                file_path=file_path,
                content_type=content_type
            )
            
            # Store the Supabase Storage URL in database
            update_data[f"{file_type}_url"] = storage_url
                
            result = await execute_query(
                self.client.table("generations")
                .update(update_data)
                .eq("id", generation_id)
            )
            logger.info(f"Updated generation {generation_id} with {file_type} file URL")
            return storage_url
            
        except Exception as e:
            logger.error(f"Failed to store {file_type} file for generation {generation_id}")
            if raise_on_error:
                raise
            # Don't raise - this shouldn't break the main flow
            return None

    async def store_order_parts_snapshot(self, generation_id: str, checksum: str, content: str) -> str:
        return await self._upload_file_to_storage(
            file_content=content,
            file_path=f"generations/{generation_id}/order_parts_{checksum}.csv",
            content_type="text/csv",
        )

    async def store_parts_list_csv(
        self,
        generation_id: str,
        ldr_content: str,
        raise_on_error: bool = False,
        *, supplier_parts: bool = False, verify_inventory: bool = False
    ) -> Optional[str]:
        """
        Generate and store a parts list CSV from LDR content in Supabase Storage
        
        Args:
            generation_id: The generation ID to update
            ldr_content: The LDR file content as string
            raise_on_error: If True, raise exceptions instead of swallowing them
            
        Returns:
            The storage URL if successful, None if failed (when raise_on_error=False)
        """
        try:
            csv_content = None
            if supplier_parts:
                # Supplier IDs enrich an export. A supplied inventory can include parts
                # without a supplier SKU and must still save its complete LDraw BOM.
                try:
                    inventory = flat_model_inventory(ldr_content)
                    catalog = get_supplier_catalog()
                    if inventory.keys() <= catalog.parts.keys():
                        csv_content = brickwith_csv((part, color, catalog.parts[part, color].sku, count)
                                                    for (part, color), count in inventory.items())
                        brick_count = sum(inventory.values())
                except (OSError, ValueError):
                    logger.warning("Supplier SKU export unavailable; saving the LDraw BOM", exc_info=True)
            if csv_content is None:
                csv_content = generate_parts_list_csv(ldr_content)
                brick_count = sum(parse_ldr_file(ldr_content).values())

            if verify_inventory:
                # Check the exact upload bytes, including the fallback for an inventory
                # with no supplier SKU. An aggregate brick count alone misses swaps.
                exported = parts_csv_inventory(csv_content)
                if exported != flat_model_inventory(ldr_content) or sum(exported.values()) != brick_count:
                    raise ValueError("Exported parts CSV differs from the verified model")

            # Upload to Supabase Storage (timestamp for unique URL to bust CDN cache)
            timestamp = int(time.time())
            file_path = f"generations/{generation_id}/parts_list_{timestamp}.csv"
            storage_url = await self._upload_file_to_storage(
                file_content=csv_content,
                file_path=file_path,
                content_type="text/csv"
            )
            
            # Keep the aggregate-friendly count beside the generated artifact so
            # public stats never need to download and parse every parts-list CSV.
            update_data = {
                "parts_list_csv_url": storage_url,
                "brick_count": brick_count,
            }
            result = await execute_query(
                self.client.table("generations")
                .update(update_data)
                .eq("id", generation_id)
            )
            logger.info(
                "Updated generation %s with parts_list_csv_url and brick_count=%s",
                generation_id,
                brick_count,
            )
            return storage_url
            
        except Exception as e:
            logger.error(f"Failed to store parts list CSV for generation {generation_id}: {e}")
            if raise_on_error:
                raise
            # Don't raise - this shouldn't break the main flow
            return None

    async def get_generation_stats(self) -> Dict[str, int]:
        """Return public, aggregate-only generation statistics."""
        try:
            rpc = getattr(self.client, "rpc", None)
            if callable(rpc):
                result = await execute_query(rpc("get_generation_stats"))
                if not result.data:
                    raise RuntimeError("Generation stats returned no aggregate")
                row = result.data[0] if isinstance(result.data, list) else result.data
                return {
                    "generation_count": int(row.get("generation_count") or 0),
                    "brick_count": int(row.get("brick_count") or 0),
                }

            # The local adapter has no RPC interface or PostgREST row cap. A
            # remote RPC failure must reach the cache instead of downloading a
            # capped, incomplete set of rows while the database is struggling.
            result = await execute_query(
                self.client.table("generations").select("brick_count", count="exact")
            )
            return {
                "generation_count": int(result.count or 0),
                "brick_count": sum(
                    int(row.get("brick_count") or 0) for row in (result.data or [])
                ),
            }
        except Exception as exc:
            logger.error("Failed to retrieve generation stats: %s", exc)
            raise
    
    async def heartbeat(self, generation_id: str) -> None:
        """Refresh a live Pip job without changing its state or reviving a finished job."""
        await execute_query(
            self.client.table("generations")
            .update({"updated_at": datetime.now(timezone.utc).isoformat()})
            .eq("id", generation_id)
            .eq("status", "processing")
        )

    async def record_failure(self, generation_id: str, message: str, reason: str, *, validation: bool = False) -> None:
        """Save the public message and enqueue the owner's diagnosis atomically."""
        if isinstance(self.client, LocalSupabaseClient):
            # The offline adapter has no owner outbox or SQL functions.
            await self.update_status(generation_id, "failed", message)
            return
        try:
            await execute_query(self.client.rpc("record_generation_failure", {
                "p_id": generation_id, "p_error_message": message, "p_reason": reason,
            }))
        except Exception as exc:
            from . import owner_alerts
            await owner_alerts.report("Pip validation failed" if validation else "Generation failed",
                f"Reason: {' '.join(reason.split())}\n\nFailed to save status for {generation_id} ({type(exc).__name__}).",
                f"generation-status/{generation_id}")
            logger.exception("Failed to save generation failure for %s", generation_id)

    async def update_status(
        self,
        generation_id: str,
        status: str,
        error_message: Optional[str] = None,
        external_image_url: Optional[str] = None,
        prompt_enhancement: Optional[str] = None,
        *, model_title: str | None = None
    ) -> None:
        """
        Update the status of a generation
        
        Args:
            generation_id: The generation ID to update
            status: New status ("started", "queued", "processing", "completed", "failed")
            error_message: Optional error message if status is "failed"
            external_image_url: Optional URL of the generated/edited image from nano-banana
            prompt_enhancement: Optional prompt enhancement text that was used
        """
        try:
            if status == "completed":
                row = await self.get_generation(generation_id)
                if row:
                    await self.ensure_generation_preview(row)
                    await self.ensure_generation_name(generation_id, row=row, model_title=model_title)
            update_data = {
                "status": status,
                "updated_at": datetime.utcnow().isoformat()
            }
            if error_message:
                update_data["error_message"] = error_message
            if external_image_url:
                update_data["external_image_url"] = external_image_url
            if prompt_enhancement:
                update_data["prompt_enhancement"] = prompt_enhancement
                
            result = await execute_query(
                self.client.table("generations")
                .update(update_data)
                .eq("id", generation_id)
                .neq("status", "cancelled")
            )
            # A cancelled job stays cancelled even if an executor finishes later.
            
        except Exception as e:
            if status == "failed":
                from . import owner_alerts
                await owner_alerts.report('Generation failed',
                    f'Reason: {" ".join((error_message or "The worker did not record a cause.").split())}\n\n'
                    f'Failed to save status for {generation_id} ({type(e).__name__}).',
                    f'generation-status/{generation_id}')
            logger.error(f"Failed to update status for generation {generation_id}: {e}")
            # Don't raise - this shouldn't break the main flow

    async def ensure_generation_name(self, generation_id: str, *, row: Optional[dict] = None,
                                     model_title: str | None = None) -> None:
        """Save an automatic title before publishing completion; never replace an owner name."""
        try:
            if row is None:
                row = await self.get_generation(generation_id)
            if not row or (row.get("name") and row.get("example_edit_prompt")) or row.get("status") == "cancelled":
                return
            if model_title:
                title = row.get("name") or model_title
                details = {"name": title, "example_edit_prompt": fallback_edit_prompt(title)}
            else:
                details = await generate_title_details(row, self.client.storage)
            if not row.get('name'):
                (
                    (
                        await execute_query(
                            self.client.table("generations")
                            .update(details)
                            .eq("id", generation_id)
                            .is_("name", "null")
                            .neq("status", "cancelled")
                        )
                    )
                )
            else:
                (
                    (
                        await execute_query(
                            self.client.table("generations")
                            .update(
                                {"example_edit_prompt": details["example_edit_prompt"]}
                            )
                            .eq("id", generation_id)
                            .eq("name", row["name"])
                            .is_("example_edit_prompt", "null")
                            .neq("status", "cancelled")
                        )
                    )
                )
        except Exception:
            # Naming must never prevent a completed build from being delivered.
            logger.warning("Unable to save model title for %s", generation_id)

    async def save_generation_usage(self, generation_id: str, values: dict) -> None:
        # Usage also belongs to failed/cancelled jobs; never change their status.
        (
            await execute_query(
                self.client.table("generations").update(values).eq("id", generation_id)
            )
        )

    async def save_example_selection(self, generation_id: str, selection: dict) -> None:
        await execute_query(
            self.client.table("generations").update({"example_selection": selection}).eq("id", generation_id)
        )
    
    async def cancel_generation(self, generation_id: str) -> bool:
        from .generation_tasks import ACTIVE_STATUSES

        result = await execute_query(
            self.client.table("generations")
            .update(
                {
            "status": "cancelled",
            "updated_at": datetime.utcnow().isoformat(),
            "error_message": None,
                }
            )
            .eq("id", generation_id)
            .in_("status", list(ACTIVE_STATUSES))
        )
        return bool(result.data)

    async def update_detail_level(self, generation_id: str, detail_level: float) -> None:
        """Record the model's actual size so the resize slider starts at it."""
        try:
            (
                await execute_query(
                    self.client.table("generations")
                    .update(
                        {
                "detail_level": detail_level,
                "updated_at": datetime.utcnow().isoformat(),
                        }
                    )
                    .eq("id", generation_id)
                )
            )
        except Exception as e:
            logger.error(f"Failed to update detail level for generation {generation_id}: {e}")

    async def update_payment_status(
        self,
        generation_id: Optional[str],
        amount_paid: int,
        stripe_session_id: Optional[str] = None,
        stripe_payment_intent: Optional[str] = None,
        brickowl_cart_id: Optional[str] = None,
        brickowl_cart_url: Optional[str] = None,
        brickowl_wishlist_name: Optional[str] = None,
        parts_list_csv_url: Optional[str] = None,
        shipping_info: Optional[dict] = None,
        instructions_key_hash: Optional[str] = None,
        queue_postcard: bool = False,
    ) -> Optional[int]:
        """
        Update the payment status of a generation by creating an order record and updating generation
        
        Args:
            generation_id: The generation ID to update
            amount_paid: Amount paid in cents
            stripe_session_id: Optional Stripe session ID for reference
            stripe_payment_intent: Optional Stripe payment intent ID
            brickowl_cart_id: Optional BrickOwl cart ID
            brickowl_cart_url: Optional BrickOwl cart URL
            brickowl_wishlist_name: Optional BrickOwl wishlist name
            parts_list_csv_url: Optional URL to the parts list CSV
            shipping_info: Optional dict with shipping details (name, email, address, etc.)
            
        Returns:
            Order ID if successful, None otherwise
        """
        try:
            # Create order record with just generation_id (foreign key)
            order_data = {
                "generation_id": generation_id,
                "amount_paid": f"{amount_paid/100:.2f}",
                "stripe_session_id": stripe_session_id,
            }
            if queue_postcard:
                order_data["postcard_status"] = "pending"
            if instructions_key_hash:
                order_data["instructions_key_hash"] = instructions_key_hash
            
            # Add payment intent if provided
            if stripe_payment_intent:
                order_data["stripe_payment_intent"] = stripe_payment_intent
            
            # Add BrickOwl fields if provided
            if brickowl_cart_id:
                order_data["brickowl_cart_id"] = brickowl_cart_id
            if brickowl_cart_url:
                order_data["brickowl_cart_url"] = brickowl_cart_url
            if brickowl_wishlist_name:
                order_data["brickowl_wishlist_name"] = brickowl_wishlist_name
            if parts_list_csv_url:
                order_data["parts_list_csv_url"] = parts_list_csv_url
            
            # Add shipping information if provided
            if shipping_info:
                order_data["shipping_info"] = shipping_info
            
            # Insert into orders table
            order_result = await execute_query(
                self.client.table("orders").insert(order_data)
            )
            
            if not order_result.data:
                # The database suppresses duplicate Stripe checkout/payment
                # inserts atomically. No new order means no new emails.
                logger.info("No new order inserted for checkout %s", stripe_session_id)
                return None
            
            # Get the order ID from the inserted record
            order_id = order_result.data[0].get("id") if order_result.data else None
            
            if (shipping_info or {}).get("product") == "custom_minifig":
                return order_id

            # Update generation table to mark as ordered
            generation_update = {
                "ordered": True,
                "updated_at": datetime.utcnow().isoformat()
            }
            
            generation_result = await execute_query(
                self.client.table("generations")
                .update(generation_update)
                .eq("id", generation_id)
            )
            
            if generation_result.data:
                logger.info(f"Created order {order_id} and updated generation {generation_id}: ${amount_paid/100:.2f} paid")
                return order_id
            else:
                logger.warning(f"No generation found with ID {generation_id} for order update")
                return None
            
        except Exception as e:
            logger.error(f"Failed to create order for generation {generation_id}: {e}")
            raise
    
    async def get_generation(self, generation_id: str, *, include_deleted: bool = False) -> Optional[Dict[str, Any]]:
        """
        Retrieve a generation record by ID
        
        Args:
            generation_id: The generation ID to retrieve
            
        Returns:
            Generation data dictionary or None if not found
        """
        try:
            result = await execute_query(
                self.client.table("generations").select("*").eq("id", generation_id)
            )
            if result.data and (include_deleted or not result.data[0].get("deleted_at")):
                return result.data[0]
            return None
            
        except Exception as e:
            logger.error(f"Failed to retrieve generation {generation_id}")
            return None
    
    async def get_user_generations(
        self,
        user_id: str,
        user_type: str,
        limit: int = 10,
        status_filter: Optional[List[str]] = None,
        offset: int = 0,
        include_details: bool = True,
    ) -> list[Dict[str, Any]]:
        """
        Retrieve the latest version per model, or every job for an activity filter
        
        Args:
            user_id: User ID to filter by
            user_type: "authenticated" or "anonymous"
            limit: Maximum number of records to return
            status_filter: Optional list of statuses to filter by (e.g., ["processing", "queued", "started"])
            offset: Number of records to skip (for pagination)
            
        Returns:
            List of generation data dictionaries
        """
        try:
            columns = GENERATION_LIST_COLUMNS if include_details else GENERATION_ACTIVITY_COLUMNS
            # Active jobs are read from the table. The latest_generations view predates Premium.
            if status_filter:
                columns += ",pip_premium"
            query = (
                self.client.table("generations" if status_filter else "latest_generations")
                .select(columns)
                .eq("user_id", user_id)
                .eq("user_type", user_type)
            )
            
            # Apply status filter if provided
            if status_filter:
                query = query.in_("status", status_filter).is_("deleted_at", "null")
            
            result = await execute_query(
                query.order("created_at", desc=True)
                .order("id", desc=True)
                     .range(offset, offset + limit - 1)
            )
            
            return result.data or []
            
        except Exception as e:
            logger.error(f"Failed to retrieve generations for user {user_id}")
            return []

    async def count_user_generations(
        self,
        user_id: str,
        user_type: str,
        status_filter: Optional[List[str]] = None,
    ) -> int:
        """
        Count models for a user, or individual jobs for an activity filter.

        Args:
            user_id: User ID to filter by
            user_type: "authenticated" or "anonymous"
            status_filter: Optional list of statuses to filter by

        Returns:
            Total number of generations matching the filters (0 on error)
        """
        try:
            query = (self.client.table("generations" if status_filter else "latest_generations")
                     .select("id", count="exact")
                     .eq("user_id", user_id)
                     .eq("user_type", user_type))

            if status_filter:
                query = query.in_("status", status_filter).is_("deleted_at", "null")

            result = await execute_query(query)
            return result.count or 0

        except Exception as e:
            logger.error(f"Failed to count generations for user {user_id}: {e}")
            return 0

    async def get_community_generations(
        self,
        limit: int = 10,
        status_filter: Optional[List[str]] = None,
        offset: int = 0,
        sort: str = "recent",
    ) -> list[Dict[str, Any]]:
        """
        Retrieve generations flagged as community (is_community = true)

        Args:
            limit: Maximum number of records to return
            status_filter: Optional list of statuses to filter by
            offset: Number of records to skip (for pagination)

        Returns:
            List of generation data dictionaries
        """
        try:

            def build_query(sort_order: str, legacy: bool = False):
                query = (
                    self.client.table("generations")
                    .select(
                        GENERATION_LIST_COLUMNS
                        if legacy
                        else GENERATION_LIST_COLUMNS + ",like_count"
                    )
                    .eq("is_community", True)
                )

                if status_filter:
                    query = query.in_("status", status_filter)

                if sort_order == "top":
                    query = query.order("like_count", desc=True).order("created_at", desc=True)
                else:
                    query = query.order("created_at", desc=True)

                return query

            try:
                result = await execute_query(
                    build_query(sort).range(offset, offset + limit - 1)
                )
            except Exception as error:
                if is_community_likes_schema_error(error):
                    logger.warning(
                        "Community likes schema unavailable; falling back to recent community generations"
                    )
                    result = await execute_query(
                        build_query("recent", legacy=True).range(
                            offset, offset + limit - 1
                        )
                    )
                else:
                    raise

            return result.data or []

        except Exception as e:
            logger.error(f"Failed to retrieve community generations: {e}")
            return []

    async def get_previous_completed_generation(self, generation: dict) -> Optional[dict]:
        """Find a usable earlier version after an edit is cancelled or fails."""
        rows = (
            await execute_query(
                self.client.table("generations")
                .select("*")
                .eq("generation_id", generation["generation_id"])
                .eq("user_id", generation["user_id"])
                .eq("user_type", generation["user_type"])
                .eq("status", "completed")
                .is_("deleted_at", "null")
                .lt("version", generation["version"])
                .order("version", desc=True)
                .limit(1)
            )
        ).data or []
        return rows[0] if rows else None

    async def get_generation_versions(
        self, generation_id: str, user_id: str, user_type: str,
    ) -> List[Dict[str, Any]]:
        """List an owner's model revisions, including models with no image."""
        rows = []
        offset = 0
        # PostgREST caps individual responses; preserve history beyond that cap.
        while True:
            batch = (
                await execute_query(
                    self.client.table("generations")
                    .select("*")
                     .eq("generation_id", generation_id)
                    .eq("user_id", user_id)
                    .eq("user_type", user_type)
                    .is_("deleted_at", "null")
                    .order("version", desc=True)
                    .range(offset, offset + 499)
                )
            ).data or []
            rows.extend(batch)
            if len(batch) < 500:
                return rows
            offset += len(batch)

    async def get_parts_list(self, generation_id: str) -> Optional[Dict[str, Any]]:
        """
        Get the parts list for a generation by downloading and parsing its LDR file
        
        Args:
            generation_id: The generation ID to get parts for
            
        Returns:
            Parsed parts list from parse_ldr_file, or None if failed
        """
        try:
            # Get the generation record
            generation = await self.get_generation(generation_id)
            if not generation:
                logger.error(f"Generation {generation_id} not found")
                return None
            
            # Get the LDR URL
            ldr_url = generation.get("ldr_url")
            if not ldr_url:
                logger.error(f"No LDR URL found for generation {generation_id}")
                return None
            
            # Download the LDR file content
            ldr_content = await self.download_file_from_storage(ldr_url)
            if not ldr_content:
                logger.error(f"Failed to download LDR file from {ldr_url}")
                return None
            
            # Convert bytes to string for parsing
            ldr_text = ldr_content.decode('utf-8')
            
            # Parse the LDR file using brickowl_utils
            parts_list = parse_ldr_file(ldr_text)
            
            logger.info(f"Successfully parsed parts list for generation {generation_id}")
            return parts_list
            
        except Exception as e:
            logger.error(f"Failed to get parts list for generation {generation_id}: {e}")
            return None
    
    async def get_user_orders(self, identity: dict) -> List[Dict[str, Any]]:
        # Legacy cart columns vary by installation. OrderInfo limits the public summary.
        fields = ("*,generations(generation_id,name,prompt,"
                  "preview_image_url,processed_image_url,external_image_url,original_image_url)")
        rows = [row async for row in buyer_order_rows(self.client, identity, fields)]
        return sorted(rows, key=lambda row: row.get('created_at') or '', reverse=True)

    async def get_original_model_titles(self, user_id: str, user_type: str, model_ids: List[str]) -> dict[str, str]:
        """Use the root title or original prompt for models predating saved names."""
        titles = {}
        # Limit the number of UUIDs in a PostgREST request URL.
        for offset in range(0, len(model_ids), 100):
            result = await execute_query(
                self.client.table("generations")
                .select("id,name,prompt")
                .eq("user_id", user_id)
                .eq("user_type", user_type)
                .in_("id", model_ids[offset:offset + 100])
            )
            titles.update({
                row["id"]: (row.get("name") or "").strip() or fallback_title(row.get("prompt"))
                for row in result.data or []
            })
        return titles

    async def store(
        self,
        user_id: str,
        user_type: str,
        prompt: str,
        detail_level: float,
        endpoint: str,
        original_image_url: str,
        model_url: str,
        mesh_path: str,
        ldr_content: str,
        processed_image_url: Optional[str] = None
    ) -> str:
        """
        Consolidated storage function - creates generation and stores all data
        
        Args:
            user_id: User ID (either supabase user ID or anonymous hash)
            user_type: "authenticated" or "anonymous"
            prompt: The text prompt used
            detail_level: Detail level for brick generation
            endpoint: API endpoint used
            original_image_url: URL of original image OR base64 data (auto-detected)
            processed_image_url: URL of processed image (optional, used when edit_image=True)
            model_url: URL of GLB model from fal.ai
            mesh_path: Local path to GLB file
            ldr_content: LDR file content as string
            
        Returns:
            generation_id: UUID string for this generation
        """
        try:
            # Create generation record
            generation_id = await self.create_generation(
                user_id=user_id,
                user_type=user_type,
                prompt=prompt,
                detail_level=detail_level,
                endpoint=endpoint
            )
            
            # Auto-detect if original_image_url is base64 data
            def is_base64_data(data: str) -> bool:
                """Check if string appears to be base64 encoded image data"""
                if not data:
                    return False
                # Check for data URL prefix
                if data.startswith('data:image'):
                    return True
                # Check if it looks like base64 (no http/https and contains base64 chars)
                if not data.startswith(('http://', 'https://')):
                    try:
                        # Try to decode a small portion to see if it's valid base64
                        base64.b64decode(data[:100])
                        return True
                    except:
                        pass
                return False
            
            # Handle base64 image upload if detected
            final_original_image_url = original_image_url
            if is_base64_data(original_image_url):
                final_original_image_url = await self._upload_base64_image(
                    base64_data=original_image_url,
                    generation_id=generation_id
                )
            
            # Store images
            await self.store_images(
                generation_id=generation_id,
                original_image_url=final_original_image_url,
                processed_image_url=processed_image_url
            )
            
            # Store GLB file - use fal.ai URL directly instead of uploading to Supabase
            # Keep the file read in case we want to revert to uploading to Supabase storage
            with open(mesh_path, 'rb') as f:
                glb_content = f.read()
            await self.store_model_file(
                generation_id=generation_id,
                file_content=glb_content,
                file_type="glb",
                external_url=model_url,
                use_external_url=True  # Use fal.ai URL directly instead of uploading to Supabase
            )
            
            # Store LDR file
            await self.store_model_file(
                generation_id=generation_id,
                file_content=ldr_content,
                file_type="ldr"
            )
            
            # Update status to completed
            await self.update_status(generation_id, "completed")
            
            logger.info(f"Successfully stored all generation data: {generation_id}")
            return generation_id
            
        except Exception as e:
            logger.error(f"Failed to store generation data")
            # Don't raise - this shouldn't break the main flow
            return ""


# Global instance for easy import. Supabase is optional: when it is not
# configured the storage layer is unavailable and this is left as None so the
# app can still boot in anonymous mode.
generation_storage: Optional["GenerationStorage"] = (
    GenerationStorage() if supabase_client else None
)
