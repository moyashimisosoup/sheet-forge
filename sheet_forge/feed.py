"""Opt-in update check against the public releases of one fixed GitHub repository.

No sign-in, no credential and no workbook context. Windows' own curl.exe makes the two requests
(the release list and one Setup), so the system certificates apply. A proxy is used only when the
usual environment variables name one, not from the Windows settings page. The size and SHA-256
that GitHub reports for the asset decide whether the file is kept. Nothing here runs the file.
"""
import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from .update import LIMIT, UpdateError, _safe_local, high_water, inbox, require_space, version_tuple
from .version import CHANNEL

REPO = "moyashimisosoup/sheet-forge"
RELEASES_URL = f"https://github.com/{REPO}/releases"
LIST_URL = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
TAG = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)-evaluation\Z", re.ASCII)
DIGEST = re.compile(r"sha256:([a-f0-9]{64})\Z")


@dataclass(frozen=True)
class Candidate:
    version: str
    size: int
    digest: str

    @property
    def name(self):
        return f"SheetForge-Setup-{self.version}.exe"

    @property
    def page(self):
        return f"{RELEASES_URL}/tag/v{self.version}-evaluation"

    @property
    def url(self):
        return f"{RELEASES_URL}/download/v{self.version}-evaluation/{self.name}"


def _curl():
    if os.name != "nt":
        raise UpdateError("Windows only")
    # The system folder itself, not the PATH or an environment variable.
    buffer = ctypes.create_unicode_buffer(260)
    if not 0 < ctypes.windll.kernel32.GetSystemDirectoryW(buffer, 260) < 260:
        raise UpdateError("System folder unavailable")
    path = Path(buffer.value) / "curl.exe"
    if not path.is_file():
        raise UpdateError("curl.exe unavailable")
    return path


def _command(url, timeout):
    # -q comes first: a personal .curlrc must not add options.
    return [str(_curl()), "-q", "--silent", "--fail", "--location", "--max-redirs", "3", "--proto", "=https", "--proto-redir", "=https",
            "--connect-timeout", "10", "--speed-limit", "1000", "--speed-time", "30", "--max-time", str(timeout), "--user-agent", "SheetForge", url]


def _environment():
    """Proxy settings stay. Options that weaken or replace certificate checks or log secrets do not."""
    return {k: v for k, v in os.environ.items() if not k.upper().startswith(("CURL_", "SSL_", "SSLKEYLOG", "GH_", "GITHUB_"))}


def _fetch(url, dest, limit, timeout):
    """Save one HTTPS response. Stops as soon as it is longer than ``limit``."""
    error = []
    with dest.open("xb") as out:
        try:
            process = subprocess.Popen(_command(url, timeout), cwd=str(dest.parent), env=_environment(), stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            raise UpdateError("Update connection unavailable") from None
        with process:
            def copy():
                try:
                    total = 0
                    while chunk := process.stdout.read(65536):
                        total += len(chunk)
                        if total > limit:
                            raise UpdateError("Download too large")
                        out.write(chunk)
                except Exception as exc:
                    error.append(exc)
                    process.kill()
            worker = threading.Thread(target=copy, daemon=True)
            worker.start()
            try:
                code = process.wait(timeout=timeout + 15)
            except subprocess.TimeoutExpired:
                process.kill()
                code = process.wait()
            worker.join()
        if code or error:
            raise UpdateError("Update request failed")


def choose(releases, current):
    """The newest published evaluation release above ``current`` that has exactly one usable Setup, or None."""
    if not isinstance(releases, list) or len(releases) > 30:
        raise UpdateError("Invalid release list")
    newest = None
    for r in releases:
        if not isinstance(r, dict) or r.get("draft") is not False or r.get("prerelease") is not True:
            continue
        m = TAG.fullmatch(r["tag_name"]) if isinstance(r.get("tag_name"), str) else None
        try:
            version = version_tuple(m.group(1)) if m else None
        except UpdateError:
            continue
        if version and version > version_tuple(current) and (newest is None or version > newest[0]):
            newest = version, m.group(1), r
    if newest is None:
        return None
    _, text, r = newest
    name = f"SheetForge-Setup-{text}.exe"
    assets = r.get("assets")
    if not isinstance(assets, list) or len(assets) > 100:
        raise UpdateError("Invalid assets")
    found = [a for a in assets if isinstance(a, dict) and a.get("name") == name]
    if len(found) != 1:
        raise UpdateError("Missing or ambiguous Setup")
    size, digest = found[0].get("size"), found[0].get("digest")
    m = DIGEST.fullmatch(digest) if isinstance(digest, str) else None
    if type(size) is not int or not 0 < size <= LIMIT or not m:
        raise UpdateError("Missing asset digest or invalid size")
    return Candidate(text, size, m.group(1))


def check(current=None):
    current = high_water() if current is None else current
    if CHANNEL != "evaluation":
        raise UpdateError("Unsupported channel")
    with tempfile.TemporaryDirectory(prefix="check-", dir=inbox()) as folder:
        answer = Path(folder) / "releases.json"
        _fetch(LIST_URL, answer, 4 * 1024 * 1024, 20)
        try:
            releases = json.loads(answer.read_bytes())
        except ValueError:
            raise UpdateError("Invalid release list") from None
    return choose(releases, current)


def verify_file(path, candidate):
    _safe_local(path)
    if path.stat().st_size != candidate.size:
        raise UpdateError("Download size mismatch")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != candidate.digest:
            raise UpdateError("Download digest mismatch")


def download(candidate, signed=False):
    """Fetch one Setup and keep it only if it matches. An earlier download is never overwritten.

    A Setup for a signed update goes to the update folder itself, where the signature check takes over.
    An unsigned one gets a folder of its own, for the user to start by hand.
    """
    if not isinstance(candidate, Candidate) or check() != candidate:
        raise UpdateError("Release changed; check again")
    root = inbox()
    if signed and (root / candidate.name).exists():
        verify_file(root / candidate.name, candidate)
        return root / candidate.name
    require_space(root, candidate.size)
    final = root if signed else Path(tempfile.mkdtemp(prefix="evaluation-", dir=root))
    try:
        with tempfile.TemporaryDirectory(prefix="download-", dir=root) as temp:
            source = Path(temp) / candidate.name
            _fetch(candidate.url, source, candidate.size, 300)
            verify_file(source, candidate)
            os.rename(source, final / candidate.name)  # Refuses to overwrite; same volume.
        return final / candidate.name
    except Exception:
        if not signed:
            shutil.rmtree(final, ignore_errors=True)
        raise
