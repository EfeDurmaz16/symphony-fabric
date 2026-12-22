"""Single direct Fabric batch for trusted, committed text fixtures."""

import difflib
import functools
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path


def client_env():
    home = Path(os.environ["FABRIC_HOME"]).resolve(strict=True).parent
    if not (home / "codex").is_file():
        raise RuntimeError("Missing isolated harness")
    return {
        "HOME": str(home),
        "FABRIC_HOME": str(home / "state"),
        "PATH": f"{home}:/usr/bin:/bin",
    }


def preflight():
    """Check the binary before changing a Kanban claim."""
    path = shutil.which(os.environ.get("FABRIC_BIN", "fabric"))
    hint = "Install Fabric v0.5.0 or set FABRIC_BIN to its absolute path."
    if not path:
        raise SystemExit(f"Fabric was not found. {hint}")
    path = str(Path(path).resolve())
    try:
        version = (
            subprocess.check_output(
                [path, "--version"], timeout=5, stderr=subprocess.DEVNULL
            )
            .decode()
            .strip()
        )
    except (subprocess.SubprocessError, UnicodeError, OSError):
        raise SystemExit(f"Could not check Fabric at {path!r}. {hint}") from None
    parsed = re.fullmatch(r"(?:fabric )?v?(\d+)\.(\d+)\.(\d+)", version)
    if not parsed or tuple(map(int, parsed.groups())) < (0, 5, 0):
        label = version if parsed else "unknown version"
        raise SystemExit(f"Found {label} at {path!r}. {hint}")

    return functools.partial(_call, path)


def _call(binary, root, *args):
    result = subprocess.run(
        [binary, "--json", "--non-interactive", *args],
        cwd=root,
        env=client_env(),
        check=False,
        capture_output=True,
        timeout=60,
    )
    if result.returncode:
        raise RuntimeError(f"Fabric {args[0]} exited {result.returncode}")
    return json.loads(result.stdout)


def _patch(root, report, job):
    (row,) = report["alternatives"]
    if row["job"] != job or not row["input"]:
        raise ValueError("unverified Fabric output")
    patch = []
    for change in row["changes"]:
        name = change["path"]
        edit = change["edit"]
        if (
            not re.fullmatch(r"[a-zA-Z0-9_./-]+", name)
            or any(p in ("", ".", "..", ".git") for p in name.split("/"))
            or not edit
            or not change["before"]
            or not change["after"]
            or any(change[k]["kind"] != "file" for k in ("before", "after"))
            or change["before"]["mode"] != change["after"]["mode"]
        ):
            raise ValueError("expected a bounded regular text edit")
        original = subprocess.check_output(
            ["git", "show", f"HEAD:{name}"], cwd=root
        ).decode()
        start = edit["line"] - 1
        lines = original.splitlines(keepends=True)
        offset = len("".join(lines[:start]))
        if not 0 <= start <= len(lines) or not original.startswith(
            edit["removed"], offset
        ):
            raise ValueError("base mismatch")
        updated = (
            original[:offset]
            + edit["added"]
            + original[offset + len(edit["removed"]) :]
        )
        for line in difflib.unified_diff(
            lines, updated.splitlines(keepends=True), "a/" + name, "b/" + name
        ):
            patch.append(
                line
                if line.endswith("\n")
                else line + "\n\\ No newline at end of file\n"
            )
    if not patch:
        raise ValueError("empty Fabric patch")
    return "".join(patch)


def _finished(call, target, batch, job):
    try:
        (outcome,) = call(target, "ps", batch)["outcomes"]
        return outcome["job"] == job and outcome["state"] in (
            "cancelled",
            "failed",
            "succeeded",
        )
    except (
        RuntimeError,
        OSError,
        ValueError,
        TypeError,
        KeyError,
        subprocess.SubprocessError,
    ):
        # A failed status read must not prevent best effort cancellation.
        return False


