"""Scene-plan data model (pure stdlib, no I/O)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class PlanError(ValueError):
    """Plan cannot be parsed or is invalid."""


class VisualKind(str, Enum):
    MAP = "map"
    PHOTO = "photo"
    VIDEO = "video"
    SATELLITE = "satellite"
    CHART = "chart"
    TIMELINE = "timeline"
    TEXT_CARD = "text_card"


class Camera(str, Enum):
    STATIC = "static"
    ZOOM_IN = "zoom_in"
    ZOOM_OUT = "zoom_out"
    PAN_LEFT = "pan_left"
    PAN_RIGHT = "pan_right"


class Transition(str, Enum):
    CUT = "cut"
    CROSSFADE = "crossfade"
    FADE_BLACK = "fade_black"
    WIPE = "wipe"


PLACEHOLDER_RE = re.compile(r"\b(todo|tbd|lorem|ipsum|placeholder|fixme)\b", re.I)
MIN_VISUAL_S = 2.0
MAX_VISUAL_S = 12.0
NEEDS_CREDIT = {VisualKind.PHOTO, VisualKind.VIDEO, VisualKind.SATELLITE}
REQUIRED_FIRST_CHAPTER = "cold_open"
REQUIRED_LAST_CHAPTER = "conclusion"


@dataclass
class Visual:
    kind: VisualKind
    ref: str
    seconds: float
    camera: Camera = Camera.STATIC
    caption: str = ""
    credit: str = ""

    def issues(self, where: str) -> list[str]:
        out: list[str] = []
        if not self.ref.strip():
            out.append(f"{where}: empty ref")
        if not (MIN_VISUAL_S <= self.seconds <= MAX_VISUAL_S):
            out.append(
                f"{where}: seconds {self.seconds} outside "
                f"[{MIN_VISUAL_S}, {MAX_VISUAL_S}]"
            )
        if self.kind in NEEDS_CREDIT and not self.credit.strip():
            out.append(f"{where}: {self.kind.value} needs a credit")
        if PLACEHOLDER_RE.search(self.caption):
            out.append(f"{where}: placeholder text in caption")
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "ref": self.ref,
            "seconds": self.seconds,
            "camera": self.camera.value,
            "caption": self.caption,
            "credit": self.credit,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Visual":
        try:
            return cls(
                kind=VisualKind(d["kind"]),
                ref=str(d["ref"]),
                seconds=float(d["seconds"]),
                camera=Camera(d.get("camera", "static")),
                caption=str(d.get("caption", "")),
                credit=str(d.get("credit", "")),
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise PlanError(f"bad visual: {exc!r}") from exc


@dataclass
class Scene:
    id: str
    chapter: str
    narration: str
    visuals: list[Visual] = field(default_factory=list)
    transition: Transition = Transition.CROSSFADE
    mood: str = "neutral"

    @property
    def visual_seconds(self) -> float:
        return sum(v.seconds for v in self.visuals)

    def issues(self) -> list[str]:
        out: list[str] = []
        where = f"scene {self.id}"
        if not self.id.strip():
            out.append("scene with empty id")
        if not self.narration.strip():
            out.append(f"{where}: empty narration")
        if PLACEHOLDER_RE.search(self.narration):
            out.append(f"{where}: placeholder text in narration")
        if not self.visuals:
            out.append(f"{where}: no visuals")
        for i, v in enumerate(self.visuals):
            out.extend(v.issues(f"{where} visual {i}"))
        for a, b in zip(self.visuals, self.visuals[1:]):
            if a.ref == b.ref:
                out.append(f"{where}: same visual twice in a row ({a.ref})")
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "chapter": self.chapter,
            "narration": self.narration,
            "visuals": [v.to_dict() for v in self.visuals],
            "transition": self.transition.value,
            "mood": self.mood,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Scene":
        try:
            return cls(
                id=str(d["id"]),
                chapter=str(d["chapter"]),
                narration=str(d["narration"]),
                visuals=[Visual.from_dict(v) for v in d["visuals"]],
                transition=Transition(d.get("transition", "crossfade")),
                mood=str(d.get("mood", "neutral")),
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise PlanError(f"bad scene: {exc!r}") from exc


@dataclass
class DocumentaryPlan:
    title: str
    central_question: str
    scenes: list[Scene] = field(default_factory=list)

    def issues(self) -> list[str]:
        out: list[str] = []
        if not self.title.strip():
            out.append("empty title")
        if not self.central_question.strip():
            out.append("empty central_question")
        if PLACEHOLDER_RE.search(self.title):
            out.append("placeholder text in title")
        if not self.scenes:
            out.append("no scenes")
            return out
        if self.scenes[0].chapter != REQUIRED_FIRST_CHAPTER:
            out.append(f"first scene chapter must be '{REQUIRED_FIRST_CHAPTER}'")
        if self.scenes[-1].chapter != REQUIRED_LAST_CHAPTER:
            out.append(f"last scene chapter must be '{REQUIRED_LAST_CHAPTER}'")
        seen_ids: set[str] = set()
        seen_refs: dict[str, str] = {}
        for sc in self.scenes:
            if sc.id in seen_ids:
                out.append(f"duplicate scene id {sc.id}")
            seen_ids.add(sc.id)
            out.extend(sc.issues())
            for v in sc.visuals:
                if v.kind is VisualKind.MAP:
                    continue
                if v.ref in seen_refs and seen_refs[v.ref] != sc.id:
                    out.append(
                        f"visual {v.ref} reused in {sc.id} "
                        f"(first in {seen_refs[v.ref]})"
                    )
                seen_refs.setdefault(v.ref, sc.id)
        return out

    def ensure_valid(self) -> None:
        problems = self.issues()
        if problems:
            shown = "; ".join(problems[:10])
            raise PlanError(f"{len(problems)} plan issue(s): {shown}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "central_question": self.central_question,
            "scenes": [s.to_dict() for s in self.scenes],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "DocumentaryPlan":
        try:
            return cls(
                title=str(d["title"]),
                central_question=str(d["central_question"]),
                scenes=[Scene.from_dict(s) for s in d["scenes"]],
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise PlanError(f"bad plan: {exc!r}") from exc
