"""One isolated local Fabric authority and two on-demand cloud proxies."""

import json
import os
import select
import shlex
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path


def _proxy(root, name, phase, args):
    """Translate Fabric's subprocess protocol to a private file exchange."""
    if args[:1] == ["--version"]:
        print("codex-cli 0.172.0 (Symphony proxy)")
        return
    if args[:1] == ["login"]:
        return
    if args[:1] != ["exec"] or phase not in ("a", "b"):
        raise SystemExit(2)
    target = Path(name)
    if not target.is_file() or target.resolve() != Path.cwd() / target:
        raise SystemExit("Invalid worktree path")
    print(json.dumps({"type": "thread.started", "thread_id": root.name}), flush=True)
    deadline = time.monotonic() + 540

    def receive(filename):
        response = root / filename
        while not response.exists():
            if (
                not root.is_dir()
                or (root / "abort").exists()
                or (root / "closed").exists()
                or (phase == "a" and (root / "retired").exists())
                or time.monotonic() >= deadline
            ):
                raise SystemExit(1)
            time.sleep(0.1)
        target.write_bytes(response.read_bytes())

    temp = root / f"{phase}.pending"
    with temp.open("xb") as stream:
        stream.write(target.read_bytes())
    os.link(temp, root / f"{phase}.in")
    receive(f"{phase}.out")
    if phase == "a":
        (root / "edited").touch()
        receive("final")
    print(
        json.dumps(
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 0,
                    "cached_input_tokens": 0,
                    "output_tokens": 0,
                },
            }
        ),
        flush=True,
    )


def _stop(proc):
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=10)


@contextmanager
def proxies(root: Path, binary: str, path: str):
    root = root.resolve(strict=True)
    binary = str(Path(binary).resolve(strict=True))
    if root.stat().st_mode & 0o077 or ":" in str(root):
        raise ValueError("Expected private temporary directory")
    if not path or Path(path).is_absolute() or ".." in Path(path).parts:
        raise ValueError("Expected relative project path")
    with ExitStack() as stack:

        def node(name, *, reopen=False):
            home = root / ("node-" + name)
            if not reopen:
                home.mkdir(mode=0o700)
            if name in ("a", "b"):
                adapter = home / "codex"
                argv = [
                    sys.executable,
                    "-I",
                    str(Path(__file__).resolve()),
                    str(root),
                    path,
                    name,
                ]
                adapter.write_text("#!/bin/sh\nexec " + shlex.join(argv) + ' "$@"\n')
                adapter.chmod(0o700)
            env = {
                "HOME": str(home),
                "FABRIC_HOME": str(home / "state"),
                "PATH": f"{home}:/usr/bin:/bin",
            }
            proc = subprocess.Popen(
                [
                    binary,
                    "--json",
                    "serve",
                    "--listen",
                    "127.0.0.1:0",
                    "--wire",
                    "tcp-tls",
                ],
                cwd=home,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
            )
            stack.callback(proc.stdout.close)
            stack.callback(_stop, proc)
            if not select.select([proc.stdout], [], [], 12)[0]:
                raise TimeoutError("Proxy startup timed out")
            info = json.loads(proc.stdout.readline())["node"]

            def call(cwd, *args):
                result = subprocess.run(
                    [binary, "--json", "--non-interactive", *args],
                    cwd=cwd or home,
                    env=env,
                    check=False,
                    capture_output=True,
                    timeout=60,
                )
                if result.returncode:
                    raise RuntimeError(f"Fabric {args[0]} exited {result.returncode}")
                return json.loads(result.stdout)

            return proc, info, call

        leader, authority, call = node("authority")
        call(None, "managed", "drain", authority["node"])

        def pair(name):
            proc, info, remote = node(name)
            remote(None, "node", "add", authority["node"])
            call(None, "node", "add", info["node"], info["listen"])
            return proc, info["node"]

        runner, runner_id = pair("a")

        def replace(job=None, attempt=None, checkpoint=None):
            if (root / "retired").exists():
                return
            _stop(runner)
            (root / "retired").touch()
            if job:
                # This isolated authority owns just one fixture job.
                # Keep a single journal writer across the offline stop receipt.
                _stop(leader)
                home = root / "node-authority"
                helper = Path(os.environ["SF_STOP_BIN"]).resolve(strict=True)
                subprocess.run(
                    [helper, job, attempt, runner_id, checkpoint],
                    cwd=home,
                    env={
                        "HOME": str(home),
                        "FABRIC_HOME": str(home / "state"),
                        "PATH": "/usr/bin:/bin",
                    },
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    check=True,
                    timeout=10,
                )
                _, resumed, _ = node("authority", reopen=True)
                if resumed["node"] != authority["node"]:
                    raise RuntimeError("Journal identity changed")
                call(None, "managed", "drain", authority["node"])
            pair("b")

        try:
            yield call, replace
        finally:
            (root / "closed").touch()


if __name__ == "__main__":
    _proxy(Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4:])
