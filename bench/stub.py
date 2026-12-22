#!/usr/bin/python3
"""An offline deterministic protocol fixture. No model or network access."""

import json
import re
import sys
from pathlib import Path


def edit():
    src = Path("repair.py")
    expr = re.search(r"Use exactly `([^`]+)`", Path("TASK.md").read_text())[1]
    src.write_text(src.read_text().split("return ")[0] + "return " + expr + "\n")


def emit(**event):
    print(json.dumps(event), flush=True)


if "--version" in sys.argv:
    print("codex-cli 0.172.0")
elif sys.argv[1:3] == ["login", "status"]:
    print("Offline stub")
elif "exec" in sys.argv:
    emit(type="thread.started", thread_id="fixture")
    edit()
    emit(
        type="turn.completed",
        usage={"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0},
    )
else:
    for line in sys.stdin:
        req = json.loads(line)
        if "id" not in req:
            continue
        emit(
            id=req["id"], result={"thread": {"id": "fixture"}, "turn": {"id": "trial"}}
        )
        if req.get("method") == "turn/start":
            edit()
            emit(method="turn/completed")
