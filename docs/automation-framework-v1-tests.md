# Framework V1 Acceptance and Failure-Injection Test Plan

This plan is normative for the Pi Runner implementation. Tests must be deterministic and offline by default. Live GitHub/Pi/Gitee tests are staging tests and must be explicitly enabled.

## A. Unit tests (offline, required in CI)

| ID | Scenario | Expected result |
|---|---|---|
| UT-001 | Valid task document | Accepted and normalized |
| UT-002 | Missing task ID or invalid status | Rejected with actionable error |
| UT-003 | Duplicate (repo, task ID) delivery | One ledger record; no second execution |
| UT-004 | Two workers claim same project simultaneously | Exactly one obtains lease |
| UT-005 | Expired lease | Task becomes RECOVERY_REQUIRED; no auto-reexecution |
| UT-006 | Unapproved task | Pi adapter is never called |
| UT-007 | Issue body contains shell metacharacters | Treated as plain text; no shell invocation |
| UT-008 | Path traversal in allowed paths | Rejected |
| UT-009 | Workspace root outside allowlist | Rejected |
| UT-010 | Pi command contains shell string | Rejected; argv array only |
| UT-011 | Pi timeout | Process terminated; evidence captured; worktree retained |
| UT-012 | Pi exits non-zero | Task failed; no PR/merge |
| UT-013 | Secret appears in stdout/stderr | Redacted in logs and report |
| UT-014 | Git push rejected as non-fast-forward | Stop; no force push |
| UT-015 | Main advances after base SHA pin | No silent rebase; reconciliation required |
| UT-016 | Crash during report write | Previous report remains valid; temp file ignored/recovered |
| UT-017 | Low disk threshold | Stop before creating worktree |
| UT-018 | Network timeout / 429 | Backoff; no duplicate task claim |
| UT-019 | Stop signal during execution | Graceful stop; preserve worktree and ledger |
| UT-020 | Two different tasks target same project | Serialized in v1 |

Required commands:
- `python -m pytest -q`
- `python -m runner --help`
- `python -m runner doctor --offline`
- `python -m runner run --dry-run`

## B. Git integration tests (temporary local bare repositories)

- Create a temporary bare Git remote and a temporary working repository.
- Verify worktree creation from pinned base SHA.
- Verify each task gets a unique branch and worktree.
- Verify existing user checkout is never switched, reset, cleaned, or overwritten.
- Verify non-force push behavior and conflict handling.
- Verify worktree is retained after failure and removed only after explicit retention cleanup.
- Verify task report is written atomically.

No test may use the operator's real project checkout or real Gitee/GitHub credentials.

## C. GitHub API tests

Mock HTTP responses for:
- successful issue pagination;
- no eligible tasks;
- duplicate task delivery;
- 401/403 permission failure;
- 404 repository/issue missing;
- 422 validation error;
- 429 rate limit and reset headers;
- 5xx transient server error;
- malformed JSON;
- network timeout.

Assertions:
- no token appears in exceptions or logs;
- retries are bounded;
- rate limit reset is honored;
- issue body is never interpreted as a command;
- API write permissions are not needed for read-only discovery.

## D. Pi adapter tests

Offline unit tests must use a fake executable and must never invoke real Pi.

Staging tests on the workstation:
1. Record actual `pi --version` and `pi --help`.
2. Identify a documented, supported invocation mode.
3. Run a harmless fixture prompt in a disposable worktree.
4. Verify stdout, stderr, exit code, timeout, cancellation and working directory.
5. Verify the adapter rejects unknown or unsupported flags.
6. Verify no secret environment variables are passed through unnecessarily.

If Pi CLI has no verified non-interactive mode, mark automatic invocation BLOCKED and provide a safe operator-assisted mode. Do not invent flags.

## E. End-to-end staging test

Use a dedicated non-production test repository with no proprietary data:
1. Create a harmless test task labelled `pi:ready`.
2. Runner discovers it in dry-run.
3. Operator approves the task.
4. Runner claims it once and records lease/run ID.
5. Runner creates isolated worktree/branch.
6. Fake or staging Pi writes a trivial file in the worktree.
7. Tests run and pass.
8. Runner commits and pushes only the feature branch.
9. Runner opens a draft PR.
10. Verify main is unchanged.
11. Verify report and audit trail.
12. Repeat polling; task must not execute a second time.

## F. Failure injection

Run each test in a disposable environment:
- Kill Runner after task claim but before Pi start.
- Kill Runner during Pi execution.
- Disconnect network after task claim.
- Return GitHub 429 and 500 responses.
- Simulate disk-full before worktree creation.
- Make Pi exit non-zero.
- Make tests fail.
- Reject feature-branch push.
- Advance main while task is running.

Expected: task is not duplicated, primary checkout remains unchanged, worktree/evidence are retained, and recovery requires deterministic reconciliation.

## G. Release gates

- Gate 1: offline unit + local bare-Git tests pass in CI.
- Gate 2: workstation Pi adapter staging test passes.
- Gate 3: end-to-end staging PR test passes.
- Gate 4: Gitee mirror direction and commit equality verified.
- Gate 5: operator approves enabling background polling.

Do not label the framework production-ready before all gates pass.
