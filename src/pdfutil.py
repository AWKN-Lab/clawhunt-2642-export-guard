"""Minimal PDF text extraction for tests (uncompressed content streams)."""

from __future__ import annotations

import re

_LITERAL_RE = re.compile(rb"\((?:[^()\\]|\\.)*\)")


def _unescape(raw: bytes) -> str:
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i:i + 1] == b"\\" and i + 1 < len(raw):
            nxt = raw[i + 1:i + 2]
            if nxt in (b"(", b")", b"\\"):
                out += nxt
                i += 2
            else:
                out += raw[i:i + 2]
                i += 2
        else:
            out.append(raw[i])
            i += 1
    return out.decode("utf-8", errors="replace")


def parse_pdf_text(data: bytes) -> str:
    """Return the concatenated literal strings of a PDF built by build_pdf."""
    parts = []
    for match in _LITERAL_RE.finditer(data):
        parts.append(_unescape(match.group(0)[1:-1]))
    return "\n".join(parts)
