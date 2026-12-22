"""Run a bounded benchmark from a clean checkout of the upstream project."""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from bench.tasks import CASES
from daemon import daemon

here = Path(__file__).resolve().parent
pin = "be10a1b79df723d6d7612b5651c8522704dafb2e"
p = argparse.ArgumentParser()
p.add_argument("arm", choices=["stock", "recover"])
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
    SF_SESSION=args.arm,
    SF_TREATMENT="yes" if args.arm == "recover" else "no",
    MIX_ENV="test",
    SF_BURST="0",
    SF_ALLOW_SOL="yes" if args.live else "no",
)
if args.live:
    if not os.environ.get("SF_IMAGE_PATH"):
        sys.exit("Set SF_IMAGE_PATH to a fresh private ledger path")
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


if image := os.environ.get("SF_IMAGE_PATH"):
    if not Path(image).is_absolute():
        sys.exit("SF_IMAGE_PATH must be absolute")
    if args.live and (
        Path(image).exists() != (args.arm == "recover") or Path(image).is_symlink()
    ):
        sys.exit(
            "Use a fresh snapshot path for stock and its existing ledger for recovery"
        )
    env["SF_IMAGE_PATH"] = image

root = Path(env["SF_ROOT"])
root.mkdir(mode=0o700)
(root / "index").write_text("2")
(root / "TASK.md").write_text(CASES[1].task())
mix = ["mix", "run", "--no-start", here / "bench/loss.exs"]


def symphony():
    subprocess.run(mix, cwd=upstream / "elixir", env=env, check=True, timeout=690)


if args.arm == "stock":
    with (root / "provider.log").open("xb") as log:
        bridge = subprocess.Popen(
            ["node", here / "cloud/run.mjs", root],
            cwd=root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log,
        )
        try:
            symphony()
            if bridge.wait(timeout=45):
                sys.exit("Control provider failed")
        finally:
            if bridge.poll() is None:
                (root / "abort").touch()
                bridge.wait(timeout=100)
    observation = json.loads((root / "control.json").read_text())
    if (
        not observation["original_restored"]
        or observation["edit_preserved"]
        or not observation["new_thread_requested"]
        or observation["previous_thread_supplied"]
        or observation["edit_in_prompt"]
    ):
        sys.exit("Unexpected control result")
else:
    with (
        tempfile.TemporaryDirectory(dir="/tmp", prefix="sf-") as d,
        daemon(Path(d), 2, here / "bench/stub.py") as settings,
    ):
        env["FABRIC_HOME"] = settings["FABRIC_HOME"]
        env["FABRIC_BIN"] = str(Path(os.environ["FABRIC_BIN"]).resolve(strict=True))
        env["SF_CODEX"] = shlex.join([sys.executable, str(here / "adapter.py")])
        symphony()
    observation = json.loads((root / "treatment.json").read_text())
    if not observation["valid_patch"]:
        sys.exit("Unexpected treatment result")

events = [json.loads(line) for line in (root / "provider.log").read_text().splitlines()]
expected = ["e2b"] if args.arm == "stock" else ["e2b", "daytona"]
deleted = [
    e["name"]
    for e in events
    if e.get("deleted")
    and e.get("live") == args.live
    and (not args.live or e["verified404"])
]
if deleted != expected or (
    args.arm == "recover" and not any(e.get("syntaxVerified") for e in events)
):
    sys.exit("Missing recovery or cleanup evidence")
turns = [e for e in events if "phase" in e]
if [t["phase"] for t in turns] != (["a"] if args.arm == "stock" else ["a", "b"]):
    sys.exit("Missing Codex turn")
if args.arm == "recover" and (
    not turns[1]["historyVerified"]
    or turns[0]["sessionHash"] != turns[1]["sessionHash"]
):
    sys.exit("Codex session changed")
print(json.dumps(observation))
