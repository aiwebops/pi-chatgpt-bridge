# Framework V1 Implementation Task

- Task ID: `FRAMEWORK-V1-IMPL-001`
- Status: `QUEUED`
- Priority: HIGH
- Target branch: `framework/v1-blueprint`
- Base branch: `main`
- Prerequisite: current `ROLLJEPA-ENV-001` must finish first; do not interrupt it.
- Architecture: `docs/automation-framework-v1.md`
- Acceptance tests: `docs/automation-framework-v1-tests.md`

## Objective
Implement and test the local Pi Runner framework according to the architecture and acceptance plan. This task is queued and must not be started until the operator confirms the current Roll-JEPA environment assessment is complete.

## Required order
1. Read `AGENTS.md`, README, architecture and acceptance-test documents.
2. Inspect actual Pi version/help and existing local Runner state. Do not assume prior Issue #1 has been implemented; verify files and commits.
3. Implement Phase A offline core: validated config, task schema, SQLite ledger/state machine, atomic project lock/lease, isolated Git worktree manager, secret redaction, CLI and offline tests.
4. Implement Phase B GitHub polling with read-only discovery first, bounded retries/backoff, pagination, duplicate suppression and mocked HTTP tests.
5. Implement Phase C Pi adapter only after recording actual `pi --version` and `pi --help`. Use documented invocation only; no guessed flags. If a safe non-interactive mode is unavailable, mark it BLOCKED and implement an operator-assisted adapter rather than inventing a command.
6. Implement Phase D local staging test with fake Pi first, then a harmless real-Pi fixture in a disposable test worktree after explicit operator approval.
7. Add CI workflow for offline tests, lint/type checks where justified, and security checks.
8. Document Windows + WSL2 installation, configuration, start/stop, recovery, logs, backup, and rollback.
9. Prepare a PR to main. Do not merge it or push directly to main.

## Non-negotiable safety
- Never change the current active task pointer for `ROLLJEPA-ENV-001` until that task is finished and archived.
- Do not interrupt a running Pi process or switch its current branch.
- Do not touch the Roll-JEPA project checkout during framework implementation.
- Use a separate bridge worktree and feature branch.
- Never use `shell=True` or execute Issue text as commands.
- Do not expose credentials or private project data.
- Do not run destructive Git commands in the user's primary checkout.
- No automatic main merge, deployment, deletion, or Gitee reverse sync.
- Keep the public bridge repository free of proprietary content.

## Required deliverables
- Runner source package and tests.
- CI workflow.
- Example configuration with placeholders only.
- Windows/WSL2 runbook.
- Test report mapped to every acceptance ID.
- Pi adapter compatibility report with exact observed CLI output.
- PR from feature branch.

## Definition of done
All release gates in `docs/automation-framework-v1-tests.md` are reported with evidence. Offline tests passing alone does not mean workstation integration or full automation is complete.
