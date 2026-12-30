"""Command-line interface for Pi Runner MVP.

Commands:

- ``status``   show configuration and queue/ledger state without secrets
- ``list``     list open issues eligible for Pi execution
- ``run``      dry-run (default) or, with ``--execute`` + confirmation, run Pi
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

from runner import __version__
from runner.config import Config, ConfigError, load_config
from runner.executor import Executor, RunSummary
from runner.github_client import GitHubClient, GitHubError
from runner.ledger import Ledger


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="runner",
        description="Pi Runner MVP: safely run Pi Agent on GitHub issues after approval.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--config",
        default=None,
        help="Path to the JSON config file (default: PI_RUNNER_CONFIG or runner/config.local.json)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show configuration and queue state (no secrets)")

    p_list = sub.add_parser("list", help="List open issues eligible for Pi execution")
    p_list.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_run = sub.add_parser("run", help="Run eligible issues (dry-run by default)")
    p_run.add_argument(
        "--execute",
        action="store_true",
        help="Actually invoke Pi. Requires per-task confirmation (or --yes).",
    )
    p_run.add_argument(
        "--yes",
        action="store_true",
        help="Skip the per-task prompt. Use only for explicit, reviewed approval.",
    )
    p_run.add_argument("--issue", type=int, default=None, help="Run only this issue number")
    return parser


def _load(argv: argparse.Namespace) -> Config:
    try:
        return load_config(argv.config)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)


def _github_token_status() -> str:
    return "set (value not shown)" if os.environ.get("GITHUB_TOKEN") else "NOT SET"


def cmd_status(config: Config) -> int:
    print("Configuration:")
    for key, value in config.redacted().items():
        if isinstance(value, list):
            value = ", ".join(value)
        print(f"  {key}: {value}")
    print("Secrets:")
    print(f"  GITHUB_TOKEN: {_github_token_status()}")

    ledger = Ledger(config.db_path)
    try:
        stats = ledger.stats()
        print("Ledger:")
        print(f"  rows: {stats['total']}")
        if stats["by_status"]:
            for status, count in sorted(stats["by_status"].items()):
                print(f"    {status}: {count}")
    finally:
        ledger.close()

    print("Queue:")
    if not os.environ.get("GITHUB_TOKEN"):
        print("  open eligible issues: unknown (GITHUB_TOKEN not set)")
    else:
        try:
            client = GitHubClient.from_env(config.repository)
            executor = Executor(config, client, ledger)
            count = len(executor.eligible_issues())
            print(f"  open eligible issues: {count}")
        except GitHubError as exc:
            print(f"  open eligible issues: unknown ({exc})")
    return 0


def cmd_list(config: Config, as_json: bool = False) -> int:
    if not os.environ.get("GITHUB_TOKEN"):
        print("error: GITHUB_TOKEN environment variable is not set", file=sys.stderr)
        return 2

    client = GitHubClient.from_env(config.repository)
    try:
        issues = client.list_open_issues(label=config.label or None)
    except GitHubError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    ledger = Ledger(config.db_path)
    try:
        executor = Executor(config, client, ledger)
        eligible = [i for i in issues if executor.is_eligible(i)]
    finally:
        ledger.close()

    if as_json:
        payload = [
            {
                "number": i.number,
                "title": i.title,
                "labels": i.labels,
                "html_url": i.html_url,
                "state": i.state,
            }
            for i in eligible
        ]
        print(json.dumps(payload, indent=2))
    else:
        if not eligible:
            print("No eligible open issues found.")
        for i in eligible:
            print(f"#{i.number} [{', '.join(i.labels) or 'no labels'}] {i.title}")
            if i.html_url:
                print(f"  {i.html_url}")
    return 0


def _print_summary(summary: RunSummary, execute: bool) -> None:
    mode = "execute" if execute else "dry-run"
    print(f"Mode: {mode}")
    print(f"Eligible issues: {summary.eligible}")
    print(f"Already executed (skipped): {summary.skipped_duplicate}")
    if execute:
        print(f"Rejected (not confirmed): {summary.rejected}")
        for result in summary.executed:
            print(
                f"  executed #{result.issue_number}: status={result.status} "
                f"exit={result.exit_code} ({result.duration_seconds:.2f}s)"
            )
    else:
        print(f"Would run (dry-run): {summary.would_run}")


def cmd_run(
    config: Config,
    execute: bool = False,
    yes: bool = False,
    issue: Optional[int] = None,
) -> int:
    # Both dry-run and execute need to query GitHub, so a token is required.
    if not os.environ.get("GITHUB_TOKEN"):
        print("error: GITHUB_TOKEN environment variable is not set", file=sys.stderr)
        return 2

    client = GitHubClient.from_env(config.repository)
    ledger = Ledger(config.db_path)
    executor = Executor(config, client, ledger)
    try:
        summary = executor.run(execute=execute, yes=yes, issue_number=issue)
    except GitHubError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        ledger.close()

    _print_summary(summary, execute)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "status":
        return cmd_status(_load(args))
    if args.command == "list":
        return cmd_list(_load(args), as_json=args.json)
    if args.command == "run":
        return cmd_run(
            _load(args), execute=args.execute, yes=args.yes, issue=args.issue
        )
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
