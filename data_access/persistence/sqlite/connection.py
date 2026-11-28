"""SQLite connection management with explicit transaction and PRAGMA handling."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path

from application.exceptions import DatabaseError


class SqliteConnectionManager:
    """Manages SQLite connections for file-backed and in-memory databases."""

    def __init__(self, db_path: Path | str) -> None:
        self._is_memory = str(db_path) == ":memory:"
        self._db_path: Path | str = ":memory:" if self._is_memory else Path(db_path)
        self._lock = threading.RLock()
        self._memory_conn: sqlite3.Connection | None = None
        self._wal_initialized = False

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
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA busy_timeout = 5000;")
            if not self._is_memory:
                with self._lock:
                    if not self._wal_initialized:
                        conn.execute("PRAGMA journal_mode = WAL;")
                        self._wal_initialized = True
        except BaseException:
            conn.close()
            raise
        return conn

    def _get_memory_connection(self) -> sqlite3.Connection:
        """Return the persistent in-memory connection, opening it if closed."""
        if self._memory_conn is None:
            self._memory_conn = self._open_connection()
        return self._memory_conn

    @staticmethod
    def _rollback_if_active(conn: sqlite3.Connection, should_rollback: bool) -> None:
        """Roll back an active SQLite transaction when owned by the current scope."""
        if should_rollback and conn.in_transaction:
            conn.rollback()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a configured SQLite connection and manage its lifecycle."""
        lock_ctx: AbstractContextManager[object] = (
            self._lock if self._is_memory else nullcontext()
        )
        with lock_ctx:
            try:
                conn = (
                    self._get_memory_connection()
                    if self._is_memory
                    else self._open_connection()
                )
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
                if not self._is_memory:
                    conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Execute operations within an explicit SQLite transaction."""
        with self.connect() as conn:
            started_tx = not conn.in_transaction
            if started_tx:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                except sqlite3.Error as exc:
                    raise DatabaseError(
                        f"Failed to start SQLite transaction: {exc}"
                    ) from exc

            try:
                yield conn
            except BaseException as exc:
                self._rollback_if_active(conn, started_tx)
                if isinstance(exc, sqlite3.Error) and not isinstance(
                    exc, sqlite3.IntegrityError
                ):
                    raise DatabaseError(f"SQLite transaction failed: {exc}") from exc
                raise
            else:
                if started_tx and conn.in_transaction:
                    try:
                        conn.commit()
                    except sqlite3.Error as exc:
                        self._rollback_if_active(conn, True)
                        if isinstance(exc, sqlite3.IntegrityError):
                            raise
                        raise DatabaseError(
                            f"Failed to commit SQLite transaction: {exc}"
                        ) from exc

    def close(self) -> None:
        """Close any persistent in-memory SQLite connection."""
        with self._lock:
            if self._memory_conn is not None:
                self._memory_conn.close()
                self._memory_conn = None
