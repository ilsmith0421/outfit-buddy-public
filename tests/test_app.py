"""app.py's /health: the commit field that tells a stale closet server from a current one."""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SERVER_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server")
sys.path.insert(0, SERVER_DIR)

from outfit_buddy import app  # noqa: E402


class FakeCloset:
    def count_items(self):
        return 3


class FakeRequest:
    closet = FakeCloset()


class HealthCommitTest(unittest.TestCase):
    def test_health_reports_the_commit_the_code_came_from(self):
        status, body = app.get_health(FakeRequest())
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["items"], 3)
        want = subprocess.run(["git", "-C", SERVER_DIR, "log", "-1", "--format=%H", "--", "."],
                              capture_output=True, text=True).stdout.strip()[:12]
        self.assertRegex(want, "^[0-9a-f]{12}$")
        self.assertEqual(body["commit"], want)

    def test_commit_is_read_once_at_start(self):
        self.assertEqual(app.get_health(FakeRequest())[1]["commit"], app.CODE_COMMIT)

    def test_unknown_outside_a_git_repo(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": os.path.dirname(d)}):
            self.assertEqual(app.code_commit(d), "unknown")

    def test_unknown_without_git(self):
        with mock.patch.dict(os.environ, {"PATH": ""}):
            self.assertEqual(app.code_commit(SERVER_DIR), "unknown")


if __name__ == "__main__":
    unittest.main()
