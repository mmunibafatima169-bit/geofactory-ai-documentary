"""Offline YouTube metadata generator.

Only values present in the supplied ledger or plan may become claims. Sources
are emitted exclusively from ledger source records.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping


MAX_TITLE_CHARS = 100
MAX_DESCRIPTION_BYTES = 5000
MAX_TAGS_CHARS = 500


def _ledger_numbers(ledger: Mapping[str, Any]) -> set[str]:
    values: set[str] = set()
    for claim in ledger.get("claims", []):
        text = str(claim.get("text", ""))
        values.update(re.findall(r"\b\d+(?:[,.]\d+)*\b", text))
        for key in ("value", "display_value", "narration_value"):
            if claim.get(key) is not None:
                values.add(str(claim[key]).replace(",", ""))
    return values


def format_chapters(chapters: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return normalized YouTube chapters with timestamps."""
    normalized: list[dict[str, Any]] = []
    for index, chapter in enumerate(chapters):
        title = str(chapter.get("title") or chapter.get("name") or "").strip()
        if not title:
            title = f"Chapter {index + 1}"
        start = max(0.0, float(chapter.get("start_s", index * 10)))
        minutes, seconds = divmod(int(round(start)), 60)
        timestamp = f"{minutes:02d}:{seconds:02d}"
        normalized.append({"title": title[:100], "start_s": start, "timestamp": timestamp})
    normalized.sort(key=lambda item: item["start_s"])
    if normalized:
        normalized[0]["timestamp"] = "00:00"
        normalized[0]["start_s"] = 0.0
    return normalized


def generate_metadata(
    plan: Mapping[str, Any],
    ledger: Mapping[str, Any],
) -> dict[str, Any]:
    """Generate deterministic title candidates, description, tags and chapters."""
    topic = str(plan.get("topic") or ledger.get("meta", {}).get("topic") or "Documentary").strip()
    question = str(plan.get("question") or ledger.get("meta", {}).get("question") or "").strip()
    hook = question or f"Why does {topic} matter?"

    base_title = topic
    candidates = [
        f"Why {topic} {('Changed Everything' if topic else 'Matters')}",
        f"How {topic} Became a Global Hub",
        f"{topic}: Geography, History and Trade",
    ]
    candidates = [title[:MAX_TITLE_CHARS] for title in candidates]

    raw_chapters = plan.get("chapters", [])
    if not raw_chapters:
        raw_chapters = [
            {"title": "The Question", "start_s": 0},
            {"title": "Geographic Context", "start_s": 15},
            {"title": "Consequences", "start_s": 30},
        ]
    chapters = format_chapters(raw_chapters)

    lines = [hook, "", "Chapters"]
    for chapter in chapters:
        lines.append(f"{chapter['timestamp']} {chapter['title']}")
    lines.extend(["", "Sources"])
    for source in ledger.get("sources", []):
        title = str(source.get("title") or "Ledger source").strip()
        url = str(source.get("url") or "").strip()
        if url:
            lines.append(f"- {title}: {url}")

    lines.extend([
        "",
        "AI-assisted documentary; claims and sources require human review.",
    ])
    description = "\n".join(lines)

    tags = [
        topic,
        "geography",
        "documentary",
        "history",
        "map",
        "trade",
    ]
    tags_text = ",".join(tags)
    if len(tags_text) > MAX_TAGS_CHARS:
        tags = tags[:3]

    return {
        "title_candidates": candidates,
        "description": description,
        "tags": tags,
        "chapters": chapters,
        "ledger_numbers": sorted(_ledger_numbers(ledger)),
    }
