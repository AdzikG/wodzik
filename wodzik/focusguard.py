"""Tells whether the focused control is a password field, and whether text can be typed into it,
through UI Automation.

The query crosses into another process and can block if that application hangs,
so it runs on its own thread; the keyboard only reads the last answer.
"""
import ctypes
import re
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass, field
from typing import Callable

from .engine.textutil import fold

SETTLE_S = 0.06                   # focus changes take a moment to reach UI Automation
UIA_IS_PASSWORD_PROPERTY = 30019
UIA_NAME_PROPERTY = 30005
UIA_AUTOMATION_ID_PROPERTY = 30011
UIA_CLASS_NAME_PROPERTY = 30012
# the input of xterm.js, the terminal of VS Code, Cursor, Tabby and Hyper; Chromium reports HTML classes
XTERM_CLASS = "xterm-helper-textarea"
UIA_CONTROL_TYPE_PROPERTY = 30003
UIA_NATIVE_WINDOW_HANDLE_PROPERTY = 30020
UIA_IS_RANGE_VALUE_PATTERN_AVAILABLE_PROPERTY = 30033
UIA_IS_VALUE_PATTERN_AVAILABLE_PROPERTY = 30043
UIA_VALUE_IS_READ_ONLY_PROPERTY = 30046
UIA_ARIA_ROLE_PROPERTY = 30101
UIA_ARIA_PROPERTIES_PROPERTY = 30102
UIA_IS_TEXT_PATTERN_AVAILABLE_PROPERTY = 30040
UIA_IS_KEYBOARD_FOCUSABLE_PROPERTY = 30009
UIA_EDIT, UIA_DOCUMENT, UIA_COMBO_BOX, UIA_SPINNER = 50004, 50030, 50003, 50016
UIA_DATA_ITEM = 50029
UIA_BOUNDING_RECTANGLE_PROPERTY = 30001
VT_BOOL, VT_I4, VT_BSTR, VT_R8, VT_ARRAY = 11, 3, 8, 5, 0x2000
GWL_STYLE, ES_NUMBER = -16, 0x2000
CLSCTX_INPROC_SERVER = 1
COINIT_MULTITHREADED = 0
# Browsers do not report inputmode, type=tel, pattern or autocomplete through UI Automation, only the
# field's name (its label) and id: a field named for a number is taken for a numbers-only field.
# Bare "kod" and "numer" are left out: a discount code or an order number has letters.
NUMERIC_NAME = re.compile(
    r"\b(?:telefon\w*|tel|komork\w*|pesel|nip|regon|blik|pin|cvv2?|cvc|kwot\w*"
    r"|kod\w* (?:pocztow|sms|weryfik|jednoraz|autoryz|blik|pin)\w*|(?:numer\w*|nr) (?:karty|konta|rachunku)"
    r"|phone|mobile|zip|zipcode|postcode|postal code|otp|pin code|security code|verification code"
    r"|one time (?:code|password)|card number|amount)\b")


def numeric_name(*names: str) -> bool:
    """True if a field's name or id says it takes a number: Numer telefonu, Kod SMS, phoneNumber."""
    for name in names:
        words = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)         # phoneNumber -> phone Number
        words = re.sub(r"[\W_]+", " ", fold(words.lower()))        # zip_code, kod-pocztowy -> words
        if NUMERIC_NAME.search(words):
            return True
    return False


# vtable slots, after the three of IUnknown
RELEASE, GET_FOCUSED_ELEMENT, GET_CURRENT_PROPERTY_VALUE = 2, 8, 10
COMPARE_ELEMENTS = 3                           # IUIAutomation
GET_CURRENT_PATTERN_AS = 14                    # IUIAutomationElement
GET_SELECTION = 5                              # IUIAutomationTextPattern
ARRAY_LENGTH, ARRAY_ELEMENT = 3, 4             # IUIAutomationTextRangeArray
GET_ATTRIBUTE_VALUE, GET_BOUNDING_RECTANGLES, GET_TEXT = 9, 10, 12     # IUIAutomationTextRange
MOVE_ENDPOINT_BY_UNIT = 14                     # IUIAutomationTextRange
ENDPOINT_START, UNIT_CHARACTER = 0, 0
UIA_IS_READ_ONLY_ATTRIBUTE = 40015
UIA_TEXT_PATTERN_ID = 10014
MAX_SELECTION = 20_000     # characters of a selection read: its new words can be added to the dictionary
RECTS_RETRY_S = 0.1        # Firefox may report a fresh selection without its rectangles at first


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, text: str) -> "_GUID":
        raw = bytes.fromhex(text.replace("-", ""))
        return cls(int.from_bytes(raw[0:4], "big"), int.from_bytes(raw[4:6], "big"),
                   int.from_bytes(raw[6:8], "big"), (ctypes.c_ubyte * 8)(*raw[8:]))


