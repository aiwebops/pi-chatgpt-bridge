# Pi ↔ ChatGPT Collaboration Bridge

This repository contains **non-sensitive collaboration documents only**. It is a hand-off mechanism, not a live connection to a local computer.

## Workflow
1. ChatGPT prepares a task document.
2. A human copies/commits it to this repository.
3. Pi reads the task and performs work in the local project workspace.
4. Pi writes progress, technical notes, and test evidence.
5. A human pushes the reports and shares the repository URL or uploads the files to ChatGPT.
6. ChatGPT reviews the evidence and prepares the next task.

## Security
This repository is public. Never commit source code, datasets, model weights, logs containing private data, credentials, access tokens, `.env` files, internal URLs, or proprietary technical details. Use an approved private repository for company-confidential work. Do not put secrets in Git history; deleting a file later does not erase its history.

## Repository structure
- `.ai-collaboration/00_PROJECT_BRIEF.md` — project-independent protocol overview
- `.ai-collaboration/01_TASK.md` — current task from ChatGPT
- `.ai-collaboration/02_PROGRESS.md` — Pi status report
- `.ai-collaboration/03_TECHNICAL_REPORT.md` — implementation notes
- `.ai-collaboration/04_REVIEW.md` — review feedback
- `.ai-collaboration/05_TEST_REPORT.md` — reproducible test evidence
- `.ai-collaboration/history/` — archived task cycles

## Important limitation
ChatGPT cannot see the local Pi process or automatically poll this repository in this setup. The user must synchronize Git and provide the repository URL or upload the relevant report files in the ChatGPT conversation.

## Pi Runner MVP
A small, safe, manually started Python runner that polls GitHub Issues and invokes
the locally installed Pi Agent only after explicit approval. See
[docs/RUNNER_SETUP.md](docs/RUNNER_SETUP.md) for setup, operations, and rollback.

```bash
python -m runner --help                 # help
python -m runner status                 # config + queue state (no secrets)
python -m runner list                   # list eligible open issues
python -m runner run                    # dry-run (default)
python -m runner run --execute --issue 12   # real run, requires confirmation
```

Key safety properties: dry-run by default, never a shell, issue text is task
context (not a command), working-directory allowlist, and a SQLite ledger with a
`UNIQUE(repository, issue_number)` constraint that prevents duplicate execution.
