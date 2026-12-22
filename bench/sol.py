#!/usr/bin/python3
"""Opt-in gate for a controlled Symphony benchmark, one launch per fixture."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

if os.environ.get("SF_ALLOW_SOL") != "yes" or sys.argv[1:] != ["app-server"]:
    raise SystemExit("Expected SF_ALLOW_SOL=yes and app-server")
cwd = Path.cwd()
if cwd.name not in map(str, range(1, 11)) or cwd.parent.name != "work":
    raise SystemExit("Expected a benchmark workspace")
binary = shutil.which("codex")
if not binary:
    raise SystemExit("Missing codex")
env = {
    key: os.environ[key]
    for key in ("HOME", "CODEX_HOME", "PATH", "LANG")
    if key in os.environ
}
if (
    subprocess.check_output([binary, "--version"], env=env, timeout=10).strip()
    != b"codex-cli 0.172.0"
):
    raise SystemExit("Version mismatch")
for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_API_KEY", "OPENAI_ORG_ID"):
    env.pop(key, None)
status = subprocess.run(
    [binary, "login", "status"],
    env=env,
    check=False,
    capture_output=True,
    text=True,
    timeout=10,
)
if status.returncode or "Logged in using ChatGPT" not in status.stdout + status.stderr:
    raise SystemExit("Expected a ChatGPT login")
(cwd.parents[1] / ("launch-" + cwd.name)).mkdir(mode=0o700)
os.execve(
    binary,
    [
        binary,
        "app-server",
        "-c",
        'model="gpt-6.2-sol"',
        "-c",
        'model_provider="openai"',
        "-c",
        'forced_login_method="chatgpt"',
    ],
    env,
)
