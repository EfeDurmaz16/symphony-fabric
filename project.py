"""Single approved issue on a disposable checkout, without cloud provisioning."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import uuid
from pathlib import Path

import worker
from daemon import daemon


def git(*args):
    return subprocess.check_output(["git", *args], timeout=20).decode().strip()


def clean():
    if git("status", "--porcelain", "--ignored"):
        raise ValueError("Use a clean disposable repository without ignored files")


def execute(goal, check):
    cwd = Path.cwd()
    root = Path(os.environ["SF_PROJECT_ROOT"]).resolve(strict=True)
    if (
        cwd.parent != root
        or not re.fullmatch("[A-Za-z0-9_.-]+", cwd.name)
        or not goal
        or len(goal) > 8192
    ):
        raise ValueError("Invalid project workspace")
    if (
        Path(git("rev-parse", "--show-toplevel")).resolve() != cwd
        or not (cwd / ".git").is_dir()
    ):
        raise ValueError("Expected a standalone checkout")
    clean()
    head = git("rev-parse", "HEAD")
    key = hashlib.sha256(json.dumps([str(cwd), head, goal]).encode()).hexdigest()
    state = Path(os.environ["SF_APPROVALS"]).resolve(strict=True)
    if (
        state.stat().st_mode & 0o077
        or state.stat().st_uid != os.getuid()
        or state.is_relative_to(root)
    ):
        raise PermissionError(
            "Private approval directory outside workspace root required"
        )
    info = state / (key + ".json")
    if not info.exists():
        with info.open("x") as stream:
            json.dump({"goal": goal, "workspace": str(cwd), "revision": head}, stream)
    permit = state / (key + ".allow")
    if not permit.exists():
        raise PermissionError("Review pending issue in SF_APPROVALS")
    if not permit.is_file() or permit.is_symlink() or permit.read_text().strip() != key:
        raise PermissionError("Invalid approval")
    check()
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="sf-project-") as tmp:
        binary = Path(os.environ["SF_HARNESS"]).resolve(strict=True)
        with daemon(Path(tmp), 1, binary) as env:
            os.environ["FABRIC_HOME"] = env["FABRIC_HOME"]
            call = worker.preflight()
            (state / (key + ".claimed")).touch(exist_ok=False)
            with (state / (key + ".events")).open("x") as log:
                patch = worker.run(
                    call,
                    cwd,
                    goal,
                    check,
                    lambda msg: print(msg, file=log, flush=True),
                    operation_key=uuid.uuid4().hex,
                )
    check()
    clean()
    if git("rev-parse", "HEAD") != head:
        raise ValueError("Source changed")
    with (state / (key + ".patch")).open("x") as out:
        out.write(patch)
    subprocess.run(["git", "apply", "--check", "-"], input=patch.encode(), check=True)
    check()
    subprocess.run(["git", "apply", "-"], input=patch.encode(), check=True)
