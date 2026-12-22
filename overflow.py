"""Supervise one paid replacement using Fabric checkpoint receipts."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pool
import worker


def recover(call, workspace, goal, check, emit, key):
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="sf-") as tmp:
        root = Path(tmp).resolve()
        (root / "index").write_text(workspace.name)
        shutil.copyfile(workspace / "TASK.md", root / "TASK.md")
        with pool.proxies(root, call.args[0], "repair.py") as (dispatch, replace):
            check()
            runtime = Path(__file__).parent / "cloud" / "run.mjs"
            with (Path(os.environ["SF_ROOT"]) / "provider.log").open("xb") as output:
                child = subprocess.Popen(
                    ["node", runtime, root],
                    cwd=root,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                )
            fast = os.environ.get("SF_STAGE") in ("B", "C", "D", "E")
            first = None
            baseline = None
            ready = False
            replaced = False
            job = None

            def observe(cwd, *args):
                nonlocal first, baseline, ready, replaced, job
                result = dispatch(cwd, *args)
                if args[0] != "ps" or ready:
                    return result
                (row,) = result["outcomes"]
                if row["state"] != "running" or not (root / "edited").exists():
                    return result
                job = row["job"]
                first = row["attempt"]
                record = dispatch(cwd, "inspect", job, "--attempt", first)["inspection"]
                cuts = [
                    e
                    for e in record["evidence"]
                    if e["kind"] == "checkpoint_ack" and e["attempt"] == first
                ]
                if baseline is None:
                    baseline = len(cuts)
                elif len(cuts) > baseline:
                    check()
                    ready = cuts[-1]["ref"]
                    emit(f"Confirmed edit checkpoint {cuts[-1]['ref']}")
                    (root / "inject").touch()
                return result

            def guard():
                nonlocal replaced
                check()
                if child.poll() not in (None, 0):
                    raise RuntimeError(
                        "Provider bridge stopped. Inspect cleanup before retry."
                    )
                if ready and (root / "lost").exists() and not replaced:
                    if fast:
                        replace(job, first, ready)
                    else:
                        replace()
                    replaced = True
                    emit("Source worker gone. Waiting for Fabric recovery.")

            try:
                patch = worker.run(
                    observe,
                    workspace,
                    goal,
                    guard,
                    emit,
                    operation_key=key,
                    replay_safe=True,
                    timeout=525,
                    wake_on_loss=root / "lost" if fast else None,
                )
                if child.wait(timeout=45) != 0 or not ready:
                    raise RuntimeError("Incomplete provider result")
                attempts = dispatch(workspace, "managed", "status", job)["job"][
                    "attempts"
                ]
                if replaced:
                    old, new = attempts
                    if (
                        old["status"] != "superseded"
                        or old["attempt"] != first
                        or new["status"] != "succeeded"
                        or new["initial_checkpoint"] != ready
                        or old["assigned_runner"] == new["assigned_runner"]
                    ):
                        raise RuntimeError("Unexpected attempt lineage")
                else:
                    raise RuntimeError("Unexpected execution route")
                emit("verified superseded source and restored successor " + job)
                return patch
            finally:
                (root / "abort").touch()
                child.wait(timeout=120)
