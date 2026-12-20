#!/usr/bin/env python3
"""PreToolUse hook: block agents from reading or editing secrets and prod deploy config."""
import json
import re
import sys

PROTECTED = [
    r"(^|/)\.env$",
    r"(^|/)\.env\.production$",
    r"(^|/)docker-compose\.prod\.yml$",
    r"(^|/)nginx/certs/.+\.(pem|key)$",
]

payload = json.load(sys.stdin)
tool_input = payload.get("tool_input", {})
path = tool_input.get("file_path") or tool_input.get("path") or ""

if any(re.search(p, path) for p in PROTECTED):
    print(
        f"Blocked by .claude/hooks/protect-files.py: '{path}' holds secrets or production "
        "config. Use the *.example files instead, or ask the human to change it.",
        file=sys.stderr,
    )
    sys.exit(2)
sys.exit(0)
