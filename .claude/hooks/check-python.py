#!/usr/bin/env python3
"""PostToolUse hook: give agents instant feedback when an edited .py file doesn't compile."""
import json
import py_compile
import sys

payload = json.load(sys.stdin)
path = payload.get("tool_input", {}).get("file_path", "")

if not path.endswith(".py"):
    sys.exit(0)

try:
    py_compile.compile(path, doraise=True)
except py_compile.PyCompileError as exc:
    print(f"Syntax error after editing {path}:\n{exc.msg}", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
