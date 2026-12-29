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
