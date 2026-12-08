"""Project directory with atomic JSON writes."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


class ProjectStore:
    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, *parts: str) -> Path:
        p = self.root.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def exists(self, *parts: str) -> bool:
        return self.root.joinpath(*parts).exists()

    def write_json(self, rel: str, data: Any) -> Path:
        target = self.path(rel)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        os.replace(tmp, target)
        return target

    def read_json(self, rel: str) -> Any:
        return json.loads(self.root.joinpath(rel).read_text(encoding="utf-8"))
