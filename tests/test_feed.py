"""The update check: one fixed public place, no credential, and nothing kept that does not match."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from sheet_forge import feed
from sheet_forge.update import SpaceError, UpdateError

DATA = b"synthetic setup" * 1000
WINDOWS = unittest.skipUnless(os.name == "nt", "Windows only")


def release(version="0.1.30", **changes):
    asset = {"name": f"SheetForge-Setup-{version}.exe", "size": len(DATA), "digest": "sha256:" + hashlib.sha256(DATA).hexdigest()}
    return {"tag_name": f"v{version}-evaluation", "draft": False, "prerelease": True, "assets": [asset, {"name": "SETUP-SHA256.txt"}], **changes}


class ChooseTests(unittest.TestCase):
    def test_newest_published_evaluation_release(self):
        found = feed.choose([release("0.1.29"), release("0.1.30"), release("0.1.9"), release("0.9.0", draft=True), release("0.8.0", prerelease=False),
                             release("0.7.0", tag_name="v0.7.0"), release("0.6.0", tag_name="v0.6.0-evaluation-x"), release("0.5.0", tag_name="v0.500.0-evaluation"), None], "0.1.23")
        self.assertEqual((found.version, found.size), ("0.1.30", len(DATA)))
        self.assertEqual(found.url, "https://github.com/moyashimisosoup/sheet-forge/releases/download/v0.1.30-evaluation/SheetForge-Setup-0.1.30.exe")
        self.assertEqual(found.page, "https://github.com/moyashimisosoup/sheet-forge/releases/tag/v0.1.30-evaluation")
        self.assertIsNone(feed.choose([release("0.1.30")], "0.1.30"))
        self.assertIsNone(feed.choose([], "0.1.0"))

    def test_incomplete_releases_are_refused(self):
        asset = release()["assets"][0]
        for assets in ([], [asset, asset], None, [{**asset, "digest": None}], [{**asset, "digest": "md5:" + "a" * 32}], [{**asset, "size": 0}],
                       [{**asset, "size": True}], [{**asset, "size": feed.LIMIT + 1}], [{**asset, "name": "SheetForge-Setup-0.1.29.exe"}]):
            with self.subTest(assets=assets), self.assertRaises(UpdateError):
                feed.choose([release(assets=assets)], "0.1.23")
        for releases in ({"message": "rate limit"}, None, [release()] * 31):
            self.assertRaises(UpdateError, feed.choose, releases, "0.1.23")


@WINDOWS
class RequestTests(unittest.TestCase):
    def test_only_https_with_the_system_program_and_no_credential(self):
        command = feed._command("https://example.com/x", 5)
        self.assertEqual(Path(command[0]), Path(os.environ["SystemRoot"]) / "System32" / "curl.exe")
        self.assertEqual(" ".join(command[1:]), "-q --silent --fail --location --max-redirs 3 --proto =https --proto-redir =https --connect-timeout 10"
                         " --speed-limit 1000 --speed-time 30 --max-time 5 --user-agent SheetForge https://example.com/x")
        with patch.dict(os.environ, {"GH_TOKEN": "x", "GITHUB_TOKEN": "x", "CURL_CA_BUNDLE": "x", "SSL_CERT_FILE": "x", "SSLKEYLOGFILE": "x", "HTTPS_PROXY": "http://proxy"}):
            kept = {k.upper() for k in feed._environment()}
        self.assertFalse({"GH_TOKEN", "GITHUB_TOKEN", "CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSLKEYLOGFILE"} & kept)
        self.assertIn("HTTPS_PROXY", kept)

    def test_plain_http_is_refused_by_the_real_program(self):
        # 1 is "unsupported protocol". 7 would mean that it tried to connect, 2 that an option is unknown.
        self.assertEqual(subprocess.run(feed._command("http://127.0.0.1:9/x", 5), stdout=subprocess.DEVNULL, timeout=20).returncode, 1)
        with tempfile.TemporaryDirectory() as folder:
            self.assertRaises(UpdateError, feed._fetch, "http://127.0.0.1:9/x", Path(folder) / "x", 100, 5)

    def test_long_failed_and_slow_answers(self):
        def program(code):
            return patch.object(feed, "_command", lambda url, timeout: [sys.executable, "-c", code])
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            with program("import sys;sys.stdout.buffer.write(b'x'*100)"):
                feed._fetch("https://x", folder / "exact", 100, 5)
                self.assertEqual((folder / "exact").stat().st_size, 100)
                self.assertRaises(UpdateError, feed._fetch, "https://x", folder / "long", 99, 5)
            with program("raise SystemExit(22)"):
                self.assertRaises(UpdateError, feed._fetch, "https://x", folder / "failed", 99, 5)
            with program("import time;time.sleep(30)"):
                self.assertRaises(UpdateError, feed._fetch, "https://x", folder / "slow", 99, -14)


@WINDOWS
class DownloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.releases, self.data, self.asked = [release()], DATA, []
        for name, value in (("CHANNEL", "evaluation"), ("inbox", lambda: self.root), ("_fetch", self.fetch), ("high_water", lambda: "0.1.23")):
            patcher = patch.object(feed, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def fetch(self, url, dest, limit, timeout):
        self.asked.append(url)
        dest.write_bytes(json.dumps(self.releases).encode() if url == feed.LIST_URL else self.data)

    def files(self):
        return sorted(p.name for p in self.root.rglob("*") if p.is_file())

    def test_unsigned_setup_waits_in_a_folder_of_its_own(self):
        found = feed.check()
        first, second = feed.download(found), feed.download(found)
        self.assertEqual((first.read_bytes(), first.name), (DATA, "SheetForge-Setup-0.1.30.exe"))
        self.assertNotEqual(first.parent, second.parent)
        self.assertEqual({first.parent.parent, second.parent.parent}, {self.root})
        self.assertEqual(set(self.asked), {feed.LIST_URL, found.url})

    def test_signed_setup_goes_to_the_update_folder_once(self):
        found = feed.check()
        path = feed.download(found, signed=True)
        self.assertEqual(path.parent, self.root)
        before = len(self.asked)
        self.assertEqual(feed.download(found, signed=True), path)
        self.assertEqual(self.asked[before:], [feed.LIST_URL])
        path.write_bytes(b"changed")
        self.assertRaises(UpdateError, feed.download, found, signed=True)
        self.assertEqual(path.read_bytes(), b"changed")

    def test_nothing_is_kept_unless_it_matches(self):
        found = feed.check()
        for data in (DATA[:-1], DATA[:-1] + b"X", b""):
            self.data = data
            for signed in (False, True):
                self.assertRaises(UpdateError, feed.download, found, signed=signed)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_a_release_that_changed_meanwhile_is_not_fetched(self):
        found = feed.check()
        self.releases = [release("0.1.31")]
        self.assertRaises(UpdateError, feed.download, found)
        self.assertRaises(UpdateError, feed.download, "https://example.com/x.exe")
        self.assertNotIn(found.url, self.asked)

    def test_the_stable_version_never_asks(self):
        with patch.object(feed, "CHANNEL", "stable"), patch.object(feed, "_fetch", side_effect=AssertionError):
            self.assertRaises(UpdateError, feed.check)

    def test_full_drive_and_unreadable_answer(self):
        found = feed.check()
        with patch.object(feed, "require_space", side_effect=SpaceError(1)):
            self.assertRaises(SpaceError, feed.download, found)
        with patch.object(feed, "_fetch", lambda url, dest, limit, timeout: dest.write_bytes(b"<html>")):
            self.assertRaises(UpdateError, feed.check)
        self.assertEqual(self.files(), [])


if __name__ == "__main__":
    unittest.main()
