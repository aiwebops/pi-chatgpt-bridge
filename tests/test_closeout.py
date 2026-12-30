"""Tests for runner.closeout (fully offline; no real git, no network)."""

import subprocess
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
                 credential_helper="!/mnt/c/gcm.exe"):
        self.branch = branch
        self.head = head
        self.http_version = http_version
        self.credential_helper = credential_helper
        self.staged = []           # staged file paths
        self.staged_content = ""   # content of `git diff --cached`
        self.remote_sha = None     # what ls-remote returns
        self.push_script = []      # list of (returncode, stderr) consumed in order
        self.commits = []          # messages committed
        self.adds = []             # paths passed to git add
        self.credential_out = "username=aiwebops\npassword=SUPERSECRET\n"

    def __call__(self, args, **kwargs):
        argv = list(args)
        # env assertions live in dedicated tests; here we just behave.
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
        if a == ["status", "--porcelain"]:
            return _proc(argv, 0, out="")
        if a == ["diff", "--cached", "--name-only"]:
            return _proc(argv, 0, out="\n".join(self.staged))
        if a == ["diff", "--cached"]:
            return _proc(argv, 0, out=self.staged_content)
        if a[:2] == ["add", "--"]:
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


class TestClassifyPushError(unittest.TestCase):
    def test_transient_tls(self):
        err = classify_push_error("GnuTLS recv error (-110)", 128)
        self.assertIsInstance(err, TransientError)

    def test_transient_connect(self):
        err = classify_push_error("Failed to connect to github.com port 443", 128)
        self.assertIsInstance(err, TransientError)

    def test_transient_empty_reply(self):
        err = classify_push_error("Empty reply from server", 128)
        self.assertIsInstance(err, TransientError)

    def test_auth(self):
        err = classify_push_error("could not read Username for 'https://github.com'", 128)
        self.assertIsInstance(err, AuthError)

    def test_auth_403(self):
        err = classify_push_error("remote: Permission to repo denied. 403", 1)
        self.assertIsInstance(err, AuthError)

    def test_non_fast_forward(self):
        err = classify_push_error("[rejected] (non-fast-forward)", 1)
        self.assertIsInstance(err, NonFastForwardError)

    def test_generic(self):
        err = classify_push_error("something weird", 1)
        self.assertIsInstance(err, CloseoutError)
        self.assertNotIsInstance(err, TransientError)


class TestScanForSecrets(unittest.TestCase):
    def test_detects_github_pat(self):
        hits = scan_for_secrets("token " + "ghp_" + "A" * 32)
        self.assertTrue(any(h["pattern"] == "github_pat" for h in hits))

    def test_hits_do_not_contain_secret_text(self):
        secret = "ghp_" + "A" * 32
        hits = scan_for_secrets(f"x = {secret}")
        blob = repr(hits)
        self.assertNotIn(secret, blob)

    def test_clean_text(self):
        self.assertEqual(scan_for_secrets("hello world"), [])


class TestCheckState(unittest.TestCase):
    def test_refuses_main(self):
        c = Closeout(repo_path=".", runner=FakeGit(branch="main"))
        with self.assertRaises(RefusedOperation):
            c.check_state()

    def test_refuses_detached(self):
        c = Closeout(repo_path=".", runner=FakeGit(branch="HEAD"))
        with self.assertRaises(RefusedOperation):
            c.check_state()

    def test_accepts_task_branch(self):
        c = Closeout(repo_path=".", runner=FakeGit(branch="task/infra"))
        self.assertEqual(c.check_state(), "task/infra")


class TestPreflightAndCredential(unittest.TestCase):
    def test_preflight_reads_config(self):
        c = Closeout(repo_path=".", runner=FakeGit(http_version="HTTP/1.1",
                                                   credential_helper="!/mnt/c/gcm.exe"))
        info = c.preflight()
        self.assertEqual(info["http_version"], "HTTP/1.1")
        self.assertIn("gcm.exe", info["credential_helper"])

    def test_credential_check_never_leaks_password(self):
        c = Closeout(repo_path=".", runner=FakeGit())
        r = c.credential_check()
        self.assertTrue(r["ok"])
        self.assertEqual(r["username"], "aiwebops")
        self.assertNotIn("SUPERSECRET", repr(r))

    def test_credential_missing(self):
        f = FakeGit()
        f.credential_out = "protocol=https\nhost=github.com\n\n"
        c = Closeout(repo_path=".", runner=f)
        r = c.credential_check()
        self.assertFalse(r["ok"])


