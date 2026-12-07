"""Start with Windows: a value in the current user's Run key (no administrator rights needed).

The registry itself is the setting, not settings.yaml: it belongs to this computer and this copy of
the program, so it is never exported, and the installer's "start with Windows" task writes the same
value, so the settings window always shows the real state.

The MSIX package (Microsoft Store) cannot use the Run key: it declares a startup task in its manifest
(installer/msix/AppxManifest.xml), switched by the WinRT StartupTask class, called here through ctypes.
"""
import ctypes
import functools
import sys
import time
import uuid
import winreg
from ctypes import POINTER, byref, c_int, c_void_p
from pathlib import Path

from . import winapi

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE = "Wodzik"
MINIMIZED = "--minimized"   # started with Windows: only the tray icon, not the keyboard over the desktop
TASK_ID = "WodzikStartup"   # desktop:StartupTask TaskId in installer/msix/AppxManifest.xml


@functools.cache
def packaged() -> bool:
    return winapi.package_family() is not None


# --- MSIX: Windows.ApplicationModel.StartupTask -------------------------------------------------------
# Interface ids checked against the Windows metadata (pywinrt's table of Windows.ApplicationModel).
_STATICS_IID = "ee5b60bd-a148-41a7-b26e-e8b88a1e62f8"    # IStartupTaskStatics
_ASYNC_INFO_IID = "00000036-0000-0000-c000-000000000046"  # IAsyncInfo
ENABLED_STATES = (2, 4)   # StartupTaskState Enabled, EnabledByPolicy (0 Disabled, 1 DisabledByUser, 3 ByPolicy)


class _GUID(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]


def _guid(text: str) -> _GUID:
    return _GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


def _method(obj: c_void_p, slot: int, *argtypes):
    """Slot `slot` of a COM object's vtable as a callable; a failed HRESULT raises OSError."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(table[slot])


def _release(obj: c_void_p) -> None:
    if obj:
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(table[2])(obj)


def _wait(operation: c_void_p, seconds: float = 5.0) -> None:
    """Wait for a WinRT async operation by polling IAsyncInfo.Status (0 started, 1 completed)."""
    info = c_void_p()
    _method(operation, 0, POINTER(_GUID), POINTER(c_void_p))(operation, byref(_guid(_ASYNC_INFO_IID)), byref(info))
    status = c_int(0)
    deadline = time.monotonic() + seconds
    try:
        while True:
            _method(info, 7, POINTER(c_int))(info, byref(status))
            if status.value != 0:
                break
            if time.monotonic() > deadline:
                raise OSError("startup task: no answer")
            time.sleep(0.005)
    finally:
        _release(info)
    if status.value != 1:
        raise OSError(f"startup task: async status {status.value}")


def _hstring(text: str) -> c_void_p:
    handle = c_void_p()
    ctypes.windll.combase.WindowsCreateString(ctypes.c_wchar_p(text), len(text), byref(handle))
    return handle


def _startup_task() -> c_void_p:
    """IStartupTask of TASK_ID; the caller releases it."""
    combase = ctypes.windll.combase
    combase.RoInitialize(0)   # S_FALSE or RPC_E_CHANGED_MODE when Qt has initialised COM already: fine
    name, task_id = _hstring("Windows.ApplicationModel.StartupTask"), _hstring(TASK_ID)
    factory, operation, task = c_void_p(), c_void_p(), c_void_p()
    try:
        combase.RoGetActivationFactory.restype = ctypes.HRESULT
        combase.RoGetActivationFactory(name, byref(_guid(_STATICS_IID)), byref(factory))
        _method(factory, 7, c_void_p, POINTER(c_void_p))(factory, task_id, byref(operation))   # GetAsync
        _wait(operation)
        _method(operation, 8, POINTER(c_void_p))(operation, byref(task))   # GetResults
        return task
    finally:
        _release(operation)
        _release(factory)
        combase.WindowsDeleteString(name)
        combase.WindowsDeleteString(task_id)


def _task_state() -> int:
    task = _startup_task()
    try:
        state = c_int()
        _method(task, 8, POINTER(c_int))(task, byref(state))   # get_State
        return state.value
    finally:
        _release(task)


def _task_set(on: bool) -> bool:
    task, operation = _startup_task(), c_void_p()
    try:
        if on:
            _method(task, 6, POINTER(c_void_p))(task, byref(operation))   # RequestEnableAsync
            _wait(operation)
            state = c_int()
            _method(operation, 8, POINTER(c_int))(operation, byref(state))
            return state.value in ENABLED_STATES   # DisabledByUser: only Windows' settings can turn it back on
        _method(task, 7)(task)   # Disable
        return True
    finally:
        _release(operation)
        _release(task)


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
    if packaged():
        return False
    if (_value() or "").strip().lower() != command(minimized=False).lower():
        return False
    return set_enabled(True)


def enabled() -> bool:
    if packaged():
        try:
            return _task_state() in ENABLED_STATES
        except OSError:
            return False
    return _value() is not None


def set_enabled(on: bool) -> bool:
    """Turn starting with Windows on or off; False when the registry or, in the package, Windows refused."""
    if packaged():
        try:
            return _task_set(on)
        except OSError:
            return False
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
