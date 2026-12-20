#!/usr/bin/env python3
"""PreToolUse hook (Bash): agents never commit to, merge into, or push to main."""
import json
import re
import subprocess
import sys

command = json.load(sys.stdin).get("tool_input", {}).get("command", "")


def block(reason: str) -> None:
    print(f"Blocked by .claude/hooks/guard-main.py: {reason} Work on a branch and open a pull request.", file=sys.stderr)
    sys.exit(2)


# Any push that names main as the target, e.g. `git push origin main`, `HEAD:main`, `+main`.
if re.search(r"\bgit\b[^;&|]*\bpush\b[^;&|]*(\s|:|\+)(refs/heads/)?main\b", command):
    block("pushing to main is not allowed.")

if re.search(r"\bgit\b[^;&|]*\b(commit|merge|push|rebase|cherry-pick|reset)\b", command):
    branch = subprocess.run(
        ["git", "symbolic-ref", "--short", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
    if branch == "main":
        block("the current branch is main; committing, merging or pushing here is not allowed.")
sys.exit(0)
