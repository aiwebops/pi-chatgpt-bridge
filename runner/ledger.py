"""SQLite ledger that prevents duplicate execution of a GitHub issue.

Each execution is keyed by ``(repository, issue_number)`` with a UNIQUE
constraint, so a given issue cannot be executed twice unintentionally.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


class DuplicateExecutionError(Exception):
    """Raised when an issue was already recorded in the ledger."""


@dataclass
class ExecutionRecord:
    repository: str
    issue_number: int
    status: str
    exit_code: Optional[int] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    duration_seconds: Optional[float] = None
    stdout_path: Optional[str] = None
    stderr_path: Optional[str] = None
    report_path: Optional[str] = None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS executions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    repository TEXT NOT NULL,
    issue_number INTEGER NOT NULL,
    status TEXT NOT NULL,
    exit_code INTEGER,
    started_at TEXT,
    finished_at TEXT,
    duration_seconds REAL,
    stdout_path TEXT,
    stderr_path TEXT,
    report_path TEXT,
    UNIQUE(repository, issue_number)
)
"""


class Ledger:
    """Thin wrapper around a single SQLite table.

    The connection is owned by this object and must be released with
    :meth:`close` (or by using the instance as a context manager). On Windows,
    an open SQLite connection holds a file lock, so callers must close the
    ledger before the database file can be moved or deleted.
    """

    def __init__(self, db_path: str) -> None:
        self.db_path = str(db_path)
        parent = Path(self.db_path).parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(_SCHEMA)
        self._conn.commit()
        self._closed = False

    def close(self) -> None:
        """Release the underlying connection. Safe to call more than once."""
        if not self._closed:
            self._conn.close()
            self._closed = True

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        # Always close so the database file is released, including on
        # exceptions raised inside the ``with`` block.
        self.close()
        return False  # never suppress exceptions

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("Ledger connection is already closed")

    def is_executed(self, repository: str, issue_number: int) -> bool:
        self._ensure_open()
        row = self._conn.execute(
            "SELECT 1 FROM executions WHERE repository = ? AND issue_number = ?",
            (repository, issue_number),
        ).fetchone()
        return row is not None

    def record(self, record: ExecutionRecord) -> None:
        self._ensure_open()
        try:
            # ``with conn:`` is a *transaction* context manager: it commits on
            # success and rolls back on exception. It does NOT close the
            # connection; closing is handled by ``close()``/``__exit__``.
            with self._conn:
                self._conn.execute(
                    """
                    INSERT INTO executions (
                        repository, issue_number, status, exit_code, started_at,
                        finished_at, duration_seconds, stdout_path, stderr_path, report_path
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.repository,
                        record.issue_number,
                        record.status,
                        record.exit_code,
                        record.started_at,
                        record.finished_at,
                        record.duration_seconds,
                        record.stdout_path,
                        record.stderr_path,
                        record.report_path,
                    ),
                )
        except sqlite3.IntegrityError:
            # The transaction was rolled back by the context manager, so the
            # connection is left in a clean state.
            raise DuplicateExecutionError(
                f"Issue #{record.issue_number} in {record.repository} is already recorded."
            )

    def stats(self) -> dict:
        self._ensure_open()
        total = self._conn.execute("SELECT COUNT(*) AS n FROM executions").fetchone()["n"]
        by_status = {
            row["status"]: row["n"]
            for row in self._conn.execute(
                "SELECT status, COUNT(*) AS n FROM executions GROUP BY status"
            ).fetchall()
        }
        return {"total": total, "by_status": by_status}
