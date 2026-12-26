"""Opt-in authenticated GitHub release discovery/download.
Only fixed repo, version and asset metadata. No workbook context.
Uses the GitHub CLI's own sign-in. The CLI may be signed in to several accounts, so for each call
the repository owner's credential is taken from the CLI and handed back to that one CLI process.
It is never stored, logged, shown or passed as an argument.
"""
from __future__ import annotations
import json
import os
import re
import subprocess
import tempfile
import hashlib
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from .update import UpdateError, version_tuple, LIMIT, _safe_local, inbox, high_water
from .version import VERSION, CHANNEL

REPO = "moyashimisosoup/sheet-forge"
OWNER = REPO.split("/")[0]
CREDENTIAL = re.compile(rb"[A-Za-z0-9_.\-]{20,1024}\Z")
TAG = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)-evaluation\Z",re.ASCII)

@dataclass(frozen=True)
class Candidate:
    tag: str
    version: str
    name: str
    size: int
    digest: str

def cli_path():
    if os.name!="nt": raise UpdateError("Windows only")
    # Do not search arbitrary current directory or PATH. Only normal installed CLI.
    for key in ("ProgramFiles","ProgramFiles(x86)"):
        base=os.environ.get(key)
        if base:
            path=Path(base)/"GitHub CLI"/"gh.exe"
            if path.is_file(): return _safe_local(path)
    raise UpdateError("GitHub CLI not installed in Program Files")

def _environment():
    env={k:v for k,v in os.environ.items() if k.upper() not in {
        "GH_TOKEN","GITHUB_TOKEN","GH_ENTERPRISE_TOKEN","GITHUB_ENTERPRISE_TOKEN",
        "GH_HOST","GH_REPO","GH_CONFIG_DIR","GH_DEBUG","GH_PAGER","GH_PROMPT_DISABLED"}}
    env.update(GH_HOST="github.com",GH_PROMPT_DISABLED="1",GH_NO_UPDATE_NOTIFIER="1",GH_NO_EXTENSION_UPDATE_NOTIFIER="1",GH_PAGER="")
    return env

def _signed_in(cli, cwd):
    """Environment for one CLI call as the repository owner, or as the CLI's default account without that sign-in."""
    env=_environment()
    try:
        p=subprocess.run([str(cli),"auth","token","--hostname","github.com","--user",OWNER],cwd=str(cwd),env=env,
                         stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=12,
                         creationflags=0x08000000)
    except (OSError,subprocess.TimeoutExpired):
        return env
    credential=p.stdout.strip()
    if p.returncode==0 and CREDENTIAL.fullmatch(credential): env["GH_TOKEN"]=credential.decode("ascii")
    return env

def _run(args, cwd, timeout=30):
    cli=cli_path()
    env=_signed_in(cli,cwd)
    try:
        p=subprocess.run([str(cli),*args],cwd=str(cwd),env=env,stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=timeout,
                         creationflags=0x08000000)
    except (OSError,subprocess.TimeoutExpired):
        raise UpdateError("Private update connection unavailable") from None
    if p.returncode or len(p.stdout)>1024*1024:
        raise UpdateError("Private update authentication or request failed")
    return p.stdout

def choose(releases, current=VERSION):
    if not isinstance(releases,list) or len(releases)>30: raise UpdateError("Invalid feed")
    choices=[]
    for r in releases:
        if not isinstance(r,dict) or r.get("isDraft") is not False or r.get("isPrerelease") is not True: continue
        tag=r.get("tagName")
        m=TAG.fullmatch(tag) if isinstance(tag,str) else None
        if not m: continue
        try: v=version_tuple(m.group(1))
        except UpdateError: continue
        if v>version_tuple(current): choices.append((v,tag))
    return max(choices)[1] if choices else None

