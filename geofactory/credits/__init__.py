"""Offline media credits and attribution generation.

License metadata is record-based and UNVERIFIED until independently reviewed.
"""

from .generator import CreditsError, generate_credits, validate_assets

__all__ = ["CreditsError", "generate_credits", "validate_assets"]
