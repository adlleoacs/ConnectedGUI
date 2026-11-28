"""Forward-only SQLite schema migration runner."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
import sqlite3

from application.exceptions import DatabaseError
from data_access.persistence.sqlite.connection import SqliteConnectionManager
from data_access.persistence.sqlite.migrations import (
    v001_initial_schema,
    v002_add_search_index,
)


@dataclass(frozen=True, slots=True)
class Migration:
    """Represents a single versioned schema migration."""

    version: int
    description: str
    apply: Callable[[sqlite3.Connection], None]


DEFAULT_MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=v001_initial_schema.VERSION,
        description=v001_initial_schema.DESCRIPTION,
        apply=v001_initial_schema.apply,
    ),
    Migration(
        version=v002_add_search_index.VERSION,
        description=v002_add_search_index.DESCRIPTION,
        apply=v002_add_search_index.apply,
    ),
)


class SqliteMigrator:
    """Tracks and applies ordered SQLite schema migrations."""

    def __init__(
        self,
        connection_manager: SqliteConnectionManager,
        migrations: Sequence[Migration] | None = None,
    ) -> None:
        self._connection_manager = connection_manager
        source = migrations if migrations is not None else DEFAULT_MIGRATIONS
        self._migrations = tuple(sorted(source, key=lambda item: item.version))

    @staticmethod
    def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
        """Create the schema_migrations tracking table if it does not exist."""
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                description TEXT NOT NULL,
                applied_at TEXT NOT NULL
            );
            """
        )

    def current_version(self) -> int:
        """Return the highest applied migration version, or 0 if none applied."""
        try:
            with self._connection_manager.connect() as conn:
                self._ensure_migrations_table(conn)
                row = conn.execute(
                    "SELECT COALESCE(MAX(version), 0) AS version FROM schema_migrations;"
                ).fetchone()
                return int(row["version"]) if row is not None else 0
        except DatabaseError:
            raise
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"Failed to read current SQLite schema version: {exc}"
            ) from exc

    def migrate(self) -> list[int]:
        """Apply all pending migrations in ascending version order."""
        try:
            with self._connection_manager.connect() as conn:
                self._ensure_migrations_table(conn)
                rows = conn.execute(
                    "SELECT version FROM schema_migrations ORDER BY version ASC;"
                ).fetchall()
                applied_versions = {int(row["version"]) for row in rows}
        except DatabaseError:
            raise
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"Failed to inspect applied SQLite migrations: {exc}"
            ) from exc

        newly_applied: list[int] = []
        for migration in self._migrations:
            if migration.version in applied_versions:
                continue
            try:
                with self._connection_manager.transaction() as conn:
                    migration.apply(conn)
                    conn.execute(
                        """
                        INSERT INTO schema_migrations (version, description, applied_at)
                        VALUES (?, ?, ?);
                        """,
                        (
                            migration.version,
                            migration.description,
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
            except DatabaseError:
                raise
            except (sqlite3.Error, Exception) as exc:
                raise DatabaseError(
                    f"Failed to apply migration v{migration.version:03d} "
                    f"({migration.description}): {exc}"
                ) from exc

            applied_versions.add(migration.version)
            newly_applied.append(migration.version)

        return newly_applied
