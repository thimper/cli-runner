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
    # Empty cli_model -> no --model flag, Claude CLI picks its own default
    "default": ModelDef(
        "default", "Claude Code Default", "anthropic", ""
    ),
    "claude-fable-5": ModelDef(
        "claude-fable-5", "Claude Fable 5", "anthropic", "claude-fable-5"
    ),
    "claude-opus-4-8": ModelDef(
        "claude-opus-4-8", "Claude Opus 4.8", "anthropic", "claude-opus-4-8"
    ),
    "claude-opus-4-6": ModelDef(
        "claude-opus-4-6", "Claude Opus 4.6", "anthropic", "opus"
    ),
    "claude-sonnet-4-6": ModelDef(
        "claude-sonnet-4-6", "Claude Sonnet 4.6", "anthropic", "sonnet"
    ),
    "claude-haiku-4-5": ModelDef(
        "claude-haiku-4-5", "Claude Haiku 4.5", "anthropic", "haiku"
    ),
    "gemini-3.1-pro": ModelDef(
        "gemini-3.1-pro", "Gemini 3.1 Pro", "google", "3.1-pro"
    ),
    "gemini-3-flash": ModelDef(
        "gemini-3-flash", "Gemini 3 Flash", "google", "3-flash"
    ),
    "gemini-2.5-pro": ModelDef(
        "gemini-2.5-pro", "Gemini 2.5 Pro", "google", "2.5-pro"
    ),
    "gemini-2.5-flash": ModelDef(
        "gemini-2.5-flash", "Gemini 2.5 Flash", "google", "2.5-flash"
    ),
}

MODEL_ALIASES: dict[str, str] = {
    "fable": "claude-fable-5",
    "opus": "claude-opus-4-6",
    "sonnet": "claude-sonnet-4-6",
    "haiku": "claude-haiku-4-5",
}


def resolve_model(model: str) -> ModelDef:
    """Resolve a model string to a ModelDef.

    Accepts canonical ids ("claude-sonnet-4"), aliases ("sonnet"),
    or provider-prefixed ids ("claude-code-cli/claude-sonnet-4").
    Unregistered "claude-*" / "gemini-*" ids pass through to the CLI
    unchanged; anything else runs the Claude CLI without a --model
    flag so the CLI picks its own default.
    """
    # Direct lookup
    if model in MODEL_REGISTRY:
        return MODEL_REGISTRY[model]

    # Alias lookup
    if model in MODEL_ALIASES:
        return MODEL_REGISTRY[MODEL_ALIASES[model]]

    # Strip provider prefix
    if "/" in model:
        stripped = model.split("/", 1)[1]
        if stripped in MODEL_REGISTRY:
            return MODEL_REGISTRY[stripped]
        if stripped in MODEL_ALIASES:
            return MODEL_REGISTRY[MODEL_ALIASES[stripped]]

    # Passthrough fallback for unregistered ids
    candidate = model.split("/", 1)[1] if "/" in model else model
    if candidate.startswith("claude-"):
        return ModelDef(candidate, candidate, "anthropic", candidate)
    if candidate.startswith("gemini-"):
        return ModelDef(
            candidate, candidate, "google", candidate.removeprefix("gemini-")
        )

    # Anything else: run the Claude CLI with its own default model
    return ModelDef(model, model, "anthropic", "")
