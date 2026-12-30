"""Real WSL2 integration tests for the closeout GitHub push path.

These tests touch the real environment (WSL2 detection, git config, GCM
credential retrieval, and optionally a real push). They are skipped when not
running in WSL2, and the real push test additionally requires opt-in via the
``RUN_WSL2_PUSH_TEST=1`` environment variable (it pushes a throwaway branch).

The Windows Git Credential Manager cannot resolve a WSL2 linked worktree's
``.git`` file, so all real git operations run from the **primary checkout**
(the directory containing the real ``.git`` directory).

No credentials are ever printed.
"""

import os
import subprocess
import unittest

from runner.closeout import Closeout, is_wsl


def primary_checkout():
    """Return the primary checkout directory (real ``.git``), or None."""
    proc = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"],
        capture_output=True, text=True, timeout=60,
    )
    if proc.returncode != 0:
        return None
    return os.path.dirname(os.path.abspath(proc.stdout.strip()))


def _run_git(args, cwd, input_text=None):
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    return subprocess.run(
        ["git"] + args, cwd=cwd, capture_output=True, text=True,
        input=input_text, env=env, timeout=120,
    )


@unittest.skipUnless(is_wsl(), "requires WSL2")
class TestWSL2RealEnvironment(unittest.TestCase):
    def test_wsl_detected(self):
        self.assertTrue(is_wsl())

    def test_http_version_configured(self):
        c = Closeout(repo_path=primary_checkout() or ".",
                     allowlist=[".ai-collaboration/reports"])
        self.assertEqual(c.preflight()["http_version"], "HTTP/1.1")

    def test_gcm_credential_non_interactive(self):
        """Real credential fill must succeed without exposing the password."""
        cwd = primary_checkout()
        self.assertIsNotNone(cwd)
        proc = _run_git(["credential", "fill"], cwd=cwd,
                        input_text="protocol=https\nhost=github.com\n\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("username=aiwebops", proc.stdout)
        self.assertIn("password=", proc.stdout)
        # Password presence is checked; its value is never asserted/printed.


@unittest.skipUnless(
    is_wsl() and os.environ.get("RUN_WSL2_PUSH_TEST") == "1",
    "opt-in real push test (RUN_WSL2_PUSH_TEST=1)",
)
class TestWSL2RealPush(unittest.TestCase):
    def test_real_push_roundtrip(self):
        """Push the current HEAD to a throwaway branch (no checkout switch)."""
        cwd = primary_checkout()
        self.assertIsNotNone(cwd)
        branch = "test/wsl-github-auth-002"
        local = _run_git(["rev-parse", "HEAD"], cwd=cwd).stdout.strip()
        # Push a specific commit to a throwaway ref without switching branches.
        push = _run_git(
            ["-c", "http.version=HTTP/1.1", "push", "origin",
             f"{local}:refs/heads/{branch}"], cwd=cwd)
        self.assertEqual(push.returncode, 0, push.stderr)
        remote = _run_git(["ls-remote", "origin", f"refs/heads/{branch}"], cwd=cwd)
        remote_sha = remote.stdout.split()[0]
        self.assertEqual(remote_sha, local)


if __name__ == "__main__":
    unittest.main()
