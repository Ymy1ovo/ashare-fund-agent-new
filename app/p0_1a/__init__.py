"""P0-1A Stage 1 offline dry-run package.

This package is independent of production strategy/decision/ingestion code and
never writes to the production database.
"""
from __future__ import annotations

__all__ = ["config", "models", "collectors", "parsing", "quality", "pipeline"]
