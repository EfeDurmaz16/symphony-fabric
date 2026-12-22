"""Run with python3 -m unittest discover -s bench -p test_tasks.py."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from bench.tasks import CASES, validate


class Tasks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def invoke(self, action, index, path, success=True):
        p = subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("tasks.py")),
                action,
                str(index),
                str(path),
            ],
            check=False,
            capture_output=True,
        )
        self.assertEqual(p.returncode == 0, success, p.stderr)

    def test_all(self):
        self.assertEqual(len(CASES), 10)
        for i, case in enumerate(CASES, 1):
            path = self.root / str(i)
            self.invoke("init", i, path)
            self.invoke("check", i, path, False)
            (path / "repair.py").write_text(case.source(True))
            self.invoke("check", i, path)
            self.invoke("init", i, path, False)
            validate(case, path)

    def test_reject_without_running(self):
        self.invoke("init", 1, self.root)
        candidate = self.root / "repair.py"
        marker = self.root / "marker"
        candidate.write_text(
            CASES[0].source(True) + f"open({str(marker)!r}, 'w').close()"
        )
        self.invoke("check", 1, self.root, False)
        self.assertFalse(marker.exists())
        marker.write_text(CASES[0].source(True))
        candidate.unlink()
        candidate.symlink_to(marker)
        self.invoke("check", 1, self.root, False)

    def test_bounds(self):
        for n in (0, 11):
            self.invoke("init", n, self.root, False)
