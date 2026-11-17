"""Deterministic YouTube metadata generation and validation.

This package uses only a supplied plan and claim ledger. It does not call an
LLM or the network. Generated metadata is a starting draft; source and claim
accuracy remains UNVERIFIED until human review.
"""

from .generator import generate_metadata, format_chapters
from .validator import validate_metadata

__all__ = ["generate_metadata", "format_chapters", "validate_metadata"]
