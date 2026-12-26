"""Stable launcher: staged activation and previous-version recovery.
Registry stores version strings only; executable paths are derived locally.
"""
from __future__ import annotations
import ctypes
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

KEY=r"Software\Sheet Forge\Installer"
VERSION_RE=re.compile(r"(?:0|[1-9][0-9]?)(?:\.(?:0|[1-9][0-9]?)){2}\Z")
EVENT_RE=re.compile(r"Local\\SheetForge\.Ready\.[a-f0-9]{32}\Z")

# The first start after installing is slow: security software reads every new file.
PROBE_SECONDS=150
READY_SECONDS=60

def valid(v):
    return isinstance(v,str) and VERSION_RE.fullmatch(v) is not None

def exe_for(root, version):
    if not valid(version): raise ValueError("Invalid version")
    p=root/"versions"/version/"SheetForge.exe"
    for q in [p,*p.parents]:
        if q.exists() or q.is_symlink():
            if q.is_symlink() or getattr(q.lstat(),"st_file_attributes",0)&0x400:
                raise ValueError("Unsafe path")
    if not p.is_file(): raise FileNotFoundError("Version executable missing")
    return p

def read_state():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,KEY) as k:
        def read(n):
            try:return winreg.QueryValueEx(k,n)[0]
            except FileNotFoundError:return ""
        return {n:read(n) for n in ("InstallDir","Version","PreviousVersion","PendingVersion")}

def write_state(**kwargs):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,KEY,0,winreg.KEY_SET_VALUE) as k:
        for name,value in kwargs.items():
            if value: winreg.SetValueEx(k,name,0,winreg.REG_SZ,value)
            else:
                try:winreg.DeleteValue(k,name)
                except FileNotFoundError:pass
        winreg.FlushKey(k)

def choose_activation(state, probe):
    pending=state.get("PendingVersion")
    old=state.get("Version")
    if not valid(pending) or (valid(old) and tuple(map(int,pending.split(".")))<tuple(map(int,old.split(".")))):
        raise ValueError("Invalid pending version")
    if not probe(pending): raise RuntimeError("Candidate probe failed")
    # Reinstalling the active version is a repair: keep the version it can still fall back to.
    before=state.get("PreviousVersion") if pending==old else old
    return {"Version":pending,"PreviousVersion":before if valid(before) else "","PendingVersion":""}

def probe(root, version, allow_legacy=False):
    try:
        p=exe_for(root,version)
        args=["--self-test"] if allow_legacy and tuple(map(int,version.split(".")))<(0,1,1) else ["--startup-probe",version]
        r=subprocess.run([str(p),*args],cwd=str(p.parent),timeout=PROBE_SECONDS)
        return r.returncode==0
    except (OSError,ValueError,subprocess.TimeoutExpired):
        return False

def kernel():
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
    k.CreateMutexW.restype=ctypes.c_void_p
    k.OpenMutexW.argtypes=[ctypes.c_uint32,ctypes.c_int,ctypes.c_wchar_p]
    k.OpenMutexW.restype=ctypes.c_void_p
    k.CreateEventW.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_wchar_p]
    k.CreateEventW.restype=ctypes.c_void_p
    k.OpenEventW.argtypes=[ctypes.c_uint32,ctypes.c_int,ctypes.c_wchar_p]
    k.OpenEventW.restype=ctypes.c_void_p
    k.SetEvent.argtypes=[ctypes.c_void_p]
    k.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_uint32]
    k.WaitForSingleObject.restype=ctypes.c_uint32
    k.CloseHandle.argtypes=[ctypes.c_void_p]
    k.ReleaseMutex.argtypes=[ctypes.c_void_p]
    return k

def signal_ready(name):
    if os.name!="nt" or not EVENT_RE.fullmatch(name or ""): return
    k=kernel()
    h=k.OpenEventW(2,False,name)
    if h:
        try:k.SetEvent(h)
        finally:k.CloseHandle(h)

def start(root, version):
    try:p=exe_for(root,version)
    except (ValueError,OSError):return "failed"
    # v0.1.0 predecessor predates readiness protocol.
    if tuple(map(int,version.split(".")))<(0,1,1):
        try: subprocess.Popen([str(p)],cwd=str(p.parent)); return "legacy"
        except OSError: return "failed"
    k=kernel(); name="Local\\SheetForge.Ready."+uuid.uuid4().hex
    h=k.CreateEventW(None,True,False,name)
    if not h: raise RuntimeError("Ready event unavailable")
    try:
        child=subprocess.Popen([str(p),"--ready-event",name],cwd=str(p.parent))
        deadline=time.monotonic()+READY_SECONDS
        while time.monotonic()<deadline:
            if k.WaitForSingleObject(h,100)==0: return "ready"
            if child.poll() is not None:return "failed"
        # Never kill an app that might still initialize; do not launch competing instance.
        return "timeout"
    except OSError:return "failed"
    finally:k.CloseHandle(h)

