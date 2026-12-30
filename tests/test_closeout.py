"""Tests for runner.closeout (offline; no real git, no network)."""

import os
import subprocess
import tempfile
import unittest

from runner.closeout import (
    AuthError,
    Closeout,
    CloseoutError,
    NonFastForwardError,
    NoChangesError,
    RefusedOperation,
    TransientError,
    classify_push_error,
    scan_for_secrets,
)


def _proc(args, code, out="", err=""):
    return subprocess.CompletedProcess(args=args, returncode=code, stdout=out, stderr=err)


class FakeGit:
    """Stateful fake for the ``Git`` wrapper (simulates a real repo)."""

    def __init__(self, branch="task/x", head="abc1234", http_version="HTTP/1.1",
                 credential_helper="!/mnt/c/gcm.exe", add_fails=False):
        self.branch = branch
        self.head = head
        self.http_version = http_version
        self.credential_helper = credential_helper
        self.staged = []
        self.staged_content = ""
        self.remote_sha = None
        self.push_script = []
        self.commits = []
        self.adds = []
        self.credential_out = "username=aiwebops\npassword=SUPERSECRET\n"
        self.add_fails = add_fails

    def __call__(self, args, **kwargs):
        argv = list(args)
        if argv[0] != "git":
            return _proc(argv, 1, err="not git")
        a = argv[1:]
        if a[:2] == ["config", "--get"]:
            key = a[2]
            if key == "http.version":
                return _proc(argv, 0, out=self.http_version + "\n") if self.http_version else _proc(argv, 1)
            if key == "credential.helper":
                return _proc(argv, 0, out=self.credential_helper + "\n") if self.credential_helper else _proc(argv, 1)
            return _proc(argv, 1)
        if a == ["rev-parse", "--abbrev-ref", "HEAD"]:
            return _proc(argv, 0, out=self.branch + "\n")
        if a == ["rev-parse", "HEAD"]:
            return _proc(argv, 0, out=self.head + "\n")
        if a == ["diff", "--cached", "--name-only"]:
            return _proc(argv, 0, out="\n".join(self.staged))
        if a == ["diff", "--cached"]:
            return _proc(argv, 0, out=self.staged_content)
        if a[:2] == ["add", "--"]:
            if self.add_fails:
                return _proc(argv, 1, err="git add failed")
            self.adds.extend(a[2:])
            self.staged = list(dict.fromkeys(self.staged + a[2:]))
            return _proc(argv, 0)
        if a[:2] == ["commit", "-m"]:
            self.commits.append(a[2])
            self.head = "deadbeef" + str(len(self.commits))
            self.staged = []
            return _proc(argv, 0, out=f"[{self.branch} {self.head}] {a[2]}\n")
        if a[:3] == ["-c", "http.version=HTTP/1.1", "push"]:
            if not self.push_script:
                self.remote_sha = self.head
                return _proc(argv, 0, out="Everything up-to-date\n")
            code, err = self.push_script.pop(0)
            if code == 0:
                self.remote_sha = self.head
            return _proc(argv, code, err=err)
        if a[:1] == ["ls-remote"]:
            if self.remote_sha is None:
                return _proc(argv, 1, err="no remote")
            return _proc(argv, 0, out=f"{self.remote_sha}\trefs/heads/{a[-1].split('/')[-1]}\n")
        if a == ["credential", "fill"]:
            return _proc(argv, 0, out=self.credential_out)
        return _proc(argv, 0)


def _state_path():
    fd, path = tempfile.mkstemp(prefix="closeout-state-", suffix=".json")
    os.close(fd)
    os.unlink(path)  # let Closeout create it fresh
    return path


class TestClassifyPushError(unittest.TestCase):
    def test_transient_tls(self):
        self.assertIsInstance(classify_push_error("GnuTLS recv error (-110)", 128), TransientError)

    def test_transient_connect(self):
        self.assertIsInstance(classify_push_error("Failed to connect to github.com port 443", 128), TransientError)

    def test_transient_empty_reply(self):
        self.assertIsInstance(classify_push_error("Empty reply from server", 128), TransientError)

    def test_auth(self):
        self.assertIsInstance(classify_push_error("could not read Username for 'https://github.com'", 128), AuthError)

    def test_non_fast_forward(self):
        self.assertIsInstance(classify_push_error("[rejected] (non-fast-forward)", 1), NonFastForwardError)


