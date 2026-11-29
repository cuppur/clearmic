"""Per-user Windows logon entry, enabled only through ClearMic settings."""
import subprocess
import sys
import winreg

from .audio import ROOT

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "ClearMic"


def command(auto_meeting=False):
    args = [sys.executable]
    if not getattr(sys, "frozen", False):
        args.append(str(ROOT / "run_muter.py"))
    args.append("--login-start")
    if auto_meeting:
        args.append("--auto-meeting")
    return subprocess.list2cmdline(args)


def preferences():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            saved, _ = winreg.QueryValueEx(key, VALUE)
    except FileNotFoundError:
        return False, False
    return True, isinstance(saved, str) and saved.endswith(" --auto-meeting")


def save(enabled, auto_meeting):
    if enabled:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, command(auto_meeting))
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, access=winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE)
    except FileNotFoundError:
        pass
