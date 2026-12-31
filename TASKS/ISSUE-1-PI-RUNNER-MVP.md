# Task: Pi Runner MVP

- GitHub Issue: https://github.com/aiwebops/pi-chatgpt-bridge/issues/1
- Task ID: RUNNER-MVP-001
- Target branch: task/pi-runner-mvp
- Base branch: main
- Priority: High
- Status: READY

## Goal
Build the first safe, manually started Python runner that polls GitHub Issues and invokes the locally installed Pi Agent only after explicit approval. This is a short infrastructure milestone; after it is validated, development can move to the user's actual target project.

## Workstation context
- Windows workstation with WSL2 available.
- Local workspace root: E:\workspace
- Pi Agent installed; DeepSeek is available through Pi.
- Git access to GitHub and Gitee works, though direct GitHub HTTPS fetch previously had one transient network failure.
- Do not assume Pi CLI flags or runtime behavior. Inspect installed version and verify help output.

## Scope
1. Inspect the existing repository and AGENTS.md before editing.
2. Verify Pi CLI version and supported non-interactive invocation using local help output. Record exact commands and observed output. Do not invent flags.
3. Implement a minimal Python package under runner/:
   - CLI: `python -m runner --help`
   - `status` command showing configuration and queue state without secrets.
   - `list` command listing open Issues tagged/labelled for Pi execution (or document a simple title/body convention if labels cannot be configured).
   - GitHub API client using a fine-grained token read only from environment variable `GITHUB_TOKEN`.
   - SQLite ledger with unique repository + issue number to prevent duplicate execution.
   - Dry-run is the default.
   - Explicit per-task confirmation before Pi is invoked.
   - Capture process exit code, timestamps, stdout/stderr paths, and report summary.
4. Add local-only config example and .gitignore entries for credentials, local config, database, logs, generated reports, and temporary worktrees.
5. Add unit tests with mocked GitHub API and mocked Pi process. Tests must not access network or invoke real Pi.
6. Document Windows PowerShell and WSL2 setup, start/stop, troubleshooting, and rollback.
7. Keep implementation small and auditable. Prefer Python standard library; add dependencies only when justified.

## Safety requirements
- Never execute issue body as shell command.
- Issue text is task context for Pi, not an OS command.
- Restrict allowed working directories to an explicit local allowlist.
- Do not run commands outside the configured project directory.
- Do not automatically install packages globally, change system settings, create Windows services, schedule tasks, merge PRs, deploy, delete files, or push to main.
- No secrets or proprietary project data in GitHub artifacts.
- Do not log token values or full environment variables.
- Keep all code changes on this feature branch.

## Acceptance criteria
- `python -m runner --help` succeeds.
- `python -m pytest -q` passes offline.
- Dry-run lists eligible issues without invoking Pi.
- Duplicate issue cannot execute twice unintentionally.
- Real Pi execution is opt-in and requires a human confirmation prompt.
- Tests demonstrate that unsafe paths and unapproved execution are rejected.
- Documentation matches verified Pi CLI behavior.
- Provide exact test commands, results, and limitations.

## Deliverables
- runner package
- tests
- .gitignore updates
- README/setup documentation
- implementation report in `.ai-collaboration/RUNNER_MVP_REPORT.md`

## Completion
Commit changes on this branch and open a Pull Request to main. Do not merge the PR.