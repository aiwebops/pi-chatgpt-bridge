# INFRA-GIT-AUTH-003 — Pi Task-End Lifecycle Automation

- Status: QUEUED
- Priority: HIGH
- Execution branch: `task/infra-git-auth-003`
- Base: `task/infra-git-auth-002` at `1fce84ca31cfa3f82b87575adfad47ff87a8e045`
- Scope: make the existing closeout/report workflow run automatically at the real end of a completed Pi task, rather than relying on a person or agent to remember to invoke `python -m runner closeout`.
- Approval: The operator approved preparation and implementation of this task. This authorizes work on this feature branch, tests, reports, commits, and push of this branch only. It does **not** authorize merging any PR, pushing to `main`, deleting branches/worktrees, changing global Git credentials, deploying, or starting Roll-JEPA Phase B.

## 1. Problem statement

INFRA-GIT-AUTH-001/002 implemented a callable closeout command and hardened its Git push path. The current CLI is still an explicit command; the repository evidence does not yet demonstrate that Pi invokes it automatically for every completed task/session.

The goal is: after Pi has genuinely completed a task, it automatically writes durable task records/reports, runs the closeout safety checks, commits only explicitly permitted task artifacts, pushes the task branch, and verifies the remote SHA. The operator should not need to copy a second command after each task.

Do not equate every conversational turn, model response, pause, cancellation, or terminal exit with successful task completion. A task that is paused, interrupted, cancelled, failed, or awaiting approval must not be falsely marked DONE or SYNCED.

## 2. Mandatory discovery before implementation

1. Inspect the actual Pi Agent version, installed package/source, configuration, and official/local documentation available in the workstation environment.
2. Identify the supported extension/hook/event mechanism and its documented lifecycle semantics. Verify whether it exposes a reliable task-completed/session-end event, task ID, final status, working directory, and cancellation/error state.
3. Do not invent hook names, event names, config keys, or API signatures. Record exact evidence (Pi version, source/doc path, event name, callback contract, and a minimal probe).
4. If Pi has no reliable completion hook, stop and present viable alternatives (for example, a Pi wrapper/launcher or explicit task-completion command) for operator approval. Do not silently install an unsupported prompt hook or shell hack.
5. Preserve the existing interactive Pi workflow; do not add a hook that blocks normal conversation or triggers on every user message.

## 3. Required lifecycle behavior

Implement an adapter between the verified Pi lifecycle mechanism and the existing Runner closeout service.

On a confirmed successful task completion:

1. Resolve a stable task ID and task branch. Prefer Pi-provided task metadata; otherwise use a documented, deterministic ID strategy and persist the mapping.
2. Capture a concise task summary, completion status, decisions, changed files, test commands/results/exit codes, known limitations, and pending approvals. Do not fabricate test results.
3. Write/update the task's progress, technical, test, and closeout records under `.ai-collaboration/reports/<TASK-ID>_*.md` (or the repository's established report naming convention). Include a machine-readable JSON closeout record.
4. Run relevant project tests and secret scanning before staging. Report tests that were not run as NOT RUN with reasons.
5. Invoke the existing closeout workflow with a task-specific explicit allowlist and explicit file list. Never use `git add .`, `git add -A`, or a broad repository-root allowlist.
6. Push only the current task branch using the verified WSL2 + Windows GCM + non-interactive + HTTP/1.1 path. Verify that the remote branch SHA equals the local commit SHA.
7. Surface a concise completion result to the Pi session: `SYNCED`, `SYNC_PENDING`, or `BLOCKED`, including report paths, branch, commit SHA, and a safe error summary.
8. Do not create or merge a PR automatically unless a separate operator-approved task explicitly authorizes it.

## 4. Non-success lifecycle states

- **Paused / waiting for user input:** do not close out as completed. Preserve current work and optionally write a non-final checkpoint only if Pi exposes a safe checkpoint event.
- **Cancelled / interrupted / process crash:** do not mark task DONE. Preserve local files/commits; allow a later explicit resume/recovery operation.
- **Failed task:** record FAILED with error context and test evidence; do not label it SYNCED merely because the failure report was pushed.
- **Awaiting approval:** record BLOCKED or AWAITING_APPROVAL and do not execute the gated operation.
- **Successful task but push unavailable:** preserve the local commit and report SYNC_PENDING. Retry only bounded transient network/TLS errors; do not retry auth/permission/non-fast-forward errors as transient failures.

## 5. Safety and reliability requirements

### Git and filesystem safety
- Refuse `main`, detached HEAD, unexpected branch, wrong repository root, and unresolved worktree ownership.
- Confirm the closeout process is operating on the intended primary checkout when Windows GCM cannot resolve a linked worktree's `.git` pointer.
- Require an explicit per-task allowlist and verify normalized paths remain inside the repository after resolving `..`, symlinks, and path separators.
- Reject symlink escapes and unexpected staged paths.
- Refuse pre-existing staged changes; preserve unrelated modified/untracked files.
- Never reset, clean, rebase, amend, force-push, or overwrite unrelated work.
- Do not change global Git identity, credential helper, or credential storage.
- Never print, persist, or include credential-fill stdout, passwords, PATs, OAuth tokens, or environment secrets in logs/reports.

