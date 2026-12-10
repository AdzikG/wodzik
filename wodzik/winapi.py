"""Thin ctypes wrappers over the Win32 calls Wodzik needs."""
import ctypes
import threading
import time
from ctypes import wintypes

EMOJI_GAP_S = 0.03

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)

ULONG_PTR = ctypes.c_size_t

# --- keyboard input ---------------------------------------------------------

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

VK = {
    "back": 0x08, "tab": 0x09, "enter": 0x0D, "shift": 0x10, "ctrl": 0x11, "alt": 0x12,
    "esc": 0x1B, "space": 0x20, "pgup": 0x21, "pgdn": 0x22, "end": 0x23, "home": 0x24,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "ins": 0x2D, "del": 0x2E,
    "win": 0x5B,
}
VK.update({f"f{n}": 0x6F + n for n in range(1, 13)})
MEDIA_KEYS = {"volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF, "media_next": 0xB0,
              "media_prev": 0xB1, "media_stop": 0xB2, "media_play": 0xB3}
VK.update(MEDIA_KEYS)
MODIFIERS = ("ctrl", "shift", "alt", "win")
_EXTENDED = {VK[k] for k in ("pgup", "pgdn", "end", "home", "left", "up", "right", "down", "ins", "del", "win")
             } | set(MEDIA_KEYS.values())


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
user32.SendInput.restype = wintypes.UINT
user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
user32.VkKeyScanW.restype = ctypes.c_short


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return inp


def _vk_event(vk: int, up: bool) -> INPUT:
    flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0)
    return _key(vk, user32.MapVirtualKeyW(vk, 0), flags)


def _send(inputs: list[INPUT]) -> None:
    if inputs:
        arr = (INPUT * len(inputs))(*inputs)
        user32.SendInput(len(arr), arr, ctypes.sizeof(INPUT))


def vk_of(key: str) -> int:
    """Virtual-key code for a key name ('ctrl', 'home', 'f5') or a single character."""
    key = key.lower()
    if key in VK:
        return VK[key]
    if len(key) == 1:
        code = user32.VkKeyScanW(key)
        if code != -1:
            return code & 0xFF
    raise ValueError(f"unknown key: {key!r}")


def send_text(text: str) -> None:
    """Type text as Unicode, independent of the active keyboard layout."""
    inputs = []
    for ch in text:
        if ch in "\n\t":
            vk = VK["enter"] if ch == "\n" else VK["tab"]
            inputs += [_vk_event(vk, False), _vk_event(vk, True)]
            continue
        data = ch.encode("utf-16-le")
        pair = len(data) > 2  # characters outside the BMP (emoji) are two units
        if pair:
            # Applications handle surrogate pairs on a different path than ordinary keys
            # and can reorder them with their neighbours, so each pair goes alone,
            # after the text before it has had time to be processed.
            _send(inputs)
            inputs = []
            time.sleep(EMOJI_GAP_S)
        for i in range(0, len(data), 2):
            unit = int.from_bytes(data[i:i + 2], "little")
            inputs += [_key(0, unit, KEYEVENTF_UNICODE), _key(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
        if pair:
            _send(inputs)
            inputs = []
            time.sleep(EMOJI_GAP_S)
    _send(inputs)


def send_combo(keys: list[str], repeat: int = 1) -> None:
    """Press keys in order and release them in reverse: ['ctrl', 'shift', 's']."""
    vks = [vk_of(k) for k in keys]
    once = [_vk_event(vk, False) for vk in vks] + [_vk_event(vk, True) for vk in reversed(vks)]
    _send(once * repeat)


def send_key(key: str, down: bool) -> None:
    """Press or release one key and leave it that way (a held modifier)."""
    _send([_vk_event(vk_of(key), not down)])


VK_UNASSIGNED = 0xE8   # a key press between Win down and up keeps the Start menu shut


def release_stuck_modifiers() -> list[str]:
    """Let go of Ctrl and Win if Windows takes them for pressed: what a held modifier of ours leaves
    behind when the process is killed or crashes. Returns the names released."""
    inputs, released = [], []
    if user32.GetAsyncKeyState(VK["ctrl"]) & 0x8000:
        inputs.append(_vk_event(VK["ctrl"], True))
        released.append("ctrl")
    if user32.GetAsyncKeyState(VK["win"]) & 0x8000:
        inputs += [_vk_event(VK_UNASSIGNED, False), _vk_event(VK_UNASSIGNED, True), _vk_event(VK["win"], True)]
        released.append("win")
    _send(inputs)
    return released


# --- window styles and effects ---------------------------------------------

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_SYSTEMBACKDROP_TYPE = 38
DWMWCP_ROUND = 2
DWMWCP_DONOTROUND = 1
WCA_ACCENT_POLICY = 19
ACCENT_DISABLED = 0
ACCENT_ENABLE_ACRYLICBLURBEHIND = 4

user32.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t)
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
dwmapi.DwmSetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [("AccentState", ctypes.c_int), ("AccentFlags", ctypes.c_int),
                ("GradientColor", ctypes.c_uint), ("AnimationId", ctypes.c_int)]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [("Attribute", ctypes.c_int), ("Data", ctypes.POINTER(ACCENT_POLICY)),
                ("SizeOfData", ctypes.c_size_t)]


user32.SetWindowCompositionAttribute.argtypes = (wintypes.HWND, ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA))
user32.SetWindowCompositionAttribute.restype = wintypes.BOOL


