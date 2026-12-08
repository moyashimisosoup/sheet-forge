"""Local UI preference, not a security exception."""
import os
from .update import PREF_KEY
NAME="HideGeneralExportReminder"
def hidden():
    if os.name!="nt":return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as key:return winreg.QueryValueEx(key,NAME)[0]==1
    except OSError:return False
def set_hidden(value):
    if os.name!="nt":return
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,PREF_KEY) as key:
        winreg.SetValueEx(key,NAME,0,winreg.REG_DWORD,int(bool(value)))
