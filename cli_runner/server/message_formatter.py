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
        if msg.role == "system":
            parts.append(f"<system>\n{msg.content}\n</system>\n")
        elif msg.role == "assistant":
            parts.append(
                f"<previous_response>\n{msg.content}\n</previous_response>\n"
            )
        else:
            # user (and any unknown role)
            parts.append(msg.content)

    return "\n".join(parts).strip()
