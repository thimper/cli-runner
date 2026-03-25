"""Convert OpenAI messages[] to a single prompt string for CLI."""

from __future__ import annotations

from .models import ChatMessage


def messages_to_prompt(messages: list[ChatMessage]) -> str:
    """Format an OpenAI-style message array into a single prompt string.

    - system  -> <system>...</system>
    - user    -> content as-is
    - assistant -> <previous_response>...</previous_response>
    """
    parts: list[str] = []

    for msg in messages:
        text = msg.text_content()
        if msg.role == "system":
            parts.append(f"<system>\n{text}\n</system>\n")
        elif msg.role == "assistant":
            parts.append(
                f"<previous_response>\n{text}\n</previous_response>\n"
            )
        else:
            # user (and any unknown role)
            parts.append(text)

    result = "\n".join(parts).strip()
    # Remove null bytes that would cause subprocess.Popen to fail
    return result.replace("\x00", "")
