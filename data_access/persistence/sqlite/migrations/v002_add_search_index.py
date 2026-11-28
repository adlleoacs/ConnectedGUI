"""Migration 002: Add title search index."""

from __future__ import annotations

import sqlite3

VERSION = 2
DESCRIPTION = "Add title search index"


def apply(conn: sqlite3.Connection) -> None:
    """Create an index on data_records.title to speed up title searches."""
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_data_records_title ON data_records (title);"
    )
