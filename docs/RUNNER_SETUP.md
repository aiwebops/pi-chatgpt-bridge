# Pi Runner MVP — Setup and Operations

This document describes how to configure and operate the Pi Runner MVP on this
workstation (Windows + WSL2). The runner is a small Python package that polls
GitHub Issues and invokes the locally installed Pi Agent **only after explicit
approval**. Dry-run is the default; Pi is never called unless you pass
`--execute` and confirm each task.

## Verified environment (observed, not assumed)

- Pi Agent version: **1.12.0**
  - Verified with: `pi --version` (via PowerShell) → `1.12.0`
- Pi non-interactive mode: **`--print` / `-p`**
  - Verified with: `pi --help` → `--print, -p  Non-interactive mode: process prompt and exit`
- Available models (via `pi --list-models`): `deepseek/deepseek-flash`,
  `deepseek/deepseek-v4-pro`
- Node.js on Windows: **v24.19.0** (nvm4w). Node is *not* on the WSL2 `PATH`.
- Python in WSL2: **3.12.3** (stdlib only; no `pip`/`ensurepip`/`venv` installed).
- Pi install path (Windows): `C:\Users\lishu\.pi\agent\bin\pi.ps1`

## Prerequisites

- A GitHub **fine-grained** personal access token with read-only access to the
  target repository's issues. Export it only in your shell session:
  - PowerShell: `$env:GITHUB_TOKEN = "github_pat_..."` (never commit it)
  - WSL2: `export GITHUB_TOKEN=github_pat_...`
- Python 3.11+ (standard library is sufficient for the runner itself).

## Configuration

1. Copy the example config and edit it:

   ```bash
   cp runner/config.example.json runner/config.local.json
   ```

2. Set the fields:

   | Field | Meaning |
   |---|---|
   | `repository` | `owner/repo` to poll |
   | `label` | (optional) GitHub label used to select issues |
   | `marker` | (optional) title/body marker convention, e.g. `[pi-run]` |
   | `work_dir` | directory where Pi runs; must be inside `allowed_dirs` |
   | `allowed_dirs` | explicit allowlist; the runner refuses to run anywhere else |
   | `pi_command` | argv used to launch Pi (see below) |
   | `pi_model` | model passed via `--model` (e.g. `deepseek/deepseek-v4-pro`) |
   | `db_path` / `report_dir` / `log_dir` | local state locations |
   | `timeout_seconds` | per-task timeout |

### `pi_command` examples

**WSL2 with Pi installed inside WSL** (POSIX path):

```json
{ "pi_command": ["pi"], "work_dir": "/mnt/e/workspace/your-project" }
```

**WSL2 invoking the Windows Pi via PowerShell interop** (verified invocation):

```json
{
  "pi_command": ["powershell.exe", "-NoProfile", "-File", "C:\\Users\\lishu\\.pi\\agent\\bin\\pi.ps1"],
  "work_dir": "E:\\workspace\\your-project"
}
```

> The non-interactive invocation was verified with:
> `powershell.exe -NoProfile -File 'C:\Users\lishu\.pi\agent\bin\pi.ps1' -p -- "Say hello"`
> which returned the Pi greeting and exited `0`. Because a Windows Pi process
> resolves Windows paths, cross-boundary `work_dir` handling should be confirmed
> by the operator on first use (see Troubleshooting).

**Windows PowerShell (native)**:

```json
{
  "pi_command": ["C:\\Users\\lishu\\.pi\\agent\\bin\\pi.cmd"],
  "work_dir": "E:\\workspace\\your-project"
}
```

## Issue selection convention

If you cannot configure GitHub labels, prefix eligible issue titles with the
`marker` (default `[pi-run]`). The runner treats an issue as eligible when:

- it has the configured `label` (if `label` is set), **and**
- its title or body contains the `marker` (if `marker` is set).

If neither `label` nor `marker` is set, all open issues are considered eligible.

## Commands

