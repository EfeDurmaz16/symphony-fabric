"""Run a bounded benchmark from a clean checkout of the upstream project."""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from daemon import daemon, sol_gate

here = Path(__file__).resolve().parent
pin = "be10a1b79df723d6d7612b5651c8522704dafb2e"
p = argparse.ArgumentParser()
p.add_argument("arm", choices=["stock", "fabric", "loss"])
p.add_argument("output", type=Path)
p.add_argument("--live", action="store_true")
args = p.parse_args()
upstream = Path(os.environ["SYMPHONY"]).resolve()
if subprocess.check_output(
    ["git", "rev-parse", "HEAD"], cwd=upstream, text=True
).strip() != pin or subprocess.check_output(
    ["git", "status", "--porcelain"], cwd=upstream
):
    sys.exit("Expected clean Symphony " + pin)
if args.live and os.environ.get("SF_ALLOW_SOL") != "yes":
    sys.exit("Explicit Sol opt-in required")
env = {
    k: os.environ[k]
    for k in (
        "PATH",
        "HOME",
        "CODEX_HOME",
        "FABRIC_BIN",
        "CAPSULE_CORE",
        "LANG",
        "MIX_HOME",
        "HEX_HOME",
    )
    if k in os.environ
}
env.update(
    SF_ROOT=str(args.output.resolve()),
    SF_SLOTS="3" if args.arm == "loss" else "2",
    MIX_ENV="test",
    SF_BURST=str(int(args.arm == "loss")),
    SF_ALLOW_SOL="yes" if args.live else "no",
)
if args.live and args.arm == "loss":
    for name in (
        "PI_PROVIDER_FILE",
        "CAPSULE_PI_DIR",
        "PY",
        "LANE",
        "SYM_CODEX_GZ",
        "PI_FREE_CONFIRMED",
        "SYM_LIVE",
    ):
        env[name] = os.environ[name]
    if env["SYM_LIVE"] != "yes" or env["PI_FREE_CONFIRMED"] != "yes":
        sys.exit("Provider confirmation missing")


def run(cmd):
    env["SF_CODEX"] = shlex.join([str(x) for x in cmd])
    subprocess.run(
        ["mix", "run", "--no-start", here / "bench/stock.exs"],
        cwd=upstream / "elixir",
        env=env,
        check=True,
    )


stub = here / "bench/stub.py"
if args.arm == "stock":
    run([here / "bench/sol.py" if args.live else stub, "app-server"])
else:
    with tempfile.TemporaryDirectory(dir="/tmp", prefix="sf-") as d:
        root = Path(d)
        shim = sol_gate(root, limit=10) if args.live else stub
        with daemon(root, 2, shim) as settings:
            env["FABRIC_HOME"] = settings["FABRIC_HOME"]
            env["FABRIC_BIN"] = str(Path(os.environ["FABRIC_BIN"]).resolve(strict=True))
            run([sys.executable, here / "adapter.py"])

if args.arm == "loss":
    events = [
        json.loads(line)
        for line in (args.output / "provider.log").read_text().splitlines()
    ]
    if [
        e["name"]
        for e in events
        if e.get("deleted")
        and e.get("live") == args.live
        and (not args.live or e["verified404"])
    ] != ["e2b", "daytona"] or not any(e.get("syntaxVerified") for e in events):
        raise SystemExit("Missing confirmed recovery or cleanup")
