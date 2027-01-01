"""Only a verified Setup of the distribution branch may reach the releases page."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tools import release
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
                (folder / "BUILD-INFO.json").write_text(json.dumps({"version": "0.1.30", "run": run, "setup_sha256": info_digest, "commit": "c" * 40}), encoding="utf-8")
                (folder / "SETUP-SHA256.txt").write_text(f"{listed}  SheetForge-Setup-0.1.30.exe\n", encoding="utf-8")
            write()
            self.assertEqual(verified(folder, 7), ("0.1.30", digest, "c" * 40))
            for wrong in ({"info_digest": "a" * 64}, {"listed": "a" * 64}, {"run": "8"}):
                write(**wrong)
                self.assertRaises(SystemExit, verified, folder, 7)

    def draft(self, **changes):
        """Run the tool against an invented GitHub. Returns the arguments of the release that was created, or None."""
        data, name = b"synthetic setup", "SheetForge-0.1.30-evaluation-setup"
        digest = hashlib.sha256(data).hexdigest()
        state = {"artifacts": [{"name": name, "expired": False}, {"name": "SheetForge-0.1.30-evaluation-windows", "expired": False}], "releases": [], "tags": [],
                 "trees": {"a" * 40: "same", "c" * 40: "same"}, "conclusion": "success", "evaluation": True, **changes}
        created = []

        def gh(*args):
            if args[:2] == ("run", "download"):
                self.assertEqual(args[args.index("--name") + 1], name)
                folder = Path(args[args.index("--dir") + 1])
                (folder / "SheetForge-Setup-0.1.30.exe").write_bytes(data)
                (folder / "BUILD-INFO.json").write_text(json.dumps({"version": "0.1.30", "run": "7", "setup_sha256": digest, "commit": "c" * 40}), encoding="utf-8")
                (folder / "SETUP-SHA256.txt").write_text(f"{digest}  SheetForge-Setup-0.1.30.exe\n", encoding="utf-8")
                return b""
            if args[:2] == ("release", "create"):
                self.assertTrue(Path(args[3]).is_file() and Path(args[4]).is_file())
                created.append(args)
                return b""
            self.assertEqual((args[0], len(args)), ("api", 2), args)
            path = args[1].removeprefix(f"repos/{REPO}/")
            if path == "actions/runs/7":
                answer = {"id": 7, "path": ".github/workflows/test.yml", "head_branch": "main", "event": "push", "status": "completed", "conclusion": state["conclusion"],
                          "head_sha": "a" * 40, "repository": {"full_name": REPO, "id": 44}, "head_repository": {"id": 44}}
            elif path.startswith("actions/runs/7/artifacts"):
                answer = {"artifacts": state["artifacts"]}
            elif path.startswith("releases"):
                answer = [{"tag_name": t} for t in state["releases"]]
            elif path.startswith("git/matching-refs/"):
                answer = [{"ref": f"refs/tags/{t}"} for t in state["tags"]]
            else:
                answer = {"tree": {"sha": state["trees"][path.removeprefix("git/commits/")]}}
            return json.dumps(answer).encode()
        with patch.object(release, "gh", gh), patch.object(release, "EVALUATION", state["evaluation"]), patch("builtins.print"):
            try:
                release.main(7, Path("notes.md"))
            except SystemExit:
                self.assertEqual(created, [])
                return None
        self.assertEqual(len(created), 1)
        return created[0]

    def test_commit_must_be_a_full_hash(self):
        with patch.object(release, "gh", side_effect=AssertionError("asked GitHub")):
            for commit in ("", "main", "c" * 39, "C" * 40, "c" * 40 + "/../x"):
                self.assertRaises(SystemExit, release.tree, commit)

    def test_only_a_draft_is_made(self):
        made = self.draft(releases=["v0.1.29-evaluation"], tags=["v0.1.30-evaluation-x"])
        self.assertEqual(made[2], "v0.1.30-evaluation")
        self.assertEqual([Path(p).name for p in made[3:5]], ["SheetForge-Setup-0.1.30.exe", "SETUP-SHA256.txt"])
        self.assertTrue({"--draft", "--prerelease"} <= set(made))
        self.assertEqual((made[made.index("--target") + 1], made[made.index("--repo") + 1]), ("a" * 40, REPO))

    def test_doubtful_states_stop_before_anything_is_made(self):
        setup = {"name": "SheetForge-0.1.30-evaluation-setup", "expired": False}
        for state in ({"artifacts": []}, {"artifacts": [setup, setup]}, {"artifacts": [{**setup, "expired": True}]}, {"releases": ["v0.1.30-evaluation"]},
                      {"tags": ["v0.1.30-evaluation"]}, {"trees": {"a" * 40: "one", "c" * 40: "other"}}, {"conclusion": "failure"}, {"evaluation": False}):
            with self.subTest(state=state):
                self.assertIsNone(self.draft(**state))
        with patch.object(release, "TRUSTED_SIGNER_SHA256", "a" * 64):
            self.assertIsNone(self.draft())


if __name__ == "__main__":
    unittest.main()
