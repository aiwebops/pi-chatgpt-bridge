"""Pi Runner — automatic GitHub session closeout (hardened).

Security hardening over INFRA-GIT-AUTH-001:

- GCM runs in forced non-interactive mode (``GCM_INTERACTIVE=never``) in
  addition to ``GIT_TERMINAL_PROMPT=0``.
- The allowlist is mandatory and explicit; ``"."`` is rejected as too broad.
- Every ``git add`` / ``commit`` / ``push`` exit code is checked.
- Pre-existing staged changes are refused so other tasks' files are never mixed.
- A local state marker makes closeout idempotent: a completed task is closed
  out exactly once (re-runs short-circuit and never duplicate a commit/push).
- No reset/rebase/clean/force-push is ever issued; a failed push always
  preserves the local commit.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple


# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------

class CloseoutError(Exception):
    """Base error for the closeout workflow."""


class RefusedOperation(CloseoutError):
    """A safety rule refused the requested operation."""


class TransientError(CloseoutError):
    """A transient network/TLS failure that may be retried."""


class AuthError(CloseoutError):
    """An authentication/permission failure. Never retried as network error."""


class NonFastForwardError(CloseoutError):
    """A non-fast-forward / branch-protection rejection. Never retried."""


class NoChangesError(CloseoutError):
    """There is nothing to commit."""


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def is_wsl() -> bool:
    for path in ("/proc/version", "/proc/sys/kernel/osrelease"):
        try:
            if "microsoft" in Path(path).read_text(encoding="utf-8").lower():
                return True
        except OSError:
            continue
    return False


_SECRET_PATTERNS: Dict[str, str] = {
    "github_pat": r"ghp_[A-Za-z0-9]{20,}",
    "github_fine_grained": r"github_pat_[A-Za-z0-9_]{20,}",
    "openai_key": r"sk-[A-Za-z0-9_-]{20,}",
    "aws_access_key": r"AKIA[0-9A-Z]{16}",
    "private_key": r"-----BEGIN (RSA|EC|OPENSSH|DSA) PRIVATE KEY-----",
    "generic_token": r"(?i)\b(token|api[_-]?key|secret|password)\b\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{16,}",
    "bearer": r"(?i)bearer\s+[A-Za-z0-9_\-\.]{20,}",
}


def scan_for_secrets(text: str) -> List[Dict[str, object]]:
    hits: List[Dict[str, object]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        for name, pattern in _SECRET_PATTERNS.items():
            if re.search(pattern, line):
                hits.append({"pattern": name, "line": line_no})
    return hits


def classify_push_error(stderr: str, returncode: int) -> CloseoutError:
    lower = (stderr or "").lower()
    if any(k in lower for k in (
        "authentication failed", "could not read username", "could not read password",
        "403", "401", "access denied", "permission denied", "invalid credentials",
    )):
        return AuthError(f"push authentication/permission failure: {stderr.strip()[:200]}")
    if any(k in lower for k in (
        "non-fast-forward", "fetch first", "[rejected]", "stale info",
        "protected branch", "required status check",
    )):
        return NonFastForwardError(f"push rejected (non-fast-forward/protected): {stderr.strip()[:200]}")
    if any(k in lower for k in (
        "gnutls", "tls", "could not resolve host", "failed to connect",
        "couldn't connect", "connection timed out", "connection reset",
        "recv error", "network is unreachable", "temporarily unavailable",
        "early eof", "broken pipe", "empty reply",
    )):
        return TransientError(f"transient network/tls failure: {stderr.strip()[:200]}")
    return CloseoutError(f"push failed (exit {returncode}): {stderr.strip()[:200]}")


# --------------------------------------------------------------------------
# Git wrapper
# --------------------------------------------------------------------------

RunnerFn = Callable[..., subprocess.CompletedProcess]


class Git:
    """Minimal git wrapper. All calls are non-interactive for both git and GCM."""

    def __init__(self, repo_path: str, runner: Optional[RunnerFn] = None) -> None:
        self.repo_path = str(repo_path)
        self._runner = runner or subprocess.run

    def run(self, args: List[str], input_text: Optional[str] = None,
            env_extra: Optional[Dict[str, str]] = None,
            timeout: int = 60) -> subprocess.CompletedProcess:
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"  # force GCM into non-interactive mode
        if env_extra:
            env.update(env_extra)
        return self._runner(
            ["git"] + list(args),
            cwd=self.repo_path,
            capture_output=True,
            text=True,
            input=input_text,
            env=env,
            timeout=timeout,
        )

    def config_get(self, key: str) -> Optional[str]:
        proc = self.run(["config", "--get", key])
        if proc.returncode != 0:
            return None
        return proc.stdout.strip()

    def current_branch(self) -> Optional[str]:
        proc = self.run(["rev-parse", "--abbrev-ref", "HEAD"])
        if proc.returncode != 0:
            return None
        return proc.stdout.strip()

    def is_detached(self) -> bool:
        return self.current_branch() == "HEAD"

    def head_sha(self) -> Optional[str]:
        proc = self.run(["rev-parse", "HEAD"])
        return proc.stdout.strip() if proc.returncode == 0 else None

    def diff_cached_names(self) -> List[str]:
        proc = self.run(["diff", "--cached", "--name-only"])
        if proc.returncode != 0:
            raise CloseoutError(f"git diff --cached failed: {proc.stderr.strip()[:200]}")
        return [ln for ln in proc.stdout.splitlines() if ln]

    def diff_cached(self) -> str:
        proc = self.run(["diff", "--cached"])
        if proc.returncode != 0:
            raise CloseoutError(f"git diff --cached failed: {proc.stderr.strip()[:200]}")
        return proc.stdout

    def add(self, paths: List[str]) -> None:
        proc = self.run(["add", "--"] + paths)
        if proc.returncode != 0:
            raise CloseoutError(f"git add failed (exit {proc.returncode}): {proc.stderr.strip()[:200]}")

    def commit(self, message: str) -> None:
        proc = self.run(["commit", "-m", message])
        if proc.returncode != 0:
            raise CloseoutError(f"git commit failed (exit {proc.returncode}): {proc.stderr.strip()[:200]}")

    def push(self, remote: str, branch: str) -> subprocess.CompletedProcess:
        return self.run(
            ["-c", "http.version=HTTP/1.1", "push", remote, branch],
            timeout=180,
        )

    def ls_remote_sha(self, remote: str, branch: str) -> Optional[str]:
        proc = self.run(["ls-remote", remote, f"refs/heads/{branch}"])
        if proc.returncode != 0:
            return None
        parts = proc.stdout.split()
        return parts[0] if parts else None


# --------------------------------------------------------------------------
# Closeout workflow
# --------------------------------------------------------------------------

@dataclass
class CloseoutResult:
    task_id: str
    status: str  # "SYNCED" | "SYNC_PENDING" | "BLOCKED"
    already_synced: bool = False
    branch: str = ""
    base_commit: str = ""
    local_sha: str = ""
    remote_sha: str = ""
    files_changed: List[str] = field(default_factory=list)
    tests: List[Dict[str, str]] = field(default_factory=list)
    secret_scan_hits: List[Dict[str, object]] = field(default_factory=list)
    push_attempts: List[Dict[str, str]] = field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""
    wsl: bool = False
    credential_helper: str = ""
    http_version: str = ""
    error: str = ""

    def to_dict(self) -> dict:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "already_synced": self.already_synced,
            "branch": self.branch,
            "base_commit": self.base_commit,
            "local_sha": self.local_sha,
            "remote_sha": self.remote_sha,
            "files_changed": self.files_changed,
            "tests": self.tests,
            "secret_scan_hits": self.secret_scan_hits,
            "push_attempts": self.push_attempts,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "wsl": self.wsl,
            "credential_helper": self.credential_helper,
            "http_version": self.http_version,
            "error": self.error,
        }


class Closeout:
    """Run the end-of-task closeout workflow exactly once per task."""

    def __init__(
        self,
        repo_path: str,
        allowlist: List[str],
        remote: str = "origin",
        branch: Optional[str] = None,
        runner: Optional[RunnerFn] = None,
        backoff: Tuple[float, ...] = (10.0, 30.0, 60.0, 120.0),
        state_path: Optional[str] = None,
    ) -> None:
        if not allowlist:
            raise ValueError("allowlist must be explicitly provided (non-empty)")
        for entry in allowlist:
            if entry.strip() in ("", "."):
                raise ValueError(
                    f"allowlist entry {entry!r} is too broad; provide explicit paths only"
                )
        self.allowlist = [e.replace("\\", "/").rstrip("/") for e in allowlist]
        self.git = Git(repo_path, runner=runner)
        self.remote = remote
        self.branch = branch
        self.backoff = backoff
        self.state_path = state_path or str(Path(repo_path) / ".closeout-state.json")

    # -- preflight ---------------------------------------------------------
    def preflight(self) -> Dict[str, object]:
        helper = self.git.config_get("credential.helper") or ""
        return {
            "wsl": is_wsl(),
            "http_version": self.git.config_get("http.version") or "",
            "credential_helper": helper,
            "gcm": "git-credential-manager" in helper.lower(),
        }

    def credential_check(self) -> Dict[str, object]:
        """Non-interactive credential probe. Password is NEVER returned/logged."""
        proc = self.git.run(
            ["credential", "fill"], input_text="protocol=https\nhost=github.com\n\n"
        )
        if proc.returncode != 0:
            return {"ok": False, "username": None, "reason": "credential fill failed"}
        out = proc.stdout
        m = re.search(r"(?m)^username=(.*)$", out)
        username = m.group(1).strip() if m else None
        has_password = "password=" in out
        return {"ok": bool(username and has_password), "username": username,
                "reason": "" if (username and has_password) else "no stored credential"}

    # -- state check -------------------------------------------------------
    def check_state(self) -> str:
        branch = self.branch or self.git.current_branch()
        if branch == "HEAD" or self.git.is_detached():
            raise RefusedOperation("refusing to run on a detached HEAD")
        if branch == "main":
            raise RefusedOperation("refusing to run on main")
        if not branch:
            raise RefusedOperation("could not determine current branch")
        return branch

    # -- staging -----------------------------------------------------------
    def check_staging_clean(self) -> None:
        existing = self.git.diff_cached_names()
        if existing:
            raise RefusedOperation(
                f"pre-existing staged changes detected; refusing to mix: {existing}"
            )

    def _allowed(self, path: str) -> bool:
        norm = path.replace("\\", "/").rstrip("/")
        for allowed in self.allowlist:
            if norm == allowed or norm.startswith(allowed + "/"):
                return True
        return False

    def stage_allowlisted(self, paths: List[str]) -> List[str]:
        if not paths:
            return []
        self.check_staging_clean()
        for p in paths:
            if not self._allowed(p):
                raise RefusedOperation(f"path not in allowlist: {p}")
        self.git.add(paths)
        staged = self.git.diff_cached_names()
        for name in staged:
            if not self._allowed(name):
                raise RefusedOperation(f"unexpected staged path: {name}")
        return staged

    def commit(self, message: str) -> Optional[str]:
        staged = self.git.diff_cached_names()
        if not staged:
            raise NoChangesError("no staged changes; refusing to create an empty commit")
        self.git.commit(message)
        return self.git.head_sha()

    # -- push + verify -----------------------------------------------------
    def push_with_retry(self, branch: str) -> List[Dict[str, str]]:
        attempts: List[Dict[str, str]] = []
        last_error: CloseoutError = CloseoutError("no attempt made")
        delays = list(self.backoff) + [None]
        for i, delay in enumerate(delays, 1):
            proc = self.git.push(self.remote, branch)
            if proc.returncode == 0:
                attempts.append({"attempt": str(i), "result": "success"})
                return attempts
            err = classify_push_error(proc.stderr, proc.returncode)
            attempts.append({"attempt": str(i), "result": type(err).__name__,
                             "detail": str(err)[:200]})
            if not isinstance(err, TransientError):
                raise err
            last_error = err
            if delay is not None and i <= len(self.backoff):
                time.sleep(delay)
        raise last_error

    def verify_remote_sha(self, branch: str, local_sha: str) -> Optional[str]:
        return self.git.ls_remote_sha(self.remote, branch)

    # -- state marker (idempotency) ---------------------------------------
    def _load_state(self) -> Dict[str, dict]:
        try:
            return json.loads(Path(self.state_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_state(self, state: Dict[str, dict]) -> None:
        try:
            Path(self.state_path).parent.mkdir(parents=True, exist_ok=True)
            Path(self.state_path).write_text(json.dumps(state, indent=2), encoding="utf-8")
        except OSError:
            pass  # local state is best-effort; never blocks the workflow

    # -- full workflow -----------------------------------------------------
    def run(
        self,
        task_id: str,
        commit_message: str,
        files_to_stage: List[str],
        tests: Optional[List[Dict[str, str]]] = None,
        push: bool = True,
    ) -> CloseoutResult:
        result = CloseoutResult(task_id=task_id, status="BLOCKED")
        result.started_at = _now_iso()
        result.wsl = is_wsl()
        result.http_version = self.git.config_get("http.version") or ""
        result.credential_helper = self.git.config_get("credential.helper") or ""
        result.tests = tests or []
        result.base_commit = self.git.head_sha() or ""

        # Idempotency: a task already closed out must not run again.
        state = self._load_state()
        if state.get(task_id, {}).get("status") == "SYNCED":
            result.status = "SYNCED"
            result.already_synced = True
            result.local_sha = self.git.head_sha() or ""
            result.remote_sha = result.local_sha
            result.finished_at = _now_iso()
            return result

        try:
            branch = self.check_state()
            result.branch = branch

            staged = self.stage_allowlisted(files_to_stage)
            if staged:
                secret_hits = scan_for_secrets(self.git.diff_cached())
                result.secret_scan_hits = secret_hits
                if secret_hits:
                    raise RefusedOperation(
                        f"secret scan found {len(secret_hits)} potential match(es); aborting"
                    )
            result.files_changed = staged

            try:
                local_sha = self.commit(commit_message)
                result.local_sha = local_sha or ""
            except NoChangesError:
                result.local_sha = self.git.head_sha() or ""
                local_sha = result.local_sha

            if not push:
                result.status = "SYNC_PENDING"
                result.finished_at = _now_iso()
                state[task_id] = {"status": result.status, "sha": result.local_sha}
                self._save_state(state)
                return result

            try:
                attempts = self.push_with_retry(branch)
                result.push_attempts = attempts
                remote_sha = self.verify_remote_sha(branch, result.local_sha)
                result.remote_sha = remote_sha or ""
                if remote_sha == result.local_sha:
                    result.status = "SYNCED"
                else:
                    result.status = "SYNC_PENDING"
                    result.error = "remote SHA does not match local commit"
            except (TransientError, AuthError, NonFastForwardError, CloseoutError) as exc:
                result.push_attempts.append(
                    {"attempt": "final", "result": type(exc).__name__, "detail": str(exc)[:200]}
                )
                result.status = "SYNC_PENDING"
                result.error = str(exc)
        except (RefusedOperation, CloseoutError) as exc:
            result.status = "BLOCKED"
            result.error = str(exc)

        # Record local state (best-effort). The local commit is never discarded.
        state[task_id] = {"status": result.status, "sha": result.local_sha}
        self._save_state(state)

        result.finished_at = _now_iso()
        return result


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
