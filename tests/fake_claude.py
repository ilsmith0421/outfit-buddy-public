#!/usr/bin/env python3
"""A stand-in for `claude -p` in tests (OUTFIT_BUDDY_CLAUDE points here).

FAKE_CLAUDE_REPLIES: a JSON file holding a list of steps, one per run (the last repeats). A step:
  {"reply": "<text>"}    print it as `--output-format json` does: {"type": "result", "result": ...}
  {"sleep": <seconds>}   wait first (for the timeout test)
  {"exit": <code>, "stderr": "<text>"}   fail like a broken run
  {"is_error": true, "reply": "<why>"}   a result Claude Code reports as an error
FAKE_CLAUDE_LOG: a file each run appends one JSON line to: its argv, working folder and whether
ANTHROPIC_API_KEY was set.
"""

import json
import os
import sys
import time


def main():
    log_path = os.environ["FAKE_CLAUDE_LOG"]
    with open(os.environ["FAKE_CLAUDE_REPLIES"]) as f:
        steps = json.load(f)
    try:
        with open(log_path) as f:
            n = sum(1 for _ in f)
    except FileNotFoundError:
        n = 0
    with open(log_path, "a") as f:
        f.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
                            "api_key": "ANTHROPIC_API_KEY" in os.environ}) + "\n")
    step = steps[min(n, len(steps) - 1)]
    if step.get("sleep"):
        time.sleep(step["sleep"])
    if step.get("exit"):
        sys.stderr.write(step.get("stderr", ""))
        return step["exit"]
    print(json.dumps({"type": "result", "subtype": "success", "is_error": bool(step.get("is_error")),
                      "result": step.get("reply", "")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