class TestScanForSecrets(unittest.TestCase):
    def test_detects_github_pat(self):
        hits = scan_for_secrets("token " + "ghp_" + "A" * 32)
        self.assertTrue(any(h["pattern"] == "github_pat" for h in hits))

    def test_hits_do_not_contain_secret_text(self):
        secret = "ghp_" + "A" * 32
        hits = scan_for_secrets(f"x = {secret}")
        self.assertNotIn(secret, repr(hits))

    def test_clean_text(self):
        self.assertEqual(scan_for_secrets("hello world"), [])


class TestAllowlistRequired(unittest.TestCase):
    def test_empty_allowlist_rejected(self):
        with self.assertRaises(ValueError):
            Closeout(repo_path=".", allowlist=[], runner=FakeGit())

    def test_none_allowlist_rejected(self):
        with self.assertRaises(ValueError):
            Closeout(repo_path=".", allowlist=None, runner=FakeGit())

    def test_dot_allowlist_rejected(self):
        with self.assertRaises(ValueError):
            Closeout(repo_path=".", allowlist=["."], runner=FakeGit())


class TestCheckState(unittest.TestCase):
    def test_refuses_main(self):
        c = Closeout(repo_path=".", allowlist=["r"], runner=FakeGit(branch="main"))
        with self.assertRaises(RefusedOperation):
            c.check_state()

    def test_refuses_detached(self):
        c = Closeout(repo_path=".", allowlist=["r"], runner=FakeGit(branch="HEAD"))
        with self.assertRaises(RefusedOperation):
            c.check_state()

    def test_accepts_task_branch(self):
        c = Closeout(repo_path=".", allowlist=["r"], runner=FakeGit(branch="task/infra"))
        self.assertEqual(c.check_state(), "task/infra")


class TestPreflightAndCredential(unittest.TestCase):
    def test_preflight_detects_gcm(self):
        c = Closeout(repo_path=".", allowlist=["r"], runner=FakeGit(
            http_version="HTTP/1.1", credential_helper="!/mnt/c/git-credential-manager.exe"))
        info = c.preflight()
        self.assertEqual(info["http_version"], "HTTP/1.1")
        self.assertTrue(info["gcm"])

    def test_credential_check_never_leaks_password(self):
        c = Closeout(repo_path=".", allowlist=["r"], runner=FakeGit())
        r = c.credential_check()
        self.assertTrue(r["ok"])
        self.assertEqual(r["username"], "aiwebops")
        self.assertNotIn("SUPERSECRET", repr(r))


class TestStagingSafety(unittest.TestCase):
    def test_pre_existing_staged_changes_refused(self):
        f = FakeGit()
        f.staged = ["other-task.md"]  # pre-existing staged change
        c = Closeout(repo_path=".", allowlist=[".ai-collaboration/reports"], runner=f)
        with self.assertRaises(RefusedOperation):
            c.stage_allowlisted([".ai-collaboration/reports/A.md"])

    def test_unlisted_path_refused(self):
        f = FakeGit()
        c = Closeout(repo_path=".", allowlist=[".ai-collaboration/reports"], runner=f)
        with self.assertRaises(RefusedOperation):
            c.stage_allowlisted(["secret.env"])

    def test_allowlisted_path_accepted(self):
        f = FakeGit()
        c = Closeout(repo_path=".", allowlist=[".ai-collaboration/reports"], runner=f)
        staged = c.stage_allowlisted([".ai-collaboration/reports/A.md"])
        self.assertIn(".ai-collaboration/reports/A.md", staged)

    def test_git_add_failure_raises(self):
        f = FakeGit(add_fails=True)
        c = Closeout(repo_path=".", allowlist=["r"], runner=f)
        with self.assertRaises(CloseoutError):
            c.stage_allowlisted(["r.md"])


