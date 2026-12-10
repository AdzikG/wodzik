"""Can a window be scrolled while the mouse is elsewhere (on the keyboard)? Program by program, for Ster.

Run it in a console. Click into the program to test (the page, the sheet, the file list), then move the
mouse back onto this console, as it would rest on the keyboard. Each way of scrolling is tried on the
window you clicked: down, a screenshot of the window compared with one from before, then back up.
Ways: a wheel message posted to the child window under the click point, the same to the top-level
window, a horizontal wheel, many small wheel steps (smooth scrolling), UI Automation's scroll pattern.
"moved" is the share of the window's pixels that changed; "noise" is what changes on its own in the
same time (a blinking caret, an animation). Nothing is typed, clicked or stored. Ctrl+C here ends.
Usage: python tools/scroll_probe.py          (--self: the trials on a test window of its own, no clicks)
"""
import ctypes
import sys
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wodzik.focusguard import (  # noqa: E402  (wodzik before numpy, or OpenBLAS starts its threads)
    _CLSID_CUIAUTOMATION, _IID_IUIAUTOMATION, CLSCTX_INPROC_SERVER, COINIT_MULTITHREADED, GET_CURRENT_PATTERN_AS,
    _GUID, _call, _release)
from wodzik.winapi import foreground_window, process_name  # noqa: E402
import numpy as np  # noqa: E402

user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.restype = wintypes.HWND
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

WM_MOUSEWHEEL, WM_MOUSEHWHEEL, WHEEL_DELTA, GA_ROOT, VK_LBUTTON = 0x020A, 0x020E, 120, 2, 0x01
SETTLE_S = 0.5           # the time over which the noise is measured
STILL_STEP_S, STILL_LIMIT_S = 0.15, 3.0   # a view is still when two grabs this far apart match (smooth scrolling)
SKIPPED_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}   # the taskbar is not a program to scroll
NOTCHES = 3              # wheel notches per try

# UI Automation: IUIAutomation::ElementFromPoint, get_ControlViewWalker; IUIAutomationTreeWalker::GetParentElement;
# IUIAutomationScrollPattern::Scroll and its scroll percents
ELEMENT_FROM_POINT, CONTROL_VIEW_WALKER, GET_PARENT = 7, 14, 3
SCROLL, H_PERCENT, V_PERCENT = 3, 5, 6
UIA_SCROLL_PATTERN_ID = 10004
_IID_SCROLL_PATTERN = _GUID.parse("88f4d42a-e881-459d-a77c-73bbbb7e02dc")
LARGE_DECREMENT, SMALL_DECREMENT, NO_AMOUNT, LARGE_INCREMENT, SMALL_INCREMENT = 0, 1, 2, 3, 4


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


def grab(rect: tuple[int, int, int, int]) -> np.ndarray:
    """The screen pixels of (left, top, right, bottom), as rows of 32-bit values."""
    left, top, right, bottom = rect
    w, h = right - left, bottom - top
    screen = user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateCompatibleBitmap(screen, w, h)
    old = gdi32.SelectObject(memory, bitmap)
    gdi32.BitBlt(memory, 0, 0, w, h, screen, left, top, 0x00CC0020)   # SRCCOPY
    info = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = np.empty((h, w), dtype=np.uint32)
    gdi32.GetDIBits(memory, bitmap, 0, h, pixels.ctypes.data_as(ctypes.c_void_p), ctypes.byref(info), 0)
    gdi32.SelectObject(memory, old)
    gdi32.DeleteObject(bitmap)
    gdi32.DeleteDC(memory)
    user32.ReleaseDC(None, screen)
    return pixels


def changed(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(a != b)) * 100


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    r = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    sw, sh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)   # virtual screen size
    sx, sy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    return max(r.left, sx), max(r.top, sy), min(r.right, sx + sw), min(r.bottom, sy + sh)


def cursor() -> tuple[int, int]:
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def post_wheel(hwnd: int, point: tuple[int, int], delta: int, horizontal: bool = False) -> None:
    wparam = (delta & 0xFFFF) << 16
    lparam = ((point[1] & 0xFFFF) << 16) | (point[0] & 0xFFFF)
    user32.PostMessageW(hwnd, WM_MOUSEHWHEEL if horizontal else WM_MOUSEWHEEL, wparam, lparam)