class _VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                ("value", ctypes.c_longlong), ("extra", ctypes.c_longlong)]


_CLSID_CUIAUTOMATION = _GUID.parse("ff48dba4-60ef-4201-aa87-54103eef594e")
_IID_IUIAUTOMATION = _GUID.parse("30cbe57d-d9d0-452a-ab13-7ac5ac4825ee")
_IID_TEXT_PATTERN = _GUID.parse("32eba289-3583-42c9-9c59-3b6d9a1e9b6a")


def _call(obj: ctypes.c_void_p, slot: int, *args, argtypes=()) -> int:
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    method = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[slot])
    return method(obj, *args)


def _release(obj: ctypes.c_void_p) -> None:
    if obj:
        _call(obj, RELEASE)


@dataclass
class Selection:
    """What UI Automation tells of the text selected where the focus is."""
    readable: bool = False      # the control has a text pattern; without it nothing is known
    text: str = ""              # the start of the selected text, "" for none
    rects: list = field(default_factory=list)   # (x, y, w, h) of its lines, in physical screen pixels
    editable: bool = False      # text can be typed there (so it can be cut or deleted)
    writable: bool | None = None   # the selected text's own read-only attribute, None if not reported
    bounds: tuple | None = None    # (x, y, w, h) of the focused control, physical pixels; None if not reported


def _rectangles(text_range: ctypes.c_void_p) -> list[tuple[int, int, int, int]]:
    """Screen rectangles (x, y, w, h) of the lines of a text range."""
    array = ctypes.c_void_p()
    if _call(text_range, GET_BOUNDING_RECTANGLES, ctypes.byref(array), argtypes=(ctypes.c_void_p,)) or not array:
        return []
    oleaut = ctypes.windll.oleaut32
    try:
        upper = ctypes.c_long()
        oleaut.SafeArrayGetUBound(array, 1, ctypes.byref(upper))
        data = ctypes.POINTER(ctypes.c_double)()
        if oleaut.SafeArrayAccessData(array, ctypes.byref(data)):
            return []
        values = [data[i] for i in range(upper.value + 1)]
        oleaut.SafeArrayUnaccessData(array)
        return [tuple(int(v) for v in values[i:i + 4]) for i in range(0, len(values) - 3, 4)]
    finally:
        oleaut.SafeArrayDestroy(array)


def _bounds(element: ctypes.c_void_p) -> tuple[int, int, int, int] | None:
    """(x, y, w, h) of a control on the screen, None if it does not say."""
    value = _VARIANT()
    if _call(element, GET_CURRENT_PROPERTY_VALUE, UIA_BOUNDING_RECTANGLE_PROPERTY, ctypes.byref(value),
             argtypes=(ctypes.c_int, ctypes.c_void_p)):
        return None
    oleaut = ctypes.windll.oleaut32
    try:
        if value.vt != VT_ARRAY | VT_R8 or not value.value:
            return None
        array = ctypes.c_void_p(value.value)
        upper = ctypes.c_long()
        if oleaut.SafeArrayGetUBound(array, 1, ctypes.byref(upper)) or upper.value < 3:
            return None
        data = ctypes.POINTER(ctypes.c_double)()
        if oleaut.SafeArrayAccessData(array, ctypes.byref(data)):
            return None
        x, y, w, h = (int(data[i]) for i in range(4))
        oleaut.SafeArrayUnaccessData(array)
        return (x, y, w, h) if w > 0 and h > 0 else None
    finally:
        oleaut.VariantClear(ctypes.byref(value))


