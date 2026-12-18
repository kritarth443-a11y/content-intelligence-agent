"""Baseline empty migration for Phase 1 database infrastructure.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-15
"""
from __future__ import annotations

from typing import Sequence, Union

revision: str = "0001_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Phase 1 establishes database/Alembic infrastructure without business-domain tables.
    pass


def downgrade() -> None:
    pass
