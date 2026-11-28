"""Deterministic SRT and WebVTT subtitle generation.

The package generates subtitle text from timeline ``WordTiming`` data.
No media codec or network dependency is used.  Export validity is validated
offline; rendering and broadcast readiness remain UNVERIFIED.
"""

from .generator import CueText, export_srt, export_vtt
from .validator import validate_srt, validate_vtt

__all__ = ["CueText", "export_srt", "export_vtt", "validate_srt", "validate_vtt"]