def run(
    call: Callable,
    workspace: Path,
    goal: str,
    check: Callable,
    emit: Callable,
    *,
    report_assignment=None,
    overflow=None,
    operation_key=None,
    journal=None,
    project=None,
    timeout=1800,
    replay_safe=False,
    wake_on_loss: Path | None = None,
) -> str:
    """Caller must authorize paid replay before supplying an overflow node."""
    args = ["run", "--goal", goal]
    if operation_key:
        args.extend(["--operation-key", operation_key])
    target = workspace
    if overflow:
        if project is None or not re.fullmatch("[0-9a-f]{64}", overflow):
            raise ValueError("Expected a routed plan bound to a project")
        args = ["run", "--approve", overflow]
        target = project
    check()
    if journal is None:
        submission = call(target, *args)
        batch = submission["batch"]
        (job,) = submission["jobs"]
    else:
        batch, job = journal(lambda: call(target, *args))
    previous = None
    seen = set()
    delay = 0.1
    deadline = time.monotonic() + timeout
    next_cut = time.monotonic() + 5
    requested = False
    try:
        while True:
            check()
            if time.monotonic() >= deadline:
                raise TimeoutError("Fabric observation deadline reached")
            (outcome,) = call(target, "ps", batch)["outcomes"]
            state = outcome["state"]
            if outcome["job"] != job:
                raise ValueError("unexpected job")
            observed = outcome
            activity = (observed.get("activity") or {}).get("state")
            if activity not in (
                "idle",
                "running",
                "waiting_for_model",
                "generating",
                "executing_tool",
                "waiting_for_permission",
                "waiting_for_input",
                "waiting_for_auth",
                "waiting_for_dependency",
                "requires_action",
            ):
                activity = None
            attempt = outcome.get("attempt")
            marker = observed.get("first_activity") or {}
            kind = marker.get("kind")
            elapsed = marker.get("launch_elapsed_ms")
            if (
                attempt
                and attempt not in seen
                and kind in ("agent_message", "tool_started", "tool_completed")
                and type(elapsed) is int
                and elapsed >= 0
            ):
                seen.add(attempt)
                emit(
                    f"Fabric {job} first activity: {kind.replace('_', ' ')} at {elapsed} ms"
                )
            if (attempt, state, activity) != previous:
                if report_assignment:
                    runner = observed.get("assigned_runner") or outcome.get(
                        "assigned_runner"
                    )
                    if attempt and not runner:
                        try:
                            record = call(target, "managed", "status", job)["job"]
                            if record["job"] == job:
                                runner = next(
                                    (
                                        a.get("assigned_runner")
                                        for a in record["attempts"]
                                        if a["attempt"] == attempt
                                    ),
                                    None,
                                )
                        except (
                            RuntimeError,
                            KeyError,
                            ValueError,
                            TypeError,
                            subprocess.TimeoutExpired,
                        ):
                            runner = None
                    report_assignment(job, attempt, runner, state)
                delay = 0.1
                emit(f"Fabric {job} {state}" + (f" ({activity})" if activity else ""))
                previous = (attempt, state, activity)
            if state in ("succeeded", "failed", "cancelled"):
                break
            if replay_safe and state == "running" and time.monotonic() >= next_cut:
                check()
                try:
                    call(target, "managed", "checkpoint", job)
                except RuntimeError:
                    emit("Checkpoint request declined. Waiting for a confirmed cut.")
                next_cut = time.monotonic() + 5
            if replay_safe and not overflow and state == "unknown" and not requested:
                record = call(target, "managed", "status", job)["job"]
                attempts = record["attempts"]
                if len(attempts) == 1 and attempts[0]["status"] == "unknown":
                    old = attempts[0]
                    report = call(
                        workspace, "inspect", job, "--attempt", old["attempt"]
                    )
                    (history,) = report["inspection"]["attempts"]
                    if history["attempt"] != old["attempt"]:
                        raise ValueError("Attempt history mismatch")
                    latest = max(
                        (
                            e
                            for e in report["inspection"].get("evidence", [])
                            if e["kind"] == "checkpoint_ack"
                            and e["attempt"] == old["attempt"]
                        ),
                        key=lambda e: e["seq"],
                        default={},
                    )
                    cut = latest.get("ref")
                    if not cut:
                        raise RuntimeError(
                            "No acknowledged checkpoint. Inspect before retry."
                        )
                    if old["attempt"] != outcome["attempt"] or record["job"] != job:
                        raise ValueError("Attempt changed during recovery")
                    check()
                    call(
                        workspace,
                        "managed",
                        "recover",
                        job,
                        "--attempt",
                        old["attempt"],
                        "--expected-revision",
                        str(record["revision"]),
                        "--from",
                        cut,
                        "--operation-key",
                        "resume-" + job,
                    )
                    requested = True
                    emit("Requested recovery from the acknowledged workspace")
            if wake_on_loss is not None:
                until = time.monotonic() + delay
                while time.monotonic() < until:
                    if wake_on_loss.exists():
                        wake_on_loss = None
                        delay = 0.05
                        break
                    time.sleep(0.01)
            else:
                time.sleep(delay)
            delay = min(1.0, delay * 2)
    except BaseException as error:
        try:
            if not _finished(call, target, batch, job):
                call(target, "managed", "cancel", job)
                if not _finished(call, target, batch, job):
                    error.add_note(
                        "Cancellation pending. Inspect the job before retry."
                    )
        except (
            RuntimeError,
            OSError,
            ValueError,
            KeyError,
            subprocess.SubprocessError,
        ):
            error.add_note("Cancellation unconfirmed. Inspect the job before retry.")
        raise
    if state != "succeeded":
        raise RuntimeError(f"Fabric job {state}")
    check()
    patch = _patch(workspace, call(target, "diff", batch), job)
    check()
    return patch
