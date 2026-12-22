"""A preloaded target must not run on a mismatched Fabric restore."""

import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from bench.tasks import CASES


class PrefetchTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("CAPSULE_CORE"), "needs local Capsule")
    def test_mismatched_restore_refuses_second_turn(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            case = CASES[1]
            for name, data in [
                ("index", "2"),
                ("TASK.md", case.task()),
                ("a.in", case.source()),
            ]:
                (root / name).write_text(data)
            env = {key: os.environ[key] for key in ("PATH", "HOME", "CAPSULE_CORE")}
            env.update(SF_STAGE="E", SF_SESSION="recover")
            with subprocess.Popen(
                ["node", "cloud/run.mjs", root],
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as proc:
                try:
                    deadline = time.monotonic() + 30
                    while not (root / "a.out").exists():
                        self.assertIsNone(proc.poll())
                        self.assertLess(time.monotonic(), deadline)
                        time.sleep(0.05)
                    (root / "inject").touch()
                    (root / "b.in").write_text(case.source())
                    out, _ = proc.communicate(timeout=20)
                    self.assertNotEqual(proc.returncode, 0)
                    events = [json.loads(line) for line in out.splitlines()]
                    self.assertTrue(any(e.get("prepared") for e in events))
                    self.assertEqual(
                        [e["phase"] for e in events if "phase" in e], ["a"]
                    )
                    self.assertEqual(
                        {e["name"] for e in events if e.get("deleted")},
                        {"daytona", "e2b"},
                    )
                    self.assertFalse((root / "b.out").exists())
                finally:
                    (root / "abort").touch()
