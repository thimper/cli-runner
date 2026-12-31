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
    # Empty cli_model -> no --model flag, selected CLI picks its own default.
    "default": ModelDef(
        "default", "Codex Default", "openai", ""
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
    "claude-opus": ModelDef(
        "claude-opus", "Claude Opus", "anthropic", "opus"
    ),
    "claude-sonnet": ModelDef(
        "claude-sonnet", "Claude Sonnet", "anthropic", "sonnet"
    ),
    "claude-haiku": ModelDef(
        "claude-haiku", "Claude Haiku", "anthropic", "haiku"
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
    "codex": ModelDef(
        "codex", "Codex Default", "openai", ""
    ),
}

MODEL_ALIASES: dict[str, str] = {
    "fable": "claude-fable-5",
    "opus": "claude-opus",
    "sonnet": "claude-sonnet",
    "haiku": "claude-haiku",
}


def resolve_model(model: str) -> ModelDef:
    """Resolve a model string to a ModelDef.

    Accepts canonical ids ("claude-sonnet-4"), aliases ("sonnet"),
    or provider-prefixed ids ("claude-code-cli/claude-sonnet-4").
    Unregistered "claude-*" / "gemini-*" / "codex-*" / "gpt-*" ids pass through
    to the matching CLI. Other unqualified ids still fall back to the Claude CLI
    default for backward compatibility.
    """
    # Direct lookup
    if model in MODEL_REGISTRY:
        return MODEL_REGISTRY[model]

    # Alias lookup
    if model in MODEL_ALIASES:
        return MODEL_REGISTRY[MODEL_ALIASES[model]]

    # Strip provider prefix
    if "/" in model:
        provider, stripped = model.split("/", 1)
        if stripped in MODEL_REGISTRY:
            return MODEL_REGISTRY[stripped]
        if stripped in MODEL_ALIASES:
            return MODEL_REGISTRY[MODEL_ALIASES[stripped]]
        if provider in ("codex", "codex-cli", "openai"):
            return ModelDef(stripped, stripped, "openai", stripped)

    # Passthrough fallback for unregistered ids
    candidate = model.split("/", 1)[1] if "/" in model else model
    if candidate.startswith("claude-"):
        return ModelDef(candidate, candidate, "anthropic", candidate)
    if candidate.startswith("gemini-"):
        return ModelDef(
            candidate, candidate, "google", candidate.removeprefix("gemini-")
        )
    if candidate.startswith("gpt-"):
        return ModelDef(candidate, candidate, "openai", candidate)
    if candidate.startswith("codex-"):
        return ModelDef(
            candidate, candidate, "openai", candidate.removeprefix("codex-")
        )

    # Backward compatibility: historical behavior sent unqualified unknown ids
    # through the Claude CLI default rather than raising.
    return ModelDef(model, model, "anthropic", "")
