"""Tests for runner.ledger."""

import tempfile
import unittest
from pathlib import Path

from runner.ledger import (
    DuplicateExecutionError,
    ExecutionRecord,
    Ledger,
)


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "ledger.db")

    def _record(self, repo="acme/project", issue=1, status="executed", exit_code=0):
        return ExecutionRecord(
            repository=repo,
            issue_number=issue,
            status=status,
            exit_code=exit_code,
            started_at="2026-01-01T00:00:00+00:00",
            finished_at="2026-01-01T00:01:00+00:00",
            duration_seconds=60.0,
            stdout_path="/tmp/out.log",
            stderr_path="/tmp/err.log",
            report_path="/tmp/report.json",
        )

    def test_record_and_is_executed(self):
        with Ledger(self.db) as ledger:
            self.assertFalse(ledger.is_executed("acme/project", 1))
            ledger.record(self._record())
            self.assertTrue(ledger.is_executed("acme/project", 1))

    def test_duplicate_raises(self):
        with Ledger(self.db) as ledger:
            ledger.record(self._record())
            with self.assertRaises(DuplicateExecutionError):
                ledger.record(self._record())

    def test_unique_key_includes_repository(self):
        with Ledger(self.db) as ledger:
            ledger.record(self._record(repo="acme/project", issue=1))
            # Same issue number in a different repository is a different task.
            ledger.record(self._record(repo="acme/other", issue=1))
            self.assertTrue(ledger.is_executed("acme/project", 1))
            self.assertTrue(ledger.is_executed("acme/other", 1))

    def test_stats(self):
        with Ledger(self.db) as ledger:
            ledger.record(self._record(issue=1, status="executed", exit_code=0))
            ledger.record(self._record(issue=2, status="failed", exit_code=1))
            stats = ledger.stats()
            self.assertEqual(stats["total"], 2)
            self.assertEqual(stats["by_status"]["executed"], 1)
            self.assertEqual(stats["by_status"]["failed"], 1)

    def test_close_is_idempotent_and_guards_use_after_close(self):
        ledger = Ledger(self.db)
        ledger.close()
        ledger.close()  # must not raise
        with self.assertRaises(RuntimeError):
            ledger.is_executed("acme/project", 1)
        with self.assertRaises(RuntimeError):
            ledger.record(self._record())
        with self.assertRaises(RuntimeError):
            ledger.stats()

    def test_context_manager_closes_on_exception(self):
        with self.assertRaises(DuplicateExecutionError):
            with Ledger(self.db) as ledger:
                ledger.record(self._record())
                ledger.record(self._record())  # raises; __exit__ still closes
        # The connection was closed even though an exception was raised, so the
        # database file is released and can be reopened.
        with Ledger(self.db) as ledger:
            self.assertTrue(ledger.is_executed("acme/project", 1))


if __name__ == "__main__":
    unittest.main()
