"""The Claude Code engine for the closet server: one `claude -p` job that answers with one JSON object.

It runs on the user's signed-in Claude account (headless Claude Code, never the API).
A job runs in a set working folder, may Read the
photos it is given, ends after a time limit, and its reply is read as a single JSON object. A reply
that is not one is sent back once with the parse error; a second bad reply is an error.

The claude binary is OUTFIT_BUDDY_CLAUDE (default `claude`), so tests use a stand-in script.
"""

import json
import logging
import os
import signal
import subprocess
import tempfile
import time

log = logging.getLogger("outfit_buddy.claude")

DEFAULT_TIMEOUT = 60  # seconds a run may take before it is ended
DEFAULT_FOLDER = os.path.join("~", ".local", "share", "outfit-buddy", "jobs")

JSON_RULES = """Answer with a single JSON object and nothing else: no prose before or after it, \
no markdown fences. Ask nothing back; do your best with what you were told."""

PHOTOS_NOTE = """Photos for this job (open each with the Read tool and look at it before you answer):
{paths}"""

RETRY_NOTE = """Your last reply could not be used: {error}
Reply again with only the single JSON object asked for above."""


class ClaudeError(RuntimeError):
    """A claude job failed: the run broke, or its reply was not a usable JSON object."""


class ClaudeTimeout(ClaudeError):
    """A claude run took longer than its time limit and was ended."""


def claude_binary():
    """The claude program to run: OUTFIT_BUDDY_CLAUDE, else `claude` on the PATH."""
    return os.environ.get("OUTFIT_BUDDY_CLAUDE") or "claude"


def jobs_folder():
    """The working folder claude jobs run in (made if missing)."""
    folder = os.path.expanduser(DEFAULT_FOLDER)
    os.makedirs(folder, exist_ok=True)
    return folder


def extract_json(text):
    """The first JSON object in a reply: the whole reply, a fenced block, or one inside prose.
    Raises ValueError, with what was wrong, when there is none."""
    text = (text or "").strip()
    if not text:
        raise ValueError("the reply was empty")
    try:
        value = json.loads(text)
    except ValueError:
        value = None
    else:
        if isinstance(value, dict):
            return value
        raise ValueError("the reply was JSON but not an object (got %s)" % type(value).__name__)
    decoder = json.JSONDecoder()
    first_error = None
    start = text.find("{")
    while start != -1:
        try:
            value, _ = decoder.raw_decode(text, start)
        except ValueError as e:
            first_error = first_error or e
        else:
            if isinstance(value, dict):
                return value
        start = text.find("{", start + 1)
    if first_error is not None:
        raise ValueError("no valid JSON object in the reply: %s" % first_error)
    raise ValueError("no JSON object in the reply")


class Job:
    """One `claude -p` job that must answer with a JSON object.

    prompt: what to do. images: photo paths Claude may Read. required: keys the object must have.
    check: an optional callable given the object, raising ValueError when it is not usable (that
    error goes back to Claude on the retry, like a parse error). model and effort: claude's --model and
    --effort for this job (None: the account's default)."""

    def __init__(self, prompt, images=(), required=(), check=None, timeout=DEFAULT_TIMEOUT,
                 claude=None, folder=None, model=None, effort=None):
        self.prompt = prompt
        self.images = [os.path.abspath(p) for p in images]
        self.required = tuple(required)
        self.check = check
        self.timeout = timeout
        self.claude = claude or claude_binary()
        self.folder = folder
        self.model = model
        self.effort = effort
        self.durations = []  # seconds each run took

    def full_prompt(self, error=None):
        parts = [self.prompt]
        if self.images:
            parts.append(PHOTOS_NOTE.format(paths="\n".join("- " + p for p in self.images)))
        parts.append(JSON_RULES)
        if error is not None:
            parts.append(RETRY_NOTE.format(error=error))
        return "\n\n".join(parts)

    def command(self, error=None):
        """The claude run's arguments."""
        tools = "Read" if self.images else ""
        cmd = [self.claude, "-p", self.full_prompt(error), "--output-format", "json",
               "--tools", tools, "--strict-mcp-config", "--setting-sources", "",
               "--disable-slash-commands", "--no-session-persistence"]
        if self.model:
            cmd += ["--model", self.model]
        if self.effort:
            cmd += ["--effort", self.effort]
        if self.images:
            # --restricted keeps Read inside the job's folder and the photos' folders.
            cmd += ["--allowedTools", "Read", "--restricted"]
            for d in sorted({os.path.dirname(p) for p in self.images}):
                cmd += ["--add-dir", d]
        return cmd

    def _run_once(self, error=None):
        """One claude run; its reply text. Raises ClaudeTimeout or ClaudeError."""
        folder = self.folder or jobs_folder()
        os.makedirs(folder, exist_ok=True)
        env = dict(os.environ)
        env.pop("ANTHROPIC_API_KEY", None)  # the account, never the API
        started = time.monotonic()
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(self.command(error), stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                    cwd=folder, env=env, start_new_session=True)
            try:
                code = proc.wait(timeout=self.timeout)
            except subprocess.TimeoutExpired:
                _end(proc)
                took = time.monotonic() - started
                self.durations.append(took)
                log.warning("claude job ended after %.1f s: over its %s s limit", took, self.timeout)
                raise ClaudeTimeout("claude -p took longer than %s s" % self.timeout)
            finally:
                if proc.poll() is None:
                    _end(proc)
            took = time.monotonic() - started
            self.durations.append(took)
            out.seek(0)
            stdout = out.read().decode("utf-8", "replace")
            err.seek(0)
            stderr = err.read().decode("utf-8", "replace").strip()
        log.info("claude job took %.1f s (exit %d)", took, code)
        try:
            result = json.loads(stdout)
        except ValueError:
            result = None
        if isinstance(result, dict) and "result" in result:
            if result.get("is_error") or code:
                raise ClaudeError("claude -p failed: %s" % (result.get("result") or result.get("subtype")
                                                            or "error"))
            return result.get("result") or ""
        if code:
            raise ClaudeError("claude -p failed: %s" % ((stderr or stdout).strip()[-300:] or "exit %d" % code))
        return stdout  # plain text output: read it as the reply itself

    def _usable(self, text):
        """The reply's object, or ValueError saying why it cannot be used."""
        value = extract_json(text)
        missing = [k for k in self.required if k not in value]
        if missing:
            raise ValueError("the JSON object is missing %s" % ", ".join(repr(k) for k in missing))
        if self.check is not None:
            self.check(value)
        return value

    def run(self):
        """The job's JSON object. A bad reply is retried once with its error; a second bad reply,
        a failed run or a timeout raises ClaudeError (ClaudeTimeout for the timeout)."""
        started = time.monotonic()
        text = self._run_once()
        try:
            value = self._usable(text)
        except ValueError as e:
            log.info("claude reply not usable (%s); asking once more", e)
            text = self._run_once(error=str(e))
            try:
                value = self._usable(text)
            except ValueError as e2:
                raise ClaudeError("claude reply not usable after a retry: %s" % e2) from e2
        log.info("claude job done in %.1f s over %d run(s)", time.monotonic() - started, len(self.durations))
        return value


def _end(proc):
    """End a run and everything it started (Claude Code runs tools as child processes)."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        proc.kill()
    proc.wait()
