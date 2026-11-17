"""Generate deterministic Markdown credits from registered asset records."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from geofactory.media.asset_manager import ALLOWED_LICENSES


ALLOWED_CREDITS_LICENSES = frozenset(ALLOWED_LICENSES)
REQUIRE_AUTHOR_URL = frozenset({
    "CC-BY-2.0", "CC-BY-3.0", "CC-BY-4.0",
    "CC-BY-SA-2.0", "CC-BY-SA-3.0", "CC-BY-SA-4.0",
})


class CreditsError(ValueError):
    """Raised when an asset record cannot be credited safely."""


def _is_http_url(value: object) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    return bool(re.match(r"^https?://\S+$", value.strip()))


def _dedupe_assets(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Deduplicate by stable asset id, then source URL, then title/path."""
    unique: dict[str, dict[str, Any]] = {}
    for record in records:
        data = dict(record)
        asset_id = str(data.get("id") or "").strip()
        origin = str(data.get("origin_url") or "").strip()
        title = str(data.get("title") or "").strip()
        path = str(data.get("path") or "").strip()
        key = f"id:{asset_id}" if asset_id else f"origin:{origin}" if origin else f"value:{title}|{path}"
        unique.setdefault(key, data)
    return list(unique.values())


def validate_assets(records: Iterable[Mapping[str, Any]]) -> list[str]:
    """Return all policy violations, without mutating the supplied records."""
    errors: list[str] = []
    for index, record in enumerate(records):
        data = dict(record)
        licence = str(data.get("licence") or "").strip()
        title = str(data.get("title") or f"asset #{index + 1}").strip()
        if licence not in ALLOWED_CREDITS_LICENSES:
            errors.append(f"{title}: licence not allowed: {licence or '(missing)'}")
            continue

        if licence in REQUIRE_AUTHOR_URL:
            author = str(data.get("creator") or "").strip()
            origin = str(data.get("origin_url") or "").strip()
            if not author:
                errors.append(f"{title}: missing author/creator")
            if not _is_http_url(origin):
                errors.append(f"{title}: missing or invalid source URL")
    return errors


def generate_credits(records: Iterable[Mapping[str, Any]]) -> str:
    """Return sorted credits.md content and raise on any policy violation."""
    unique = _dedupe_assets(records)
    errors = validate_assets(unique)
    if errors:
        raise CreditsError("; ".join(errors))

    lines = ["# Media credits", ""]
    if not unique:
        lines.append("No external assets are included.")
        return "\n".join(lines) + "\n"

    for record in sorted(unique, key=lambda item: str(item.get("title") or "").casefold()):
        title = str(record.get("title") or "(Untitled)").strip()
        author = str(record.get("creator") or "Unknown").strip()
        origin = str(record.get("origin_url") or "").strip()
        licence = str(record.get("licence") or "").strip()
        licence_url = str(record.get("licence_url") or "").strip()

        lines.append(f"## {title}")
        lines.append(f"- Author: {author}")
        lines.append(f"- Source: {origin or '(missing)'}")
        lines.append(f"- Licence: {licence}")
        if licence_url:
            lines.append(f"- Licence URL: {licence_url}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
