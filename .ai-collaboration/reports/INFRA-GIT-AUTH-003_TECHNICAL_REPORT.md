# INFRA-GIT-AUTH-003 — Technical Report

- Task ID: `INFRA-GIT-AUTH-003`
- Updated at: 2026-12-30 (CST)

## 1. Scope and outcome

The task asked to make the hardened closeout workflow run automatically at the
end of a genuinely completed Pi task, only on success, and only via a real,
verified Pi mechanism.

The mandatory discovery step determined that Pi 1.12.0 has **no reliable
"task successfully completed" event**. Per the task's own stop conditions, the
automatic trigger was not implemented. This report documents the evidence and
the alternatives.

## 2. Pi lifecycle mechanism (verified)

- Mechanism: TypeScript **extensions** subscribing via `pi.on(event, handler)`.
- Source: installed `docs/extensions.md` (`## Events` → `### Lifecycle Overview`)
  and `docs/cli-integration.md`.
- Relevant events and their documented semantics are reproduced in
  `INFRA-GIT-AUTH-003_PI_LIFECYCLE_DISCOVERY.md`.

### Why no event is sufficient

| Candidate signal | Fires when | Fatal limitation |
|---|---|---|
| `agent_settled` | every agent run settles | fires after every turn, not only task completion; no success/failure field |
| `agent_end` | each low-level run ends | "not a final-idle signal" (docs) |
| `session_shutdown` | process exit (quit/reload/new/resume/fork) | includes Ctrl+C / SIGHUP / SIGTERM (crash/cancel) |
| print-mode exit code | process exits | exit 0 ≠ task success; only flags model `error`/`aborted` stop reason |
| RPC `prompt` ack | prompt accepted | "does not mean the run completed" (docs) |

## 3. Why implementation was stopped

Task §2.4: "If Pi has no reliable completion hook, stop and present viable
alternatives." Task §10: stop rather than guess. Implementing a hook on
`agent_settled` or `session_shutdown` would falsely mark paused, cancelled,
interrupted, failed, or awaiting-approval tasks as DONE/SYNCED — precisely what
the task forbids.

## 4. Alternatives (for operator decision)

1. **Explicit closeout command** (already implemented in 001/002, recommended).
2. **Pi exit/launcher wrapper** — runs closeout after Pi exits only when an
   explicit "task DONE" completion convention is satisfied; never on Ctrl+C/SIGTERM.
3. **RPC/JSON supervisor** — waits for `agent_settled` and triggers closeout only
   when a completion convention (a dedicated mark-complete tool/marker + stable
   task ID) is met.

## 5. Files changed (this task)

- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_PI_LIFECYCLE_DISCOVERY.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_PROGRESS.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_TECHNICAL_REPORT.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_TEST_REPORT.md`
- `.ai-collaboration/reports/INFRA-GIT-AUTH-003_CLOSEOUT.md` (+ JSON)

No runner code was changed (implementation stopped by design).
