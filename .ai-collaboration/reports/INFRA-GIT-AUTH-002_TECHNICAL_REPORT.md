# INFRA-GIT-AUTH-002 — Technical Report

- Task ID: `INFRA-GIT-AUTH-002`
- Updated at: 2026-12-30 (CST)

## 1. Review issues addressed (1–10)

| # | Review issue | Implementation |
|---|---|---|
| 1 | GCM must be truly non-interactive | `Git.run` sets `GCM_INTERACTIVE=never` in addition to `GIT_TERMINAL_PROMPT=0` |
| 2 | Allowlist must be explicit; no default `"."` | `Closeout.__init__` requires a non-empty allowlist and rejects `"."`/empty entries; CLI `--allowlist` is `required=True` |
| 3 | Check all `add`/`commit`/`push` exit codes | `Git.add` now raises on non-zero; `commit` and `push` already checked; `diff --cached` failures raise |
| 4 | Isolate pre-existing staged changes | `check_staging_clean()` refuses to run if staged files exist before this closeout |
| 5 | Real WSL2 GitHub push integration test | `tests/test_integration_wsl2.py` — real credential fill (always in WSL2) + opt-in real push (`RUN_WSL2_PUSH_TEST=1`) that pushes HEAD to a throwaway branch and verifies the remote SHA |
| 6 | Integrate into Pi task-end lifecycle | `python -m runner closeout` is the explicit lifecycle hook; state marker makes it once-per-task |
| 7 | Each task closes out exactly once | local state file `.closeout-state*.json`; a task already `SYNCED` short-circuits with `already_synced=True` |
| 8 | Simulate network/auth/interruption recovery | offline tests cover transient retry, auth stop, transient exhaustion, and interrupted-push retry |
| 9 | Failure never deletes/overwrites local commits | no reset/rebase/clean/force-push anywhere; failed push leaves the commit and reports `SYNC_PENDING` |
| 10 | Complete report, new branch, commit+push, verify SHA | this report set; branch `task/infra-git-auth-002`; remote SHA verification in CLOSEOUT |

## 2. Key behavioral changes vs 001

- `Closeout(repo_path, allowlist, ...)` — `allowlist` is now a required
  positional argument; passing `[]`/`None`/`["."]` raises `ValueError`.
- `stage_allowlisted` first calls `check_staging_clean()`; any staged file that
  predates the run aborts with `RefusedOperation`.
- `run()` consults the local state marker before doing any git work; a task that
  is already `SYNCED` returns immediately (no commit, no push, no duplicate).
- `CloseoutResult` gains `already_synced: bool`.

## 3. Idempotency state file

- Path: `<repo>/.closeout-state.json` (gitignored, best-effort, never blocks).
- Shape: `{"<task_id>": {"status": "SYNCED", "sha": "<local_sha>"}}`.
- Only `SYNCED` short-circuits; `SYNC_PENDING` allows a retry (the commit is
  already preserved, so the retry does not duplicate it).

## 4. Real push integration test

- `TestWSL2RealEnvironment` (runs in WSL2): real `git credential fill` with
  `GCM_INTERACTIVE=never`; asserts `username=aiwebops` and password presence
  without ever printing the password.
- `TestWSL2RealPush` (opt-in): `git push origin <sha>:refs/heads/test/wsl-github-auth-002`
  from the primary checkout (no branch switch), then `ls-remote` SHA equality.
  Observed result: **passed**, remote branch `test/wsl-github-auth-002` created.

## 5. Files changed

- `runner/closeout.py`, `runner/__main__.py`, `runner/__init__.py`
- `tests/test_closeout.py`, `tests/test_integration_wsl2.py`
- `.gitignore`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-002_*.md` (+ JSON)
