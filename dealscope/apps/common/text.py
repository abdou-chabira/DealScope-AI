"""Small text-sanitising helpers for untrusted (scraped / LLM) strings."""

import re
import unicodedata

_WHITESPACE_RUN = re.compile(r"\s+")
# C0 and C1 control characters, except newline and tab.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def clean_text(value: object, max_len: int, *, single_line: bool = False) -> str:
    """Normalise untrusted text: NFC, no control characters, trimmed, capped at ``max_len``.

    This limits size and junk only. It deliberately does not strip ``<`` or ``>``:
    output escaping at render time is the XSS defence.
    """
    if value is None:
        return ""
    text = unicodedata.normalize("NFC", str(value))
    if single_line:
        text = _WHITESPACE_RUN.sub(" ", text)
    text = _CONTROL_CHARS.sub("", text)
    return text.strip()[:max_len].strip()