def read_selection(automation: ctypes.c_void_p) -> Selection:
    """The selection in the focused control. Password fields are never read: the caller checks first."""
    element = ctypes.c_void_p()
    if _call(automation, GET_FOCUSED_ELEMENT, ctypes.byref(element), argtypes=(ctypes.c_void_p,)) or not element:
        return Selection()
    pattern, ranges, text_range = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    try:
        bounds = _bounds(element)
        _call(element, GET_CURRENT_PATTERN_AS, UIA_TEXT_PATTERN_ID, ctypes.byref(_IID_TEXT_PATTERN),
              ctypes.byref(pattern), argtypes=(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p))
        if not pattern:
            return Selection(bounds=bounds)
        if _call(pattern, GET_SELECTION, ctypes.byref(ranges), argtypes=(ctypes.c_void_p,)) or not ranges:
            return Selection(readable=True, bounds=bounds)
        count = ctypes.c_int()
        _call(ranges, ARRAY_LENGTH, ctypes.byref(count), argtypes=(ctypes.c_void_p,))
        if count.value < 1:
            return Selection(readable=True, bounds=bounds)
        _call(ranges, ARRAY_ELEMENT, 0, ctypes.byref(text_range), argtypes=(ctypes.c_int, ctypes.c_void_p))
        if not text_range:
            return Selection(readable=True, bounds=bounds)
        bstr = ctypes.c_void_p()
        _call(text_range, GET_TEXT, MAX_SELECTION, ctypes.byref(bstr), argtypes=(ctypes.c_int, ctypes.c_void_p))
        text = ctypes.wstring_at(bstr.value) if bstr.value else ""
        ctypes.windll.oleaut32.SysFreeString(bstr)
        found = Selection(readable=True, text=text, rects=_rectangles(text_range) if text else [], bounds=bounds)
        # the text itself says whether it can be changed; the editable guess of _look is careful with
        # documents (Notepad, Qt editors pass for read-only there), so it is only the fallback
        value = _VARIANT()
        if _call(text_range, GET_ATTRIBUTE_VALUE, UIA_IS_READ_ONLY_ATTRIBUTE, ctypes.byref(value),
                 argtypes=(ctypes.c_int, ctypes.c_void_p)) == 0:
            if value.vt == VT_BOOL:
                found.writable = not (value.value & 0xFFFF)
            ctypes.windll.oleaut32.VariantClear(ctypes.byref(value))
        return found
    finally:
        for obj in (text_range, ranges, pattern, element):
            _release(obj)


def read_before_caret(automation: ctypes.c_void_p, chars: int) -> str | None:
    """Up to `chars` characters before the caret in the focused control, None if it does not tell
    (no text pattern), if text is selected (an edit would replace it) or if there are several carets.
    Password fields are never read: the caller checks first."""
    element = ctypes.c_void_p()
    if _call(automation, GET_FOCUSED_ELEMENT, ctypes.byref(element), argtypes=(ctypes.c_void_p,)) or not element:
        return None
    pattern, ranges, text_range = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()

    def text_of(limit: int) -> str:
        bstr = ctypes.c_void_p()
        _call(text_range, GET_TEXT, limit, ctypes.byref(bstr), argtypes=(ctypes.c_int, ctypes.c_void_p))
        try:
            return ctypes.wstring_at(bstr.value) if bstr.value else ""
        finally:
            ctypes.windll.oleaut32.SysFreeString(bstr)

    try:
        _call(element, GET_CURRENT_PATTERN_AS, UIA_TEXT_PATTERN_ID, ctypes.byref(_IID_TEXT_PATTERN),
              ctypes.byref(pattern), argtypes=(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p))
        if not pattern or _call(pattern, GET_SELECTION, ctypes.byref(ranges), argtypes=(ctypes.c_void_p,)) or not ranges:
            return None
        count = ctypes.c_int()
        _call(ranges, ARRAY_LENGTH, ctypes.byref(count), argtypes=(ctypes.c_void_p,))
        if count.value != 1:
            return None
        _call(ranges, ARRAY_ELEMENT, 0, ctypes.byref(text_range), argtypes=(ctypes.c_int, ctypes.c_void_p))
        if not text_range or text_of(1):
            return None   # a selection, not a bare caret
        moved = ctypes.c_int()
        if _call(text_range, MOVE_ENDPOINT_BY_UNIT, ENDPOINT_START, UNIT_CHARACTER, -chars, ctypes.byref(moved),
                 argtypes=(ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)):
            return None
        return text_of(2 * chars + 16)   # a provider may count UTF-16 units: read with room to spare
    finally:
        for obj in (text_range, ranges, pattern, element):
            _release(obj)


