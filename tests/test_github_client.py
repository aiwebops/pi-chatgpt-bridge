"""Tests for runner.github_client (mocked transport, no network)."""

import json
import unittest

from runner.github_client import GitHubClient, GitHubError, Issue


def _issue_payload(number, title="t", body="b", labels=(), html_url=""):
    return {
        "number": number,
        "title": title,
        "body": body,
        "state": "open",
        "labels": [{"name": name} for name in labels],
        "html_url": html_url,
    }


class FakeTransport:
    def __init__(self, payloads, status=200):
        self.payloads = payloads
        self.status = status
        self.calls = []

    def __call__(self, url, headers):
        self.calls.append((url, headers))
        return self.status, json.dumps(self.payloads).encode("utf-8")


class TestListOpenIssues(unittest.TestCase):
    def test_parses_issues_and_excludes_pull_requests(self):
        payload = [
            _issue_payload(1, title="one", labels=["pi-runner"], html_url="http://x/1"),
            {"number": 2, "title": "pr", "pull_request": {}},
        ]
        transport = FakeTransport(payload)
        client = GitHubClient("acme/project", token="tok", transport=transport)

        issues = client.list_open_issues(label="pi-runner")

        self.assertEqual(len(issues), 1)
        self.assertIsInstance(issues[0], Issue)
        self.assertEqual(issues[0].number, 1)
        self.assertEqual(issues[0].html_url, "http://x/1")
        self.assertTrue(issues[0].has_label("pi-runner"))

    def test_label_is_encoded_in_query(self):
        transport = FakeTransport([])
        client = GitHubClient("acme/project", token="tok", transport=transport)
        client.list_open_issues(label="pi-runner")
        url = transport.calls[0][0]
        self.assertIn("state=open", url)
        self.assertIn("labels=pi-runner", url)
        self.assertIn("/repos/acme/project/issues", url)

    def test_auth_header(self):
        transport = FakeTransport([])
        client = GitHubClient("acme/project", token="secret-token", transport=transport)
        client.list_open_issues()
        headers = transport.calls[0][1]
        self.assertEqual(headers["Authorization"], "Bearer secret-token")
        self.assertEqual(headers["Accept"], "application/vnd.github+json")

    def test_http_error_raises(self):
        transport = FakeTransport([], status=401)
        client = GitHubClient("acme/project", token="tok", transport=transport)
        with self.assertRaises(GitHubError):
            client.list_open_issues()

    def test_no_label_query(self):
        transport = FakeTransport([])
        client = GitHubClient("acme/project", token="tok", transport=transport)
        client.list_open_issues()
        self.assertNotIn("labels=", transport.calls[0][0])


if __name__ == "__main__":
    unittest.main()
