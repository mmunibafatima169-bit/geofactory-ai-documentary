"""Offline pronunciation lexicon support.

Lexicon entries are UNVERIFIED replacements.  This module does not assert that
a geography name's pronunciation is accurate.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, Mapping

LEXICON_PATH = Path(__file__).with_name("pronunciation_lexicon.json")


def load_lexicon(path: str | Path | None = None) -> dict[str, dict[str, object]]:
    source = LEXICON_PATH if path is None else Path(path)
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Pronunciation lexicon must be a JSON object")
    return data


def apply_pronunciation(
    text: str,
    lexicon: Mapping[str, Mapping[str, object]] | None = None,
) -> str:
    """Apply case-insensitive whole-word replacements from an UNVERIFIED lexicon."""
    entries = load_lexicon() if lexicon is None else lexicon
    result = text
    for name, metadata in entries.items():
        respelling = metadata.get("respelling")
        unverified = metadata.get("unverified")
        if not isinstance(respelling, str) or unverified is not True:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(name) + r"(?!\w)", re.IGNORECASE)
        result = pattern.sub(lambda match: respelling, result)
    return result
