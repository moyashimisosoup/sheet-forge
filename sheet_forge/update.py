"""Separate offline update path. Never receives workbook, schema or source paths."""
from __future__ import annotations
import ctypes
import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from .version import VERSION, TRUSTED_SIGNER_SHA256

KEY = r"Software\Sheet Forge\Installer"
PREF_KEY = r"Software\Sheet Forge\Preferences"
MUTEX = r"Local\SheetForge.App"
NAME = re.compile(r"SheetForge-Setup-((?:0|[1-9][0-9]?)\.(?:0|[1-9][0-9]?)\.(?:0|[1-9][0-9]?))\.exe\Z",re.ASCII)
LIMIT = 160 * 1024 * 1024

class UpdateError(ValueError):
    pass


class SpaceError(UpdateError):
    """Too little room on the drive. ``need`` is in bytes."""

    def __init__(self, need):
        super().__init__("Insufficient disk space")
        self.need = need


def require_space(folder, size):
    """Room for the archive, the extracted Setup and a margin, so that an update never fills the drive."""
    need = size * 3 + 32 * 1024 * 1024
    if shutil.disk_usage(folder).free < need:
        raise SpaceError(need)

def version_tuple(s):
    if not isinstance(s,str) or not re.fullmatch(r"(?:0|[1-9][0-9]?)(?:\.(?:0|[1-9][0-9]?)){2}",s,re.ASCII):
        raise UpdateError("Invalid version")
    return tuple(map(int,s.split(".")))

def high_water(current=VERSION, rank=None):
    """Do not reoffer a failed/rolled-back version at or below the installed rank."""
    v=version_tuple(current)
    if rank is None and os.name=="nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,KEY) as k:
                rank=winreg.QueryValueEx(k,"VersionRank")[0]
        except OSError:
            rank=None
    if type(rank) is int and 0<=rank<=999999:
        r=(rank//10000,(rank//100)%100,rank%100)
        v=max(v,r)
    return ".".join(map(str,v))

def _safe_local(p: Path):
    if not p.is_absolute() or str(p).startswith(("\\\\","//")):
        raise UpdateError("Local path required")
    if os.name=="nt" and ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor))!=3:
        raise UpdateError("Fixed drive required")
    for item in [p,*p.parents]:
        if item.exists() or item.is_symlink():
            st=item.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,"st_file_attributes",0)&0x400:
                raise UpdateError("Reparse point rejected")
    return p

def inbox():
    if os.name!="nt":
        raise UpdateError("Windows only")
    base=Path(os.environ["LOCALAPPDATA"])/"Sheet Forge"/"Updates"
    _safe_local(base)
    base.mkdir(parents=True,exist_ok=True)
    return _safe_local(base)

def installed():
    if os.name!="nt" or not getattr(sys,"frozen",False):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,KEY) as k:
            root=Path(winreg.QueryValueEx(k,"InstallDir")[0])
            active=winreg.QueryValueEx(k,"Version")[0]
        expected=root/"versions"/active/"SheetForge.exe"
        return active==VERSION and _safe_local(expected).resolve()==Path(sys.executable).resolve()
    except Exception:
        return False

def online_enabled():
    if os.name!="nt": return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as k:
            return winreg.QueryValueEx(k,"AutoCheckOnline")[0]==1
    except OSError: return False

def set_online(value):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as k:
        winreg.SetValueEx(k,"AutoCheckOnline",0,winreg.REG_DWORD,int(bool(value)))

def auto_enabled():
    if os.name!="nt": return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as k:
            return winreg.QueryValueEx(k,"AutoCheckLocal")[0]==1
    except OSError:
        return False

def set_auto(value):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as k:
        winreg.SetValueEx(k,"AutoCheckLocal",0,winreg.REG_DWORD,int(bool(value)))

def discover(folder: Path, current=None):
    """Bounded local directory scan, no network or credentials."""
    current=high_water() if current is None else current
    _safe_local(folder)
    if not folder.is_dir(): return None
    latest=None
    for i,p in enumerate(folder.iterdir()):
        if i>=200: raise UpdateError("Too many update entries")
        m=NAME.fullmatch(p.name)
        if not m: continue
        try:
            v=version_tuple(m.group(1))
            _safe_local(p)
            if not p.is_file() or not 0<p.stat().st_size<=LIMIT: continue
        except (OSError,UpdateError):
            continue
        if v>version_tuple(current) and (latest is None or v>latest[0]):
            latest=(v,p)
    return latest[1] if latest else None

