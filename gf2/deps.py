"""External tool checks. Missing tools are errors, never silent skips."""
from __future__ import annotations

import shutil


class MissingDependency(RuntimeError):
    """A required external tool is not installed."""


def require_tools(*names: str) -> dict[str, str]:
    found: dict[str, str] = {}
    missing: list[str] = []
    for name in names:
        path = shutil.which(name)
        if path is None:
            missing.append(name)
        else:
            found[name] = path
    if missing:
        raise MissingDependency("missing required tools: " + ", ".join(missing))
    return found