def show_running(root):
    """Bring the already running window to the front. Only a window of this installation qualifies."""
    from ctypes import wintypes as w
    user=ctypes.WinDLL("user32");k=ctypes.WinDLL("kernel32")
    k.OpenProcess.argtypes=[w.DWORD,w.BOOL,w.DWORD];k.OpenProcess.restype=w.HANDLE
    k.QueryFullProcessImageNameW.argtypes=[w.HANDLE,w.DWORD,w.LPWSTR,ctypes.POINTER(w.DWORD)]
    k.CloseHandle.argtypes=[w.HANDLE]
    callback=ctypes.WINFUNCTYPE(w.BOOL,w.HWND,w.LPARAM)
    user.EnumWindows.argtypes=[callback,w.LPARAM]
    for name in ("IsWindowVisible","IsIconic","SetForegroundWindow"):getattr(user,name).argtypes=[w.HWND]
    user.GetWindowThreadProcessId.argtypes=[w.HWND,ctypes.POINTER(w.DWORD)]
    user.GetWindow.argtypes=[w.HWND,w.UINT];user.GetWindow.restype=w.HWND
    user.ShowWindow.argtypes=[w.HWND,ctypes.c_int]
    versions=str((root/"versions").resolve()).casefold()+os.sep
    found=[]
    def visit(hwnd,_):
        if not user.IsWindowVisible(hwnd) or user.GetWindow(hwnd,4):return True  # 4: owner, set for dialogs
        pid=w.DWORD();user.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
        h=k.OpenProcess(0x1000,False,pid.value)
        if h:
            try:
                size=w.DWORD(32768);name=ctypes.create_unicode_buffer(size.value)
                if k.QueryFullProcessImageNameW(h,0,name,ctypes.byref(size)):
                    path=Path(name.value)
                    if path.name.casefold()=="sheetforge.exe" and str(path).casefold().startswith(versions):found.append(hwnd)
            finally:k.CloseHandle(h)
        return not found
    user.EnumWindows(callback(visit),0)
    if not found:return False
    if user.IsIconic(found[0]):user.ShowWindow(found[0],9)
    user.SetForegroundWindow(found[0])
    return True

def main():
    if os.name!="nt":return 1
    k=kernel()
    h=k.CreateMutexW(None,True,"Local\\SheetForge.Launcher")
    if not h:return 1
    if ctypes.get_last_error()==183:
        k.CloseHandle(h);return 0
    try:
        state=read_state()
        root=Path(state["InstallDir"])
        if not root.is_absolute() or root.resolve()!=Path(sys.executable).parent.resolve():
            raise ValueError("Launcher installation mismatch")
        running=k.OpenMutexW(0x00100000,False,"Local\\SheetForge.App")
        if running:
            k.CloseHandle(running)
            if len(sys.argv)==1 and not show_running(root):
                ctypes.windll.user32.MessageBoxW(None,"Sheet Forgeはすでに起動しています。タスクバーから開いてください。","Sheet Forge",0x40)
            return 1 if "--activate" in sys.argv else 0
        if "--activate" in sys.argv:
            changes=choose_activation(state,lambda v:probe(root,v))
            # Single registry value is authoritative; record previous first.
            write_state(PreviousVersion=changes["PreviousVersion"])
            write_state(Version=changes["Version"])
            write_state(PendingVersion="")
            return 0
        if "--repair" in sys.argv:
            current=state.get("Version")
            old=state.get("PreviousVersion")
            if probe(root,current,allow_legacy=True):
                return 0
            if not valid(old) or old==current or not probe(root,old,allow_legacy=True):
                return 1
            write_state(Version=old)
            write_state(PreviousVersion="")
            return 0
        if "--self-test" in sys.argv:
            return subprocess.run([str(exe_for(root,state["Version"])),"--self-test"],cwd=str(root),timeout=PROBE_SECONDS).returncode
        if state.get("PendingVersion"):
            # Interrupted installer never implicitly promotes pending files.
            pass
        result=start(root,state["Version"])
        if result=="failed" and valid(state.get("PreviousVersion")):
            old=state["PreviousVersion"]
            if old!=state["Version"] and probe(root,old,allow_legacy=True):
                result=start(root,old)
                if result in ("ready","legacy"):
                    write_state(Version=old)
                    write_state(PreviousVersion="")
                    ctypes.windll.user32.MessageBoxW(None,"新版の起動に失敗したため、前の版に戻しました。","Sheet Forge",0x40)
        if result=="failed":
            ctypes.windll.user32.MessageBoxW(None,"起動できません。インストールを確認してください。","Sheet Forge",0x10)
            return 1
        if result=="timeout":
            ctypes.windll.user32.MessageBoxW(None,"起動に時間がかかっています。画面が開くまで、そのままお待ちください。","Sheet Forge",0x30)
        return 0
    except Exception:
        return 1
    finally:
        k.ReleaseMutex(h);k.CloseHandle(h)
