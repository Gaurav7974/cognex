
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Generator


class ConnectionPool:

    def __init__(self, db_path: Path, pool_size: int = 3) -> None:
        self.db_path = db_path
        self.pool_size = pool_size
        self._local = threading.local()
        if pool_size < 1:
            raise ValueError("pool_size must be positive")
        self._condition = threading.Condition()
        self._connections: list[sqlite3.Connection] = []
        self._active = 0
        self._closed = False

    def _create_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        # Concurrency: allow readers while a writer holds the WAL lock.
        conn.execute("PRAGMA busy_timeout = 10000")   # wait up to 10 s on lock
        conn.execute("PRAGMA journal_mode = WAL")      # write-ahead logging
        conn.execute("PRAGMA wal_autocheckpoint = 100")# checkpoint every 100 pages
        # Performance: larger page cache and memory-backed temp tables.
        conn.execute("PRAGMA cache_size = -32000")     # 32 MB page cache
        conn.execute("PRAGMA mmap_size = 134217728")   # 128 MB memory-mapped I/O
        conn.execute("PRAGMA synchronous = NORMAL")    # safe with WAL
        conn.execute("PRAGMA temp_store = MEMORY")     # temp tables in RAM
        # Referential integrity for junction tables (tags, embeddings, etc.)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn


    @contextmanager
    def get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        # Nested store calls must share the outer transaction, even at size one.
        if hasattr(self._local, "conn"):
            yield self._local.conn
            return
        with self._condition:
            self._condition.wait_for(lambda: self._closed or self._active < self.pool_size)
            if self._closed:
                raise RuntimeError("Connection pool is closed")
            conn = self._connections.pop() if self._connections else self._create_connection()
            self._active += 1
        self._local.conn = conn
        try:
            yield conn
        finally:
            del self._local.conn
            with self._condition:
                self._active -= 1
                try:
                    if self._closed:
                        conn.close()
                    else:
                        if conn.in_transaction:
                            conn.rollback()
                        self._connections.append(conn)
                finally:
                    self._condition.notify_all()

    def close_all(self) -> None:
        # In-flight leases close on return. Never close an executing SQLite handle.
        with self._condition:
            self._closed = True
            self._condition.notify_all()
            while self._connections:
                self._connections.pop().close()


def execute_with_retry(
    conn: sqlite3.Connection,
    sql: str,
    params: tuple | list | None = None,
    max_retries: int = 3,
) -> sqlite3.Cursor:
    last_error: sqlite3.OperationalError | None = None
    for attempt in range(max_retries):
        try:
            return conn.execute(sql, params) if params else conn.execute(sql)
        except sqlite3.OperationalError as exc:
            last_error = exc
            if "locked" in str(exc).lower() and attempt < max_retries - 1:
                time.sleep(0.1 * (2 ** attempt))  # 100 ms, 200 ms, 400 ms …
                continue
            raise
    # Unreachable in practice, but satisfies the type checker.
    assert last_error is not None
    raise last_error
