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
    """Thin wrapper around a single SQLite table."""

    def __init__(self, db_path: str) -> None:
        self.db_path = str(db_path)
        parent = Path(self.db_path).parent
        if str(parent) not in ("", "."):
            parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def is_executed(self, repository: str, issue_number: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM executions WHERE repository = ? AND issue_number = ?",
            (repository, issue_number),
        ).fetchone()
        return row is not None

    def record(self, record: ExecutionRecord) -> None:
        try:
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
            self._conn.commit()
        except sqlite3.IntegrityError:
            raise DuplicateExecutionError(
                f"Issue #{record.issue_number} in {record.repository} is already recorded."
            )

    def stats(self) -> dict:
        total = self._conn.execute("SELECT COUNT(*) AS n FROM executions").fetchone()["n"]
        by_status = {
            row["status"]: row["n"]
            for row in self._conn.execute(
                "SELECT status, COUNT(*) AS n FROM executions GROUP BY status"
            ).fetchall()
        }
        return {"total": total, "by_status": by_status}