def scroll_pattern(automation: ctypes.c_void_p, point: tuple[int, int]) -> ctypes.c_void_p | None:
    """The scroll pattern of the element at the point or of the nearest ancestor that has one."""
    element = ctypes.c_void_p()
    if _call(automation, ELEMENT_FROM_POINT, wintypes.POINT(*point), ctypes.byref(element),
             argtypes=(wintypes.POINT, ctypes.c_void_p)) or not element:
        return None
    walker = ctypes.c_void_p()
    _call(automation, CONTROL_VIEW_WALKER, ctypes.byref(walker), argtypes=(ctypes.c_void_p,))
    try:
        for _ in range(30):
            pattern = ctypes.c_void_p()
            _call(element, GET_CURRENT_PATTERN_AS, UIA_SCROLL_PATTERN_ID, ctypes.byref(_IID_SCROLL_PATTERN),
                  ctypes.byref(pattern), argtypes=(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p))
            if pattern:
                return pattern
            parent = ctypes.c_void_p()
            if not walker or _call(walker, GET_PARENT, element, ctypes.byref(parent),
                                   argtypes=(ctypes.c_void_p, ctypes.c_void_p)) or not parent:
                return None
            _release(element)
            element = parent
    finally:
        _release(element)
        _release(walker)
    return None


def percent(pattern: ctypes.c_void_p, slot: int) -> float | None:
    value = ctypes.c_double()
    return None if _call(pattern, slot, ctypes.byref(value), argtypes=(ctypes.c_void_p,)) else round(value.value, 1)


def uia_scroll(pattern: ctypes.c_void_p, vertical: int, horizontal: int = NO_AMOUNT) -> bool:
    return _call(pattern, SCROLL, horizontal, vertical, argtypes=(ctypes.c_int, ctypes.c_int)) == 0


def still(rect, limit_s: float = STILL_LIMIT_S) -> np.ndarray:
    """The window's pixels once they stop changing (a smooth scroll has ended), or after limit_s."""
    last = grab(rect)
    deadline = time.monotonic() + limit_s
    while time.monotonic() < deadline:
        time.sleep(STILL_STEP_S)
        now = grab(rect)
        if changed(last, now) < 0.2:
            return now
        last = now
    return last


def trial(rect, name: str, forward, back) -> None:
    """One way of scrolling: from a still view, forward and measured, then back. Noise: what changed
    on its own over the same time just before."""
    before = still(rect)
    time.sleep(SETTLE_S)
    noise = changed(before, grab(rect))
    before = still(rect)
    forward()
    time.sleep(STILL_STEP_S)
    moved = changed(before, still(rect))
    back()
    time.sleep(STILL_STEP_S)
    restored = changed(before, still(rect))
    verdict = "WORKS" if moved > max(3 * noise, 1.0) else "unsure" if noise > 5 else "no"
    print(f"  {name:<22} {verdict:<6} moved {moved:5.1f}%  noise {noise:4.1f}%  after going back {restored:5.1f}%")


def probe(automation, point: tuple[int, int], target: int) -> None:
    child = user32.WindowFromPoint(wintypes.POINT(*point))
    rect = window_rect(target)
    cls = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(child, cls, 128)
    print(f"{time.strftime('%H:%M:%S')} {process_name(target)}  child window {cls.value!r}  point {point}")
    trial(rect, "wheel to child", lambda: [post_wheel(child, point, -WHEEL_DELTA) for _ in range(NOTCHES)],
          lambda: [post_wheel(child, point, WHEEL_DELTA) for _ in range(NOTCHES)])
    trial(rect, "wheel to top window", lambda: [post_wheel(target, point, -WHEEL_DELTA) for _ in range(NOTCHES)],
          lambda: [post_wheel(target, point, WHEEL_DELTA) for _ in range(NOTCHES)])
    trial(rect, "small steps to child", lambda: [post_wheel(child, point, -20) for _ in range(6 * NOTCHES)],
          lambda: [post_wheel(child, point, 20) for _ in range(6 * NOTCHES)])
    trial(rect, "horizontal to child", lambda: [post_wheel(child, point, WHEEL_DELTA, True) for _ in range(NOTCHES)],
          lambda: [post_wheel(child, point, -WHEEL_DELTA, True) for _ in range(NOTCHES)])
    pattern = scroll_pattern(automation, point) if automation else None
    if not pattern:
        print("  UI Automation          none   no scroll pattern at the point or above it")
        return
    try:
        print(f"  UI Automation          pattern found, scrolled at {percent(pattern, V_PERCENT)}% down, "
              f"{percent(pattern, H_PERCENT)}% across (-1: cannot)")
        trial(rect, "UIA scroll", lambda: [uia_scroll(pattern, SMALL_INCREMENT) for _ in range(NOTCHES)],
              lambda: [uia_scroll(pattern, SMALL_DECREMENT) for _ in range(NOTCHES)])
    finally:
        _release(pattern)