def asset(tag, data, current=VERSION):
    m=TAG.fullmatch(tag)
    if not m or version_tuple(m.group(1))<=version_tuple(current):
        raise UpdateError("Invalid release version")
    if data.get("tagName")!=tag or data.get("isDraft") is not False or data.get("isPrerelease") is not True:
        raise UpdateError("Wrong release channel")
    v=m.group(1)
    name=f"SheetForge-Setup-{v}.exe"
    assets=data.get("assets")
    if not isinstance(assets,list) or len(assets)>100: raise UpdateError("Invalid assets")
    items=[a for a in assets if isinstance(a,dict) and a.get("name")==name]
    if len(items)!=1: raise UpdateError("Missing or ambiguous setup")
    a=items[0]
    size=a.get("size"); digest=a.get("digest")
    if type(size) is not int or not 0<size<=LIMIT or not isinstance(digest,str) or not re.fullmatch(r"sha256:[a-f0-9]{64}",digest):
        raise UpdateError("Missing asset digest or invalid size")
    return Candidate(tag,v,name,size,digest[7:])

def check(current=None):
    current=high_water() if current is None else current
    if CHANNEL!="evaluation": raise UpdateError("Unsupported channel")
    folder=inbox()
    releases=json.loads(_run(["release","list","--repo",REPO,"--limit","30","--json","tagName,isDraft,isPrerelease"],folder))
    tag=choose(releases,current)
    if not tag: return None
    # REST API supplies the asset digest; gh release view JSON may omit it.
    response=json.loads(_run(["api","--hostname","github.com",f"repos/{REPO}/releases/tags/{tag}"],folder))
    return asset(tag,{"tagName":response.get("tag_name"),"isDraft":response.get("draft"),
                      "isPrerelease":response.get("prerelease"),"assets":response.get("assets")},current)

def verify_file(path, candidate):
    _safe_local(path)
    if path.stat().st_size!=candidate.size: raise UpdateError("Download size mismatch")
    with path.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=candidate.digest:
            raise UpdateError("Download digest mismatch")

def download(candidate):
    # Candidate is accepted only after fresh authenticated metadata read.
    fresh=check()
    if fresh!=candidate: raise UpdateError("Release changed; check again")
    folder=inbox()
    dest=folder/candidate.name
    if dest.exists():
        verify_file(dest,candidate)
        return dest
    if shutil.disk_usage(folder).free < candidate.size*3+32*1024*1024:
        raise UpdateError("Insufficient disk space")
    with tempfile.TemporaryDirectory(prefix="download-",dir=folder) as temp:
        temp=Path(temp)
        _run(["release","download",candidate.tag,"--repo",REPO,"--pattern",candidate.name,"--dir",str(temp)],temp,timeout=180)
        source=temp/candidate.name
        verify_file(source,candidate)
        # Windows rename refuses overwrite; same volume.
        os.rename(source,dest)
    return dest


def _run_binary(args, cwd, dest, size, timeout=180):
    """Bound stdout to the authenticated expected byte count; never execute it."""
    if type(size) is not int or not 0<size<=LIMIT:raise UpdateError("Invalid download size")
    cli=cli_path()
    error=[]
    with dest.open("xb") as out:
        with subprocess.Popen([str(cli),*args],cwd=str(cwd),env=_signed_in(cli,cwd),
                              stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL,creationflags=0x08000000) as proc:
            def copy():
                try:
                    total=0
                    while True:
                        chunk=proc.stdout.read(65536)
                        if not chunk:break
                        total+=len(chunk)
                        if total>size:raise UpdateError("Download too large")
                        out.write(chunk)
                    if total!=size:raise UpdateError("Download size mismatch")
                except Exception as exc:
                    error.append(exc)
                    try:proc.kill()
                    except OSError:pass
            worker=threading.Thread(target=copy,daemon=True)
            worker.start()
            try:code=proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill();proc.wait();worker.join()
                raise UpdateError("Download timed out") from None
            worker.join()
            if code or error:raise UpdateError("Download failed")
