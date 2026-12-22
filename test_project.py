import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import project
from bench.tasks import CASES, validate


class ProjectTests(unittest.TestCase):
    def test_preview_approval_dispatch_and_replay(self):
        stub = Path("bench/stub.py").resolve()
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            root = Path(d).resolve()
            checkout = root / "issues" / "ABC-1"
            checkout.mkdir(parents=True)
            state = root / "state"
            state.mkdir(mode=0o700)
            before = Path.cwd()
            self.addCleanup(os.chdir, before)
            os.chdir(checkout)
            case = CASES[3]
            (checkout / "TASK.md").write_text(case.task())
            (checkout / "repair.py").write_text(case.source())
            for args in [
                ["init", "-q"],
                ["add", "."],
                [
                    "-c",
                    "user.name=fixture",
                    "-c",
                    "user.email=fixture@example.invalid",
                    "commit",
                    "-qm",
                    "seed",
                ],
            ]:
                project.git(*args)
            with patch.dict(
                os.environ,
                SF_PROJECT_ROOT=str(checkout.parent),
                SF_APPROVALS=str(state),
                SF_HARNESS=str(stub),
            ):

                def call():
                    project.execute("Repair the counter", lambda: None)

                with self.assertRaises(PermissionError):
                    call()
                (preview,) = state.glob("*.json")
                preview.with_suffix(".allow").write_text(preview.stem)
                call()
                validate(case, checkout)
                subprocess.run(
                    ["git", "apply", "-R", str(preview.with_suffix(".patch"))],
                    check=True,
                )
                with self.assertRaises(FileExistsError):
                    call()
            os.chdir(before)