def _dwm_int(hwnd: int, attribute: int, value: int) -> None:
    data = ctypes.c_int(value)
    dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(data), ctypes.sizeof(data))


def make_non_activating(hwnd: int) -> None:
    """Clicks on the window must never take focus away from the application being typed into."""
    style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOPMOST | WS_EX_TOOLWINDOW)


def is_non_activating(hwnd: int) -> bool:
    return bool(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_NOACTIVATE)


def set_round_corners(hwnd: int, dark: bool, system: bool = True) -> None:
    """Windows 11 rounds the window's corners (8 px), or, with system=False, leaves them square for a
    window that paints its own rounded shape on a transparent background."""
    _dwm_int(hwnd, DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND if system else DWMWCP_DONOTROUND)
    _dwm_int(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark))


DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36


def set_title_bar(hwnd: int, dark: bool, background: tuple[int, int, int], text: tuple[int, int, int]) -> None:
    """Colour the system title bar of a normal window to match the theme (Windows 11; ignored before)."""
    _dwm_int(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, int(dark))
    for attribute, (r, g, b) in ((DWMWA_CAPTION_COLOR, background), (DWMWA_TEXT_COLOR, text)):
        _dwm_int(hwnd, attribute, (b << 16) | (g << 8) | r)


def set_acrylic(hwnd: int, rgb: tuple[int, int, int] | None, alpha: float = 0.6) -> bool:
    """Blur what is behind the window and tint it; rgb=None switches the effect off.

    Uses the accent policy rather than DWMWA_SYSTEMBACKDROP_TYPE because system
    backdrops fall back to a solid colour in windows that are never active.
    """
    policy = ACCENT_POLICY()
    if rgb is not None:
        r, g, b = rgb
        a = max(1, min(255, round(alpha * 255)))  # alpha 0 disables the blur entirely
        policy.AccentState = ACCENT_ENABLE_ACRYLICBLURBEHIND
        policy.GradientColor = (a << 24) | (b << 16) | (g << 8) | r
    else:
        policy.AccentState = ACCENT_DISABLED
    data = WINDOWCOMPOSITIONATTRIBDATA(WCA_ACCENT_POLICY, ctypes.pointer(policy), ctypes.sizeof(policy))
    return bool(user32.SetWindowCompositionAttribute(hwnd, ctypes.byref(data)))


# --- global hotkey, mouse state --------------------------------------------

WM_HOTKEY = 0x0312
_HOTKEY_MODS = {"alt": 0x1, "ctrl": 0x2, "shift": 0x4, "win": 0x8}
MOD_NOREPEAT = 0x4000

user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetForegroundWindow.restype = wintypes.HWND


def register_hotkey(hwnd: int, hotkey_id: int, combo: str) -> bool:
    """Register e.g. 'ctrl+alt+k'; False when the combination is invalid or taken."""
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        return False
    mods = MOD_NOREPEAT
    for part in parts[:-1]:
        if part not in _HOTKEY_MODS:
            return False
        mods |= _HOTKEY_MODS[part]
    try:
        vk = vk_of(parts[-1])
    except ValueError:
        return False
    return bool(user32.RegisterHotKey(hwnd, hotkey_id, mods, vk))


def unregister_hotkey(hwnd: int, hotkey_id: int) -> None:
    user32.UnregisterHotKey(hwnd, hotkey_id)