class PasswordWatcher:
    """`secret` is True while the keyboard focus is in a password field (as far as Windows can tell).
    After every look `on_focus(editable, numeric, changed)` reports whether text can be typed where the focus
    is, whether the field takes numbers only (a spinner, a range, ARIA spinbutton, a Win32 ES_NUMBER edit),
    and whether it is another control than at the previous look."""

    def __init__(self, on_change: Callable[[bool], None] | None = None,
                 on_focus: Callable[[bool, bool, bool], None] | None = None,
                 on_selection: Callable[[Selection | None], None] | None = None):
        self.secret = False
        self.terminal = False           # the focus is in a web terminal (xterm.js), set before on_focus
        self.cells = False              # ... in a cell of a grid (UIA DataItem: a spreadsheet), likewise
        self.available = True          # False if UI Automation could not be started
        self.on_change = on_change      # called from the watcher's thread
        self.on_focus = on_focus        # likewise, after every look
        self.on_selection = on_selection   # after a look asked with selection=True; None in a password field
        self._wake = threading.Event()
        self._want_selection = False
        self._want_caret: list[tuple[int, Callable[[str | None], None]]] = []   # see read_caret
        self._focused: ctypes.c_void_p | None = None   # the control of the last look, held on the watcher's thread
        threading.Thread(target=self._run, daemon=True, name="password-watcher").start()

    def check(self, selection: bool = False) -> None:
        """Ask for a fresh look at the focused control; returns immediately.
        selection: also read the selected text (after a drag or a double click)."""
        self._want_selection = self._want_selection or selection
        self._wake.set()

    def read_caret(self, chars: int, answer: Callable[[str | None], None]) -> None:
        """Read up to `chars` characters before the caret of the focused control (read_before_caret) and
        call `answer` with them from the watcher's thread; None in a password field or if it cannot tell.
        Returns immediately; every request gets its answer."""
        self._want_caret.append((chars, answer))
        self._wake.set()

    def _run(self) -> None:
        ole32 = ctypes.WinDLL("ole32")
        ole32.CoInitializeEx(None, COINIT_MULTITHREADED)
        automation = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(_CLSID_CUIAUTOMATION), None, CLSCTX_INPROC_SERVER,
                                    ctypes.byref(_IID_IUIAUTOMATION), ctypes.byref(automation))
        if hr != 0 or not automation:
            self.available = False
            return
        while True:
            self._wake.wait()
            time.sleep(SETTLE_S)
            self._wake.clear()
            element = ctypes.c_void_p()
            try:
                secret, editable, numeric = self._look(automation, element)
                self.terminal = bool(element) and XTERM_CLASS in self._class_name(element)
                self.cells = bool(element) and self._control_type(element) == UIA_DATA_ITEM
            except OSError:
                secret, editable, numeric = False, False, False
                self.terminal = self.cells = False
            changed = self._replace_focused(automation, element)
            if secret != self.secret:
                self.secret = secret
                if self.on_change:
                    self.on_change(secret)
            if self.on_focus:
                self.on_focus(editable, numeric, changed)
            wanted, self._want_selection = self._want_selection, False
            if wanted and self.on_selection:
                self.on_selection(None if secret else self._selection(automation, editable))
            asked, self._want_caret = self._want_caret, []
            if asked:
                try:
                    seen = None if secret else read_before_caret(automation, max(chars for chars, _ in asked))
                except OSError:
                    seen = None
                for chars, answer in asked:
                    answer(seen if seen is None else seen[-(2 * chars + 16):])

    @staticmethod
    def _selection(automation: ctypes.c_void_p, editable: bool) -> Selection:
        try:
            found = read_selection(automation)
            if found.text and not found.rects:
                time.sleep(RECTS_RETRY_S)
                again = read_selection(automation)
                if again.text == found.text:
                    found = again
        except OSError:
            found = Selection()
        found.editable = editable if found.writable is None else found.writable
        return found

    def _replace_focused(self, automation: ctypes.c_void_p, element: ctypes.c_void_p) -> bool:
        """Keep `element` (the focused control just looked at, or empty) as the last one; True if it is
        not the control seen at the previous look (another field, or no field)."""
        previous, self._focused = self._focused, element if element else None
        if previous is None or not element:
            changed = True
        else:
            same = wintypes.BOOL()
            hr = _call(automation, COMPARE_ELEMENTS, previous, element, ctypes.byref(same),
                       argtypes=(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p))
            changed = hr != 0 or not same.value
        _release(previous)
        return changed

    @staticmethod
    def _control_type(element: ctypes.c_void_p) -> int:
        value = _VARIANT()
        if _call(element, GET_CURRENT_PROPERTY_VALUE, UIA_CONTROL_TYPE_PROPERTY, ctypes.byref(value),
                 argtypes=(ctypes.c_int, ctypes.c_void_p)):
            return 0
        return value.value & 0xFFFFFFFF if value.vt == VT_I4 else 0

    @staticmethod
    def _class_name(element: ctypes.c_void_p) -> str:
        value = _VARIANT()
        if _call(element, GET_CURRENT_PROPERTY_VALUE, UIA_CLASS_NAME_PROPERTY, ctypes.byref(value),
                 argtypes=(ctypes.c_int, ctypes.c_void_p)):
            return ""
        try:
            return ctypes.wstring_at(value.value) if value.vt == VT_BSTR and value.value else ""
        finally:
            ctypes.windll.oleaut32.VariantClear(ctypes.byref(value))

    @staticmethod
    def _look(automation: ctypes.c_void_p, element: ctypes.c_void_p) -> tuple[bool, bool, bool]:
        """(password field, text can be typed, numbers only) for the focused control. `element` receives
        the control; the caller releases it."""
        hr = _call(automation, GET_FOCUSED_ELEMENT, ctypes.byref(element), argtypes=(ctypes.c_void_p,))
        if hr != 0 or not element:
            return False, False, False
        def prop(property_id: int) -> _VARIANT | None:
            value = _VARIANT()
            hr = _call(element, GET_CURRENT_PROPERTY_VALUE, property_id, ctypes.byref(value),
                       argtypes=(ctypes.c_int, ctypes.c_void_p))
            return value if hr == 0 else None

        def flag(property_id: int) -> bool | None:
            value = prop(property_id)
            return None if value is None or value.vt != VT_BOOL else (value.value & 0xFFFF) != 0

        def number(property_id: int) -> int:
            value = prop(property_id)
            return value.value & 0xFFFFFFFF if value is not None and value.vt == VT_I4 else 0

        def text(property_id: int) -> str:
            value = prop(property_id)
            if value is None:
                return ""
            try:
                return ctypes.wstring_at(value.value) if value.vt == VT_BSTR and value.value else ""
            finally:
                ctypes.windll.oleaut32.VariantClear(ctypes.byref(value))   # frees the string

        secret = bool(flag(UIA_IS_PASSWORD_PROPERTY))
        kind = number(UIA_CONTROL_TYPE_PROPERTY)
        readonly = flag(UIA_VALUE_IS_READ_ONLY_PROPERTY) if flag(UIA_IS_VALUE_PATTERN_AVAILABLE_PROPERTY) else None
        # an edit box unless it says it is read-only; a document or a combo box only when it says it is
        # writable (a web page is a read-only document)
        if kind in (UIA_EDIT, UIA_SPINNER):
            editable = readonly is not True
        elif kind in (UIA_DOCUMENT, UIA_COMBO_BOX):
            editable = readonly is False
        else:
            editable = False
        if not editable and flag(UIA_IS_TEXT_PATTERN_AVAILABLE_PROPERTY) and flag(UIA_IS_KEYBOARD_FOCUSABLE_PROPERTY):
            # an editable element of a web page (contenteditable: Gmail, Teams, chats) is a "group"
            # with text; page text has no text pattern or says readonly=true. Only web content
            # carries ARIA properties, so text views of other programs are not taken for fields.
            aria = text(UIA_ARIA_PROPERTIES_PROPERTY)
            editable = bool(aria) and "readonly=true" not in aria
        numeric = editable and not secret and (
            kind == UIA_SPINNER
            or bool(flag(UIA_IS_RANGE_VALUE_PATTERN_AVAILABLE_PROPERTY))
            or text(UIA_ARIA_ROLE_PROPERTY).lower() == "spinbutton"
            or _win32_number_edit(number(UIA_NATIVE_WINDOW_HANDLE_PROPERTY))
            or numeric_name(text(UIA_NAME_PROPERTY), text(UIA_AUTOMATION_ID_PROPERTY)))
        return secret, editable or secret, numeric


def _win32_number_edit(hwnd: int) -> bool:
    """A classic Windows edit box created to take digits only."""
    if not hwnd:
        return False
    user32 = ctypes.windll.user32
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(wintypes.HWND(hwnd), name, 64)
    if name.value.lower() != "edit":   # the same style bit means something else in other classes
        return False
    user32.GetWindowLongW.restype = ctypes.c_long
    return bool(user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_STYLE) & ES_NUMBER)
