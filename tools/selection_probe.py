"""What Wodzik can see of a text selection and of the clipboard, program by program.

Run it, then select text in other programs and copy something. Every change is printed: the program,
the focused control, whether it has the UI Automation text pattern, the selected text and where it
lies on the screen, and the clipboard. It uses the same calls as the keyboard (focusguard.read_selection,
winapi.read_clipboard), so password fields and private clipboard content are never read.
Nothing is written anywhere. Ctrl+C in this console ends it.
Usage: python tools/selection_probe.py [seconds between looks, default 0.5]
"""
import ctypes
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wodzik.focusguard import (  # noqa: E402
    _CLSID_CUIAUTOMATION, _IID_IUIAUTOMATION, CLSCTX_INPROC_SERVER, COINIT_MULTITHREADED, PasswordWatcher,
    _release, read_selection)
from wodzik.winapi import foreground_window, process_name, read_clipboard  # noqa: E402


def look(automation: ctypes.c_void_p) -> dict:
    out = {"program": process_name(foreground_window())}
    element = ctypes.c_void_p()
    secret, editable, _ = PasswordWatcher._look(automation, element)
    _release(element)
    if secret:
        out["password"] = True   # never read
        return out
    found = read_selection(automation)
    out.update(editable=editable, text_pattern=found.readable)
    if found.readable:
        out["selection"] = repr(found.text[:60]) if found.text else "none"
        if found.rects:
            out["rects"] = found.rects[:3]
    return out


def clipboard() -> str:
    text, flags = read_clipboard(40)
    shown = (repr(text) if text else "*** kept out of history, not shown ***" if text == ""
             else "*** private or not text ***")
    return f"{shown} {flags or ''}".strip()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    interval = float(sys.argv[1]) if len(sys.argv) > 1 else 0.5
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    automation = ctypes.c_void_p()
    if ole32.CoCreateInstance(ctypes.byref(_CLSID_CUIAUTOMATION), None, CLSCTX_INPROC_SERVER,
                              ctypes.byref(_IID_IUIAUTOMATION), ctypes.byref(automation)) or not automation:
        print("UI Automation is not available")
        return
    print("Select text in other programs and copy something; Ctrl+C here ends.")
    user32 = ctypes.windll.user32
    last_look, last_seq = None, None
    while True:
        try:
            state = look(automation)
        except OSError as exc:
            state = {"error": str(exc)}
        if state != last_look:
            print(time.strftime("%H:%M:%S"), "  ".join(f"{k}={v}" for k, v in state.items()))
            last_look = state
        seq = user32.GetClipboardSequenceNumber()
        if seq != last_seq:
            last_seq = seq
            print(time.strftime("%H:%M:%S"), "clipboard:", clipboard())
        time.sleep(interval)


if __name__ == "__main__":
    main()