def _signature(path):
    """Windows trust validation. May perform OS certificate revocation checks.
    Called only on explicit update approval while no workbook is loaded.
    """
    if os.name!="nt": raise UpdateError("Windows only")
    ps=Path(os.environ["SystemRoot"])/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    env=dict(os.environ)
    env["SHEETFORGE_UPDATE_CANDIDATE"]=str(path)
    # Do not inherit PowerShell 7 or user module search paths into Windows PS 5.1.
    env["PSModulePath"]=str(ps.parent/"Modules")
    script=r"""$ErrorActionPreference='Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
try {
  Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Security\Microsoft.PowerShell.Security.psd1" -ErrorAction Stop
  Import-Module "$PSHOME\Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1" -ErrorAction Stop
  $p=$env:SHEETFORGE_UPDATE_CANDIDATE
  $s=Microsoft.PowerShell.Security\Get-AuthenticodeSignature -LiteralPath $p
  if ($s.Status -ne 'Valid' -or $null -eq $s.SignerCertificate) {
    [Console]::WriteLine("STATUS:"+$s.Status.ToString())
    exit 3
  }
  $h=[Security.Cryptography.SHA256]::Create()
  try { $pin=[BitConverter]::ToString($h.ComputeHash([byte[]]$s.SignerCertificate.RawData)).Replace('-','').ToLowerInvariant() } finally {$h.Dispose()}
  $v=[Diagnostics.FileVersionInfo]::GetVersionInfo($p)
  @{pin=$pin;timestamped=($null -ne $s.TimeStamperCertificate);product=$v.ProductName;version=("{0}.{1}.{2}" -f $v.ProductMajorPart,$v.ProductMinorPart,$v.ProductBuildPart)} | Microsoft.PowerShell.Utility\ConvertTo-Json -Compress
} catch {
  [Console]::WriteLine("VERIFY_EXCEPTION:"+$_.Exception.GetType().Name)
  exit 4
}
"""
    # Windows PowerShell's -Command argument can reinterpret embedded quotes.
    # UTF-16LE encoded command preserves the fixed script, no input interpolation.
    encoded=base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-EncodedCommand",encoded],env=env,
                          capture_output=True,encoding="utf-8",errors="replace",timeout=25,creationflags=0x08000000)
    if result.returncode:
        safe=result.stdout.strip()
        if not re.fullmatch(r"(?:STATUS|VERIFY_EXCEPTION):[A-Za-z0-9_]+",safe): safe=""
        raise UpdateError(f"Signature verification failed ({result.returncode}) {safe}".strip())
    return json.loads(result.stdout)

def _validate(path, pin, current, verifier, *, require_timestamp=True):
    if not re.fullmatch(r"[a-f0-9]{64}",pin or ""):
        raise UpdateError("Trusted signer not configured")
    m=NAME.fullmatch(path.name)
    if not m or version_tuple(m.group(1))<=version_tuple(current):
        raise UpdateError("Not a newer supported update")
    data=verifier(path)
    if data.get("pin")!=pin:
        raise UpdateError("Signer pin mismatch")
    if require_timestamp and data.get("timestamped") is not True:
        raise UpdateError("Trusted timestamp required")
    # Inno Setup pads version-resource strings with ASCII spaces.
    # Accept only that padding; reject any different product name.
    product=data.get("product")
    if not isinstance(product,str) or product.rstrip(" ")!="Sheet Forge":
        raise UpdateError("Product name mismatch")
    if data.get("version")!=m.group(1):
        raise UpdateError("Product version mismatch")

def stage(path: Path):
    """Production path: timestamped, pinned Authenticode only."""
    return _stage(path,_signature,require_timestamp=True)

def _stage(path: Path, verifier, *, require_timestamp):
    """Internal staging primitive. The CI-only harness tests a timestamp-free ephemeral signature."""
    if not installed(): raise UpdateError("Install first")
    if not re.fullmatch(r"[a-f0-9]{64}",TRUSTED_SIGNER_SHA256 or ""):
        raise UpdateError("Signed update trust not configured")
    root=inbox()
    _safe_local(path)
    if path.parent.resolve()!=root.resolve() or not NAME.fullmatch(path.name):
        raise UpdateError("Unexpected update location")
    tmp=Path(tempfile.mkdtemp(prefix="stage-",dir=root))
    dest=tmp/path.name
    try:
        with path.open("rb") as src,dest.open("xb") as out:
            size=0
            while True:
                chunk=src.read(1024*1024)
                if not chunk: break
                size+=len(chunk)
                if size>LIMIT: raise UpdateError("Update size limit")
                out.write(chunk)
        if not size: raise UpdateError("Empty update")
        _validate(dest,TRUSTED_SIGNER_SHA256,high_water(),verifier,require_timestamp=require_timestamp)
        return dest
    except Exception:
        dest.unlink(missing_ok=True)
        tmp.rmdir()
        raise

def launch_staged(path):
    _safe_local(path)
    root=inbox()
    if path.parent.parent.resolve()!=root.resolve() or not path.parent.name.startswith("stage-"):
        raise UpdateError("Invalid staging")
    _validate(path,TRUSTED_SIGNER_SHA256,high_water(),_signature)
    # Normal Inno installer: user sees setup; no silent install or elevation.
    subprocess.Popen([str(path),"/LANG=japanese"],cwd=str(path.parent),shell=False)

class AppMutex:
    def __enter__(self):
        self.handle=None
        if os.name=="nt":
            k=ctypes.WinDLL("kernel32",use_last_error=True)
            k.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
            k.CreateMutexW.restype=ctypes.c_void_p
            k.CloseHandle.argtypes=[ctypes.c_void_p]
            k.ReleaseMutex.argtypes=[ctypes.c_void_p]
            h=k.CreateMutexW(None,True,MUTEX)
            if not h: raise UpdateError("Mutex unavailable")
            if ctypes.get_last_error()==183:
                k.CloseHandle(h)
                raise UpdateError("Already running")
            self.handle=h
            self.kernel=k
        return self
    def __exit__(self,*args):
        if self.handle:
            self.kernel.ReleaseMutex(self.handle)
            self.kernel.CloseHandle(self.handle)
            self.handle=None
