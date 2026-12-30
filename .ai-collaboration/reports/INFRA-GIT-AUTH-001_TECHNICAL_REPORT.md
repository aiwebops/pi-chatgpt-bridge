# INFRA-GIT-AUTH-001 — Technical Report

- Task ID: `INFRA-GIT-AUTH-001`
- Updated at: 2026-12-30 (CST)

## 1. Purpose

Integrate the verified WSL2 → Windows Git Credential Manager → GitHub push path
into a safe, idempotent, end-of-task closeout hook for the Pi Runner.

## 2. Verified environment (observed)

| Item | Value |
|---|---|
| WSL2 | `uname -r` → `5.15.146.1-microsoft-standard-WSL2` |
| `origin` remote | `https://github.com/aiwebops/pi-chatgpt-bridge.git` |
| `http.version` (local) | `HTTP/1.1` |
| credential helper (global) | `!"/mnt/c/Program Files/Git Credential Manager/git-credential-manager.exe"` |
| GCM executable | present, executable (31,178,088 bytes) |
| Credential probe (primary checkout) | `username=aiwebops`, password present (redacted) |

## 3. Implementation

### `runner/closeout.py`
- `is_wsl()` — read-only WSL detection via `/proc/version`.
- `scan_for_secrets(text)` — returns pattern+line hits WITHOUT the matched secret text.
- `classify_push_error(stderr, code)` — classifies push failures into
  `TransientError` (network/TLS), `AuthError`, `NonFastForwardError`, or generic.
- `Git` — git wrapper; every call sets `GIT_TERMINAL_PROMPT=0`.
- `Closeout`:
  - `preflight()` — WSL2 / HTTP/1.1 / credential-helper readout (no secrets).
  - `credential_check()` — non-interactive `git credential fill`; returns only
    `ok` + `username`, never the password.
  - `check_state()` — refuses `main` and detached HEAD.
  - `stage_allowlisted(paths)` — stages only allowlisted paths; re-verifies the
    staged set; never `git add .`.
  - `commit(message)` — refuses an empty commit; never amends.
  - `push_with_retry(branch)` — HTTP/1.1 push with bounded backoff
    (10s/30s/60s/120s) retrying **only** `TransientError`; auth/NFF errors stop
    immediately; never force-push.
  - `verify_remote_sha(branch, local)` — `git ls-remote` SHA equality check.
  - `run(...)` — full workflow returning a `CloseoutResult`
    (`SYNCED` / `SYNC_PENDING` / `BLOCKED`).

### `runner/__main__.py`
- CLI `python -m runner closeout --task-id ... --message ... --file ... [--no-push] [--json]`.

## 4. Error classification details

- Retryable (transient): `gnutls`, `tls`, `could not resolve host`,
  `failed to connect`, `connection timed out/reset`, `recv error`, `early eof`,
  `broken pipe`, `network is unreachable`.
- Stop (auth): `authentication failed`, `could not read username/password`,
  `403`, `401`, `access denied`, `permission denied`.
- Stop (non-fast-forward): `non-fast-forward`, `fetch first`, `[rejected]`,
  `stale info`, `protected branch`, `required status check`.

## 5. Known limitation (GCM + worktrees)

GCM runs as a Windows executable; when git (WSL) invokes it from a linked
worktree, GCM's internal Windows `git` cannot resolve the worktree `.git` file
(which points to `/mnt/...`). Consequently credential retrieval/push via GCM
succeeds from the **primary checkout** but fails from a **linked worktree**. The
closeout push for this task is therefore executed from the primary checkout; the
module reports the credential state honestly in either location.

## 6. Files changed

- `runner/__init__.py`, `runner/__main__.py`, `runner/closeout.py`
- `tests/__init__.py`, `tests/test_closeout.py`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-001_*.md`
