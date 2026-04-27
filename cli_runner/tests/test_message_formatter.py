"""Tests for multimodal → prompt conversion."""

from __future__ import annotations

import base64
import os

from cli_runner.server.message_formatter import messages_to_prompt
from cli_runner.server.models import ChatMessage


# 1x1 transparent PNG
_PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNgAAIAAAUAAeImBZsAAAAASUVORK5CYII="
)


def test_text_only_unchanged(tmp_path):
    msgs = [ChatMessage(role="user", content="hi there")]
    out = messages_to_prompt(msgs, image_dir=str(tmp_path))
    assert out == "hi there"


def test_image_url_data_scheme_saves_and_references(tmp_path):
    b64 = base64.b64encode(_PNG_1x1).decode()
    msgs = [
        ChatMessage(
            role="user",
            content=[
                {"type": "text", "text": "describe this"},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ],
        )
    ]
    out = messages_to_prompt(msgs, image_dir=str(tmp_path))
    saved = list(tmp_path.iterdir())
    assert len(saved) == 1
    assert saved[0].suffix == ".png"
    assert saved[0].read_bytes() == _PNG_1x1
    assert "describe this" in out
    assert f"@{saved[0]}" in out


def test_anthropic_style_image_source(tmp_path):
    b64 = base64.b64encode(_PNG_1x1).decode()
    msgs = [
        ChatMessage(
            role="user",
            content=[
                {"type": "text", "text": "look"},
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": "image/png", "data": b64},
                },
            ],
        )
    ]
    out = messages_to_prompt(msgs, image_dir=str(tmp_path))
    saved = list(tmp_path.iterdir())
    assert len(saved) == 1
    assert saved[0].read_bytes() == _PNG_1x1
    assert f"@{saved[0]}" in out


def test_image_shorthand_and_input_image(tmp_path):
    b64 = base64.b64encode(_PNG_1x1).decode()
    msgs = [
        ChatMessage(
            role="user",
            content=[
                {"type": "image_url", "image_url": f"data:image/png;base64,{b64}"},
                {"type": "input_image", "image_url": f"data:image/png;base64,{b64}"},
            ],
        )
    ]
    out = messages_to_prompt(msgs, image_dir=str(tmp_path))
    assert len(list(tmp_path.iterdir())) == 2
    assert out.count("@") == 2


def test_assistant_images_skipped(tmp_path):
    b64 = base64.b64encode(_PNG_1x1).decode()
    msgs = [
        ChatMessage(
            role="assistant",
            content=[
                {"type": "text", "text": "prior reply"},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ],
        )
    ]
    out = messages_to_prompt(msgs, image_dir=str(tmp_path))
    assert list(tmp_path.iterdir()) == []
    assert "<previous_response>" in out
    assert "prior reply" in out


def test_malformed_data_url_ignored(tmp_path):
    msgs = [
        ChatMessage(
            role="user",
            content=[
                {"type": "text", "text": "bad"},
                {"type": "image_url", "image_url": {"url": "data:garbage"}},
            ],
        )
    ]
    out = messages_to_prompt(msgs, image_dir=str(tmp_path))
    assert list(tmp_path.iterdir()) == []
    assert out == "bad"


def test_no_image_dir_drops_images(tmp_path):
    b64 = base64.b64encode(_PNG_1x1).decode()
    msgs = [
        ChatMessage(
            role="user",
            content=[
                {"type": "text", "text": "no dir"},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ],
        )
    ]
    out = messages_to_prompt(msgs, image_dir=None)
    assert out == "no dir"