class ClickWatcher:
    """Detects new mouse-button presses by polling, without a system-wide hook.

    Only the transition counts: a button that stays down (a drag, ClickLock)
    is one press, not a press on every poll.
    """

    _BUTTONS = (0x01, 0x02, 0x04)
    # The left button released this far from where it went down (in pixels at 100% scaling): a drag,
    # which selects text. Less, and a hand that shifts a little while clicking counts as a drag.
    DRAG_DIPS = 8

    def __init__(self, state=None, cursor=None, clock=None, double_ms: int | None = None,
                 drag_px: int | None = None) -> None:
        """state, cursor, clock: GetAsyncKeyState, the cursor position and a clock in seconds (tests pass their own)."""
        self.DRAG_PX = drag_px or max(self.DRAG_DIPS, round(self.DRAG_DIPS * system_dpi() / 96))
        self._state = state or user32.GetAsyncKeyState
        self._cursor = cursor or cursor_pos
        self._clock = clock or time.monotonic
        self._double_s = (double_ms if double_ms is not None else user32.GetDoubleClickTime()) / 1000
        self._down = [False] * len(self._BUTTONS)
        self._press_at = (0, 0)              # where the left button last went down
        self._last_press = (-1e9, (0, 0))    # (time, position) of the press before, for double clicks
        self._double = False                 # the current press is the second of a double click
        self.selected = False                # set by clicked(): released after a drag or a double click
        self.gesture: tuple = ()             # with `selected`: (double click, where pressed, where released)

    def clicked(self) -> bool:
        """True if a button went down since the previous call. Sets `selected` when the left button
        has just been released after a drag or a double click: gestures that select text."""
        new_press = False
        self.selected = False
        for i, vk in enumerate(self._BUTTONS):
            state = self._state(vk)
            down = bool(state & 0x8000)
            pressed = (down and not self._down[i]) or bool(state & 0x0001)
            if pressed:
                new_press = True
            if i == 0:
                if pressed:
                    self._left_press()
                if self._down[0] and not down:            # released: how far did it move?
                    x, y = self._cursor()
                    moved = max(abs(x - self._press_at[0]), abs(y - self._press_at[1])) >= self.DRAG_PX
                    self.selected = moved or self._double
                    self.gesture = (self._double and not moved, self._press_at, (x, y))
                elif pressed and not down:                # pressed and released between two looks
                    self.selected = self._double
                    self.gesture = (True, self._press_at, self._press_at)
            self._down[i] = down
        return new_press

    @property
    def press_at(self) -> tuple[int, int]:
        """Where the left button last went down, in screen pixels."""
        return self._press_at

    @property
    def busy(self) -> bool:
        """The left button is down, or a second click of a double click may still come: worth looking
        more often, or a quick double click falls between two looks and is taken for one click."""
        return self._down[0] or self._clock() - self._last_press[0] <= self._double_s

    def _left_press(self) -> None:
        now, at = self._clock(), self._cursor()
        then, before = self._last_press
        self._double = (now - then <= self._double_s
                        and max(abs(at[0] - before[0]), abs(at[1] - before[1])) < self.DRAG_PX)
        self._press_at = at
        self._last_press = (now, at)


def system_dpi() -> int:
    try:
        return user32.GetDpiForSystem() or 96
    except AttributeError:   # before Windows 10
        return 96


def cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


# --- clipboard ----------------------------------------------------------------

CF_UNICODETEXT = 13
# Formats that keep clipboard content private. The first one asks every clipboard watcher to leave
# the content alone. The two "Can..." ones hold a DWORD; 0 keeps it out of the Windows clipboard
# history, and Chromium programs (Chrome, VS Code, Bitwarden) set 0 on every copy, so 0 does not
# tell a password from any other text.
CLIPBOARD_FLAGS = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
                   "CanUploadToCloudClipboard")
PRIVATE, UNLISTED = "private", "unlisted"


def clipboard_privacy(flags: dict) -> str:
    """PRIVATE: never read. UNLISTED: kept out of the clipboard history, may be a password: read only
    for a paste the user asked for, never shown. '': ordinary text."""
    if CLIPBOARD_FLAGS[0] in flags:
        return PRIVATE
    if flags.get(CLIPBOARD_FLAGS[1]) == 0 or flags.get(CLIPBOARD_FLAGS[2]) == 0:
        return UNLISTED
    return ""
