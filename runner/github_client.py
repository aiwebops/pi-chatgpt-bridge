"""Minimal GitHub Issues API client using only the standard library.

The fine-grained token is read from the ``GITHUB_TOKEN`` environment variable.
It is never persisted, logged, or embedded in URLs.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, List, Optional


class GitHubError(Exception):
    """Raised for any GitHub API transport or HTTP error."""


@dataclass
class Issue:
    number: int
    title: str
    body: str
    state: str
    labels: List[str] = field(default_factory=list)
    html_url: str = ""

    def has_label(self, name: str) -> bool:
        return name in self.labels


# A transport receives (url, headers) and returns (status, bytes).
Transport = Callable[[str, dict], tuple]


def _default_transport(url: str, headers: dict) -> tuple:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except urllib.error.URLError as exc:
        raise GitHubError(f"Network error contacting GitHub: {exc.reason}")


class GitHubClient:
    """Read-only client for the GitHub Issues REST API."""

    def __init__(
        self,
        repository: str,
        token: Optional[str] = None,
        api_base: str = "https://api.github.com",
        transport: Optional[Transport] = None,
    ) -> None:
        self.repository = repository
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN", "")
        self.api_base = api_base.rstrip("/")
        self._transport = transport or _default_transport

    @staticmethod
    def from_env(repository: str, api_base: str = "https://api.github.com") -> "GitHubClient":
        token = os.environ.get("GITHUB_TOKEN", "")
        return GitHubClient(repository=repository, token=token, api_base=api_base)

    def _headers(self) -> dict:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pi-runner-mvp",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _get_json(self, path: str) -> object:
        url = f"{self.api_base}{path}"
        status, body = self._transport(url, self._headers())
        if status < 200 or status >= 300:
            snippet = ""
            if isinstance(body, (bytes, bytearray)):
                snippet = body[:200].decode("utf-8", errors="replace")
            raise GitHubError(
                f"GitHub API {path} returned HTTP {status}: {snippet}"
            )
        try:
            return json.loads(body)
        except (json.JSONDecodeError, TypeError) as exc:
            raise GitHubError(f"GitHub API returned non-JSON response: {exc}")

    def list_open_issues(self, label: Optional[str] = None) -> List[Issue]:
        """Return open issues for the configured repository.

        Items that are actually pull requests are excluded.
        """
        params = {"state": "open", "per_page": "100"}
        if label:
            params["labels"] = label
        query = urllib.parse.urlencode(params)
        path = f"/repos/{self.repository}/issues?{query}"
        raw = self._get_json(path)
        if not isinstance(raw, list):
            raise GitHubError(f"GitHub API returned unexpected payload for {path}")

        issues: List[Issue] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            if "pull_request" in item:
                continue
            labels = [
                lab.get("name", "")
                for lab in item.get("labels", [])
                if isinstance(lab, dict)
            ]
            issues.append(
                Issue(
                    number=int(item.get("number", 0)),
                    title=str(item.get("title", "")),
                    body=str(item.get("body") or ""),
                    state=str(item.get("state", "")),
                    labels=labels,
                    html_url=str(item.get("html_url", "")),
                )
            )
        return issues
