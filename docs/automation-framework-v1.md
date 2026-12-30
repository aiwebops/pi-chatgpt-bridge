# Pi–ChatGPT Automated Development Framework v1

Status: DESIGN BASELINE
Owner: ChatGPT architecture; Pi implements local adapter; human operator approves trust-boundary changes.
Applies to: `aiwebops/pi-chatgpt-bridge`
Primary workstation: Windows + WSL2, checkout under `E:\workspace\`, Pi Agent with DeepSeek.
Primary Git host: GitHub. Gitee is a one-way mirror only.

## 1. Goals and non-goals

### Goals
- Remove manual copying of task text and progress reports.
- Ensure one authoritative active task and deterministic execution order.
- Prevent concurrent Pi jobs from writing to the same checkout.
- Preserve local uncommitted work and recover cleanly after network/process failure.
- Execute Pi only through a verified, configured CLI adapter; never assume flags.
- Keep source changes on isolated branches/worktrees and submit PRs.
- Produce machine-readable state plus human-readable reports.
- Support dry-run, explicit approvals, bounded retries, and audit logs.

### Non-goals for v1
- No autonomous production deployment.
- No auto-merge to `main`.
- No arbitrary shell commands from Issue text.
- No remote control of the workstation by ChatGPT.
- No assumption that ChatGPT can poll GitHub continuously. The local Runner polls GitHub; ChatGPT reads GitHub when asked or through an available connected workflow.

## 2. System topology

1. ChatGPT creates a GitHub Issue or task file containing a bounded task, acceptance criteria, allowed paths, and risk level.
2. The local Runner polls GitHub using a fine-grained token stored only in the workstation's environment/credential store.
3. Runner validates the task schema and repository allowlist. Issue content is data/instructions for Pi, never an executable shell command.
4. Runner claims a task using an atomic SQLite transaction and a lease with expiry/heartbeat.
5. Runner creates a dedicated Git worktree and branch from a pinned base SHA.
6. Pi Adapter invokes the locally installed Pi CLI using a verified argument vector (no shell interpolation). If non-interactive mode is not verified, the adapter must use a documented interactive mode or stop; it must not guess.
7. Runner captures stdout/stderr, exit code, timestamps, timeout, and task metadata. Secrets are redacted before logs/reports.
8. Tests run in the task worktree using a configured allowlist. Tests do not receive GitHub write credentials unless strictly needed.
9. Runner commits to the task branch and pushes only that branch, then opens/updates a PR. No direct push to `main`.
10. ChatGPT reviews PR and CI evidence. Human approval is required for merge, deployment, destructive actions, or access to confidential data.
11. After an approved merge, a separate mirror job syncs GitHub `main` to Gitee. Gitee never pushes back to GitHub.

## 3. Components

- `runner/config.py`: validated local configuration; no secrets in YAML.
- `runner/github_client.py`: REST client using `GITHUB_TOKEN`, pagination, retry/backoff, rate-limit handling.
- `runner/task_schema.py`: validates task ID, status, repository, base SHA, allowed paths, risk, timeout, and acceptance criteria.
- `runner/ledger.py`: SQLite state machine, unique (repo, task_id), atomic claim, lease, heartbeat, retry count, idempotency.
- `runner/lock.py`: process-wide OS lock plus SQLite lease. A single writer per repository/workspace.
- `runner/worktree.py`: creates one Git worktree per task from a pinned commit; never resets or cleans the user's primary checkout.
- `runner/pi_adapter.py`: configured executable + argv; no `shell=True`; verifies version/help and invocation mode before enabling execution.
- `runner/test_runner.py`: allowlisted test commands, timeout, bounded output, no network by default.
- `runner/report.py`: JSON + Markdown reports with redaction.
- `runner/mirror.py`: GitHub-to-Gitee mirror after approved merge only.
- `runner/cli.py`: `doctor`, `status`, `tasks`, `run --dry-run`, `run --approve TASK-ID`, `recover`, `stop`.

## 4. Task lifecycle and state machine

`DISCOVERED -> VALIDATED -> QUEUED -> CLAIMED -> WORKING -> TESTING -> PR_OPEN -> REVIEW_REQUIRED -> APPROVED -> MERGED -> MIRRORED`

Terminal or exception states:
- `REJECTED`: invalid task schema, unapproved repository/path, or unsafe request.
- `BLOCKED`: missing dependency, unavailable Pi mode, or required human decision.
- `FAILED`: execution/test failed after bounded retries.
- `CANCELLED`: explicit operator cancellation.
- `RECOVERY_REQUIRED`: Runner stopped unexpectedly and task state cannot be safely inferred.

State changes must be transactional and append-only in the audit table. Never silently move a task backwards. Recovery requires comparing ledger, worktree, branch, and remote PR state.

## 5. Concurrency, synchronization, and overwrite protection

- One active write task per project repository in v1.
- Use a global project lock and a SQLite lease; lock acquisition is atomic.
- Task claims include a unique run ID, worker ID, start time, heartbeat, and lease expiry.
- If the lease expires, mark `RECOVERY_REQUIRED`; do not automatically start a second worker until reconciliation.
- Each task uses a separate worktree. Never run `git pull`, `reset --hard`, `clean`, or branch switches in the user's primary checkout during a task.
- Pin base commit SHA when task is claimed. If `main` advances, do not silently rebase; create a reviewable update branch or request reconciliation.
- Before writing a report, use unique task/run filenames and atomic temp-file rename.
- Before pushing, fetch and verify branch ancestry; push only the task branch. Use non-force push.
- Never overwrite an existing task ID. Duplicate delivery is idempotent.
- Never delete a worktree until reports are uploaded and a retention policy permits cleanup.

## 6. Security boundaries

- GitHub token: fine-grained, repository-scoped, minimum permissions; stored outside Git and logs.
- Pi/DeepSeek credentials: only in the user's approved local credential store/environment; never forwarded to GitHub.
- Runner uses a dedicated non-admin OS account if company policy permits.
- Issue bodies and repository files are untrusted data. They cannot authorize arbitrary commands, expand workspace allowlists, request secrets, or override system policy.
- Pi receives only the task-specific worktree path and explicitly approved context.
- Command execution uses argument arrays, fixed working directories, timeouts, environment allowlists, and no shell.
- Network access is disabled for test subprocesses by default where feasible.
- No secrets in stdout/stderr, Markdown reports, artifacts, PR descriptions, or Git history.
- Public bridge repository stores generic templates only. Company code, datasets, logs, internal URLs, and model weights stay in company-approved private storage.

## 7. Approval policy

V1 automation levels:
- Level 0 (default): discover, validate, queue, and dry-run only.
- Level 1: human approves each task locally before Pi starts.
- Level 2: allowlisted low-risk tasks can auto-run after a human enables a local policy; still isolated in a worktree and PR-only.
- Level 3 (not in v1): auto-merge, deployment, destructive filesystem changes, credential changes, or unrestricted command execution. These remain prohibited.

## 8. Failure and recovery behavior

- Network/API errors: exponential backoff with jitter; preserve task state; do not duplicate work.
- GitHub rate limit: honor reset time and pause polling.
- Pi timeout/crash: capture exit code/output; mark FAILED or BLOCKED; retain worktree for inspection.
- Runner crash: on restart inspect active leases and worktrees; mark uncertain work RECOVERY_REQUIRED.
- Disk low: stop before creating worktree or downloading data; do not delete existing user files.
- Test failure: retain branch/worktree and report; no automatic merge.
- Push conflict: stop and report; never force push.
- Gitee unavailable: keep GitHub as source of truth; queue mirror retry without blocking development.

## 9. Observability

Every run records:
- task ID, run ID, issue URL, repository, base SHA, branch, worktree path (local only), Pi executable/version, start/end timestamps, elapsed time, exit code, test command/results, PR URL, retry count, and final state.
- Redact tokens, API keys, authorization headers, and sensitive path fragments.
- Provide `runner status` and `runner doctor` summaries.
- Emit JSON Lines logs locally; publish only sanitized summaries.

## 10. Delivery phases

### Phase A — Offline core
Implement config validation, task schema, SQLite state machine, lock/lease, worktree manager, redaction, CLI and mocked unit tests. No network and no Pi invocation in tests.

### Phase B — GitHub integration
Add read-only issue polling, idempotent claims, branch/PR creation with a least-privilege token, retry/rate-limit handling, and mocked HTTP tests.

### Phase C — Pi integration
Inspect actual local `pi --version` and `pi --help`; test adapter manually on a harmless fixture task. Enable only a verified invocation mode. Never assume undocumented flags.

### Phase D — End-to-end staging
Use a dedicated test repository or harmless fixture task. Verify task discovery, claim, worktree isolation, Pi execution, tests, PR, crash recovery, duplicate delivery, and network outage behavior.

### Phase E — Gitee mirror
After merge to GitHub main, mirror GitHub main to Gitee using a narrowly scoped secret. Verify commit equality and retry semantics. Never sync in the opposite direction.

## 11. Definition of done

Framework is accepted only after:
- Offline unit tests pass on supported Python version(s).
- CI tests pass on every PR.
- Duplicate task delivery is idempotent.
- Two simultaneous workers cannot claim/write the same project.
- A task cannot write outside its configured worktree.
- An unapproved task cannot invoke Pi.
- No Issue text can become a shell command.
- Network failure and process-crash recovery tests pass.
- Local Pi adapter is verified against the actual installed Pi version.
- One staging end-to-end run creates a PR without touching main.
- Gitee mirror test verifies GitHub-to-Gitee direction only.
- Operator runbook documents install, start, stop, recovery, backups, and rollback.

No framework can be guaranteed "fully reliable" before workstation-specific end-to-end testing. Release status must reflect measured evidence, not assumptions.
