"""Tests for runner.config."""

import os
import tempfile
import unittest

from runner.config import (
    Config,
    ConfigError,
    from_dict,
    is_path_allowed,
)


def _valid(tmp: str) -> dict:
    return {
        "repository": "acme/project",
        "work_dir": tmp,
        "allowed_dirs": [tmp],
        "pi_command": ["pi"],
    }


class TestIsPathAllowed(unittest.TestCase):
    def test_inside(self):
        self.assertTrue(is_path_allowed("/tmp/a/b", ["/tmp/a"]))

    def test_outside(self):
        self.assertFalse(is_path_allowed("/tmp/a", ["/tmp/b"]))

    def test_prefix_is_not_parent(self):
        # /tmp/a must not be considered inside /tmp/ab
        self.assertFalse(is_path_allowed("/tmp/ab/c", ["/tmp/a"]))

    def test_resolves_relative(self):
        self.assertTrue(is_path_allowed("x/y", [os.getcwd()]))


class TestFromDict(unittest.TestCase):
    def test_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = from_dict(_valid(tmp))
            self.assertIsInstance(cfg, Config)
            self.assertEqual(cfg.repository, "acme/project")

    def test_missing_keys(self):
        with self.assertRaises(ConfigError):
            from_dict({})

    def test_bad_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = _valid(tmp)
            data["repository"] = "no-slash"
            with self.assertRaises(ConfigError):
                from_dict(data)

    def test_work_dir_outside_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            outside = tempfile.mkdtemp()
            data = _valid(tmp)
            data["work_dir"] = outside
            with self.assertRaises(ConfigError):
                from_dict(data)

    def test_empty_pi_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = _valid(tmp)
            data["pi_command"] = []
            with self.assertRaises(ConfigError):
                from_dict(data)

    def test_bad_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = _valid(tmp)
            data["timeout_seconds"] = 0
            with self.assertRaises(ConfigError):
                from_dict(data)

    def test_redacted_has_no_token(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = from_dict(_valid(tmp))
            red = cfg.redacted()
            self.assertNotIn("token", " ".join(str(v) for v in red.values()).lower())


if __name__ == "__main__":
    unittest.main()
