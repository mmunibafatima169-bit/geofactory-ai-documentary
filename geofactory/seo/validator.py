"""Validation rules for offline YouTube metadata."""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from .generator import (
    MAX_DESCRIPTION_BYTES,
    MAX_TAGS_CHARS,
    MAX_TITLE_CHARS,
)


def _ledger_numbers(ledger: Mapping[str, Any]) -> set[str]:
    values: set[str] = set()
    for claim in ledger.get("claims", []):
        for key in ("value", "display_value", "narration_value"):
            if claim.get(key) is not None:
                values.add(str(claim[key]).replace(",", "").strip())
        values.update(re.findall(r"\b\d+(?:[,.]\d+)*\b", str(claim.get("text", ""))))
    return values


def validate_metadata(
    metadata: Mapping[str, Any],
    ledger: Mapping[str, Any] | None = None,
) -> list[str]:
    """Return a list of validation error strings. An empty list means valid."""
    errors: list[str] = []
    ledger = ledger or {}

    titles = metadata.get("title_candidates", [])
    if not isinstance(titles, list) or not titles:
        errors.append("At least one title candidate is required")
    else:
        for title in titles:
            if not isinstance(title, str) or not title.strip():
                errors.append("Title candidates must be non-empty strings")
            elif len(title) > MAX_TITLE_CHARS:
                errors.append(f"Title exceeds {MAX_TITLE_CHARS} characters")

            if ledger:
                for number in re.findall(r"\b\d+(?:[,.]\d+)*\b", str(title)):
                    if number not in _ledger_numbers(ledger):
                        errors.append(f"Title contains number not present in ledger: {number}")

    description = str(metadata.get("description", ""))
    if len(description.encode("utf-8")) > MAX_DESCRIPTION_BYTES:
        errors.append(f"Description exceeds {MAX_DESCRIPTION_BYTES} bytes")

    tags = metadata.get("tags", [])
    if not isinstance(tags, list):
        errors.append("Tags must be a list")
    else:
        joined = ",".join(str(tag) for tag in tags)
        if len(joined) > MAX_TAGS_CHARS:
            errors.append(f"Tags exceed {MAX_TAGS_CHARS} characters")

    chapters = metadata.get("chapters", [])
    if not isinstance(chapters, list) or len(chapters) < 3:
        errors.append("At least 3 chapters are required")
    else:
        previous = -1.0
        for index, chapter in enumerate(chapters):
            start = float(chapter.get("start_s", -1))
            timestamp = str(chapter.get("timestamp", ""))
            if not re.fullmatch(r"\d{1,}:[0-5]\d", timestamp):
                errors.append(f"Invalid chapter timestamp: {timestamp}")
            if index == 0:
                if start != 0.0 or timestamp != "00:00":
                    errors.append("First chapter must start at 00:00")
            elif start - previous < 10.0:
                errors.append("Each chapter must be at least 10 seconds after the previous")
            previous = start

    if ledger:
        allowed_urls = {
            str(source.get("url", "")).strip()
            for source in ledger.get("sources", [])
            if str(source.get("url", "")).strip()
        }
        for url in re.findall(r"https://[^\s]+", description):
            url = url.rstrip(".,)")
            if url not in allowed_urls:
                errors.append(f"Description source URL is outside ledger: {url}")

    return errors
