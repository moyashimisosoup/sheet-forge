"""Put the Setup of one successful CI run on the public releases page, as a draft.

Usage: python tools/release.py RUN_ID NOTES.md
Needs the GitHub CLI signed in as the repository owner. Publishing the draft is a separate, deliberate step:
    gh release edit vX.Y.Z-evaluation --repo moyashimisosoup/sheet-forge --draft=false
The app offers a release only after that step.
"""
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sheet_forge.feed import REPO  # noqa: E402
from sheet_forge.update import version_tuple  # noqa: E402
from sheet_forge.version import EVALUATION, TRUSTED_SIGNER_SHA256  # noqa: E402

SOURCES = {("feature/m1-m2-synthetic-core", "pull_request"), ("main", "push")}


def gh(*args):
    return subprocess.run(["gh", *args], check=True, stdout=subprocess.PIPE).stdout


def acceptable(run):
    """A finished, successful test run of this repository's own distribution branch, not of a fork."""
    return (run["path"] == ".github/workflows/test.yml" and (run["head_branch"], run["event"]) in SOURCES
            and (run["status"], run["conclusion"]) == ("completed", "success")
            and run["repository"]["full_name"] == REPO and run["head_repository"]["id"] == run["repository"]["id"])


def verified(folder, run_id):
    """Version, hash and built commit of the downloaded Setup, after comparing it with the hashes written by the same run."""
    info = json.loads((folder / "BUILD-INFO.json").read_text(encoding="utf-8-sig"))
    version = info["version"]
    version_tuple(version)
    digest = hashlib.sha256((folder / f"SheetForge-Setup-{version}.exe").read_bytes()).hexdigest()
    listed = re.findall(rf"^([a-f0-9]{{64}})  SheetForge-Setup-{re.escape(version)}\.exe\r?$", (folder / "SETUP-SHA256.txt").read_text(encoding="utf-8-sig"), re.M)
    if (info["run"], info["setup_sha256"], listed) != (str(run_id), digest, [digest]):
        raise SystemExit("The Setup does not match its build record")
    return version, digest, info["commit"]


def tree(commit):
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise SystemExit("Invalid commit")
    return json.loads(gh("api", f"repos/{REPO}/git/commits/{commit}"))["tree"]["sha"]


def main(run_id, notes):
    if not EVALUATION:
        raise SystemExit("The stable version goes to the Microsoft Store only")
    if TRUSTED_SIGNER_SHA256:
        raise SystemExit("Signed updates are in use; an unsigned Setup would block them")
    run = json.loads(gh("api", f"repos/{REPO}/actions/runs/{int(run_id)}"))
    if not acceptable(run):
        raise SystemExit("Not a successful run of the distribution branch")
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        artifacts = json.loads(gh("api", f"repos/{REPO}/actions/runs/{run['id']}/artifacts?per_page=100"))["artifacts"]
        setups = [a["name"] for a in artifacts if re.fullmatch(r"SheetForge-[0-9.]+-evaluation-setup", a["name"]) and not a["expired"]]
        if len(setups) != 1:
            raise SystemExit("Expected exactly one Setup")
        gh("run", "download", str(run["id"]), "--repo", REPO, "--name", setups[0], "--dir", name)
        version, digest, built = verified(folder, run["id"])
        tag = f"v{version}-evaluation"
        if any(r["tag_name"] == tag for r in json.loads(gh("api", f"repos/{REPO}/releases?per_page=100"))):
            raise SystemExit(f"{tag} exists; a release is never replaced")
        if any(r["ref"] == f"refs/tags/{tag}" for r in json.loads(gh("api", f"repos/{REPO}/git/matching-refs/tags/{tag}"))):
            raise SystemExit(f"The git tag {tag} exists and may name another commit")
        # A pull request run builds a merge commit. The tag names the branch commit, so both must hold the same files.
        if tree(built) != tree(run["head_sha"]):
            raise SystemExit("The Setup was not built from the files of the branch commit")
        gh("release", "create", tag, str(folder / f"SheetForge-Setup-{version}.exe"), str(folder / "SETUP-SHA256.txt"), "--repo", REPO, "--target", run["head_sha"],
           "--draft", "--prerelease", "--title", f"Sheet Forge {version}（評価版）", "--notes-file", str(notes))
    print(f"draft {tag} commit={run['head_sha']} run={run['id']} sha256={digest}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    main(int(sys.argv[1]), Path(sys.argv[2]).resolve(strict=True))
