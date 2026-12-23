"""Shared FastAPI dependencies (auth & tenant dependencies arrive in Phase 2)."""

from __future__ import annotations

from app.database.session import get_db

__all__ = ["get_db"]
