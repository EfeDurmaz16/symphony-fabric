"""Single turn Symphony command for trusted, isolated repair workspaces."""

import fcntl
import json
import os
import select
import subprocess
import sys
import time
import uuid
from pathlib import Path

import worker
from bench.tasks import CASES, validate
from overflow import recover


def require(ok):
    if not ok:
        raise ValueError("Unexpected session or workspace")


def send(**data):
    print(json.dumps(data), flush=True)


def receive(method):
    line = sys.stdin.buffer.readline(65537)
    require(0 < len(line) <= 65536)
    msg = json.loads(line)
    require(msg["method"] == method)
    return msg


def check():
    if select.select([sys.stdin], [], [], 0)[0]:
        raise RuntimeError("Supervisor closed or interrupted turn")


def route(root, call):
    # Serialize admission. A slot reservation precedes the Fabric submission.
    for n in range(2):
        slot = (root / f"slot-{n}").open("a")
        try:
            fcntl.flock(slot, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return slot
        except BlockingIOError:
            slot.close()
    if os.environ.get("SF_BURST") == "1" and not (root / "burst").exists():
        for _ in range(60):
            check()
            facts = {
                f["name"]: str(f["value"])
                for f in call(None, "doctor")["report"]["facts"]
            }
            if (
                facts.get("authority.estimated_available_slots") == "0"
                and facts.get("authority.runner_slots") == "2"
            ):
                try:
                    (root / "burst").touch(exist_ok=False)
                    return None
                except FileExistsError:
                    break
            time.sleep(0.1)
    raise BlockingIOError


def dispatch(goal):
    root = Path(os.environ["SF_ROOT"]).resolve(strict=True)
    cwd = Path.cwd()
    require(cwd.parent == root / "work" and cwd.name in map(str, range(1, 11)))
    case = CASES[int(cwd.name) - 1]
    for name, expected in [("TASK.md", case.task()), ("repair.py", case.source())]:
        p = cwd / name
        require(not p.is_symlink() and p.read_text() == expected)
    require(set(os.listdir(cwd)) == {".git", "repair.py", "TASK.md"})
    require(not subprocess.check_output(["git", "status", "--porcelain"]))
    (root / f"claimed-{cwd.name}").touch(exist_ok=False)
    call = worker.preflight()
    deadline = time.monotonic() + 120
    while True:
        check()
        try:
            if os.environ.get("SF_SESSION") == "recover":
                require(os.environ.get("SF_TREATMENT") == "yes" and cwd.name == "2")
                slot = None
            else:
                slot = route(root, call)
            break
        except BlockingIOError:
            if time.monotonic() > deadline:
                raise TimeoutError
            time.sleep(0.15)
    with (root / f"trace-{cwd.name}.jsonl").open("x") as trace:

        def emit(msg):
            trace.write(
                json.dumps({"time_ns": time.monotonic_ns(), "message": msg}) + "\n"
            )
            trace.flush()

        try:
            emit("local" if slot else "overflow")
            key = uuid.uuid4().hex
            if slot:
                patch = worker.run(
                    call, cwd, goal, check, emit, operation_key=key, timeout=165
                )
            else:
                patch = recover(call, cwd, goal, check, emit, key)
            check()
            require(
                [
                    line
                    for line in patch.splitlines()
                    if line.startswith(("--- ", "+++ "))
                ]
                == ["--- a/repair.py", "+++ b/repair.py"]
            )
            require(not subprocess.check_output(["git", "status", "--porcelain"]))
            subprocess.run(["git", "apply", "-"], input=patch.encode(), check=True)
            try:
                validate(case, cwd)
                check()
            except BaseException:
                subprocess.run(
                    ["git", "apply", "-R", "-"], input=patch.encode(), check=True
                )
                raise
            emit("verified")
        finally:
            if slot:
                slot.close()


def main():
    init = receive("initialize")
    send(id=init["id"], result={"userAgent": "symphony-fabric"})
    receive("initialized")
    req = receive("thread/start")
    tid = uuid.uuid4().hex
    require(Path(req["params"]["cwd"]).resolve() == Path.cwd())
    send(id=req["id"], result={"thread": {"id": tid}})
    turn = receive("turn/start")
    params = turn["params"]
    require(params["threadId"] == tid and Path(params["cwd"]).resolve() == Path.cwd())
    goal = params["input"][0]["text"].strip()
    project = sys.argv[1:] == ["--project"]
    require(
        project
        or goal
        == "Read TASK.md and fix repair.py exactly as specified. Do not change any other files."
    )
    turn_id = uuid.uuid4().hex
    send(id=turn["id"], result={"turn": {"id": turn_id}})
    try:
        if project:
            from project import execute

            execute(goal, check)
        else:
            dispatch(goal)
    except Exception as exc:
        send(
            method="turn/failed",
            params={
                "threadId": tid,
                "turn": {
                    "id": turn_id,
                    "status": "failed",
                    "error": {"message": type(exc).__name__},
                },
            },
        )
        raise
    send(
        method="turn/completed",
        params={"threadId": tid, "turn": {"id": turn_id, "status": "completed"}},
    )


if __name__ == "__main__":
    main()
