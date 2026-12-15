"""The Claude Code engine (server/outfit_buddy/claude.py), run against tests/fake_claude.py."""

import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "server"))

from outfit_buddy import claude  # noqa: E402

FAKE = os.path.join(HERE, "fake_claude.py")


class ClaudeJobTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = os.path.join(self.tmp.name, "jobs")
        self.replies = os.path.join(self.tmp.name, "replies.json")
        self.log = os.path.join(self.tmp.name, "runs.jsonl")
        env = mock.patch.dict(os.environ, {"OUTFIT_BUDDY_CLAUDE": FAKE, "FAKE_CLAUDE_REPLIES": self.replies,
                                           "FAKE_CLAUDE_LOG": self.log, "ANTHROPIC_API_KEY": "not-used"})
        env.start()
        self.addCleanup(env.stop)

    def steps(self, *steps):
        with open(self.replies, "w") as f:
            json.dump(list(steps), f)

    def runs(self):
        try:
            with open(self.log) as f:
                return [json.loads(line) for line in f]
        except FileNotFoundError:
            return []

    def job(self, prompt="Pick an outfit.", **kwargs):
        kwargs.setdefault("folder", self.folder)
        return claude.Job(prompt, **kwargs)

    def test_good_json(self):
        self.steps({"reply": '{"shirt": 1, "pants": 2, "shoes": 3, "why": "browns go together"}'})
        job = self.job()
        with self.assertLogs("outfit_buddy.claude", "INFO") as logs:
            value = job.run()
        self.assertEqual(value, {"shirt": 1, "pants": 2, "shoes": 3, "why": "browns go together"})
        runs = self.runs()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["cwd"], os.path.realpath(self.folder))
        self.assertFalse(runs[0]["api_key"], "the account, never the API key")
        argv = runs[0]["argv"]
        self.assertEqual(argv[0], "-p")
        self.assertIn("single JSON object", argv[1])
        self.assertEqual(argv[argv.index("--output-format") + 1], "json")
        self.assertEqual(len(job.durations), 1)
        self.assertTrue(any("took" in line for line in logs.output), logs.output)

    def test_json_inside_prose(self):
        self.steps({"reply": 'Here is the outfit:\n```json\n{"shirt": 4, "why": "a {warm} pick"}\n```\nEnjoy!'})
        self.assertEqual(self.job().run(), {"shirt": 4, "why": "a {warm} pick"})
        self.assertEqual(len(self.runs()), 1)

    def test_bad_json_then_retry(self):
        self.steps({"reply": "Sure! {shirt: 1, oops"}, {"reply": '{"shirt": 1}'})
        self.assertEqual(self.job().run(), {"shirt": 1})
        runs = self.runs()
        self.assertEqual(len(runs), 2)
        retry_prompt = runs[1]["argv"][1]
        self.assertIn("could not be used", retry_prompt)
        self.assertIn("Pick an outfit.", retry_prompt)

    def test_bad_json_twice_fails(self):
        self.steps({"reply": "no json here"}, {"reply": "still none"})
        with self.assertRaises(claude.ClaudeError):
            self.job().run()
        self.assertEqual(len(self.runs()), 2)

    def test_missing_key_is_retried(self):
        self.steps({"reply": '{"shirt": 1}'}, {"reply": '{"shirt": 1, "why": "ok"}'})
        self.assertEqual(self.job(required=["shirt", "why"]).run(), {"shirt": 1, "why": "ok"})
        self.assertIn("'why'", self.runs()[1]["argv"][1])

    def test_timeout(self):
        self.steps({"sleep": 30, "reply": '{"late": true}'})
        job = self.job(timeout=1)
        started = time.monotonic()
        with self.assertRaises(claude.ClaudeTimeout), self.assertLogs("outfit_buddy.claude", "WARNING"):
            job.run()
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(len(self.runs()), 1, "a timeout is not retried")

    def test_failed_run(self):
        self.steps({"exit": 1, "stderr": "not logged in"})
        with self.assertRaisesRegex(claude.ClaudeError, "not logged in"):
            self.job().run()

    def test_error_result(self):
        self.steps({"is_error": True, "reply": "usage limit reached"})
        with self.assertRaisesRegex(claude.ClaudeError, "usage limit"):
            self.job().run()

    def test_images_can_be_read(self):
        photos = os.path.join(self.tmp.name, "photos")
        os.makedirs(photos)
        photo = os.path.join(photos, "shirt.jpg")
        open(photo, "wb").close()
        self.steps({"reply": '{"kind": "shirt"}'})
        self.assertEqual(self.job("Tag this photo.", images=[photo]).run(), {"kind": "shirt"})
        argv = self.runs()[0]["argv"]
        self.assertIn(photo, argv[1])
        self.assertEqual(argv[argv.index("--tools") + 1], "Read")
        self.assertEqual(argv[argv.index("--add-dir") + 1], photos)
        self.assertIn("--restricted", argv)

    def test_no_images_no_tools(self):
        self.steps({"reply": "{}"})
        self.job().run()
        argv = self.runs()[0]["argv"]
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertNotIn("--add-dir", argv)

    def test_default_folder(self):
        with mock.patch.dict(os.environ, {"HOME": self.tmp.name}):
            folder = claude.jobs_folder()
        self.assertEqual(folder, os.path.join(self.tmp.name, ".local", "share", "outfit-buddy", "jobs"))
        self.assertTrue(os.path.isdir(folder))


