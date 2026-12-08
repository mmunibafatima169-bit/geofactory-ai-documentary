"""Resumable stage runner. Failures are recorded and re-raised, never swallowed."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Callable

from .store import ProjectStore

log = logging.getLogger("gf2.pipeline")
STATE_FILE = "state.json"


@dataclass(frozen=True)
class Stage:
    name: str
    run: Callable[[ProjectStore], None]


class Pipeline:
    def __init__(self, stages: list[Stage]) -> None:
        names = [s.name for s in stages]
        if len(set(names)) != len(names):
            raise ValueError("duplicate stage names")
        self.stages = list(stages)

    @staticmethod
    def load_state(store: ProjectStore) -> dict[str, dict]:
        if store.exists(STATE_FILE):
            return store.read_json(STATE_FILE)
        return {}

    def run(self, store: ProjectStore, force: tuple[str, ...] = ()) -> dict[str, dict]:
        state = self.load_state(store)
        for stage in self.stages:
            entry = state.get(stage.name, {})
            if entry.get("status") == "done" and stage.name not in force:
                log.info("stage %s: already done, resuming past it", stage.name)
                continue
            state[stage.name] = {"status": "running", "started": time.time()}
            store.write_json(STATE_FILE, state)
            log.info("stage %s: running", stage.name)
            try:
                stage.run(store)
            except Exception as exc:
                state[stage.name] = {
                    "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}",
                    "finished": time.time(),
                }
                store.write_json(STATE_FILE, state)
                log.error("stage %s: FAILED: %s", stage.name, exc)
                raise
            state[stage.name] = {
                "status": "done",
                "started": state[stage.name]["started"],
                "finished": time.time(),
            }
            store.write_json(STATE_FILE, state)
        return state