kernel32_clip = ctypes.WinDLL("kernel32")
kernel32_clip.GlobalLock.restype = ctypes.c_void_p
kernel32_clip.GlobalLock.argtypes = kernel32_clip.GlobalUnlock.argtypes = [ctypes.c_void_p]
kernel32_clip.GlobalSize.restype = ctypes.c_size_t
kernel32_clip.GlobalSize.argtypes = [ctypes.c_void_p]
user32.GetClipboardData.restype = ctypes.c_void_p


def _text_tail(max_chars: int):
    """A reader of the last max_chars characters of a clipboard text, without copying the rest."""
    def read(pointer: int, size: int) -> str:
        length = ctypes.windll.kernel32.lstrlenW(ctypes.c_void_p(pointer))   # up to the terminating zero
        length = max(0, min(length, size // 2))
        start = max(0, length - max_chars)
        return ctypes.wstring_at(pointer + 2 * start, length - start)
    return read


def _clipboard_data(fmt: int, read):
    handle = user32.GetClipboardData(fmt)
    pointer = kernel32_clip.GlobalLock(handle) if handle else None
    if not pointer:
        return None
    try:
        return read(pointer, kernel32_clip.GlobalSize(handle))
    finally:
        kernel32_clip.GlobalUnlock(handle)


# One reader at a time in this process. OpenClipboard(NULL) does not keep a second thread of the same
# process out, so two readers overlapped: one closed the clipboard while the other still held the
# data locked, the copying program freed it, and GlobalUnlock corrupted the heap (crash 0xc0000374).
_clipboard_lock = threading.Lock()


def _open_clipboard(tries: int) -> bool:
    """Opens the clipboard holding _clipboard_lock; _close_clipboard lets go of both."""
    _clipboard_lock.acquire()
    for attempt in range(tries):
        if user32.OpenClipboard(None):
            return True
        time.sleep(0.05)
    _clipboard_lock.release()
    return False


def _close_clipboard() -> None:
    try:
        user32.CloseClipboard()
    finally:
        _clipboard_lock.release()


CF_DIB = 8


def clipboard_image(tries: int = 5) -> bool:
    """An image is on the clipboard (CF_DIB, or PNG alone) and it is not private. Nothing is read
    from it. Call it off the UI thread."""
    if not _open_clipboard(tries):
        return False
    try:
        if user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW(CLIPBOARD_FLAGS[0])):
            return False
        return bool(user32.IsClipboardFormatAvailable(CF_DIB)
                    or user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW("PNG")))
    finally:
        _close_clipboard()


def read_clipboard(max_chars: int = 200, tries: int = 5, unlisted: bool = False,
                   tail: bool = False) -> tuple[str | None, dict]:
    """(the start of the clipboard text, or its end with `tail`, the privacy flags on it). The text is None when there is
    none or when it is private; UNLISTED text (see clipboard_privacy) is read only with `unlisted`,
    else it comes back as "": there is text, withheld.
    Another program may hold the clipboard for a moment, hence the tries. The owner of the data may
    render it only now and could hang: call this off the UI thread."""
    if not _open_clipboard(tries):
        return None, {}
    try:
        flags = {}
        for name in CLIPBOARD_FLAGS:
            fmt = user32.RegisterClipboardFormatW(name)
            if user32.IsClipboardFormatAvailable(fmt):
                flags[name] = _clipboard_data(fmt, lambda p, size: ctypes.c_uint32.from_address(p).value
                                              if size >= 4 else None)
        privacy = clipboard_privacy(flags)
        if privacy == PRIVATE or not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
            return None, flags
        if privacy == UNLISTED and not unlisted:
            return "", flags
        return _clipboard_data(CF_UNICODETEXT, _text_tail(max_chars) if tail else lambda p, size: ctypes.wstring_at(
            p, min(max_chars, size // 2)).split("\0", 1)[0]), flags
    finally:
        _close_clipboard()


def foreground_window() -> int:
    return user32.GetForegroundWindow() or 0


PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                ctypes.POINTER(wintypes.DWORD))
kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))


def process_name(hwnd: int) -> str:
    """Lowercase file name of the program that owns a window ('notepad.exe'), '' if it cannot be read."""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value) if pid.value else None
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        path = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            return ""
        return path.value.rsplit("\\", 1)[-1].lower()
    finally:
        kernel32.CloseHandle(handle)


