"""Isolated local Fabric daemon and optional subscription-only benchmark gate."""

import fcntl
import hashlib
import json
import os
import select
import shlex
import shutil
import signal
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def daemon(root: Path, slots: int, codex: Path):
    """Use a fresh private subdirectory. The harness never inherits provider keys."""
    if type(slots) is not int or not 1 <= slots <= 128:
        raise ValueError("Expected 1..128 slots")
    home = root.resolve() / "local-daemon"
    home.mkdir(mode=0o700, parents=True)
    if ":" in str(home):
        raise ValueError("Invalid PATH directory")
    (home / "codex").symlink_to(codex.resolve(strict=True))
    binary = Path(
        os.environ.get("FABRIC_BIN") or shutil.which("fabric") or "fabric"
    ).resolve(strict=True)
    state = home / "state"
    env = {
        "HOME": str(home),
        "FABRIC_HOME": str(state),
        "PATH": f"{home}:/usr/bin:/bin",
    }
    version = subprocess.check_output([binary, "--version"], env=env, timeout=5)
    if version.strip() not in (b"0.5.0", b"fabric 0.5.0"):
        raise RuntimeError("Set FABRIC_BIN to Fabric v0.5.0")

    @contextmanager
    def serve():
        proc = subprocess.Popen(
            [binary, "--json", "serve", "--listen", "127.0.0.1:0", "--wire", "tcp-tls"],
            cwd=home,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            if not select.select([proc.stdout], [], [], 12)[0]:
                raise TimeoutError("Fabric startup timed out")
            yield json.loads(proc.stdout.readline())["node"]["node"]
        finally:
            proc.stdout.close()
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                except ProcessLookupError:
                    proc.wait()

    with serve() as node:
        config = state / "authority.toml"
        config.write_text(f'[runner_slots]\n"{node}" = {slots}\n')
        config.chmod(0o600)
    with serve() as actual:
        if node != actual:
            raise RuntimeError("Fabric node changed during setup")
        yield env


def sol_gate(root: Path, limit: int = 9, version: str = "0.172.0") -> Path:
    """One invocation per distinct TASK.md. Reservations survive failure."""
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("Expected a budget of 1..10 local jobs")
    gate = root.resolve() / "sol-budget"
    gate.mkdir(mode=0o700, parents=True)
    binary = Path(shutil.which("codex") or "codex").resolve(strict=True)
    home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex")).resolve()
    shim = gate / "codex"
    args = [
        sys.executable,
        "-I",
        str(Path(__file__).resolve()),
        str(gate),
        str(limit),
        version,
        str(binary),
        str(home),
    ]
    shim.write_text("#!/bin/sh\nexec " + shlex.join(args) + ' "$@"\n')
    shim.chmod(0o700)
    return shim


def _invoke(gate, limit, version, binary, home, *args):
    env = {"HOME": os.environ["HOME"], "CODEX_HOME": home, "PATH": "/usr/bin:/bin"}

    def verify(*cmd):
        return (
            subprocess.check_output(
                [binary, *cmd], env=env, stderr=subprocess.STDOUT, timeout=8, text=True
            )
            .strip()
            .splitlines()[-1]
        )

    if verify("--version") != f"codex-cli {version}":
        raise SystemExit("Codex version mismatch")
    if args == ("--version",):
        print(f"codex-cli {version}")
        return
    if verify("login", "status") != "Logged in using ChatGPT":
        raise SystemExit("ChatGPT subscription login required")
    if args == ("login", "status"):
        print("Logged in using ChatGPT")
        return
    if not args or args[0] != "exec" or len(args) < 2:
        raise SystemExit("Expected Fabric Codex exec")
    task = Path("TASK.md")
    if task.is_symlink() or not task.is_file():
        raise SystemExit("Benchmark task missing")
    identity = hashlib.sha256(task.read_bytes()).hexdigest()
    root = Path(gate)
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if len(list(root.glob("*.reserved"))) >= int(limit):
            raise SystemExit("Local budget exhausted")
        (root / (identity + ".reserved")).touch(exist_ok=False)
    # Do not relay provider overrides, configuration flags or ambient keys.
    os.execve(
        binary,
        [
            binary,
            "exec",
            "--skip-git-repo-check",
            "--json",
            "--ignore-user-config",
            "--ephemeral",
            "--sandbox",
            "workspace-write",
            "--model",
            "gpt-6.2-sol",
            "--",
            args[-1],
        ],
        env,
    )


if __name__ == "__main__":
    _invoke(*sys.argv[1:])
