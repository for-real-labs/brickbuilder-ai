"""Building agents that run inside the API process for All parts generations.

Nova runs in its own service. Astrology and the Fable variants run here. The Pip agent on its
default model is every account's default All parts agent. Choosing another agent or model is
available locally and to allowlisted accounts on hosted deployments.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from functools import lru_cache

from fastapi import Request

from .local_provider_connections import is_loopback_request, local_providers_enabled

ASTROLOGY = "astrology"
PIP_AGENT = "pip-agent"
FIRST_PIP_AGENT = "fable-lean-v2-gpt-6.2-sol"
PIP_AGENTS = (PIP_AGENT, FIRST_PIP_AGENT)
PIP_ENDPOINT = "pipModelCall"


@dataclass(frozen=True)
class FableVariant:
    """One way to run the Fable agent: a model, a method and the key that pays for it."""

    model: str
    method: str  # "thorough", "thorough-v2", "lean" or "lean-v2"; see docs/fable-agent.md
    key_env: str
    effort: str | None = None  # reasoning effort; None uses the method's own default
    models: tuple[str, ...] = ()  # models the customer may pick instead of ``model``; empty means none
    software_rendering: bool = False

    def using(self, model: str | None) -> FableVariant:
        """This option on ``model``, which must be one it offers. None keeps its default model."""
        if model is None or model == self.model:
            return self
        if model not in self.models:
            raise ValueError("This building agent does not offer that model")
        return replace(self, model=model, key_env=key_env_for(model))


def key_env_for(model: str) -> str:
    """The environment variable holding the key that pays for ``model``: OpenAI for gpt-*, else Anthropic."""
    return "OPENAI_API_KEY" if model.startswith("gpt-") else "ANTHROPIC_API_KEY"


# The Pip agent is the lean v2 method (ready-made trees and automatic repair) with a choice of model.
PIP_MODELS = ("gpt-6.2-sol", "gpt-6.2-astra", "claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2")


# The id is stored as the generation's model_used_3d, so never rename one: add a new id instead.
FABLE_AGENTS = {
    "fable-claude-fable-5-2": FableVariant("claude-fable-5-2", "thorough", "ANTHROPIC_API_KEY"),
    "fable-gpt-6.2-sol": FableVariant("gpt-6.2-sol", "thorough", "OPENAI_API_KEY"),
    # The v2 options add ready-made trees and automatic repair, and leave the first versions as they
    # were. Thorough v2 also has part measurements in its prompt and batched edits, to take fewer turns.
    "fable-thorough-v2-gpt-6.2-sol": FableVariant("gpt-6.2-sol", "thorough-v2", "OPENAI_API_KEY"),
    "fable-gpt-6.1-sol": FableVariant("gpt-6.1-sol", "thorough", "OPENAI_API_KEY"),
    "fable-lean-claude-fable-5-2": FableVariant("claude-fable-5-2", "lean", "ANTHROPIC_API_KEY"),
    # The cheapest Claude option. In its test run it built a plainer model than medium effort did.
    "fable-lean-low-claude-fable-5-2": FableVariant("claude-fable-5-2", "lean", "ANTHROPIC_API_KEY", effort="low"),
    "fable-lean-gpt-6.2-sol": FableVariant("gpt-6.2-sol", "lean", "OPENAI_API_KEY"),
    PIP_AGENT: FableVariant("gpt-6.2-sol", "lean-v2", "OPENAI_API_KEY", models=PIP_MODELS, software_rendering=True),
    # Pip's first release, before it had a model choice. Kept so its builds can still be opened and
    # changed, but no longer offered for new builds (see RETIRED_AGENTS).
    FIRST_PIP_AGENT: FableVariant("gpt-6.2-sol", "lean-v2", "OPENAI_API_KEY", software_rendering=True),
    "fable-lean-gpt-6.1-sol": FableVariant("gpt-6.1-sol", "lean", "OPENAI_API_KEY"),
}
IN_PROCESS_AGENTS = (ASTROLOGY, *FABLE_AGENTS)
RETIRED_AGENTS = frozenset({FIRST_PIP_AGENT})
# What an allowlisted account may pick for a new build, in the order offered.
OFFERED_AGENTS = tuple(agent for agent in IN_PROCESS_AGENTS if agent not in RETIRED_AGENTS)


# Agents whose Generation settings offer example builds: the v2 methods, which are the ones told
# how to use the example builds found for a request.
EXAMPLE_AGENTS = tuple(agent for agent in OFFERED_AGENTS
                       if agent in FABLE_AGENTS and FABLE_AGENTS[agent].method.endswith("-v2"))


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
        and email.casefold() in allowed_emails(os.getenv("ASTROLOGY_ALLOWED_EMAILS", ""))
    )


def open_to_everyone(agent: str | None, model: str | None = None) -> bool:
    """Whether an account off the allowlist may build with this agent and model: the Pip agent on its default."""
    return agent == PIP_AGENT and model in (None, FABLE_AGENTS[PIP_AGENT].model)


def in_process_agent(value) -> str | None:
    """The agent's id when a generation was built here rather than by Nova."""
    return value if isinstance(value, str) and value in IN_PROCESS_AGENTS else None
