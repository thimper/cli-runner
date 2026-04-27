"""Convert OpenAI messages[] to a single prompt string for CLI."""

from __future__ import annotations

import base64
import logging
import mimetypes
import os
import re
import urllib.parse
import urllib.request
import uuid

from .models import ChatMessage

_log = logging.getLogger(__name__)

_MIME_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "image/heic": ".heic",
    "image/heif": ".heif",
}

_DATA_URL_RE = re.compile(r"^data:(?P<mime>[^;,]+)?(?:;charset=[^;,]+)?(?P<b64>;base64)?,(?P<data>.*)$", re.DOTALL)


def _ext_for_mime(mime: str | None) -> str:
    if not mime:
        return ".png"
    mime = mime.lower().strip()
    if mime in _MIME_EXT:
        return _MIME_EXT[mime]
    guessed = mimetypes.guess_extension(mime)
    return guessed or ".png"


def _save_image(url: str, out_dir: str) -> str | None:
    """Resolve an image URL (data: / http(s) / file:) to a local file path."""
    try:
        if url.startswith("data:"):
            m = _DATA_URL_RE.match(url)
            if not m:
                return None
            mime = m.group("mime") or "image/png"
            raw = m.group("data")
            if m.group("b64"):
                data = base64.b64decode(raw, validate=False)
            else:
                data = urllib.parse.unquote_to_bytes(raw)
            ext = _ext_for_mime(mime)
        elif url.startswith(("http://", "https://")):
            with urllib.request.urlopen(url, timeout=15) as resp:  # noqa: S310
                data = resp.read()
                mime = resp.headers.get_content_type()
            ext = _ext_for_mime(mime) if mime else os.path.splitext(
                urllib.parse.urlparse(url).path
            )[1] or ".png"
        elif url.startswith("file://"):
            path = urllib.parse.urlparse(url).path
            if os.path.isfile(path):
                return path
            return None
        else:
            # Looks like a raw path on disk
            if os.path.isfile(url):
                return url
            return None

        os.makedirs(out_dir, exist_ok=True)
        name = f"{uuid.uuid4().hex}{ext}"
        path = os.path.join(out_dir, name)
        with open(path, "wb") as f:
            f.write(data)
        return path
    except Exception as exc:  # pragma: no cover - defensive
        _log.warning("failed to save image from url: %s", exc)
        return None


def messages_to_prompt(
    messages: list[ChatMessage],
    image_dir: str | None = None,
) -> str:
    """Format an OpenAI-style message array into a single prompt string.

    - system  -> <system>...</system>
    - user    -> content as-is, with any images saved to `image_dir` and
                 appended as `@<path>` refs so Claude CLI will Read them.
    - assistant -> <previous_response>...</previous_response>
    """
    parts: list[str] = []

    for msg in messages:
        text = msg.text_content()
        image_refs: list[str] = []
        if image_dir is not None and msg.role != "assistant":
            for url in msg.image_urls():
                path = _save_image(url, image_dir)
                if path:
                    image_refs.append(f"@{path}")

        if msg.role == "system":
            parts.append(f"<system>\n{text}\n</system>\n")
        elif msg.role == "assistant":
            parts.append(
                f"<previous_response>\n{text}\n</previous_response>\n"
            )
        else:
            body = text
            if image_refs:
                joined = " ".join(image_refs)
                body = f"{body}\n{joined}" if body else joined
            parts.append(body)

    result = "\n".join(parts).strip()
    # Remove null bytes that would cause subprocess.Popen to fail
    return result.replace("\x00", "")
