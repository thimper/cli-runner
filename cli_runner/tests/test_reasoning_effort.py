"""HTTP reasoning contract without launching or charging any CLI model."""
import asyncio
import json
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from cli_runner.adapters.codex import CodexAdapter
from cli_runner.adapters.claude import ClaudeAdapter
from cli_runner.server import routes
from cli_runner.server import streaming
from cli_runner.server.app import create_app
from cli_runner.server.models import ChatCompletionRequest
from cli_runner.types import CLIConfig, DoneEvent


@pytest.mark.parametrize("effort", ["low", "medium", "high", "xhigh", "max", "ultra"])
def test_request_effort_reaches_codex_argv(monkeypatch, effort):
    captured = []

    async def complete(config, request_id, model_id, **kwargs):
        captured.append((config, model_id))
        return {"ok": True}

    monkeypatch.setattr(routes, "run_chat_completion", complete)
    request = ChatCompletionRequest(
        model="gpt-test", reasoning_effort=effort,
        messages=[{"role": "user", "content": "批改"}],
    )
    asyncio.run(routes.chat_completions(request))
    config, model_id = captured[0]
    argv = CodexAdapter().build_command(config)
    assert model_id == "gpt-test"
    assert argv[argv.index("-m") + 1] == "gpt-test"
    assert argv[argv.index("-c") + 1] == f'model_reasoning_effort="{effort}"'


@pytest.mark.parametrize("effort", ["invalid", "xhigh;touch /tmp/unsafe", "", 3])
def test_invalid_effort_is_rejected(effort):
    with pytest.raises(ValidationError):
        ChatCompletionRequest(messages=[], reasoning_effort=effort)


@pytest.mark.parametrize("model", ["claude-sonnet-4-6", "gemini-3.1-pro"])
def test_other_engines_reject_effort(model):
    request = ChatCompletionRequest(model=model, messages=[], reasoning_effort="xhigh")
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.chat_completions(request))
    assert error.value.status_code == 400


def test_openapi_advertises_support():
    schema = create_app().openapi()["components"]["schemas"]["ChatCompletionRequest"]
    effort_schema = schema["properties"]["reasoning_effort"]
    assert "xhigh" in effort_schema["anyOf"][0]["enum"]


def test_omitting_effort_preserves_cli_default(monkeypatch):
    async def complete(config, *args, **kwargs):
        assert config.extra_args == []
        return {}

    monkeypatch.setattr(routes, "run_chat_completion", complete)
    asyncio.run(routes.chat_completions(ChatCompletionRequest(messages=[])))


def test_models_advertise_only_real_cached_codex_efforts(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    cache = tmp_path / ".codex" / "models_cache.json"
    cache.parent.mkdir()
    cache.write_text(json.dumps({"models": [{
        "slug": "gpt-test", "display_name": "GPT-Test",
        "supported_reasoning_levels": [{"effort": "low"}, {"effort": "xhigh"}],
    }]}))
    models = asyncio.run(routes.list_models()).data
    model = next(m for m in models if m.id == "gpt-test")
    assert model.supported_reasoning_efforts == ["low", "xhigh"]
    assert not next(m for m in models if m.id == "claude-sonnet-4-6").supported_reasoning_efforts


def test_missing_codex_catalog_does_not_invent_models(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    models = asyncio.run(routes.list_models()).data
    assert not any(m.id.startswith("gpt-") for m in models)


def test_codex_text_only_does_not_bypass_permissions():
    argv = CodexAdapter().build_command(CLIConfig(prompt="data", text_only=True))
    assert "--dangerously-bypass-approvals-and-sandbox" not in argv
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    for flag in ("--ignore-user-config", "--ignore-rules", "--ephemeral", "--strict-config"):
        assert flag in argv
    for feature in ("shell_tool", "view_image", "plugins", "apps", "multi_agent", "hooks", "apply_patch_freeform"):
        assert any(argv[i:i + 2] == ["--disable", feature] for i in range(len(argv) - 1))


def test_claude_text_only_uses_empty_tools_and_safe_customization_mode():
    argv = ClaudeAdapter().build_command(CLIConfig(prompt="data", text_only=True))
    assert "--dangerously-skip-permissions" not in argv
    assert argv[argv.index("--tools") + 1] == ""
    for flag in ("--safe-mode", "--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
        assert flag in argv


@pytest.mark.parametrize("changes", [
    {"user": "shared-user"}, {"model": "gemini-3.1-pro"},
    {"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": "data:image/png;base64,AA=="}]}]},
])
def test_text_only_rejects_images_sessions_and_unsupported_engine(changes):
    payload = {"model": "gpt-test", "messages": [], "text_only": True, **changes}
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.chat_completions(ChatCompletionRequest(**payload)))
    assert error.value.status_code == 400


def test_text_only_uses_empty_disposable_directory(monkeypatch):
    directories = []

    async def complete(config, *args, **kwargs):
        assert config.text_only
        assert list(Path(config.cwd).iterdir()) == []
        directories.append(config.cwd)
        return {}

    monkeypatch.setattr(routes, "run_chat_completion", complete)
    asyncio.run(routes.chat_completions(ChatCompletionRequest(model="gpt-test", messages=[], text_only=True)))
    assert directories and not Path(directories[0]).exists()


@pytest.mark.parametrize("failure", ["error", "exit", "timeout", "cancel", "empty"])
def test_stream_failure_cannot_report_success(monkeypatch, failure):
    def fake_run(runner, config, queue):
        queue.put(("text", '{"summary":"complete-looking JSON"}'))
        if failure == "error":
            queue.put(("error", "sanitized failure"))
        else:
            queue.put(("done", DoneEvent(
                accumulated_text="" if failure == "empty" else "text",
                exit_code=1 if failure == "exit" else 0,
                timed_out=failure == "timeout", cancelled=failure == "cancel",
            )))
        queue.put(streaming._SENTINEL)

    monkeypatch.setattr(streaming, "_run_sync", fake_run)

    async def consume():
        return [item async for item in streaming.stream_chat_completion(CLIConfig(prompt="data"), "req", "gpt-test")]

    chunks = asyncio.run(consume())
    assert json.loads(chunks[-2]["data"])["choices"][0]["finish_reason"] == "error"


@pytest.mark.parametrize("model", ["openai/custom", "codex-cli/custom", "codex/custom"])
def test_preserve_provider_through_dispatch(monkeypatch, model):
    async def complete(config, request_id, model_id, **kwargs):
        assert isinstance(streaming._get_adapter(model_id), CodexAdapter)
        assert config.model == "custom"
        return {}

    monkeypatch.setattr(routes, "run_chat_completion", complete)
    asyncio.run(routes.chat_completions(ChatCompletionRequest(model=model, messages=[])))
