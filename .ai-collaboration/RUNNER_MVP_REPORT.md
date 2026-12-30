# Pi Runner MVP — Implementation Report

- Task ID: `RUNNER-MVP-001`
- GitHub Issue: https://github.com/aiwebops/pi-chatgpt-bridge/issues/1
- Status: `DONE`
- Branch: `task/pi-runner-mvp` (base: `main`)
- Updated at: `2026-12-30 10:30 CST`
- Follow-up: Windows SQLite file-lock fix — see `.ai-collaboration/REPORTS/LEDGER_WINDOWS_FIX.md`

## 1. Pi CLI verification (observed, not assumed)

Pi is installed on Windows at `C:\Users\lishu\.pi\agent\bin\`. WSL2 does not have
`node` on its `PATH`, so Pi was invoked from WSL through PowerShell interop.

| # | Command | Exit | Observed output |
|---|---|---|---|
| 1 | `powershell.exe -NoProfile -Command "& 'C:\Users\lishu\.pi\agent\bin\pi.ps1' --version"` | 0 | `1.12.0` |
| 2 | `powershell.exe -NoProfile -File 'C:\Users\lishu\.pi\agent\bin\pi.ps1' --version` | 0 | `1.12.0` |
| 3 | `...pi.ps1 --help` | 0 | `--print, -p  Non-interactive mode: process prompt and exit` |
| 4 | `...pi.ps1 --list-models` | 0 | `deepseek/deepseek-flash` and `deepseek/deepseek-v4-pro` |
| 5 | `...pi.ps1 -p -- "Say hello"` | 0 | Pi greeting (`Hello! 👋 I'm ready to help...`) |

Conclusion: non-interactive invocation uses **`--print` / `-p`** with the prompt
as a message argument; `--` terminates option parsing. The runner always passes
the prompt as a single argv element after `--`.

## 2. What was implemented

New Python package under `runner/` (standard library only):

- `runner/cli.py` — CLI with `status`, `list`, `run`; `--config`, `--version`.
- `runner/config.py` — JSON config loading + validation (repository, work_dir
  allowlist, pi_command, model, ledger/log/report paths).
- `runner/github_client.py` — read-only GitHub Issues client (`urllib`), token
  read only from `GITHUB_TOKEN`, excludes pull requests.
- `runner/ledger.py` — SQLite ledger with `UNIQUE(repository, issue_number)`
  duplicate guard.
- `runner/executor.py` — orchestration: eligibility filter, dry-run default,
  per-task confirmation, Pi subprocess (no shell), exit-code/timestamp capture,
  report writing, and allowlist re-check before every run.
- `runner/config.example.json` — local-only config example.
- `docs/RUNNER_SETUP.md` — PowerShell/WSL2 setup, commands, troubleshooting, rollback.
- `.gitignore` — ignores credentials, local config, `*.db`, logs, reports,
  `__pycache__`, `.venv`, `*.zip`, worktrees.

Tests under `tests/` (mocked GitHub transport and mocked Pi process; no network,
no real Pi): `test_config.py`, `test_github_client.py`, `test_ledger.py`,
`test_executor.py`, `test_cli.py`.

## 3. Files changed

- `runner/__init__.py`, `runner/__main__.py`, `runner/cli.py`, `runner/config.py`,
  `runner/github_client.py`, `runner/ledger.py`, `runner/executor.py`,
  `runner/config.example.json`
- `tests/__init__.py`, `tests/test_config.py`, `tests/test_github_client.py`,
  `tests/test_ledger.py`, `tests/test_executor.py`, `tests/test_cli.py`
- `.gitignore`, `README.md`, `docs/RUNNER_SETUP.md`, this report

## 4. Test evidence

WSL2 Python 3.12.3 has no `pip`/`ensurepip`/`venv`. pytest 7.4.4 was bootstrapped
locally (no `sudo`, no global change) from Ubuntu package files downloaded with
`apt-get download` into `~/.local/share/pytest-bundle/`.

### Command 1 (pytest)

```
PYTHONPATH=~/.local/share/pytest-bundle/root/usr/lib/python3/dist-packages python3 -m pytest -q
```

- Exit code: `0`
- Output: `42 passed in 1.59s`

### Command 2 (stdlib unittest, no pytest required)

```
python3 -m unittest discover -s tests -v
```

- Exit code: `0`
- Output: `Ran 42 tests ...` — `OK`

### Command 3 (Windows pytest — conda env `pi-bridge-test`, Python 3.12.16, pytest 9.2.0)

```
python -m pytest -q
```

- Exit code: `0`
- Output: `42 passed in 0.33s`

### Command 4 (CLI help)

```
python3 -m runner --help
```

- Exit code: `0`
- Output: usage line with `{status,list,run}` and all options.

### Command 5 (status, no token)

```
env -u GITHUB_TOKEN python3 -m runner --config /tmp/pi-runner-config.json status
```

- Exit code: `0`
- Output: configuration summary; `GITHUB_TOKEN: NOT SET`; `Ledger: rows: 0`;
  `open eligible issues: unknown (GITHUB_TOKEN not set)`. No token value printed.

### Command 6 (list/run without token are rejected)

```
env -u GITHUB_TOKEN python3 -m runner ... list   # exit 2
env -u GITHUB_TOKEN python3 -m runner ... run    # exit 2
```

- Output: `error: GITHUB_TOKEN environment variable is not set`

## 5. Acceptance criteria mapping

| Criterion | Result |
|---|---|
| `python -m runner --help` succeeds | PASS (exit 0) |
| `python -m pytest -q` passes offline | PASS (42 passed on Windows and WSL2) |
| Dry-run lists eligible issues without invoking Pi | PASS (tested: invoker not called) |
| Duplicate issue cannot execute twice | PASS (SQLite UNIQUE constraint; test covers) |
| Real execution opt-in + human confirmation | PASS (tested: rejected without confirmation) |
| Unsafe paths and unapproved execution rejected | PASS (tests cover both) |
| Documentation matches verified Pi CLI behavior | PASS (see section 1) |
| Exact test commands + results + limitations | PASS (this report) |

## 6. Limitations

- pytest is not installed system-wide in WSL2; it is bootstrapped locally (see
  section 4). The test suite is also runnable via stdlib `unittest`.
- Real end-to-end Pi execution on a real GitHub issue was **not** performed:
  doing so requires the operator to provide `GITHUB_TOKEN` and explicitly
  approve a task. Only the non-interactive invocation mechanics were verified
  with a trivial prompt (section 1, command 5).
- When invoking the Windows Pi from WSL2, `work_dir`/`cwd` cross-boundary path
  handling is environment-specific and should be confirmed by the operator on
  first use (documented in `docs/RUNNER_SETUP.md`).

## 7. Safety notes

- No token, password, `.env`, or proprietary data was committed.
- The pre-existing untracked `pi-chatgpt-bridge-next-step.zip` was left
  untouched and added to `.gitignore` (treated as untrusted data).
- No packages were installed globally; no system settings changed; no services
  created; nothing was pushed or merged. Commits and PR are left for the human
  operator to review.

## 8. Windows follow-up fix

A follow-up fixed a Windows-only SQLite file-lock bug in `runner/ledger.py`
(open connections were never closed, so `tempfile` cleanup raised `WinError 32`).
The `Ledger` class now supports context-manager usage, `close()` is idempotent,
`record()` rolls back cleanly on duplicate, and all tests close their
connections. Full details and exact command results are in
`.ai-collaboration/REPORTS/LEDGER_WINDOWS_FIX.md`.
