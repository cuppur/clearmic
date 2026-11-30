"""Per-user Windows logon entry, enabled only through ClearMic settings."""
import subprocess
import sys
from pathlib import Path
import winreg

from .audio import ROOT

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "ClearMic"


def command(auto_meeting=False, launcher=None):
    args = [str(launcher) if launcher is not None else sys.executable]
    if launcher is None and not getattr(sys, "frozen", False):
        args.append(str(ROOT / "run_muter.py"))
    args.append("--login-start")
    if auto_meeting:
        args.append("--auto-meeting")
    return subprocess.list2cmdline(args)


def saved_command():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            saved, _ = winreg.QueryValueEx(key, VALUE)
    except FileNotFoundError:
        return None
    return saved if isinstance(saved, str) and saved.strip() else None


def preferences():
    saved = saved_command()
    return saved is not None, bool(saved and saved.endswith(" --auto-meeting"))


def desktop_preferences(launcher):
    saved = saved_command()
    automatic = bool(saved and saved.endswith(" --auto-meeting"))
    return {
        "enabled": saved is not None,
        "automatic": automatic,
        "current": bool(saved and saved.casefold() == command(automatic, launcher).casefold()),
    }


def save(enabled, auto_meeting, launcher=None):
    if enabled:
        if launcher is not None and not Path(launcher).is_file():
            raise ValueError("找不到当前 ClearMic 程序。")
        entry = command(auto_meeting, launcher)
        if len(entry.encode("utf-16-le")) // 2 > 260:
            raise ValueError("程序路径过长，Windows 无法注册登录启动项。")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, entry)
        return
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, access=winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, VALUE)
    except FileNotFoundError:
        pass
