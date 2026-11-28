"""Migration 001: Create data_records table and core indexes."""

from __future__ import annotations

import sqlite3

VERSION = 1
DESCRIPTION = "Create data_records table and core indexes"


def apply(conn: sqlite3.Connection) -> None:
    """Create the initial data_records table and supporting indexes."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS data_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            status TEXT NOT NULL,
            priority INTEGER NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            tags_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_data_records_code ON data_records (code);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_data_records_category ON data_records (category);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_data_records_status ON data_records (status);"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_data_records_updated_at ON data_records (updated_at);"
    )
