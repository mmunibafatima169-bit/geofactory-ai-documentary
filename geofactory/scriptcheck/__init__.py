"""Documentary script quality validator."""

from __future__ import annotations

from geofactory.scriptcheck.checks import (
    check_hook,
    check_chapters,
    check_open_loops,
    check_unsourced_numbers,
    check_repetition,
    check_sentence_length,
    check_cta_filler,
    run_all_checks,
)
from geofactory.scriptcheck.report import ScriptReport

__all__ = [
    "ScriptReport",
    "check_hook",
    "check_chapters",
    "check_open_loops",
    "check_unsourced_numbers",
    "check_repetition",
    "check_sentence_length",
    "check_cta_filler",
    "run_all_checks",
]
