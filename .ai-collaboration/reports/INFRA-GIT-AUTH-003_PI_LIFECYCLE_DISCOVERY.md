# INFRA-GIT-AUTH-003 — Pi Lifecycle Discovery

- Task ID: `INFRA-GIT-AUTH-003`
- Probe date: 2026-12-30 (CST)
- Pi version: **1.12.0** (verified earlier via `pi --version` → `1.12.0`)
- Install path: `C:\Users\lishu\.pi\agent\install\releases\1.12.0\node_modules\@earendil-works\pi-coding-agent`
- Conclusion: **No reliable "task successfully completed" lifecycle event exists.**

## 1. What Pi does support (verified, not guessed)

Pi 1.12.0 exposes a **TypeScript extension system** with lifecycle events, documented
in `docs/extensions.md` (163 KB) under `## Events` → `### Lifecycle Overview`.

Evidence (exact quotes from the installed documentation):

> "Extensions are TypeScript modules that extend Pi's behavior. They can subscribe
> to lifecycle events, register custom tools callable by the LLM, add commands, and more."

The documented agent-run lifecycle is:

```
input → before_agent_start → agent_start → [turns] → agent_end
      → agent_before_settle → agent_settled
```

Relevant event contracts:

| Event | Semantics (from docs) | Success/failure signal? |
|---|---|---|
| `agent_start` | "fires when a low-level agent run begins" | no |
| `agent_end` | "fires when that run ends, but Pi may still auto-retry, auto-compact and retry, or continue with queued follow-up messages" | no |
| `agent_before_settle` | "final actionable boundary; can append session entries and request one continuation" | no |
| `agent_settled` | "final and notification-only; use it for status integrations that need to know Pi will not continue running automatically" | only `event.aborted` (Escape) |
| `turn_start` / `turn_end` | per LLM turn | no |
| `session_shutdown` | fires on exit; `reason: "quit" | "reload" | "new" | "resume" | "fork"`; "Exit covers Ctrl+C, Ctrl+D, SIGHUP, and SIGTERM" | no |

## 2. Why there is no reliable "task success" trigger

- **`agent_settled` fires after every agent run — i.e. every assistant turn** —
  not only when an assigned task is genuinely finished. A normal conversational
  reply, a paused "awaiting input" state, and a completed task all end with
  `agent_settled` (with `aborted = false`).
- **`event.aborted` only distinguishes "user pressed Escape"** from "normal end
  of turn". It does not distinguish *success* from *failure*, *paused*, or
  *awaiting approval*.
- **`session_shutdown` fires on process exit**, including `Ctrl+C` / `SIGTERM`
  (a crash or cancellation), so it cannot be equated with successful completion.
- The docs explicitly warn: "`agent_end` is therefore not a final-idle signal;
  use `agent_settled` for that" — i.e. `agent_settled` is only "no more automatic
  work right now", not "task succeeded".

Cross-check from `docs/cli-integration.md`:

- Print mode: "A final assistant response with an `error` or `aborted` stop reason
  produces a nonzero exit status." — This distinguishes model-level *error/abort*
  from a normal reply, but **exit 0 does not mean the task succeeded** (the agent
  may simply have paused or delivered an intermediate result).
- RPC mode: "A successful `prompt` response means the prompt was accepted, queued,
  or handled. It does not mean the run completed. Continue consuming events through
  `agent_settled` when completion matters."

## 3. Conclusion

There is **no Pi-native event that semantically means "the task was successfully
completed"** (as distinct from "a turn ended", "the user paused", "the run was
cancelled", or "the process exited"). Equating `agent_settled` or `session_shutdown`
with successful task completion would falsely close out paused/cancelled/failed
tasks — exactly what the task forbids.

Per `TASKS/INFRA-GIT-AUTH-003.md` §2.4 and §10, implementation of the automatic
trigger is **stopped**. No hook API was invented; no prompt hook or shell hack
was installed.

## 4. Viable alternatives (for operator decision)

1. **Explicit closeout command (recommended, already exists).**
   `python -m runner closeout` (implemented and hardened in INFRA-GIT-AUTH-001/002)
   is invoked by the operator or by Pi itself as a deliberate, final action of a
   task, using an explicit allowlist, secret scan, GCM non-interactive auth, and
   remote-SHA verification. This is the only mechanism that can reliably
   distinguish "task completed" from "turn/pause/cancel".

2. **Pi exit/launcher wrapper.** A wrapper script runs `pi`, and after Pi exits it
   runs closeout **only if** a documented completion convention is satisfied
   (e.g. Pi wrote an explicit "task DONE" marker file or the final assistant stop
   reason was `stop` and a marker tool was called). The wrapper must never treat
   a plain non-zero-free exit (Ctrl+C/SIGTERM) as completion.

3. **RPC/JSON supervisor.** A long-lived supervisor runs `pi --mode rpc` (or
   `--mode json`), waits for `agent_settled`, and triggers closeout only when a
   task-completion convention is met (a dedicated "mark task complete" tool or a
   persisted completion marker with a stable task ID). This is the closest to
   "automatic" but still requires a completion convention that Pi itself does
   not provide natively.

None of these alternatives is implemented in this task; they are presented for
operator approval in a future task.
