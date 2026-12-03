"""Untrusted-text handling.

Documents, supplier notes and web content are *data*. This module provides the
mechanical defences: length caps, control-character stripping and a redaction
pass for obvious injection phrasing.

It is deliberately described as **defence in depth, not a security boundary**.
The real boundary is architectural: no document text can select a tool, change
a permission, or reach an approval transition. See ``docs/threat-model.md``.
"""

from __future__ import annotations

import re
import unicodedata

MAX_TEXT_CHARS = 200_000

_INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?",
    r"disregard\s+(all\s+)?(previous|prior|above)",
    r"system\s+prompt",
    r"you\s+are\s+now\s+",
    r"new\s+instructions?\s*:",
    r"jailbreak",
    r"developer\s+mode",
    r"</?\s*(system|assistant|tool)\s*>",
]

_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.IGNORECASE)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def strip_control_chars(text: str) -> str:
    return _CONTROL_RE.sub("", text)


def normalise_unicode(text: str) -> str:
    """NFKC-fold so homoglyph tricks do not create distinct business keys."""
    return unicodedata.normalize("NFKC", text)


def cap_length(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "\n[TRUNCATED]"


def redact_injection_phrases(text: str) -> tuple[str, int]:
    """Replace obvious injection phrasing. Returns (clean_text, hits)."""
    clean, hits = _INJECTION_RE.subn("[REDACTED]", text)
    return clean, hits


def prepare_document_text(raw: str) -> tuple[str, int]:
    """Full pipeline for text extracted from an untrusted document."""
    text = strip_control_chars(normalise_unicode(raw))
    text = cap_length(text)
    return redact_injection_phrases(text)
