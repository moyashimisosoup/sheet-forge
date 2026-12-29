"""Only a verified Setup of the distribution branch may reach the releases page."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from tools.release import acceptable, verified
from sheet_forge.feed import REPO


class ReleaseToolTests(unittest.TestCase):
    def test_only_successful_runs_of_our_own_branch(self):
        run = {"path": ".github/workflows/test.yml", "head_branch": "feature/m1-m2-synthetic-core", "event": "pull_request", "status": "completed", "conclusion": "success",
               "repository": {"full_name": REPO, "id": 44}, "head_repository": {"id": 44}}
        self.assertTrue(acceptable(run))
        for key, value in (("conclusion", "failure"), ("status", "in_progress"), ("event", "push"), ("head_branch", "other"), ("path", ".github/workflows/x.yml"),
                           ("head_repository", {"id": 45}), ("repository", {"full_name": "other/repo", "id": 44})):
            self.assertFalse(acceptable({**run, key: value}), key)

    def test_setup_must_match_its_build_record(self):
        with tempfile.TemporaryDirectory() as name:
            folder, data = Path(name), b"synthetic setup"
            digest = hashlib.sha256(data).hexdigest()

            def write(info_digest=digest, listed=digest, run="7"):
                (folder / "SheetForge-Setup-0.1.30.exe").write_bytes(data)
                (folder / "BUILD-INFO.json").write_text(json.dumps({"version": "0.1.30", "run": run, "setup_sha256": info_digest}), encoding="utf-8")
                (folder / "SETUP-SHA256.txt").write_text(f"{listed}  SheetForge-Setup-0.1.30.exe\n", encoding="utf-8")
            write()
            self.assertEqual(verified(folder, 7), ("0.1.30", digest))
            for wrong in ({"info_digest": "a" * 64}, {"listed": "a" * 64}, {"run": "8"}):
                write(**wrong)
                self.assertRaises(SystemExit, verified, folder, 7)


if __name__ == "__main__":
    unittest.main()
