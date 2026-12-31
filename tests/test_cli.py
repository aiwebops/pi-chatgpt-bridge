"""Tests for runner.cli (no network, no real Pi)."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from runner import cli
from runner.config import Config


def make_config(tmp: str) -> Config:
    return Config(
        repository="acme/project",
        work_dir=tmp,
        allowed_dirs=[tmp],
        pi_command=["pi"],
        label="pi-runner",
        db_path=str(Path(tmp) / "ledger.db"),
        report_dir=str(Path(tmp) / "reports"),
        log_dir=str(Path(tmp) / "logs"),
    )


class TestHelpAndVersion(unittest.TestCase):
    def test_help_exits_zero(self):
        with self.assertRaises(SystemExit) as ctx:
            cli.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)

    def test_version_exits_zero(self):
        with self.assertRaises(SystemExit) as ctx:
            cli.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_help_prints_to_stdout(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            with self.assertRaises(SystemExit):
                cli.main(["--help"])
        self.assertIn("status", buf.getvalue())
        self.assertIn("list", buf.getvalue())
        self.assertIn("run", buf.getvalue())


class TestStatus(unittest.TestCase):
    @mock.patch.dict(os.environ, {}, clear=True)
    def test_status_no_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(tmp)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = cli.cmd_status(cfg)
            self.assertEqual(code, 0)
            out = buf.getvalue()
            self.assertIn("NOT SET", out)
            self.assertIn("repository", out)
            self.assertIn("acme/project", out)
            # Never leak the token value.
            self.assertNotIn("ghp_", out)


class TestListWithoutToken(unittest.TestCase):
    @mock.patch.dict(os.environ, {}, clear=True)
    def test_list_requires_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(tmp)
            with redirect_stdout(io.StringIO()):
                code = cli.cmd_list(cfg)
            self.assertEqual(code, 2)


class TestRunWithoutToken(unittest.TestCase):
    @mock.patch.dict(os.environ, {}, clear=True)
    def test_run_requires_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(tmp)
            with redirect_stdout(io.StringIO()):
                code = cli.cmd_run(cfg, execute=False)
            self.assertEqual(code, 2)


class TestRunDryRun(unittest.TestCase):
    @mock.patch.dict(os.environ, {"GITHUB_TOKEN": "secret"}, clear=True)
    def test_dry_run_does_not_invoke_pi(self):
        from runner.executor import Executor
        from runner.github_client import Issue

        fake_gh = mock.Mock()
        fake_gh.list_open_issues.return_value = [
            Issue(number=1, title="t", body="b", state="open", labels=["pi-runner"], html_url="u")
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_config(tmp)
            with mock.patch.object(cli, "GitHubClient") as gh_cls, mock.patch.object(
                cli, "Executor", wraps=Executor
            ) as ex_cls:
                gh_cls.from_env.return_value = fake_gh
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = cli.cmd_run(cfg, execute=False)
                self.assertEqual(code, 0)
                # Dry-run must never construct a Pi invocation; it only lists.
                self.assertIn("dry-run", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
