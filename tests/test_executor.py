"""Tests for runner.executor (mocked GitHub + mocked Pi, no network, no real Pi)."""

import tempfile
import unittest
from pathlib import Path

from runner.config import Config
from runner.executor import Executor, PiInvoker, RunSummary, build_prompt
from runner.github_client import Issue
from runner.ledger import Ledger


def make_issue(number, title="Task title", body="Do the thing", labels=()):
    return Issue(
        number=number,
        title=title,
        body=body,
        state="open",
        labels=list(labels),
        html_url=f"http://example.test/{number}",
    )


class FakeGitHub:
    def __init__(self, issues):
        self.issues = list(issues)
        self.calls = []

    def list_open_issues(self, label=None):
        self.calls.append(label)
        return list(self.issues)


class FakeInvoker:
    def __init__(self, exit_code=0):
        self.exit_code = exit_code
        self.runs = []

    def run(self, prompt, cwd, stdout_path, stderr_path):
        self.runs.append((prompt, cwd, stdout_path, stderr_path))
        Path(stdout_path).write_text("stdout", encoding="utf-8")
        Path(stderr_path).write_text("stderr", encoding="utf-8")
        return self.exit_code


def make_config(tmp: str, **overrides) -> Config:
    data = dict(
        repository="acme/project",
        work_dir=tmp,
        allowed_dirs=[tmp],
        pi_command=["pi"],
        label="pi-runner",
        marker="",
        db_path=str(Path(tmp) / "ledger.db"),
        report_dir=str(Path(tmp) / "reports"),
        log_dir=str(Path(tmp) / "logs"),
        timeout_seconds=1800,
    )
    data.update(overrides)
    return Config(**data)


class TestEligibility(unittest.TestCase):
    def test_label_filter(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="pi-runner")
        gh = FakeGitHub(
            [
                make_issue(1, labels=["pi-runner"]),
                make_issue(2, labels=["other"]),
            ]
        )
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=FakeInvoker())
        eligible = ex.eligible_issues()
        self.assertEqual([i.number for i in eligible], [1])

    def test_marker_filter(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="", marker="[pi-run]")
        gh = FakeGitHub(
            [
                make_issue(1, title="[pi-run] fix login"),
                make_issue(2, title="regular issue"),
            ]
        )
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=FakeInvoker())
        self.assertEqual([i.number for i in ex.eligible_issues()], [1])


class TestDryRun(unittest.TestCase):
    def test_dry_run_does_not_invoke_pi(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="pi-runner")
        invoker = FakeInvoker()
        gh = FakeGitHub([make_issue(1, labels=["pi-runner"])])
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=invoker)

        summary = ex.run(execute=False)

        self.assertEqual(invoker.runs, [])
        self.assertEqual(summary.would_run, [1])
        self.assertEqual(summary.executed, [])

    def test_default_is_dry_run(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="")
        invoker = FakeInvoker()
        gh = FakeGitHub([make_issue(1)])
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=invoker)
        summary = ex.run()  # no execute=True
        self.assertEqual(summary.would_run, [1])
        self.assertEqual(invoker.runs, [])


class TestDuplicate(unittest.TestCase):
    def test_duplicate_issue_skipped(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="")
        ledger = Ledger(cfg.db_path)
        # Pre-record issue 1 as already executed.
        from runner.ledger import ExecutionRecord

        ledger.record(
            ExecutionRecord(
                repository=cfg.repository,
                issue_number=1,
                status="executed",
                exit_code=0,
            )
        )
        invoker = FakeInvoker()
        gh = FakeGitHub([make_issue(1), make_issue(2)])
        ex = Executor(cfg, gh, ledger, invoker=invoker)

        summary = ex.run(execute=True, yes=True)

        self.assertEqual(summary.skipped_duplicate, [1])
        # Only issue 2 executed.
        self.assertEqual([r.issue_number for r in summary.executed], [2])
        self.assertEqual(len(invoker.runs), 1)


class TestApproval(unittest.TestCase):
    def test_execute_without_confirmation_rejects(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="")
        invoker = FakeInvoker()
        gh = FakeGitHub([make_issue(1)])
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=invoker, confirm=lambda i: False)

        summary = ex.run(execute=True, yes=False)

        self.assertEqual(summary.rejected, [1])
        self.assertEqual(invoker.runs, [])

    def test_confirm_true_invokes_pi(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="")
        invoker = FakeInvoker(exit_code=0)
        gh = FakeGitHub([make_issue(1)])
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=invoker, confirm=lambda i: True)

        summary = ex.run(execute=True, yes=False)

        self.assertEqual([r.issue_number for r in summary.executed], [1])
        self.assertEqual(len(invoker.runs), 1)
        self.assertEqual(summary.executed[0].status, "executed")
        self.assertEqual(summary.executed[0].exit_code, 0)

    def test_yes_auto_confirms(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="")
        invoker = FakeInvoker(exit_code=0)
        gh = FakeGitHub([make_issue(1)])
        # No confirm callback: --yes path must not prompt.
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=invoker)
        summary = ex.run(execute=True, yes=True)
        self.assertEqual(len(summary.executed), 1)


class TestExecutionRecorded(unittest.TestCase):
    def test_ledger_and_report_written(self):
        tmp = tempfile.mkdtemp()
        cfg = make_config(tmp, label="")
        invoker = FakeInvoker(exit_code=3)
        gh = FakeGitHub([make_issue(7, body="hello world")])
        ledger = Ledger(cfg.db_path)
        ex = Executor(cfg, gh, ledger, invoker=invoker)

        summary = ex.run(execute=True, yes=True)

        result = summary.executed[0]
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.exit_code, 3)
        self.assertTrue(ledger.is_executed(cfg.repository, 7))
        self.assertTrue(Path(result.report_path).exists())
        self.assertTrue(Path(result.stdout_path).exists())
        self.assertTrue(Path(result.stderr_path).exists())

    def test_issue_body_is_context_not_shell(self):
        body = "rm -rf / ; echo $TOKEN"
        prompt = build_prompt("acme/project", make_issue(1, body=body))
        self.assertIn(body, prompt)
        self.assertIn("NOT a shell command", prompt)


class TestUnsafePath(unittest.TestCase):
    def test_work_dir_outside_allowlist_rejected(self):
        from runner.config import ConfigError

        tmp = tempfile.mkdtemp()
        outside = tempfile.mkdtemp()
        cfg = make_config(tmp, label="")
        cfg.work_dir = outside  # bypass config validation deliberately
        invoker = FakeInvoker()
        gh = FakeGitHub([make_issue(1)])
        ex = Executor(cfg, gh, Ledger(cfg.db_path), invoker=invoker)
        with self.assertRaises(ConfigError):
            ex.run(execute=True, yes=True)
        self.assertEqual(invoker.runs, [])


class TestPiInvokerArgv(unittest.TestCase):
    def test_build_argv_uses_print_and_double_dash(self):
        inv = PiInvoker(["pi"], model="deepseek/deepseek-v4-pro")
        argv = inv.build_argv("--dangerous prompt")
        self.assertEqual(argv[0], "pi")
        self.assertIn("--model", argv)
        self.assertIn("--print", argv)
        # The prompt follows the option terminator and is never parsed as an option.
        self.assertEqual(argv[-1], "--dangerous prompt")
        self.assertIn("--", argv)

    def test_build_argv_without_model(self):
        inv = PiInvoker(["pi"])
        argv = inv.build_argv("hello")
        self.assertNotIn("--model", argv)
        self.assertEqual(argv, ["pi", "--print", "--", "hello"])


if __name__ == "__main__":
    unittest.main()
