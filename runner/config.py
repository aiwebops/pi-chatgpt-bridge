"""Configuration loading and validation for Pi Runner MVP.

The runner is driven by a small JSON configuration file. Credentials are *not*
part of the configuration: the GitHub fine-grained token is read only from the
``GITHUB_TOKEN`` environment variable at runtime.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


class ConfigError(Exception):
    """Raised when the configuration file is missing or invalid."""


@dataclass
class Config:
    repository: str
    work_dir: str
    allowed_dirs: List[str]
    pi_command: List[str]
    pi_model: str = ""
    label: str = ""
    marker: str = ""
    db_path: str = "runner/ledger.db"
    report_dir: str = "runner/reports"
    log_dir: str = "runner/logs"
    timeout_seconds: int = 1800

    def redacted(self) -> dict:
        """Return a dict safe to print (no secrets)."""
        return {
            "repository": self.repository,
            "label": self.label or "(none)",
            "marker": self.marker or "(none)",
            "work_dir": self.work_dir,
            "allowed_dirs": list(self.allowed_dirs),
            "db_path": self.db_path,
            "report_dir": self.report_dir,
            "log_dir": self.log_dir,
            "pi_command": list(self.pi_command),
            "pi_model": self.pi_model or "(default)",
            "timeout_seconds": self.timeout_seconds,
        }


def _resolve(path_str: str) -> str:
    """Resolve a path to an absolute, normalized form without requiring it to exist."""
    return str(Path(path_str).expanduser().resolve())


def is_path_allowed(path: str, allowed_dirs: List[str]) -> bool:
    """Return True if *path* is inside one of the allowlisted directories."""
    target = Path(path).resolve()
    for allowed in allowed_dirs:
        allowed_path = Path(allowed).resolve()
        try:
            target.relative_to(allowed_path)
            return True
        except ValueError:
            continue
    return False


def _load_json(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise ConfigError(
            f"Config file not found: {path}. "
            "Copy runner/config.example.json to runner/config.local.json and edit it."
        )
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Config file {path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise ConfigError(f"Config file {path} must contain a JSON object.")
    return data


def from_dict(data: dict, source: str = "<dict>") -> Config:
    """Build a validated :class:`Config` from a plain dict."""
    missing = [
        key
        for key in ("repository", "work_dir", "allowed_dirs", "pi_command")
        if key not in data
    ]
    if missing:
        raise ConfigError(f"Config {source} is missing required keys: {', '.join(missing)}")

    repository = str(data["repository"]).strip()
    if "/" not in repository or repository.startswith("/") or repository.endswith("/"):
        raise ConfigError(
            f"Config {source}: 'repository' must look like 'owner/repo', got {repository!r}"
        )

    work_dir = _resolve(str(data["work_dir"]))
    allowed_dirs_raw = data["allowed_dirs"]
    if not isinstance(allowed_dirs_raw, list) or not allowed_dirs_raw:
        raise ConfigError(f"Config {source}: 'allowed_dirs' must be a non-empty list.")
    allowed_dirs = [_resolve(str(d)) for d in allowed_dirs_raw]

    if not is_path_allowed(work_dir, allowed_dirs):
        raise ConfigError(
            f"Config {source}: 'work_dir' ({work_dir}) is not inside any allowed directory."
        )

    pi_command = data["pi_command"]
    if not isinstance(pi_command, list) or not pi_command:
        raise ConfigError(f"Config {source}: 'pi_command' must be a non-empty list.")
    pi_command = [str(part) for part in pi_command]

    timeout = data.get("timeout_seconds", 1800)
    if not isinstance(timeout, int) or timeout <= 0:
        raise ConfigError(f"Config {source}: 'timeout_seconds' must be a positive integer.")

    return Config(
        repository=repository,
        work_dir=work_dir,
        allowed_dirs=allowed_dirs,
        pi_command=pi_command,
        pi_model=str(data.get("pi_model", "") or ""),
        label=str(data.get("label", "") or "").strip(),
        marker=str(data.get("marker", "") or ""),
        db_path=str(data.get("db_path", "runner/ledger.db")),
        report_dir=str(data.get("report_dir", "runner/reports")),
        log_dir=str(data.get("log_dir", "runner/logs")),
        timeout_seconds=timeout,
    )


def default_config_path() -> str:
    return os.environ.get("PI_RUNNER_CONFIG", "runner/config.local.json")


def load_config(path: str | None = None) -> Config:
    path = path or default_config_path()
    data = _load_json(path)
    return from_dict(data, source=path)
