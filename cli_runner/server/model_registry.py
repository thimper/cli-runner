"""Model definitions and routing: model_id -> cli_model alias."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelDef:
    id: str  # "claude-sonnet-4"
    name: str  # "Claude Sonnet 4"
    owned_by: str  # "anthropic"
    cli_model: str  # "sonnet"


MODEL_REGISTRY: dict[str, ModelDef] = {
    "claude-opus-4-6": ModelDef(
        "claude-opus-4-6", "Claude Opus 4.6", "anthropic", "opus"
    ),
    "claude-sonnet-4-6": ModelDef(
        "claude-sonnet-4-6", "Claude Sonnet 4.6", "anthropic", "sonnet"
    ),
    "claude-haiku-4-5": ModelDef(
        "claude-haiku-4-5", "Claude Haiku 4.5", "anthropic", "haiku"
    ),
}

MODEL_ALIASES: dict[str, str] = {
    "opus": "claude-opus-4-6",
    "sonnet": "claude-sonnet-4-6",
    "haiku": "claude-haiku-4-5",
}


def resolve_model(model: str) -> ModelDef | None:
    """Resolve a model string to a ModelDef.

    Accepts canonical ids ("claude-sonnet-4"), aliases ("sonnet"),
    or provider-prefixed ids ("claude-code-cli/claude-sonnet-4").
    """
    # Direct lookup
    if model in MODEL_REGISTRY:
        return MODEL_REGISTRY[model]

    # Alias lookup
    if model in MODEL_ALIASES:
        return MODEL_REGISTRY[MODEL_ALIASES[model]]

    # Strip provider prefix
    stripped = model.removeprefix("claude-code-cli/")
    if stripped in MODEL_REGISTRY:
        return MODEL_REGISTRY[stripped]
    if stripped in MODEL_ALIASES:
        return MODEL_REGISTRY[MODEL_ALIASES[stripped]]

    return None
