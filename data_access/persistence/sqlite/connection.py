"""SQLite connection management with explicit transaction and PRAGMA handling."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import threading

from application.exceptions import DatabaseError


class SqliteConnectionManager:
    """Manages SQLite connections for file-backed and in-memory databases."""

    def __init__(self, db_path: Path | str) -> None:
        self._is_memory = str(db_path) == ":memory:"
        self._db_path: Path | str = ":memory:" if self._is_memory else Path(db_path)
        self._lock = threading.RLock()
        self._memory_conn: sqlite3.Connection | None = None

        if not self._is_memory:
            assert isinstance(self._db_path, Path)
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        else:
            self._memory_conn = self._open_connection()

    @property
    def db_path(self) -> Path | str:
        """Return the configured database path or ':memory:'."""
        return self._db_path

    def _open_connection(self) -> sqlite3.Connection:
        """Open and configure a SQLite connection with required PRAGMAs."""
        target = ":memory:" if self._is_memory else str(self._db_path)
        conn = sqlite3.connect(
            target,
            isolation_level=None,
            check_same_thread=False if self._is_memory else True,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        if not self._is_memory:
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _get_memory_connection(self) -> sqlite3.Connection:
        """Return the persistent in-memory connection, opening it if closed."""
        if self._memory_conn is None:
            self._memory_conn = self._open_connection()
        return self._memory_conn

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a configured SQLite connection and manage its lifecycle."""
        if self._is_memory:
            with self._lock:
                try:
                    conn = self._get_memory_connection()
                except sqlite3.Error as exc:
                    raise DatabaseError(
                        f"Failed to connect to SQLite database: {exc}"
                    ) from exc

                try:
                    yield conn
                except sqlite3.IntegrityError:
                    raise
                except sqlite3.Error as exc:
                    raise DatabaseError(f"SQLite operation failed: {exc}") from exc
            return

        try:
            conn = self._open_connection()
        except sqlite3.Error as exc:
            raise DatabaseError(
                f"Failed to connect to SQLite database: {exc}"
            ) from exc

        try:
            yield conn
        except sqlite3.IntegrityError:
            raise
        except sqlite3.Error as exc:
            raise DatabaseError(f"SQLite operation failed: {exc}") from exc
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute operations within an explicit SQLite transaction."""
        with self.connect() as conn:
            started_tx = not conn.in_transaction
            if started_tx:
                try:
                    conn.execute("BEGIN")
                except sqlite3.Error as exc:
                    raise DatabaseError(
                        f"Failed to start SQLite transaction: {exc}"
                    ) from exc

            try:
                yield conn
            except sqlite3.IntegrityError:
                if started_tx and conn.in_transaction:
                    conn.rollback()
                raise
            except DatabaseError:
                if started_tx and conn.in_transaction:
                    conn.rollback()
                raise
            except sqlite3.Error as exc:
                if started_tx and conn.in_transaction:
                    conn.rollback()
                raise DatabaseError(f"SQLite transaction failed: {exc}") from exc
            except BaseException:
                if started_tx and conn.in_transaction:
                    conn.rollback()
                raise
            else:
                if started_tx and conn.in_transaction:
                    try:
                        conn.commit()
                    except sqlite3.IntegrityError:
                        if conn.in_transaction:
                            conn.rollback()
                        raise
                    except sqlite3.Error as exc:
                        if conn.in_transaction:
                            conn.rollback()
                        raise DatabaseError(
                            f"Failed to commit SQLite transaction: {exc}"
                        ) from exc

    def close(self) -> None:
        """Close any persistent in-memory SQLite connection."""
        with self._lock:
            if self._memory_conn is not None:
                self._memory_conn.close()
                self._memory_conn = None
