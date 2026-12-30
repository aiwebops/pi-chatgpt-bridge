# Runner V2 — Windows Logged-in Background Worker

- Task ID: `RUNNER-V2-WIN-001`
- Status: `QUEUED`
- Priority: HIGH
- Target repository: `aiwebops/pi-chatgpt-bridge`
- Primary OS: Windows 10/11 + existing WSL2 development environment
- Runtime choice: Windows user-session background process, automatically started at user logon
- User requirement: workstation may remain logged in; no requirement to run after user logout
- GitHub is the source of truth; Gitee is a one-way mirror only.

## 0. Scheduling and prerequisites

This task is queued. Do not interrupt an active Pi task or change the active task pointer automatically.

Start only after:
1. The current `ROLLJEPA-ENV-001` assessment has completed or the operator explicitly reprioritizes it.
2. PR #3 (Runner MVP) has been reviewed and the operator has approved the implementation baseline.
3. Pi confirms the actual local installation paths and supported CLI behavior.

Before implementation, inspect the existing Runner source and reports. Do not assume the architecture document and current MVP code are already consistent.

## 1. Objective

Extend the one-shot Runner MVP into a safe, recoverable, long-running worker that starts automatically when the configured Windows user signs in, continuously polls GitHub for eligible tasks, executes approved tasks through the locally installed Pi Agent (DeepSeek), records progress, and publishes results to isolated Git branches/PRs.

This is not a Windows service. The user accepts keeping the Windows account signed in. Use Windows Task Scheduler with an **At log on** trigger and the current user's account, or a documented Startup-folder alternative if Task Scheduler is blocked by company policy. Do not configure "run whether user is logged on or not".

## 2. Required operating model

- One worker instance per configured repository/workspace (enforced by OS-level single-instance mutex/lock plus SQLite lease).
- Polling interval configurable; default 60 seconds with jitter and bounded exponential backoff.
- Worker starts in safe mode: health checks and task discovery only; execution disabled until local policy explicitly enables it.
- Every task must be eligible by an explicit label/status and pass a strict task schema and repository allowlist.
- Per-task execution requires a durable approval record or an explicitly configured low-risk auto-run policy. No blanket `--yes` bypass.
- Each task executes in a dedicated Git worktree and feature branch pinned to a recorded base SHA.
- The primary checkout must never be pulled, switched, reset, cleaned, or modified by the worker.
- No direct push to main, no auto-merge, no deployment, no destructive system changes.
- Results are committed/pushed only to the task branch; PR creation is allowed only after validation.
- GitHub remains canonical. Gitee mirroring is a separate post-merge job and one-way only.

## 3. Windows startup and lifecycle

Implement and document:
- `runner install-autostart`: create a per-user Task Scheduler entry with an At-log-on trigger, configured working directory, executable, and log path.
- `runner uninstall-autostart`: remove only the Runner-owned scheduled task.
- `runner start`: start worker in foreground for debugging.
- `runner status`: report worker heartbeat, last poll, queue, current task, lock, and last error without secrets.
- `runner stop`: request graceful stop; do not kill Pi abruptly unless a configured hard timeout is exceeded.
- `runner doctor`: verify Python environment, Git, Pi executable/version, GitHub connectivity, workspace permissions, disk threshold, and configuration.
- `runner logs`: show sanitized recent logs.
- Handle sleep/resume, network unavailable at login, GitHub rate limits, and Pi process exit.
- Use a bounded shutdown timeout and persist task state before exit.
- Avoid hidden persistence: the scheduled task name, trigger, executable path, and log location must be visible and documented.
- Do not request administrator privileges unless absolutely necessary; prefer current-user Task Scheduler permissions.

## 4. Task lifecycle and recovery

Implement a transactional state machine at minimum:
`DISCOVERED -> VALIDATED -> QUEUED -> CLAIMED -> WORKING -> TESTING -> PR_OPEN -> REVIEW_REQUIRED`

Failure/recovery states:
`BLOCKED`, `FAILED`, `CANCELLED`, `RECOVERY_REQUIRED`.

Requirements:
- Atomically claim task before starting Pi, with unique (repository, task ID) and run ID.
- Lease expiry must not trigger blind re-execution. On expired lease, inspect worktree/process/report and mark RECOVERY_REQUIRED pending reconciliation.
- Heartbeat while Pi runs.
- Idempotent issue discovery and bounded retries.
- Handle GitHub pagination, 401/403, 404, 422, 429, 5xx, timeouts and Retry-After/rate-limit headers.
- Record base SHA, branch, worktree, process ID, timestamps, exit code, test evidence, report path, PR URL and state transitions.
- Never overwrite task reports; use unique task/run IDs and atomic writes.