def wait_for_click(console: int) -> tuple[tuple[int, int], int]:
    """The point of a left click into another window than this console, and that window."""
    while True:
        while not user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000:
            time.sleep(0.02)
        point = cursor()
        while user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000:
            time.sleep(0.02)
        time.sleep(0.2)
        # where the click landed, not the foreground: Wodzik never takes the focus, the taskbar does
        hit = user32.GetAncestor(user32.WindowFromPoint(wintypes.POINT(*point)), GA_ROOT)
        cls = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(hit, cls, 128)
        if cls.value in SKIPPED_CLASSES or cls.value.startswith("Qt"):
            print(f"  skipped: the click was on {'the taskbar' if cls.value in SKIPPED_CLASSES else 'a Qt window (Wodzik?)'}")
            continue
        target = foreground_window()
        if target and target != console:
            return point, target


def wait_until_away(rect: tuple[int, int, int, int]) -> bool:
    """True once the mouse has left the clicked window (within 10 s)."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        x, y = cursor()
        if not (rect[0] <= x < rect[2] and rect[1] <= y < rect[3]):
            time.sleep(0.5)
            return True
        time.sleep(0.05)
    return False


SELF_TITLE = "scroll_probe self test"
SELF_WINDOW = f"""
from PySide6.QtWidgets import QApplication, QPlainTextEdit
app = QApplication([])
editor = QPlainTextEdit("\\n".join(f"line {{i}} " + "x" * (i % 40) for i in range(600)))
editor.setWindowTitle({SELF_TITLE!r})
editor.resize(700, 500)
editor.move(80, 80)
editor.show()
app.exec()
"""


def self_test(automation) -> None:
    """The trials on a scrollable window of our own (a Qt text editor), the mouse never over it."""
    import subprocess
    child = subprocess.Popen([sys.executable, "-c", SELF_WINDOW])
    try:
        hwnd = 0
        for _ in range(100):
            time.sleep(0.1)
            hwnd = user32.FindWindowW(None, SELF_TITLE)
            if hwnd:
                break
        if not hwnd:
            print("the test window did not come up")
            return
        time.sleep(1.0)
        rect = window_rect(hwnd)
        x, y = cursor()
        if rect[0] <= x < rect[2] and rect[1] <= y < rect[3]:
            print("move the mouse off the test window (top left of the screen) and run again")
            return
        probe(automation, ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2), hwnd)
    finally:
        child.kill()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))   # physical pixels, as the screen grabs
    ole32 = ctypes.WinDLL("ole32")
    ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
    automation = ctypes.c_void_p()
    if ole32.CoCreateInstance(ctypes.byref(_CLSID_CUIAUTOMATION), None, CLSCTX_INPROC_SERVER,
                              ctypes.byref(_IID_IUIAUTOMATION), ctypes.byref(automation)) or not automation:
        automation = None
        print("UI Automation is not available: its trial is skipped")
    if "--self" in sys.argv:
        self_test(automation)
        return
    console = foreground_window()
    print("Click into the program to test (page, sheet, file list), then move the mouse back here. Ctrl+C ends.")
    while True:
        point, target = wait_for_click(console)
        if not wait_until_away(window_rect(target)):
            print("  the mouse stayed over that window: move it away after the click; try again")
            continue
        try:
            probe(automation, point, target)
        except OSError as exc:
            print("  error:", exc)
        print("Next program: click into it, then move the mouse back here.")


if __name__ == "__main__":
    main()
