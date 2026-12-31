# Ledger Windows File-Lock Fix

- Task: `RUNNER-MVP-001` (follow-up fix)
- Status: `DONE`
- Branch: `task/pi-runner-mvp` (base `main`)
- Updated at: `2026-12-30`

## Problem

On Windows, four ledger tests failed with a common error while cleaning up the
per-test temporary directory:

```
PermissionError: [WinError 32] 另一个程序正在使用此文件，进程无法访问。
    'C:\Users\...\AppData\Local\Temp\tmp...\ledger.db'
```

Result before the fix (Windows, conda env `pi-bridge-test`, Python 3.12.16,
pytest 9.2.0): `36 passed, 4 failed`.

## Root cause

`runner/ledger.py` opened a `sqlite3.Connection` in `Ledger.__init__` and never
released it in the tests. The `tests/test_ledger.py` methods created `Ledger(...)`
without calling `close()`. On Windows, SQLite holds a file lock on the database
file for the lifetime of an open connection, so
`tempfile.TemporaryDirectory.cleanup()` (via `shutil.rmtree` → `os.unlink`)
raised `WinError 32`.

The bug was a connection-lifecycle defect, not a `tempfile` issue. It did not
surface on Linux/WSL because POSIX permits unlinking a file that is still open.

## Fix

### `runner/ledger.py`

- Added a `_closed` flag and made `close()` idempotent (safe to call multiple
  times).
- Implemented the context-manager protocol (`__enter__` / `__exit__`) so the
  connection is always released when the `with` block exits, including when an
  exception is raised. `__exit__` returns `False` (never suppresses exceptions).
- Changed `record()` to use `with self._conn:` as a *transaction* context
  manager: it commits on success and rolls back on exception. On
  `sqlite3.IntegrityError` the transaction is rolled back cleanly before
  `DuplicateExecutionError` is re-raised, leaving the connection in a clean
  state. (Note: `with conn:` commits/rolls back a transaction; it does **not**
  close the connection. Closing is handled by `close()`/`__exit__`.)
- Added `_ensure_open()` guards so using a closed ledger fails with a clear
  `RuntimeError` instead of a raw `sqlite3.ProgrammingError`.

### `runner/cli.py`

- `cmd_list` previously created a `Ledger` inline and never closed it. It now
  closes the ledger in a `finally` block, matching `cmd_status` and `cmd_run`.

### `tests/test_ledger.py`

- All tests now use `with Ledger(...) as ledger:`, so each connection is closed
  before the test teardown deletes the temporary directory.
- Added `test_close_is_idempotent_and_guards_use_after_close` (double close is
  a no-op; methods on a closed ledger raise `RuntimeError`).
- Added `test_context_manager_closes_on_exception` (the connection is released
  even when `DuplicateExecutionError` is raised inside the `with` block, and the
  database can be reopened afterwards).

## What was deliberately NOT done

- No `PermissionError` suppression, no retry/backoff around deletion, and no
  `os.unlink`-after-delay. The connection is closed at the correct point instead.
- No change to the public `Ledger` API (`Ledger`, `close`, `record`,
  `is_executed`, `stats`) or to `ExecutionRecord`/`DuplicateExecutionError`.
  The context manager is additive.

## Test evidence

### Windows (conda env `pi-bridge-test`, Python 3.12.16, pytest 9.2.0)

| Command | Exit code | Result |
|---|---|---|
| `python -m pytest tests/test_ledger.py -q` | 0 | `6 passed in 0.08s` |
| `python -m pytest -q` | 0 | `42 passed in 0.33s` |
| `python -m runner --help` | 0 | usage printed correctly |

### WSL2 (Python 3.12.3; pytest 7.4.4 bootstrapped locally)

| Command | Exit code | Result |
|---|---|---|
| `PYTHONPATH=~/.local/share/pytest-bundle/root/usr/lib/python3/dist-packages python3 -m pytest -q` | 0 | `42 passed in 1.59s` |
| `python3 -m unittest discover -s tests` | 0 | `Ran 42 tests ... OK` |

## Files changed

- `runner/ledger.py`
- `runner/cli.py`
- `tests/test_ledger.py`
- `.ai-collaboration/RUNNER_MVP_REPORT.md` (test evidence updated)
- `.ai-collaboration/REPORTS/LEDGER_WINDOWS_FIX.md` (this report)
