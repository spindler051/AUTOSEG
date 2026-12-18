"""Validation helpers for local redirect targets and login ``next`` values."""
from __future__ import annotations

from urllib.parse import unquote, urlsplit


def safe_local_path(value, *, max_length: int = 2000) -> str:
    """Return a same-origin absolute path, or an empty string when unsafe.

    Rejects scheme-relative targets (``//host``), backslashes (browsers treat
    ``/\\host`` like ``//host``), raw or percent-encoded control characters
    (header injection via CR/LF), and anything longer than ``max_length``.
    """
    if not isinstance(value, str):
        value = str(value or "")
    value = value.strip()
    if not value or len(value) > max_length:
        return ""
    if not value.startswith("/") or value.startswith("//"):
        return ""
    if "\\" in value or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        return ""
    decoded = unquote(value)
    if "\\" in decoded or any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in decoded):
        return ""
    if decoded.startswith("//"):
        return ""
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc:
        return ""
    return value