class TestPushWithRetry(unittest.TestCase):
    def test_retries_transient_then_succeeds(self):
        f = FakeGit()
        f.push_script = [(128, "GnuTLS recv error (-110)"), (0, "")]
        c = Closeout(repo_path=".", allowlist=["r"], runner=f, backoff=(0,))
        attempts = c.push_with_retry("task/x")
        self.assertEqual(attempts[0]["result"], "TransientError")
        self.assertEqual(attempts[1]["result"], "success")

    def test_auth_stops_without_retry(self):
        f = FakeGit()
        f.push_script = [(128, "could not read Username")]
        c = Closeout(repo_path=".", allowlist=["r"], runner=f, backoff=(0, 0, 0))
        with self.assertRaises(AuthError):
            c.push_with_retry("task/x")
        self.assertEqual(len(f.push_script), 0)

    def test_transient_exhausted_preserves_state(self):
        f = FakeGit()
        f.push_script = [(128, "Empty reply from server"), (128, "GnuTLS recv error")]
        c = Closeout(repo_path=".", allowlist=["r"], runner=f, backoff=(0,))
        with self.assertRaises(TransientError):
            c.push_with_retry("task/x")


class TestRunWorkflow(unittest.TestCase):
    def _mk(self, f, allowlist=None, state_path=None):
        return Closeout(repo_path=".", allowlist=allowlist or ["r.md"],
                        runner=f, state_path=state_path or _state_path())

    def test_success_synced(self):
        f = FakeGit(branch="task/infra")
        c = self._mk(f)
        r = c.run("T-001", "msg", files_to_stage=["r.md"], push=True)
        self.assertEqual(r.status, "SYNCED")
        self.assertEqual(r.remote_sha, r.local_sha)

    def test_push_auth_failure_preserves_commit_and_sync_pending(self):
        f = FakeGit(branch="task/infra")
        f.push_script = [(128, "could not read Username")]
        c = self._mk(f)
        r = c.run("T-001", "msg", files_to_stage=["r.md"], push=True)
        self.assertEqual(r.status, "SYNC_PENDING")
        self.assertEqual(len(f.commits), 1)
        self.assertTrue(r.local_sha)

    def test_no_changes_no_empty_commit(self):
        f = FakeGit(branch="task/infra")
        c = self._mk(f)
        r = c.run("T-001", "msg", files_to_stage=[], push=False)
        self.assertEqual(len(f.commits), 0)

    def test_secret_scan_blocks_commit(self):
        f = FakeGit(branch="task/infra")
        f.staged_content = "x = " + "ghp_" + "A" * 32 + "\n"
        c = self._mk(f)
        r = c.run("T-001", "msg", files_to_stage=["r.md"], push=False)
        self.assertEqual(r.status, "BLOCKED")
        self.assertEqual(len(f.commits), 0)

    def test_rerun_is_idempotent_no_duplicate_commit(self):
        f = FakeGit(branch="task/infra")
        state_path = _state_path()
        c = self._mk(f, state_path=state_path)
        r1 = c.run("T-001", "msg", files_to_stage=["r.md"], push=True)
        self.assertEqual(r1.status, "SYNCED")
        n_commits = len(f.commits)
        n_pushes_expected = 1
        # Re-run with same task id: must short-circuit.
        r2 = c.run("T-001", "msg2", files_to_stage=[], push=True)
        self.assertTrue(r2.already_synced)
        self.assertEqual(r2.status, "SYNCED")
        self.assertEqual(len(f.commits), n_commits)


class TestGitEnvNonInteractive(unittest.TestCase):
    def test_git_run_sets_prompt_off_and_gcm_never(self):
        captured = {}

        def fake_runner(args, **kwargs):
            captured["env"] = kwargs.get("env", {})
            return _proc(args, 0)

        from runner.closeout import Git
        g = Git(repo_path=".", runner=fake_runner)
        g.run(["rev-parse", "HEAD"])
        self.assertEqual(captured["env"].get("GIT_TERMINAL_PROMPT"), "0")
        self.assertEqual(captured["env"].get("GCM_INTERACTIVE"), "never")


if __name__ == "__main__":
    unittest.main()
