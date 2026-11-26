"""Compatibility-result persistence.

The implementation lives in ``database.repositories.repos`` (registered in the DI container). This module only
re-exports it, so there is a single implementation and no divergent copy. Phase 16 (B-15) replaced a duplicate class
here whose ``summary()`` docstring promised a "best result" ordering that its SQL never implemented.
"""
from __future__ import annotations

from database.repositories.repos import CompatibilityRepository

__all__ = ["CompatibilityRepository"]
