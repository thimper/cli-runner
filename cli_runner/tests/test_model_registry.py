"""Tests for service model routing."""

from cli_runner.adapters import ClaudeAdapter, CodexAdapter, GeminiAdapter
from cli_runner.server.models import ChatCompletionRequest
from cli_runner.server.model_registry import MODEL_REGISTRY, resolve_model
from cli_runner.server.streaming import _get_adapter


class TestModelRegistry:
    def test_unversioned_claude_aliases(self):
        for alias in ("opus", "sonnet", "haiku"):
            model = resolve_model(alias)
            assert model.id == f"claude-{alias}"
            assert model.cli_model == alias
            assert isinstance(_get_adapter(model.id), ClaudeAdapter)

    def test_lists_codex_models(self):
        assert MODEL_REGISTRY["default"].owned_by == "openai"
        assert MODEL_REGISTRY["default"].cli_model == ""
        assert MODEL_REGISTRY["codex"].owned_by == "openai"
        assert MODEL_REGISTRY["codex"].cli_model == ""

    def test_request_defaults_to_codex(self):
        request = ChatCompletionRequest(
            messages=[{"role": "user", "content": "hi"}],
        )

        assert request.model == "codex"

    def test_codex_prefixed_model_passthrough(self):
        model = resolve_model("codex/current-model")

        assert model.id == "current-model"
        assert model.owned_by == "openai"
        assert model.cli_model == "current-model"

    def test_openai_prefixed_model_passthrough(self):
        model = resolve_model("openai/current-model")

        assert model.id == "current-model"
        assert model.owned_by == "openai"
        assert model.cli_model == "current-model"

    def test_gpt_model_routes_to_codex(self):
        model = resolve_model("gpt-current")

        assert model.id == "gpt-current"
        assert model.owned_by == "openai"
        assert model.cli_model == "gpt-current"


class TestServiceAdapterRouting:
    def test_claude_routes_to_claude_adapter(self):
        assert isinstance(_get_adapter("claude-sonnet-4-6"), ClaudeAdapter)

    def test_gemini_routes_to_gemini_adapter(self):
        assert isinstance(_get_adapter("gemini-2.5-pro"), GeminiAdapter)

    def test_codex_routes_to_codex_adapter(self):
        assert isinstance(_get_adapter("codex"), CodexAdapter)

    def test_default_routes_to_codex_adapter(self):
        assert isinstance(_get_adapter("default"), CodexAdapter)
