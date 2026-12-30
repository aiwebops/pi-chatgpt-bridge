# INFRA-GIT-AUTH-001 — Automatic GitHub Session Closeout

- Status: QUEUED
- Priority: HIGH
- Source of truth: this task file on `main`
- Execution branch: `task/infra-git-auth-001` (create from freshly fetched `origin/main`)
- Scope: integrate the already verified WSL2 → Windows Git Credential Manager → GitHub push path into the Pi Runner.
- Approval: The operator has approved resolving GitHub authentication and automating task-end report synchronization. This does **not** authorize merging PRs, pushing directly to `main`, destructive cleanup, or unattended long-running project work.

## Verified environment evidence

The operator verified:
- WSL2 can execute Windows GCM 3.0.2.
- Git credential helper works using:
  `!"/mnt/c/Program Files/Git Credential Manager/git-credential-manager.exe"`
- `git credential fill` returned a GitHub credential for account `aiwebops` (secret was not shared).
- WSL2 push succeeded with:
  `git -c http.version=HTTP/1.1 push -u origin test/wsl-github-auth`
- Local repository config was set:
  `git config --local http.version HTTP/1.1`
- Local HEAD and remote `test/wsl-github-auth` both resolved to:
  `e2852e6f7e1233fb7ba6bb43904311971c90b2d0`
- A subsequent non-interactive push returned `Everything up-to-date`.

Treat this as a verified successful push path, but still test it from the actual Pi Runner process/environment.

## Objectives

1. Make task closeout reliably write progress, technical, and test reports to the task's designated report paths.
2. Update the task ledger/status only after verifying the actual task result.
3. Run secret scanning and a strict changed-file allowlist before staging.
4. Create a commit on the current task branch; never stage with an unrestricted `git add .`.
5. Push non-interactively using the configured Windows GCM helper and HTTP/1.1.
6. Verify the remote branch SHA equals the local commit SHA.
7. Record the result in a session closeout report.
8. Make the workflow safe to rerun without duplicate commits or lost work.

## Required implementation

### A. Git/auth preflight

- Detect WSL2 and confirm the configured credential helper is executable.
- Confirm `git config --local http.version` is `HTTP/1.1` for this repository.
- Use a non-interactive credential check without printing or logging credentials.
- Never call `git credential fill` in a way that exposes stdout in logs or reports.
- Never store PATs, passwords, OAuth tokens, or credential output in repository files, environment dumps, or logs.
- Do not change global Git identity or credential settings from the runner.

### B. Closeout and commit safety

- Require a clean understanding of branch, upstream, HEAD, and worktree state before modifying Git.
- Refuse to operate if the current branch is `main`, detached HEAD, or an unexpected branch.
- Refuse if another process/worktree is actively modifying the same checkout.
- Stage only explicit allowlisted report/config/code paths for this task.
- Preserve unrelated modified and untracked files.
- Run tests and secret scanning before commit.
- If no diff exists, do not create an empty commit.
- Never amend or rewrite existing commits automatically.

### C. Push and retry

- Use `GIT_TERMINAL_PROMPT=0` and non-interactive GCM mode.
- Use HTTP/1.1.
- Retry only transient network/TLS failures, with bounded exponential backoff (for example 10s, 30s, 60s, 120s).
- Do not retry authentication failures, permission errors, non-fast-forward errors, or branch protection failures as if they were network errors.
- Never use force push, force-with-lease, or push to `main`.
- After push, query the remote branch ref and verify its SHA equals the local pushed commit.
- If push cannot complete, keep the local commit and mark `SYNC_PENDING`; do not discard, reset, or rebase automatically.

### D. Session closeout

Produce a machine-readable closeout record and a Markdown report containing:
- Task ID and status
- Start/end timestamps and runtime environment
- Branch and base commit
- Files changed
- Tests run and exit codes
- Secret-scan result
- Local commit SHA
- Push attempts and classified errors (without secrets)
- Remote branch SHA verification
- Final status: `SYNCED`, `SYNC_PENDING`, or `BLOCKED`

### E. Runner integration

- Integrate closeout as an explicit end-of-task lifecycle hook, not as an unconditional shell prompt hook.
- Ensure it runs once per completed Pi task/session, and is idempotent.
- Distinguish task completion from conversation pause/interruption. Do not claim a task is complete if it was interrupted.
- Do not auto-create or merge PRs unless a separate task explicitly authorizes that action.
- Do not start Roll-JEPA Phase B as part of this task.

## Tests and acceptance criteria

Add automated tests covering:
1. Correct HTTP/1.1 and non-interactive environment.
2. Credential helper missing/unavailable.
3. No credential/token leakage in stdout, stderr, logs, or reports.
4. Transient TLS/network failure followed by successful retry.
5. Authentication failure stops without retrying indefinitely.
6. Non-fast-forward/branch protection failure stops safely.
7. Push success with remote SHA equality.
8. Push failure preserves local commit and marks `SYNC_PENDING`.
9. Dirty unrelated files are not staged or overwritten.
10. Rerunning closeout does not create duplicate commits.
11. Main branch and detached HEAD are refused.
12. No empty commit when there are no changes.

## Required deliverables

- Implementation and automated tests.
- `.ai-collaboration/reports/INFRA-GIT-AUTH-001_PROGRESS.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-001_TECHNICAL_REPORT.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-001_TEST_REPORT.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-001_CLOSEOUT.md`

## Execution protocol

1. Fetch `origin` using HTTP/1.1.
2. Inspect repository status, worktrees, task files, and existing runner architecture.
3. Create the execution branch from current `origin/main`; do not switch or alter other active worktrees.
4. Implement only this task's scope.
5. Run tests and security checks.
6. Commit and push the task branch using the verified GCM path.
7. Verify remote SHA.
8. Stop and report; do not merge the PR or begin Roll-JEPA Phase B.

If branch/worktree conflicts, unexpected uncommitted files, or uncertain ownership are found, stop and report before modifying anything.
