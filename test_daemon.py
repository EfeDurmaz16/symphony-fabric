"""Offline daemon smoke and gate safety checks."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from daemon import daemon, sol_gate


class DaemonTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.fake = self.root / "codex"
        self.fake.write_text("""#!/bin/sh
case "$1" in
  --version) echo 'codex-cli 0.172.0';;
  login) echo 'Logged in using ChatGPT';;
  exec) test -z "$OPENAI_API_KEY" || exit 13; echo "$@" ;;
  *) exit 12 ;;
esac
""")
        self.fake.chmod(0o700)

    def test_daemon(self):
        with daemon(self.root, 2, self.fake) as env:
            report = json.loads(
                subprocess.check_output(
                    [os.environ["FABRIC_BIN"], "--json", "doctor"],
                    env=env,
                    cwd=self.root,
                )
            )
            facts = {f["name"]: f["value"] for f in report["report"]["facts"]}
            self.assertEqual(str(facts["authority.runner_slots"]), "2")

    def test_gate(self):
        with patch.dict(os.environ, PATH=str(self.root), OPENAI_API_KEY="denied"):
            shim = sol_gate(self.root, limit=2)

            def run():
                return subprocess.run(
                    [shim, "exec", "--model", "wrong", "goal"],
                    capture_output=True,
                    check=False,
                    cwd=self.root,
                    text=True,
                )

            task = self.root / "TASK.md"
            task.write_text("one")
            first = run()
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertIn("gpt-6.2-sol", first.stdout)
            self.assertNotIn("wrong", first.stdout)
            self.assertNotEqual(run().returncode, 0)
            task.write_text("two")
            self.assertEqual(run().returncode, 0)
            task.write_text("three")
            self.assertNotEqual(run().returncode, 0)
