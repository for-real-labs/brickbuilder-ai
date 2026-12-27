"""Pip model choices and compatibility identifiers for saved builds."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from functools import lru_cache

from fastapi import Request

from .local_provider_connections import is_loopback_request, local_providers_enabled

PIP_AGENT = "pip-agent"
FIRST_PIP_AGENT = "fable-lean-v2-gpt-6.2-sol"
PIP_AGENTS = (PIP_AGENT, FIRST_PIP_AGENT)
PIP_ENDPOINT = "pipModelCall"


@dataclass(frozen=True)
class PipModel:
    """Model and runtime settings for a Pip build."""

    model: str
    method: str  # "thorough", "thorough-v2", "lean" or "lean-v2"; see docs/pip-agent.md
    key_env: str
    effort: str | None = None  # reasoning effort; None uses the method's own default
    models: tuple[str, ...] = ()  # models the customer may pick instead of ``model``; empty means none
    software_rendering: bool = False

    @property
    def premium(self) -> bool:
        return self.model == PREMIUM

    @property
    def provider_model(self) -> str:
        return OPUS if self.premium else self.model

    def using(self, model: str | None) -> PipModel:
        """This option on ``model``, which must be one it offers. None keeps its default model."""
        if model is None or model == self.model:
            return self
        if model not in self.models and not (model == PREMIUM and OPUS in self.models):
            raise ValueError("This building agent does not offer that model")
        return replace(self, model=model, key_env=key_env_for(model))


def key_env_for(model: str) -> str:
    """The environment variable holding the key that pays for ``model``: OpenAI for gpt-*, else Anthropic."""
    return "OPENAI_API_KEY" if model.startswith("gpt-") else "ANTHROPIC_API_KEY"


# The Pip agent is the lean v2 method (ready-made trees and automatic repair) with a choice of model.
PIP_ADMIN_EMAIL = "jakejohnson3700@gmail.com"
OPUS = "claude-opus-5-6"
PREMIUM = "claude-opus-5-6-premium"
ADMIN_MODELS = ("gpt-6.3-astra", OPUS, PREMIUM)
# Only provider identifiers belong in the connector's model enum.
PIP_MODELS = ("gpt-6.2-sol", "gpt-6.3-astra", OPUS, "gpt-6.2-astra", "claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2")


PIP_CONFIGS = {
    PIP_AGENT: PipModel("gpt-6.2-sol", "lean-v2", "OPENAI_API_KEY", models=PIP_MODELS, software_rendering=True),
    FIRST_PIP_AGENT: PipModel("gpt-6.2-sol", "lean-v2", "OPENAI_API_KEY", software_rendering=True),
}

# Saved revisions still use these identifiers and the original artifact filenames.
LEGACY_SCRIPT_AGENTS = frozenset({
    "fable-claude-fable-5-2", "fable-gpt-6.2-sol", "fable-thorough-v2-gpt-6.2-sol",
    "fable-gpt-6.1-sol", "fable-lean-claude-fable-5-2", "fable-lean-low-claude-fable-5-2",
    "fable-lean-gpt-6.2-sol", "fable-lean-gpt-6.1-sol",
})
IN_PROCESS_AGENTS = frozenset({"astrology", *PIP_AGENTS, *LEGACY_SCRIPT_AGENTS})


@lru_cache(maxsize=4)
def allowed_emails(config):
    return {email.strip().casefold() for email in config.split(",") if email.strip()}


def can_choose_building_agent(identity: dict, request: Request | None = None) -> bool:
    if request is not None and local_providers_enabled() and is_loopback_request(request):
        return True
    email = identity.get("user_email")
    return (
        identity.get("authenticated") is True
        and identity.get("auth_method") in {"jwt", "mcp_oauth"}
        and not identity.get("is_anonymous")
        and isinstance(email, str)
        and email.casefold() in allowed_emails(os.getenv("PIP_ALLOWED_EMAILS", os.getenv("ASTROLOGY_ALLOWED_EMAILS", "")))
    )


def selectable_models(identity: dict, request: Request | None = None) -> tuple[str, ...]:
    if not can_choose_building_agent(identity, request):
        return ()
    # Production model overrides are explicit admin tests. Keep local provider development separate.
    if can_choose_building_agent(identity) and identity["user_email"].casefold() == PIP_ADMIN_EMAIL:
        return (*PIP_MODELS, PREMIUM)
    if request is not None and local_providers_enabled() and is_loopback_request(request):
        return tuple(model for model in PIP_MODELS if model not in ADMIN_MODELS)
    return ()


# A Pip Premium build may name the engine version that makes it. This one is a separate engine
# (backend/pip_premium_claude_v1) that only the administrator is offered.
CLAUDE_V1 = "pip-premium-claude-v1"


def premium_versions(identity: dict) -> tuple[str, ...]:
    """Pip Premium versions this account is offered beyond the standard ones: the signed-in administrator's."""
    admin = can_choose_building_agent(identity) and identity["user_email"].casefold() == PIP_ADMIN_EMAIL
    return (CLAUDE_V1,) if admin else ()


def open_to_everyone(agent: str | None, model: str | None = None) -> bool:
    """Whether an account off the allowlist may build with this agent and model: the Pip agent on its default."""
    return agent == PIP_AGENT and model in (None, PIP_CONFIGS[PIP_AGENT].model)


def in_process_agent(value) -> str | None:
    """Read an existing revision's in-process agent identifier."""
    return value if isinstance(value, str) and value in IN_PROCESS_AGENTS else None
