"""Dispatch a new build or edit to Pip."""
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field, field_validator, model_validator

from .llmToBricks import LlmToBricksRequest
from .pipToBricks import pip_to_bricks
from ..utils.authorization import require_generation_access
from ..utils.building_agents import INDEPENDENT_VERSIONS, PIP_AGENT, PIP_AGENTS, PIP_CONFIGS
from ..utils.generation_storage import generation_storage
from ..utils.parts_inventory import PartsInventory
from ..utils.pip_drafts import is_pip_draft
from ..utils.reference_photos import ReferencePhotoRequest


class ValidationGuidance(ReferencePhotoRequest):
    guidance: str = Field(default="", max_length=2000)


class PipModelCallRequest(LlmToBricksRequest):
    building_agent: str = PIP_AGENT
    agent_model: str | None = Field(default=None, max_length=64)
    use_examples: bool = False
    premium_version: Literal["pip-premium", "pip-one-by-one-subassemblies", "pip-premium-claude-v1", "pip-premium-chatgpt"] | None = None
    use_larger_parts: bool = Field(default=False, strict=True)
    auth_mode: Literal["api_key"] = "api_key"
    parts_inventory: PartsInventory | None = None
    saved_parts_list_id: UUID | None = None
    model: str = PIP_CONFIGS[PIP_AGENT].model

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        return PIP_CONFIGS[PIP_AGENT].using(value.strip()).model

    @model_validator(mode="after")
    def resolve_model_choice(self):
        if "model" in self.model_fields_set:
            if self.agent_model is not None and self.agent_model != self.model:
                raise ValueError("Choose one model for Pip")
            self.agent_model = self.model
        variant = PIP_CONFIGS[self.building_agent].using(self.agent_model)
        if self.premium_version and (not variant.premium or self.generation_id):
            raise ValueError("Choose a version for new Pip Premium builds only.")
        if self.use_larger_parts and (not variant.premium or self.generation_id):
            raise ValueError("Use larger parts is available for new Pip Premium builds only.")
        if self.premium_version in INDEPENDENT_VERSIONS and self.use_larger_parts:
            raise ValueError("Use larger parts is unavailable with this Pip Premium version.")
        return self

    @field_validator("building_agent")
    @classmethod
    def pip_agent_only(cls, value):
        if value not in PIP_AGENTS:
            raise ValueError("Choose Pip to build or edit a model")
        return value

    @field_validator("parts_inventory")
    @classmethod
    def compatible_inventory(cls, value):
        return value


async def pip_model_call(request, auth_info, http_request=None):
    if generation_storage is None:
        raise HTTPException(503, "Generation storage is unavailable")
    source = await generation_storage.get_generation(request.generation_id) if request.generation_id else None
    if request.generation_id and (not source or source.get("deleted_at")):
        raise HTTPException(404, "Generation not found")
    if not source and request.building_agent != PIP_AGENT:
        raise HTTPException(422, "Choose Pip to start a new build")
    if source and source.get("status") != "completed" and not is_pip_draft(source):
        require_generation_access(source, auth_info)
    return await pip_to_bricks(request, auth_info, source, http_request=http_request)