### Idempotency and concurrency
- Use a per-task lock (cross-process safe) so duplicate lifecycle events cannot run closeout concurrently.
- Persist state atomically (write temporary file, fsync where supported, then replace); state-write failures must be visible and must not silently claim durable completion.
- Define a state machine with at least: `RUNNING`, `REPORTS_WRITTEN`, `COMMIT_CREATED`, `SYNC_PENDING`, `SYNCED`, `FAILED`, and `BLOCKED`.
- Store task ID, branch, local SHA, remote SHA, timestamps, attempt metadata, and lifecycle event identity.
- Reconcile local state with Git and the remote ref before treating a repeated event as already synced. Do not assume local state alone proves remote synchronization.
- Handle process interruption between report creation, commit, push, remote verification, and state persistence without duplicate commits or loss of work.
- Ensure two different tasks cannot stage or commit each other's files.

### Observability
- Logs must be structured and redact secrets.
- Every closeout result must identify the exact task, branch, report files, commit SHA, remote SHA, test evidence, and final state.
- Do not report SYNCED unless the remote SHA was queried successfully and exactly matches the intended local commit.

## 6. Required automated tests

Add unit and integration tests for:

1. Verified Pi lifecycle event fires once after successful task completion.
2. Ordinary user message/assistant turn, pause, cancellation, interruption, and failure do not trigger a successful closeout.
3. Missing/unsupported Pi hook is detected and fails closed with a clear diagnostic.
4. Task ID and branch association are stable across restart/resume.
5. Correct report files are written and contain only observed facts.
6. Explicit allowlist rejects traversal, absolute paths outside repo, symlink escape, and unexpected staged files.
7. Pre-existing staged and unrelated working-tree changes remain untouched.
8. Duplicate and concurrent events for one task are serialized and idempotent.
9. Concurrent distinct tasks do not mix staged files or commits.
10. Crash/restart injection at every lifecycle boundary recovers safely.
11. Credential helper unavailable/auth failure produces BLOCKED or SYNC_PENDING without leaking secrets.
12. Transient TLS/network failure retries are bounded; permanent errors stop immediately.
13. Push success requires exact remote/local SHA equality.
14. Remote SHA lookup failure or mismatch never reports SYNCED.
15. State persistence failure is surfaced and cannot silently claim durable closeout.
16. End-to-end test uses the actual Pi integration mechanism in a disposable test task/repository; any real GitHub push test must be explicitly opt-in and use a uniquely named disposable branch.

Tests must be deterministic by default and must not require a real GitHub push in the normal unit-test suite.

## 7. Acceptance criteria

This task is accepted only when all of the following are demonstrated:

- [ ] Actual Pi version and supported lifecycle mechanism are documented with evidence.
- [ ] A real completed Pi task automatically triggers closeout without a second manual command.
- [ ] A paused/interrupted/cancelled/failed task is not mislabeled as successfully completed.
- [ ] Reports are generated automatically and accurately.
- [ ] Only explicit task-owned files are staged and committed.
- [ ] WSL2 GCM authentication works non-interactively from the actual Pi process environment.
- [ ] Push uses HTTP/1.1 and bounded retry behavior.
- [ ] Remote SHA equals local SHA before status becomes SYNCED.
- [ ] Duplicate and concurrent lifecycle events are safe.
- [ ] Crash/restart recovery is demonstrated.
- [ ] Full unit suite, integration suite, security scan, and actual Pi end-to-end test pass; exact commands and exit codes are recorded.
- [ ] Three consecutive disposable Pi tasks each auto-generate reports, commit, push, and verify remote SHA without manual post-task intervention.
- [ ] A failure-injection run proves that interrupted/failed tasks are not falsely marked DONE/SYNCED.
- [ ] No PR is merged, no push is made to `main`, and Roll-JEPA Phase B is not started.

## 8. Required deliverables

- Pi lifecycle discovery note: `.ai-collaboration/reports/INFRA-GIT-AUTH-003_PI_LIFECYCLE_DISCOVERY.md`
- Implementation and automated tests.
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_PROGRESS.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_TECHNICAL_REPORT.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_TEST_REPORT.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_CLOSEOUT.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_CLOSEOUT.json`

## 9. Execution protocol

1. Fetch `origin` with `http.version=HTTP/1.1`; inspect status, branch, worktrees, and the current task branch.
2. Confirm the execution branch is `task/infra-git-auth-003` and its base is the specified INFRA-GIT-AUTH-002 commit. Do not switch or modify other active worktrees.
3. Perform mandatory Pi lifecycle discovery first. If no supported reliable completion event exists, stop before implementation and report the evidence and alternatives.
4. Implement in small, reviewable increments. Do not change unrelated runner behavior.
5. Run deterministic unit tests, security checks, and the actual Pi integration tests.
6. Run the three-task acceptance sequence only after the adapter is proven safe; use disposable task branches and do not merge them.
7. Write all required reports, then invoke the hardened closeout workflow with an explicit allowlist.
8. Push only `task/infra-git-auth-003`; verify remote SHA equals local SHA.
9. Stop and report. Do not merge any PR, push to `main`, delete branches/worktrees, or start Roll-JEPA Phase B.

## 10. Stop conditions

Stop without guessing if:
- the Pi lifecycle API/event contract cannot be established from the installed version or authoritative documentation;
- the actual Pi process environment cannot access the verified Git/GCM setup;
- task identity, branch ownership, or file ownership is ambiguous;
- path validation, locking, or recovery cannot be made safe;
- an existing staged change or unrelated worktree conflict is found;
- a required test would modify a non-disposable branch or perform an unapproved external action.

On stop, preserve all local work, write a discovery/blocker report if safe, and report the exact evidence and the next decision required from the operator.
