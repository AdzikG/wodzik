"""Start with Windows: a value in the current user's Run key (no administrator rights needed).

The registry itself is the setting, not settings.yaml: it belongs to this computer and this copy of
the program, so it is never exported, and the installer's "start with Windows" task writes the same
value, so the settings window always shows the real state.
"""
import sys
import winreg
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "Wodzik"
MINIMIZED = "--minimized"   # started with Windows: only the tray icon, not the keyboard over the desktop


def command(minimized: bool = True) -> str:
    """How Windows should start this copy: the installed Wodzik.exe, or pythonw -m wodzik from source."""
    if getattr(sys, "frozen", False):
        program = f'"{sys.executable}"'
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        program = f'"{pythonw if pythonw.exists() else sys.executable}" -m wodzik'
    return f"{program} {MINIMIZED}" if minimized else program


def _value() -> str | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return str(winreg.QueryValueEx(key, VALUE)[0])
    except OSError:
        return None


def update_old_entry() -> bool:
    """An entry of an earlier version, which started this copy without MINIMIZED, gets it; True if rewritten.
    An entry for another copy of the program is left alone."""
    if (_value() or "").strip().lower() != command(minimized=False).lower():
        return False
    return set_enabled(True)


def enabled() -> bool:
    return _value() is not None


def set_enabled(on: bool) -> bool:
    """Turn starting with Windows on or off; False when the registry refused."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, VALUE, 0, winreg.REG_SZ, command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False