LIVE = os.environ.get("OUTFIT_BUDDY_LIVE_CLAUDE") == "1"


def solid_png(size, rgb):
    """A size x size PNG of one colour, for the live photo check."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


@unittest.skipUnless(LIVE, "set OUTFIT_BUDDY_LIVE_CLAUDE=1 to run the real claude (uses the signed-in account)")
class LiveClaudeTest(unittest.TestCase):
    """The same job paths with the real `claude -p`, not the stand-in. Opt-in: each run uses the account."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = os.path.join(self.tmp.name, "jobs")
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("OUTFIT_BUDDY_CLAUDE", None)

    def test_good(self):
        job = claude.Job('Answer with {"colour": "<any colour name>"}.', required=["colour"], folder=self.folder)
        value = job.run()
        self.assertIsInstance(value["colour"], str)
        self.assertEqual(len(job.durations), 1)

    def test_timeout_ends_the_run_and_its_children(self):
        pids = []
        real_popen = subprocess.Popen

        def spy(*a, **k):
            proc = real_popen(*a, **k)
            pids.append(proc.pid)
            return proc

        job = claude.Job('Write a 3000-word essay about socks, then answer with {"essay": "<it>"}.',
                         required=["essay"], folder=self.folder, timeout=5)
        started = time.monotonic()
        with mock.patch.object(claude.subprocess, "Popen", spy), self.assertRaises(claude.ClaudeTimeout):
            job.run()
        self.assertLess(time.monotonic() - started, 15)
        self.assertEqual(len(pids), 1, "a timeout is not retried")
        time.sleep(1)
        ps = subprocess.run(["ps", "-e", "-o", "pgid="], capture_output=True, text=True).stdout.split()
        self.assertNotIn(str(pids[0]), ps, "the run's process group is gone")

    def test_default_60_s_limit(self):
        job = claude.Job('Write a 10000-word story about a sock drawer, then answer with {"story": "<it>"}.',
                         required=["story"], folder=self.folder)
        self.assertEqual(job.timeout, 60)
        started = time.monotonic()
        with self.assertRaises(claude.ClaudeTimeout):
            job.run()
        took = time.monotonic() - started
        self.assertGreaterEqual(took, 60)
        self.assertLess(took, 70)
        self.assertEqual(len(job.durations), 1)

    def test_not_json_is_retried(self):
        # A first reply that is not JSON: this job's text is the house shorthand, keys without quotes.
        job = claude.Job("This is a test of a parser. On a first try, copy this exact text as your whole "
                         "reply, unquoted keys and all: {greeting: hello}\nIf you are told your last reply "
                         "could not be used, send proper JSON instead.", required=["greeting"],
                         folder=self.folder)
        with self.assertLogs("outfit_buddy.claude", "INFO") as logs:
            value = job.run()
        self.assertEqual(value["greeting"], "hello")
        self.assertEqual(len(job.durations), 2, "the not-JSON first reply was sent back once")
        self.assertTrue(any("asking once more" in line for line in logs.output), logs.output)

    def test_bad_twice_fails(self):
        def check(value):
            raise ValueError("this answer is never usable")

        job = claude.Job('Answer with {"size": "small"}.', required=["size"], check=check, folder=self.folder)
        with self.assertRaisesRegex(claude.ClaudeError, "not usable after a retry"):
            job.run()
        self.assertEqual(len(job.durations), 2)

    def test_retry_sends_the_error_back(self):
        seen = []

        def check(value):
            seen.append(dict(value))
            if len(seen) == 1:
                raise ValueError("'size' must be the word large, not %r" % value.get("size"))

        job = claude.Job('Answer with {"size": "small"}.', required=["size"], check=check, folder=self.folder)
        value = job.run()
        self.assertEqual(len(job.durations), 2)
        self.assertEqual(len(seen), 2)
        self.assertEqual(value["size"], "large", "the second run read the error it was sent")

    def test_photo_is_read(self):
        photos = os.path.join(self.tmp.name, "photos")
        os.makedirs(photos)
        photo = os.path.join(photos, "shirt.png")
        with open(photo, "wb") as f:
            f.write(solid_png(64, (20, 160, 40)))  # green: not a colour a guess would land on
        job = claude.Job('Look at the photo and answer with {"colour": "<its one main colour, one word>"}.',
                         images=[photo], required=["colour"], folder=self.folder)
        self.assertIn("green", job.run()["colour"].lower())


class ExtractJsonTest(unittest.TestCase):
    def test_whole(self):
        self.assertEqual(claude.extract_json(' {"a": 1} '), {"a": 1})

    def test_skips_broken_brace(self):
        self.assertEqual(claude.extract_json('use {this} or {"a": [1, 2]} ok'), {"a": [1, 2]})

    def test_not_an_object(self):
        with self.assertRaises(ValueError):
            claude.extract_json("[1, 2]")

    def test_empty(self):
        with self.assertRaises(ValueError):
            claude.extract_json("")


if __name__ == "__main__":
    unittest.main()
