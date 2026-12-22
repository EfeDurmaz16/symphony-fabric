#!/usr/bin/python3
"""Offline app-server double. Observe what stock Symphony supplies after executor loss."""

import hashlib
import json
import os
import sys
import time
from pathlib import Path

root = Path(os.environ["SF_ROOT"]).resolve(strict=True)
index = (root / "index").read_text().strip()
cwd = Path.cwd()
if index != "2" or cwd != root / "work" / index:
    raise SystemExit("Unexpected location")
source = cwd / "repair.py"
retry = (root / "lost").exists()
thread = "retry" if retry else "initial"


def publish(name, data):
    tmp = root / (name + ".pending")
    with tmp.open("xb") as f:
        f.write(data)
    tmp.rename(root / name)


def wait(name):
    deadline = time.monotonic() + 540
    while not (root / name).is_file():
        if time.monotonic() >= deadline:
            raise TimeoutError(name)
        time.sleep(0.05)
    return (root / name).read_bytes()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def emit(**event):
    print(json.dumps(event), flush=True)


started = False
for line in sys.stdin:
    req = json.loads(line)
    if "id" not in req:
        continue
    method = req["method"]
    if method == "thread/start":
        started = True
    emit(id=req["id"], result={"thread": {"id": thread}, "turn": {"id": thread}})
    if method != "turn/start":
        continue
    if not started:
        raise RuntimeError("Expected thread/start")
    if not retry:
        publish("a.in", source.read_bytes())
        edited = wait("a.out")
        if not edited or edited == source.read_bytes() or len(edited) > 8192:
            raise ValueError("No bounded edit")
        source.write_bytes(edited)
        if source.read_bytes() != edited:
            raise OSError("Edit failed")
        publish("inject", b"ok")
        wait("lost")
        # Discard only this run's disposable checkout. The retry hook seeds a clean one.
        cwd.rename(root / "discarded-control")
        publish("loss.time", str(time.time_ns()).encode())
        sys.exit(1)
    original = wait("a.in")
    edited = wait("a.out")
    current = source.read_bytes()
    result = {
        "issue": index,
        "new_thread_requested": started,
        "previous_thread_supplied": req["params"].get("threadId") == "initial",
        "edit_in_prompt": edited.decode().strip()
        in json.dumps(req["params"].get("input", []), ensure_ascii=False).replace(
            "\\n", "\n"
        ),
        "edit_preserved": current == edited,
        "original_restored": current == original,
        "initial_sha256": digest(original),
        "edited_sha256": digest(edited),
        "retry_sha256": digest(current),
        "retry_ms": (time.time_ns() - int(wait("loss.time"))) // 1000000,
        "retry_model_calls": 0,
    }
    publish("control.json", json.dumps(result).encode())
    emit(method="turn/completed")
    break