```bash
# Help (always works, no config needed)
python -m runner --help

# Show configuration and queue state (never prints the token)
python -m runner --config runner/config.local.json status

# List eligible open issues
python -m runner --config runner/config.local.json list

# Dry-run (default): show what would run, do NOT invoke Pi
python -m runner --config runner/config.local.json run

# Real execution: still prompts for each task unless --yes
python -m runner --config runner/config.local.json run --execute
python -m runner --config runner/config.local.json run --execute --yes
python -m runner --config runner/config.local.json run --execute --issue 12
```

The `--config` flag can be omitted if `PI_RUNNER_CONFIG` is set or the file is at
`runner/config.local.json`.

## Safety model

- **Dry-run by default.** Pi is invoked only with `--execute` **and** confirmation.
- **Never a shell.** Pi runs via `subprocess` with `shell=False`. The issue body
  is passed as a single argv element and is never interpreted by a shell.
- **Issue text is context, not commands.** The prompt explicitly tells Pi not to
  execute the body as a shell command.
- **Allowlist enforcement.** `work_dir` must be inside `allowed_dirs`; this is
  re-checked immediately before every execution.
- **Duplicate prevention.** The SQLite ledger has `UNIQUE(repository, issue_number)`,
  so an issue cannot execute twice unintentionally.
- **No secrets.** The token comes only from `GITHUB_TOKEN`; it is never stored,
  logged, or shown by `status`.

## Running tests

The tests are fully offline (mocked GitHub client, mocked Pi process). This
workstation's WSL2 Python has no `pip`/`pytest`; pytest 7.4.4 was bootstrapped
locally (no `sudo`, no global change) from Ubuntu package files:

```bash
# One-time bootstrap into a local directory (not committed, not global):
mkdir -p ~/.local/share/pytest-bundle && cd /tmp
for p in python3-pytest python3-iniconfig python3-packaging python3-pluggy; do apt-get download $p; done
mkdir -p root && for d in *.deb; do dpkg-deb -x "$d" root/; done
cp -r root ~/.local/share/pytest-bundle/root

# Run the suite:
cd /path/to/pi-chatgpt-bridge
PYTHONPATH=~/.local/share/pytest-bundle/root/usr/lib/python3/dist-packages python3 -m pytest -q

# Equivalent stdlib-only run (no pytest needed):
python3 -m unittest discover -s tests -v
```

## Start / stop

- The runner is a **one-shot CLI**, not a daemon. It does not schedule itself,
  create services, or run in the background. "Start" = run a command; "stop" =
  let the command finish or interrupt it with `Ctrl+C`.

## Troubleshooting

- `GITHUB_TOKEN environment variable is not set` → export the token in the
  current shell only.
- `Config file not found` → copy `runner/config.example.json` to
  `runner/config.local.json`.
- `work_dir is not inside any allowed directory` → fix `work_dir` or add the
  directory to `allowed_dirs`.
- `GitHub API ... returned HTTP 401/403` → the token is missing, expired, or
  lacks read access to the repository issues.
- Windows Pi invoked from WSL resolves Windows paths: if the Pi process cannot
  see the project, test the boundary by running the documented
  `powershell.exe -NoProfile -File ...pi.ps1 --version` and a trivial `-p`
  prompt from the same working directory.
- Issue body contains very large text or quotes: the runner passes it as a single
  argv element without a shell; if your platform's process boundary mangles it,
  consider installing Pi natively inside WSL2.

## Rollback

The runner only writes to `db_path`, `report_dir`, and `log_dir` (all local and
git-ignored), plus the directory where you kept your copy of
`runner/config.local.json`. To roll back:

1. Delete `runner/config.local.json` (or restore it from backup).
2. Delete the ledger and generated logs/reports: `rm -rf runner/ledger.db* runner/logs runner/reports`.
3. `git checkout main` (or delete the feature branch) to remove the code. No
   system settings, services, or global packages were changed by the runner.
