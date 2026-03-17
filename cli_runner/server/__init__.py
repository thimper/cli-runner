"""cli_runner.server — OpenAI-compatible HTTP API for cli-runner."""

from .app import create_app

__all__ = ["create_app"]
