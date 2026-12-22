"""Exercise the isolated stop helper against an actual ephemeral authority."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HELPER = HERE / "runs" / "stop"


@unittest.skipUnless(
    HELPER.is_file()
    and all(os.getenv(k) for k in ("SYMPHONY", "FABRIC_BIN", "CAPSULE_CORE")),
    "Build runs/stop and set up the offline benchmark first",
)
class StopProofTest(unittest.TestCase):
    def test_wrong_checkpoint_denies_recovery(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            root = Path(tmp).resolve()
            wrapper = root / "wrong-proof"
            marker = root / "rejection"
            out = root / "result"
            wrapper.write_text(
                "#!/bin/sh\n"
                + shlex.quote(str(HELPER))
                + ' "$1" "$2" "$3" '
                + "0" * 64
                + " 2>"
                + shlex.quote(str(marker))
                + "\n"
                + "exit $?\n"
            )
            wrapper.chmod(0o700)
            proc = subprocess.run(
                [sys.executable, HERE / "paired.py", "recover", out, "--stage", "B"],
                env={**os.environ, "SF_STOP_BIN": str(wrapper)},
                capture_output=True,
                check=False,
                timeout=120,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("stale loss proof", marker.read_text())
            events = [
                json.loads(line)
                for line in (out / "provider.log").read_text().splitlines()
            ]
            self.assertTrue(
                any(e.get("deleted") and e.get("name") == "e2b" for e in events)
            )
            self.assertFalse(
                any(e.get("phase") == "b" or e.get("live") for e in events)
            )
            self.assertFalse((out / "treatment.json").exists())