## 5. Pi Agent adapter

- Inspect actual `pi --version` and `pi --help`; use only verified invocation flags.
- Current evidence indicates Pi 1.12.0 supports `--print`, but re-verify locally before relying on it.
- Invoke with argument arrays and `shell=False`; fixed working directory must be the task worktree.
- Pass only an allowlisted environment; never dump environment variables.
- Enforce execution timeout, graceful termination, output limits and secret redaction.
- Treat GitHub Issue/task body as untrusted task context, not trusted policy.
- Use a fixed system/developer instruction wrapper and validate task schema. Do not let issue text change repository allowlists, permissions, secrets, approval policy or executable commands.
- Only trusted repository maintainers may create executable tasks. Require a human approval token/record for each task by default.
- Do not allow Pi to access GitHub write credentials unless required for the final branch push; prefer Runner-owned Git operations after Pi exits.

## 6. Security and local configuration

- Store non-secret configuration in a user-local config file outside the repository.
- Store GitHub token using Windows Credential Manager or a documented user-scoped secret mechanism; environment variable is acceptable for development only if not persisted in plaintext.
- Never store tokens, DeepSeek credentials, or private project data in the public repository.
- Use fine-grained GitHub token permissions scoped to this repository and minimum necessary read/write operations.
- Verify company policy allows Task Scheduler and persistent background processes before installation.
- Provide a kill switch and a clear uninstall procedure.
- Do not run as Administrator by default.

## 7. Testing requirements

### Offline tests (CI required)
- Single-instance lock under concurrent startup.
- Atomic task claim under two concurrent workers.
- Lease expiry enters RECOVERY_REQUIRED, not automatic duplicate execution.
- Duplicate Issue delivery is idempotent.
- Pagination and rate-limit/backoff behavior with mocked HTTP.
- Invalid/untrusted issue content cannot alter policy or execute shell commands.
- Pi adapter timeout, cancellation, non-zero exit and output redaction.
- Worktree isolation; primary checkout remains unchanged.
- Graceful stop and restart recovery.
- Configuration validation and secret redaction.
- Autostart command builds the expected per-user task definition without invoking OS changes in unit tests.

### Windows workstation staging tests (required)
1. Install autostart in a test-only task name and verify trigger is At log on for the current user.
2. Verify worker starts after sign-in and reports healthy heartbeat.
3. Verify worker does not run when execution policy is disabled.
4. Create a harmless trusted fixture task; verify it is discovered once.
5. Approve it and verify a disposable worktree is used.
6. Use a fake Pi executable first; then run a harmless real Pi prompt after operator approval.
7. Verify test result/report and feature branch publication.
8. Restart worker and confirm no duplicate execution.
9. Disconnect/reconnect network and verify bounded recovery.
10. Stop/uninstall and verify no Runner process or scheduled task remains.

Do not install autostart on the user's daily environment until the test-only staging task passes and the operator explicitly approves enabling it.

## 8. Deliverables

- Updated Runner package and migration notes.
- Windows Task Scheduler integration (per-user, At log on).
- Config example without secrets.
- Service lifecycle CLI and operator runbook.
- Unit and integration tests.
- Windows staging report with exact commands, exit codes, task name/trigger, and evidence.
- Security review checklist and recovery/rollback instructions.
- Draft PR; do not merge automatically.

## 9. Acceptance gates

A. Offline tests pass in CI.
B. Concurrency/duplicate/lease tests pass.
C. Worktree isolation tests prove primary checkout untouched.
D. Pi adapter verified on the actual workstation.
E. Test-only Windows scheduled task starts after sign-in and stops/uninstalls cleanly.
F. Harmless supervised end-to-end task creates a feature branch/PR without modifying main.
G. Network failure and restart recovery pass.
H. Operator explicitly approves enabling the real background worker.

Do not call the system fully automatic, reliable, or production-ready until all gates A-H have evidence.

## 10. Required report

Create:
- `.ai-collaboration/reports/RUNNER-V2-WIN-001_PROGRESS.md`
- `.ai-collaboration/reports/RUNNER-V2-WIN-001_TECHNICAL_REPORT.md`
- `.ai-collaboration/reports/RUNNER-V2-WIN-001_TEST_REPORT.md`

Report exact evidence, skipped checks, limitations, and final gate status. No fabricated results.