TOKEN_QUERY = 0x0008
TOKEN_INTEGRITY_LEVEL = 25
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD))
advapi32.GetSidSubAuthorityCount.argtypes = (ctypes.c_void_p,)
advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
advapi32.GetSidSubAuthority.argtypes = (ctypes.c_void_p, wintypes.DWORD)
advapi32.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
kernel32.GetCurrentProcess.restype = wintypes.HANDLE


def _integrity_level(process) -> int:
    """Mandatory integrity level of a process (0x2000 medium, 0x3000 high: run as administrator), 0 if unknown."""
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process, TOKEN_QUERY, ctypes.byref(token)):
        return 0
    try:
        label = ctypes.create_string_buffer(64)   # TOKEN_MANDATORY_LABEL: a SID pointer and the SID itself
        size = wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, TOKEN_INTEGRITY_LEVEL, label, 64, ctypes.byref(size)):
            return 0
        sid = ctypes.cast(label, ctypes.POINTER(ctypes.c_void_p))[0]
        return advapi32.GetSidSubAuthority(sid, advapi32.GetSidSubAuthorityCount(sid)[0] - 1)[0]
    finally:
        kernel32.CloseHandle(token)


_own_level = 0


def above_our_level(hwnd: int) -> bool:
    """The window belongs to a program with more rights than Wodzik (run as administrator): Windows
    drops the keys sent to it without telling (UIPI). False when it cannot be told."""
    global _own_level
    if not _own_level:
        _own_level = _integrity_level(kernel32.GetCurrentProcess())
    pid = wintypes.DWORD()
    if not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or not pid.value:
        return False
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if not handle:
        return False
    try:
        return bool(_own_level) and _integrity_level(handle) > _own_level
    finally:
        kernel32.CloseHandle(handle)


# Terminals: a password prompt there (ssh, git, sudo) is not marked as a password field.
TERMINAL_CLASSES = {"consolewindowclass", "cascadia_hosting_window_class", "mintty", "putty", "virtualconsoleclass"}
TERMINAL_APPS = {"windowsterminal.exe", "openconsole.exe", "conhost.exe", "mintty.exe", "putty.exe", "kitty.exe",
                 "alacritty.exe", "wezterm-gui.exe", "tabby.exe", "hyper.exe", "conemu.exe", "conemu64.exe"}


def window_class(hwnd: int) -> str:
    """Lowercase window class name, '' if there is no window."""
    if not hwnd:
        return ""
    name = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(wintypes.HWND(hwnd), name, 128)
    return name.value.lower()


# --- text as window messages --------------------------------------------------
# Notepad of Windows 11 reads a typed character only when it gets round to the key event, so a burst
# of Unicode key events (VK_PACKET) comes out as the last character over and over ("ala ppppies").
# Characters posted to its edit control as WM_CHAR each carry their own and arrive intact; Backspace,
# arrows and Enter go the same way, as messages are handled before key events and the order must hold.
# Accelerators come from key events, never from posted messages, so no shortcut can fire this way.
# Measured 2026-11-23: no gap between Unicode key events is safe (6 ms failed), and key events with
# AltGr for Polish letters let Ctrl reach the following letters (Ctrl+S, Ctrl+P opened).
POSTED_TEXT = {("notepad.exe", "richeditd2dpt")}   # (program, class of the focused control)
POSTED_KEYS = frozenset(("back", "enter", "tab", "left", "right", "up", "down", "home", "end", "del", "pgup", "pgdn"))
WM_KEYDOWN, WM_KEYUP, WM_CHAR = 0x0100, 0x0101, 0x0102
user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD), ("hwndActive", wintypes.HWND),
                ("hwndFocus", wintypes.HWND), ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND), ("rcCaret", wintypes.RECT)]


user32.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(GUITHREADINFO))


def posted_text_target() -> int:
    """The focused control of the foreground window when it takes text as messages (POSTED_TEXT), else
    0; never while Wodzik holds Ctrl, Alt or Win down, where a key must reach the program with them."""
    foreground = foreground_window()
    if not foreground:
        return 0
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if not user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(foreground, None), ctypes.byref(info)):
        return 0
    control = info.hwndFocus or 0
    kind = window_class(control)
    if not any(kind == cls for _, cls in POSTED_TEXT):   # the cheap test first: one call, no process
        return 0
    if (process_name(foreground), kind) not in POSTED_TEXT:
        return 0
    if any(user32.GetAsyncKeyState(VK[m]) & 0x8000 for m in ("ctrl", "alt", "win")):
        return 0
    return control