class TestPushWithRetry(unittest.TestCase):
    def test_retries_transient_then_succeeds(self):
        f = FakeGit()
        f.push_script = [
            (128, "GnuTLS recv error (-110)"),
            (0, ""),
        ]
        c = Closeout(repo_path=".", runner=f, backoff=(0,))
        attempts = c.push_with_retry("task/x")
        self.assertEqual(attempts[0]["result"], "TransientError")
        self.assertEqual(attempts[1]["result"], "success")

    def test_auth_stops_without_retry(self):
        f = FakeGit()
        f.push_script = [(128, "could not read Username")]
        c = Closeout(repo_path=".", runner=f, backoff=(0, 0, 0))
        with self.assertRaises(AuthError):
            c.push_with_retry("task/x")
        self.assertEqual(len(f.push_script), 0)  # only one attempt consumed

    def test_non_fast_forward_stops(self):
        f = FakeGit()
        f.push_script = [(1, "[rejected] (non-fast-forward)")]
        c = Closeout(repo_path=".", runner=f)
        with self.assertRaises(NonFastForwardError):
            c.push_with_retry("task/x")


class TestStageAllowlisted(unittest.TestCase):
    def test_allowlist_blocks_unlisted(self):
        f = FakeGit()
        c = Closeout(repo_path=".", runner=f, allowlist=[".ai-collaboration/reports"])
        with self.assertRaises(RefusedOperation):
            c.stage_allowlisted(["secret.env"])

    def test_allowlist_accepts_listed(self):
        f = FakeGit()
        c = Closeout(repo_path=".", runner=f, allowlist=[".ai-collaboration/reports"])
        staged = c.stage_allowlisted([".ai-collaboration/reports/A.md"])
        self.assertIn(".ai-collaboration/reports/A.md", staged)

    def test_unrelated_files_not_staged(self):
        f = FakeGit()
        c = Closeout(repo_path=".", runner=f, allowlist=[".ai-collaboration/reports"])
        c.stage_allowlisted([".ai-collaboration/reports/A.md"])
        self.assertNotIn("unrelated.txt", f.staged)


class TestRunWorkflow(unittest.TestCase):
    def _closeout(self, f, allowlist=None):
        return Closeout(repo_path=".", runner=f, allowlist=allowlist or ["."])

    def test_success_synced(self):
        f = FakeGit(branch="task/infra")
        c = self._closeout(f)
        r = c.run("T-001", "msg", files_to_stage=["r.md"], push=True)
        self.assertEqual(r.status, "SYNCED")
        self.assertTrue(r.local_sha)
        self.assertEqual(r.remote_sha, r.local_sha)

    def test_push_auth_failure_preserves_commit_and_sync_pending(self):
        f = FakeGit(branch="task/infra")
        f.push_script = [(128, "could not read Username")]
        c = self._closeout(f)
        r = c.run("T-001", "msg", files_to_stage=["r.md"], push=True)
        self.assertEqual(r.status, "SYNC_PENDING")
        self.assertEqual(len(f.commits), 1)  # local commit preserved
        self.assertTrue(r.local_sha)

    def test_no_changes_no_empty_commit(self):
        f = FakeGit(branch="task/infra")
        c = self._closeout(f)
        r = c.run("T-001", "msg", files_to_stage=[], push=False)
        self.assertEqual(len(f.commits), 0)  # no empty commit
        self.assertEqual(r.status, "SYNC_PENDING")

    def test_secret_scan_blocks_commit(self):
        f = FakeGit(branch="task/infra")
        f.staged_content = "x = " + "ghp_" + "A" * 32 + "\n"
        c = self._closeout(f)
        r = c.run("T-001", "msg", files_to_stage=["r.md"], push=False)
        self.assertEqual(r.status, "BLOCKED")
        self.assertEqual(len(f.commits), 0)

    def test_rerun_no_duplicate_commit(self):
        f = FakeGit(branch="task/infra")
        c = self._closeout(f)
        c.run("T-001", "msg", files_to_stage=["r.md"], push=False)
        first_commits = len(f.commits)
        # second run has nothing new to stage (staged list was cleared after commit)
        c.run("T-001", "msg2", files_to_stage=[], push=False)
        self.assertEqual(len(f.commits), first_commits)


class TestGitEnvNonInteractive(unittest.TestCase):
    def test_git_run_sets_terminal_prompt_off(self):
        captured = {}

        def fake_runner(args, **kwargs):
            captured["env"] = kwargs.get("env", {})
            return _proc(args, 0)

        from runner.closeout import Git
        g = Git(repo_path=".", runner=fake_runner)
        g.run(["rev-parse", "HEAD"])
        self.assertEqual(captured["env"].get("GIT_TERMINAL_PROMPT"), "0")


if __name__ == "__main__":
    unittest.main()
