"""Entry point for ``python -m runner``.

Exposes the ``closeout`` subcommand — the explicit end-of-task lifecycle hook.
The allowlist is mandatory and explicit; there is no default ``"."``.
"""

import argparse
import json
import sys
from typing import List, Optional

from runner.closeout import Closeout


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="runner",
        description="Pi Runner — automatic GitHub session closeout.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("closeout", help="Commit and push task-end reports safely")
    p.add_argument("--task-id", required=True, help="Task ID (e.g. INFRA-GIT-AUTH-002)")
    p.add_argument("--message", required=True, help="Commit message")
    p.add_argument("--allowlist", nargs="*", required=True,
                   help="Explicit allowlisted paths/prefixes to stage (required)")
    p.add_argument("--file", nargs="*", default=None,
                   help="Explicit files to stage (must be within allowlist)")
    p.add_argument("--no-push", action="store_true", help="Commit only, do not push")
    p.add_argument("--repo", default=".", help="Repository path")
    p.add_argument("--json", action="store_true", help="Emit machine-readable result")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command != "closeout":
        return 2

    files = args.file if args.file is not None else []

    try:
        closeout = Closeout(repo_path=args.repo, allowlist=args.allowlist)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    result = closeout.run(
        task_id=args.task_id,
        commit_message=args.message,
        files_to_stage=files,
        push=not args.no_push,
    )

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(f"task_id={result.task_id}")
        print(f"status={result.status}")
        print(f"already_synced={result.already_synced}")
        print(f"branch={result.branch}")
        print(f"local_sha={result.local_sha}")
        print(f"remote_sha={result.remote_sha}")
        print(f"files_changed={result.files_changed}")
        print(f"secret_scan_hits={len(result.secret_scan_hits)}")
        if result.error:
            print(f"error={result.error}")

    return 0 if result.status in ("SYNCED", "SYNC_PENDING") else 1


if __name__ == "__main__":
    sys.exit(main())