def has_caret(window: int) -> bool:
    """The thread of `window` shows a text caret (a Win32 caret, which editors and browsers keep in a field
    with the focus, also for screen readers)."""
    if not window:
        return False
    info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
    if not user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(window, None), ctypes.byref(info)):
        return False
    return bool(info.hwndCaret)


def _post_key(control: int, key: str, repeat: int = 1) -> None:
    vk = VK[key]
    data = 1 | (user32.MapVirtualKeyW(vk, 0) << 16) | ((1 << 24) if vk in _EXTENDED else 0)
    for _ in range(repeat):
        user32.PostMessageW(control, WM_KEYDOWN, vk, data)
        user32.PostMessageW(control, WM_KEYUP, vk, data | (3 << 30))


def post_text(control: int, text: str) -> None:
    """Type `text` into `control` as WM_CHAR messages (a line break and a tab as their keys)."""
    for ch in text:
        if ch in "\n\t":
            _post_key(control, "enter" if ch == "\n" else "tab")
            continue
        data = ch.encode("utf-16-le")
        for i in range(0, len(data), 2):
            user32.PostMessageW(control, WM_CHAR, int.from_bytes(data[i:i + 2], "little"), 1)


def post_keys(control: int, key: str, repeat: int = 1) -> None:
    """Press a key without modifiers (one of POSTED_KEYS) in `control`, as messages."""
    _post_key(control, key, repeat)


# --- Ster: scrolling a window the mouse is not over ------------------------------
# A wheel message posted to the window under a point scrolls it there, wherever the mouse is: Firefox,
# Explorer's file list and Foxit took it (tools/scroll_probe.py, 2026-12-10), steps of 30 as smoothly as 120.
WM_MOUSEWHEEL, WM_MOUSEHWHEEL = 0x020A, 0x020E
user32.WindowFromPoint.argtypes = (wintypes.POINT,)
user32.WindowFromPoint.restype = wintypes.HWND


def post_wheel(point: tuple[int, int], delta: int, horizontal: bool = False) -> bool:
    """Turn the wheel by `delta` (120 a notch; up or right when positive) over the screen `point`, in the
    window there; False when there is none."""
    x, y = point
    hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
    if not hwnd:
        return False
    wparam = (delta & 0xFFFF) << 16
    lparam = ((y & 0xFFFF) << 16) | (x & 0xFFFF)
    return bool(user32.PostMessageW(hwnd, WM_MOUSEHWHEEL if horizontal else WM_MOUSEWHEEL, wparam, lparam))


user32.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
user32.GetAncestor.restype = wintypes.HWND
GA_ROOT = 2


def scroll_point(pressed: tuple[int, int] | None, window: int) -> tuple[int, int] | None:
    """Where to turn the wheel for `window`: the point last clicked, while it still lies in that window
    (the part of the page clicked), else the window's middle; None without a window."""
    if not window:
        return None
    if pressed is not None:
        hit = user32.WindowFromPoint(wintypes.POINT(*pressed))
        if hit and user32.GetAncestor(hit, GA_ROOT) == window:
            return pressed
    rect = wintypes.RECT()
    if not user32.GetWindowRect(window, ctypes.byref(rect)) or rect.right <= rect.left:
        return None
    return (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2


def is_terminal(hwnd: int) -> bool:
    """The window is a terminal (Windows Terminal, the console, Git Bash, PuTTY...)."""
    return window_class(hwnd) in TERMINAL_CLASSES or process_name(hwnd) in TERMINAL_APPS


# --- Windows voice typing (Win+H) ----------------------------------------------
# Its panel is a CoreWindow of TextInputHost.exe in an ApplicationFrameWindow of explorer.exe, on a
# band EnumWindows skips (FindWindowEx finds it). The frame stays after the first use; DWM cloaks it
# while the panel is closed. A second Win+H only stops listening and leaves the panel up. Closing it from
# outside: a real Esc reaches the program with the focus too and did not always close it; WM_CLOSE to the
# frame hid it, but Win+H in that program opened nothing afterwards; UI Automation cannot see the panel;
# whether it listens is not in the microphone consent entries either (checked 2026-11-25/26, Windows 11
# 26300). So the microphone key only sends Win+H and is lit while the panel is up.

# The emoji panel (Win+.) and the clipboard history (Win+V) are frames of TextInputHost too, each its own,
# and any of them may be found first: every frame is looked at, and the voice panel is told by its
# height (about 100 px at 100% against some 450). Remembering one frame once took the emoji panel's
# for it, and an open voice panel went unseen.

DWMWA_CLOAKED = 14
VOICE_PANEL_MAX_DIP = 200   # height of the voice panel at 96 dpi is about 102
dwmapi.DwmGetWindowAttribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
user32.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
user32.FindWindowExW.restype = wintypes.HWND
user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
user32.GetDpiForWindow.restype = wintypes.UINT
_input_frames: dict[int, bool] = {}   # frame -> it holds a CoreWindow of TextInputHost (asked once per frame)


def _cloaked(hwnd: int) -> bool:
    value = wintypes.DWORD()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(value), ctypes.sizeof(value)):
        return True
    return bool(value.value)


def _is_input_frame(frame: int) -> bool:
    if frame not in _input_frames:
        core = user32.FindWindowExW(frame, None, "Windows.UI.Core.CoreWindow", None)
        _input_frames[frame] = bool(core) and process_name(core) == "textinputhost.exe"
    return _input_frames[frame]


def _voice_sized(frame: int) -> bool:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(frame, ctypes.byref(rect)):
        return False
    dpi = user32.GetDpiForWindow(frame) or 96
    return 0 < (rect.bottom - rect.top) * 96 / dpi <= VOICE_PANEL_MAX_DIP


def voice_typing_open() -> bool:
    """The panel of Windows voice typing is on the screen (not the emoji panel or the clipboard history)."""
    frames, frame = [], None
    while frame := user32.FindWindowExW(None, frame, "ApplicationFrameWindow", None):
        frames.append(frame)
    for gone in set(_input_frames) - set(frames):
        del _input_frames[gone]   # a handle may be given to another window later
    return any(_is_input_frame(f) and user32.IsWindowVisible(f) and not _cloaked(f) and _voice_sized(f)
               for f in frames)


# --- taskbar ---------------------------------------------------------------

WM_DWMSENDICONICTHUMBNAIL = 0x0323
DWMWA_FORCE_ICONIC_REPRESENTATION = 7
DWMWA_HAS_ICONIC_BITMAP = 10
DWMWA_DISALLOW_PEEK = 11

gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
gdi32.CreateDIBSection.argtypes = (wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
                                   wintypes.HANDLE, wintypes.DWORD)
gdi32.CreateDIBSection.restype = ctypes.c_void_p
gdi32.DeleteObject.argtypes = (ctypes.c_void_p,)
dwmapi.DwmSetIconicThumbnail.argtypes = (wintypes.HWND, ctypes.c_void_p, wintypes.DWORD)
dwmapi.DwmSetIconicThumbnail.restype = ctypes.c_long
dwmapi.DwmInvalidateIconicBitmaps.argtypes = (wintypes.HWND,)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


def set_app_id(app_id: str) -> None:
    """Own taskbar identity: without it the windows are grouped under pythonw.exe with Python's icon."""
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))


def use_custom_thumbnail(hwnd: int) -> None:
    """The taskbar preview of this window is supplied by the app (WM_DWMSENDICONICTHUMBNAIL); no peek."""
    for attribute in (DWMWA_FORCE_ICONIC_REPRESENTATION, DWMWA_HAS_ICONIC_BITMAP, DWMWA_DISALLOW_PEEK):
        _dwm_int(hwnd, attribute, 1)


def set_thumbnail(hwnd: int, width: int, height: int, bgra: bytes) -> bool:
    """Hand DWM a premultiplied 32-bit top-down image as the taskbar preview."""
    header = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0)
    bits = ctypes.c_void_p()
    bitmap = gdi32.CreateDIBSection(None, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
    if not bitmap:
        return False
    try:
        ctypes.memmove(bits, bgra, width * height * 4)
        return dwmapi.DwmSetIconicThumbnail(hwnd, bitmap, 0) == 0
    finally:
        gdi32.DeleteObject(bitmap)


def invalidate_thumbnail(hwnd: int) -> None:
    dwmapi.DwmInvalidateIconicBitmaps(hwnd)


WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11
user32.SetWindowDisplayAffinity.argtypes = (wintypes.HWND, wintypes.DWORD)


def set_capture_hidden(hwnd: int, hidden: bool) -> bool:
    """Keep the window out of screenshots, recordings and screen sharing (Windows 10 2004 and later)."""
    return bool(user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if hidden else WDA_NONE))
