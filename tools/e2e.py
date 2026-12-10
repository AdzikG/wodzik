"""End-to-end check: click real keys of the real window and read what another process received.

Starts a separate text-editor process, keeps it focused, clicks keys of the keyboard
window and compares the editor content. Uses a temporary settings file.
Usage: python tools/e2e.py [screenshot-dir]
"""
import ctypes
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication, QWheelEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from wodzik import winapi  # noqa: E402
from wodzik.app import Controller  # noqa: E402
from wodzik.engine.composer import TypingOptions  # noqa: E402
from wodzik.settings import Settings  # noqa: E402

TARGET_TITLE = "Wodzik e2e target"
TARGET = f"""
import sys
from PySide6.QtWidgets import QApplication, QPlainTextEdit
app = QApplication(sys.argv)
edit = QPlainTextEdit()
edit.setWindowTitle({TARGET_TITLE!r})
edit.setGeometry(120, 120, 700, 260)
def dump():
    # an emoji arrives as two key events; between them the text holds a lone surrogate
    data = edit.toPlainText().encode("utf-16-le", "surrogatepass")
    open(sys.argv[1], "wb").write(data)
edit.textChanged.connect(dump)
edit.show(); edit.raise_(); edit.activateWindow()
app.exec()
"""


PASSWORD_TITLE = "Wodzik e2e password"
PASSWORD_TARGET = f"""
import sys
from PySide6.QtWidgets import QApplication, QLineEdit
app = QApplication(sys.argv)
edit = QLineEdit()
edit.setEchoMode(QLineEdit.EchoMode.Password)
edit.setWindowTitle({PASSWORD_TITLE!r})
edit.setGeometry(120, 120, 400, 40)
edit.show(); edit.raise_(); edit.activateWindow()
app.exec()
"""


def window_title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def main() -> int:
    shots = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    tmp = Path(tempfile.mkdtemp(prefix="wodzik-e2e-"))
    sink = tmp / "text.txt"
    sink.write_text("", encoding="utf-8")
    settings = Settings(tmp / "settings.yaml")
    settings.set("typing.t9_available", True)   # off on a new install; the run goes through T9 too
    settings.set("window.x", 140)
    settings.set("window.y", 330)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    ctl = Controller(app, settings)
    ctl.show()
    ctl._poll.stop()  # the real mouse is elsewhere; its clicks must not reset the typed context
    covered_at_start = ctl.window.busy.isVisible()
    deadline = time.time() + 30
    while ctl.window.busy.isVisible() and time.time() < deadline:   # dictionaries and the swipe index
        app.processEvents()
        time.sleep(0.02)
    print(f"{'PASS' if covered_at_start and ctl.swipe.ready() else 'FAIL'}"
          "  the keys are covered from start until the keyboard is ready", flush=True)
    while not ctl.predictor.lexicons and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)

    target = subprocess.Popen([sys.executable, "-c", TARGET, str(sink)])
    failures = 0

    def check(name: str, ok: bool, detail: str = "") -> None:
        nonlocal failures
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}{'  ' + detail if detail else ''}", flush=True)

    def settle(ms: int = 180) -> None:
        end = time.time() + ms / 1000
        while time.time() < end:
            app.processEvents()
            time.sleep(0.01)

    def click(grid, key_id: str, right: bool = False) -> None:
        rect = grid.key_rect(key_id)
        assert rect is not None, key_id
        button = Qt.MouseButton.RightButton if right else Qt.MouseButton.LeftButton
        QTest.mouseClick(grid, button, pos=rect.center().toPoint())
        settle(60)

    def from_menu(key_id: str) -> None:
        """Open the ⋯ menu of the top strip and click one of its buttons; the menu closes after it."""
        click(ctl.window.tools, "menu")
        settle(80)
        assert ctl.menu.isVisible(), "the menu opens"
        click(ctl.menu.grid, key_id)

    def type_keys(text: str) -> None:
        for ch in text:
            click(ctl.window.keys, "space" if ch == " " else f"c:{ch}")

    def expect(name: str, wanted: str) -> None:
        settle()
        deadline = time.time() + 2.0  # the editor is another process; give it time to catch up
        while (got := sink.read_bytes().decode("utf-16-le", "surrogatepass")) != wanted and time.time() < deadline:
            settle(50)
        check(name, got == wanted, "" if got == wanted else f"wanted {wanted!r}, got {got!r}")
        check("  focus stays in the editor", window_title(winapi.foreground_window()) == TARGET_TITLE)

    try:
        deadline = time.time() + 15
        while window_title(winapi.foreground_window()) != TARGET_TITLE and time.time() < deadline:
            settle(100)
        check("editor has focus", window_title(winapi.foreground_window()) == TARGET_TITLE)
        if failures:  # the keys would be typed into whatever the user is working in
            print("aborted: the test editor did not come to the foreground")
            return 1
        settle(400)   # the editor has the foreground a moment before it starts taking input
        hwnd = int(ctl.window.winId())
        check("window is non-activating", winapi.is_non_activating(hwnd))
        check("dictionaries loaded", len(ctl.predictor.lexicons.get("pl", ())) > 100000)

        keys, bar, panel = ctl.window.keys, ctl.window.suggestions, ctl.window.shortcuts
        type_keys("pozno ")
        expect("space restores diacritics", "późno ")
        type_keys("zolw")
        settle()
        if shots:
            geo = ctl.window.frameGeometry().adjusted(-40, -230, 40, 40)
            QGuiApplication.primaryScreen().grabWindow(0, geo.x(), geo.y(), geo.width(), geo.height()).save(
                str(shots / "e2e-dark.png"))
        click(bar, "sug:0")
        expect("suggestion replaces the prefix", "późno żółw ")
        type_keys(".")
        type_keys("to")
        expect("period reattaches, sentence starts with a capital", "późno żółw. To")
        click(keys, "c:a", right=True)
        expect("right click types a Polish letter", "późno żółw. Toą")
        center = keys.key_rect("c:e").center().toPoint()
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=center)
        settle(keys.hold_ms + 200)
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=center)
        expect("holding a key with a digit and a letter types the digit by default", "późno żółw. Toą3")
        # a key with two alternatives opens a choice under it; releasing on the second one types it
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=center)
        settle(keys.hold_ms + 200)
        check("holding e offers 3 and ę", keys._popup is not None and keys._popup[1] == ("3", "ę"))
        second = keys._popup[2][1].center().toPoint()
        QTest.mouseMove(keys, second)
        settle(60)
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=second)
        expect("releasing on the second alternative types it", "późno żółw. Toą3ę")
        center_q = keys.key_rect("c:q").center().toPoint()
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=center_q)
        settle(keys.hold_ms + 200)
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=center_q)
        expect("holding a key with one alternative types it at once", "późno żółw. Toą3ę1")
        click(keys, "back")
        click(keys, "back")
        click(keys, "back")
        click(keys, "layer")
        type_keys("1@")
        click(keys, "layer")
        expect("symbol layer", "późno żółw. Toą1@")
        click(keys, "back")
        click(keys, "back")
        expect("backspace", "późno żółw. Toą")
        ctl.output.text(" \U0001F600 ę")
        settle(400)
        expect("emoji outside the BMP", "późno żółw. Toą \U0001F600 ę")
        click(keys, "mod:ctrl")
        type_keys("a")
        type_keys("x")
        expect("sticky Ctrl+A selects all, next letter replaces", "x")
        click(panel, "s:0:0")
        expect("shortcut button Cofnij (Ctrl+Z)", "późno żółw. Toą \U0001F600 ę")
        # a selection as UI Automation reports it after a drag: its wrap button retypes it inside a pair
        from wodzik.focusguard import Selection
        ctl.logic.combo(["ctrl", "a"])
        ctl.output.text("Ala ma kota")
        ctl.logic.combo(["ctrl", "a"])
        settle()
        ctl.settings.set("selection.place", "bar")
        ctl._selection_asked = time.monotonic()
        ctl._on_selection(Selection(readable=True, text="Ala ma kota", editable=True))
        click(bar, "sel:wrap_quote")
        expect("wrap button puts the selection in quotes", "„Ala ma kota”")
        # Aa on a selection changes its case and selects it again: each next click retypes it
        ctl.logic.combo(["ctrl", "a"])
        settle()
        ctl._selection_asked = time.monotonic()
        ctl._on_selection(Selection(readable=True, text="„Ala ma kota”", editable=True))
        click(bar, "sel:recase")
        expect("Aa on a selection: capitals", "„ALA MA KOTA”")
        click(bar, "sel:recase")
        expect("second Aa: the selection was kept, lowercase", "„ala ma kota”")
        click(bar, "sel:recase")
        expect("third Aa: back to the sentence form", "„Ala ma kota”")
        click(keys, "shift")
        check("Shift on a selection is plain Shift", ctl.logic.mods["shift"])
        settle(600)   # past the double click, which would lock Caps
        click(keys, "shift")
        ctl.settings.set("selection.place", "bubble")

        # Ster held and the mouse moved left: the caret goes back a few characters
        ctl.output.combo(["end"])
        settle()
        check("Ster: the editor is a text field", ctl._ster_mode() == "text")
        knob = keys.key_rect("ster").center()
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=knob.toPoint())
        QTest.mouseMove(keys, (knob - QPointF(0.6 * keys._unit, 0)).toPoint())
        settle(500)
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=(knob - QPointF(0.6 * keys._unit, 0)).toPoint())
        ctl.output.text("|")
        settle(300)
        got = sink.read_bytes().decode("utf-16-le", "surrogatepass")
        check("Ster moves the caret back by characters", "|" in got[:-2] and got.replace("|", "") == "„Ala ma kota”",
              repr(got))
        ctl.logic.combo(["ctrl", "a"])
        ctl.output.text("„Ala ma kota”")
        expect("text restored after Ster", "„Ala ma kota”")

        def swipe(word: str) -> None:
            stops = [keys.key_rect(f"c:{ch}").center() for ch in word]
            QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=stops[0].toPoint())
            for a, b in zip(stops, stops[1:]):
                for step in range(1, 9):
                    QTest.mouseMove(keys, (a + (b - a) * step / 8).toPoint())
                    settle(5)
            QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=stops[-1].toPoint())
            settle(120)

        deadline = time.time() + 30
        while not ctl.swipe.ready() and time.time() < deadline:
            settle(100)
        check("swipe indexes built", ctl.swipe.ready())
        click(keys, "mod:ctrl")
        type_keys("a")
        click(keys, "del")
        swipe("dobrze")
        expect("a swipe types a whole word", "dobrze ")
        swipe("dom")
        expect("the next swipe follows after the automatic space", "dobrze dom ")
        check("the bar offers other readings", bar.key_rect("sug:0") is not None and bool(ctl.composer._swiped[1]))
        click(keys, "back")
        expect("Backspace takes the swiped word back", "dobrze ")
        type_keys("to")
        expect("clicking still types single letters", "dobrze to")
        type_keys(" zzkot zzkot zzk")
        click(bar, "sug:0")
        expect("a new word is suggested after its second use", "dobrze to zzkot zzkot zzkot ")
        ctl.save()
        stored = (tmp / "personal.dat").read_bytes() if (tmp / "personal.dat").exists() else b"zzkot"
        check("the personal dictionary is stored encrypted next to the settings",
              b"zzkot" not in stored and ctl.personal.uses.get("zzkot", 0) >= 2)
        check("word pairs are recorded", ctl.personal.pairs.get("zzkot", {}).get("zzkot", 0) >= 1)

        settings.set("macros", {"a": "{ctrl+a}Makro{tab 2}{back}!"})
        click(keys, "mod:fn")
        check("Fn shows the function keys", bar.key_rect("f12") is not None)
        type_keys("a")
        expect("Fn + a runs the macro", "Makro\t!")
        settings.set("macros", {"a": {"name": "Podpis", "text": "{ctrl+a}Jan"}})
        click(keys, "mod:fn")
        click(panel, "macro:a")
        expect("a named macro runs from the side panel", "Jan")
        check("the side panel shows the shortcuts again", panel.key_rect("s:0:0") is not None)
        click(panel, "s:0:0")
        expect("undo restores the text before the macro", "Makro\t!")
        check("Fn is released, suggestions are back", bar.key_rect("f12") is None and not ctl.logic.fn_active)

        # the shortcut panel: icons with tooltips, and it can be hidden
        width_with_panel = ctl.window.width()
        check("panel buttons are icons with tooltips", panel.isVisible()
              and all(k.svg and k.tip for _, k in panel._cells))
        from_menu("panel")
        settle(150)
        check("the panel hides and the window narrows, the menu closes",
              not panel.isVisible() and ctl.window.width() < width_with_panel - 100 and not ctl.menu.isVisible())
        from_menu("panel")
        settle(150)
        check("and comes back at the same width", panel.isVisible() and abs(ctl.window.width() - width_with_panel) <= 2)

        # settings window and every live appearance switch must work without errors
        ctl.open_settings()
        settle(300)
        check("settings window opens", ctl.dialog is not None and ctl.dialog.isVisible())
        ctl.dialog.close()
        for key, value in (("appearance.theme", "contrast"), ("appearance.blur", False), ("appearance.theme", "dark"),
                           ("appearance.opacity", 0.4), ("appearance.key_gap", 9), ("appearance.font_scale", 1.3),
                           ("typing.language", "en"), ("typing.language", "pl+en"), ("appearance.blur", True),
                           ("appearance.key_gap", 5), ("appearance.font_scale", 1.0), ("appearance.opacity", 0.7)):
            settings.set(key, value)
            settle(80)
        check("polish hints follow the language", ctl.window.keys.key_rect("c:a") is not None)
        settings.save()
        reloaded = Settings(settings.path)
        check("settings survive a save and reload", reloaded.load_error is None and reloaded.data == settings.data)

        # T9: eight fields, the dictionary picks the word; swiping over the fields works too
        click(keys, "mod:ctrl")
        type_keys("a")
        click(keys, "del")
        from_menu("t9")
        check("T9 grid replaces the letters", keys.key_rect("t9:2") is not None and keys.key_rect("c:q") is None)
        spot = keys.mapTo(ctl.window, keys.key_rect("t9:5").center().toPoint())
        # with the index cached on disk the overlay may already be gone again
        check("the keys are covered while the T9 index is being built",
              ctl.swipe_t9.ready() or (ctl.window.busy.isVisible() and ctl.window.childAt(spot) is ctl.window.busy))
        deadline = time.time() + 30
        while ctl.window.busy.isVisible() and time.time() < deadline:
            settle(100)
        check("and uncovered when it is ready",
              not ctl.window.busy.isVisible() and ctl.swipe_t9.ready() and ctl.window.childAt(spot) is keys)
        for digit in "366":
            click(keys, f"t9:{digit}")
        expect("T9 keys 3-6-6 give a word", "dom")
        click(keys, "space")
        for digit in "93":
            click(keys, f"t9:{digit}")
        click(keys, "back")
        click(keys, "t9:3")
        shown = ctl.composer._t9_shown   # whatever the dictionary makes of keys 9-3 after "dom"
        field = keys.key_rect("t9:2").center().toPoint()
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=field)
        settle(keys.hold_ms + 200)
        check("holding a T9 field offers its digit and letters",
              keys._popup is not None and keys._popup[1] == ("2", "a", "b", "c", "ą", "ć"))
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=field)
        expect("the digit is the default", f"dom {shown}2")
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=field)
        settle(keys.hold_ms + 200)
        letter = keys._popup[2][4].center().toPoint()
        QTest.mouseMove(keys, letter)
        settle(60)
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=letter)
        expect("a single letter can be picked from the field", f"dom {shown}2ą")
        for _ in range(4):
            click(keys, "back")
        for digit in "93":
            click(keys, f"t9:{digit}")
        other = ctl.composer.suggestions(5)[0][0]   # another word for the same keys
        check("T9 offers alternatives", other != ctl.composer._t9_shown)
        click(bar, "sug:0")
        expect("T9 alternative from the bar replaces the word", f"dom {other} ")
        deadline = time.time() + 30
        while not ctl.swipe_t9.ready() and time.time() < deadline:
            settle(100)
        stops = [keys.key_rect(f"t9:{d}").center() for d in "362793"]   # d-o-b-r-z-e
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=stops[0].toPoint())
        for a, b in zip(stops, stops[1:]):
            for step in range(1, 9):
                QTest.mouseMove(keys, (a + (b - a) * step / 8).toPoint())
                settle(5)
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=stops[-1].toPoint())
        expect("a swipe over the T9 fields types a word", f"dom {other} dobrze ")
        click(keys, "multitap")
        for _ in range(3):
            click(keys, "t9:2")
        click(keys, "t9:6")
        expect("multi-tap: three presses of abc give c", f"dom {other} dobrze cm")
        click(keys, "multitap")
        check("multi-tap can be switched off again", settings.get("typing.t9_multitap") is False)
        for _ in range(2):
            click(keys, "back")

        def hold_and_pick(key_id: str, option: str) -> None:
            start = keys.key_rect(key_id).center().toPoint()
            QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=start)
            settle(keys.hold_ms + 200)
            cell = keys._popup[2][keys._popup[1].index(option)].center().toPoint()
            QTest.mouseMove(keys, cell)
            settle(60)
            QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=cell)
            settle(60)

        hold_and_pick("layer", "#")
        hold_and_pick("t9:1", "!")
        expect("held keys reach symbols without leaving the T9 grid", f"dom {other} dobrze #!")
        start = keys.key_rect("layer").center().toPoint()
        QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=start)
        settle(keys.hold_ms + 200)
        QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=start)
        settle(60)
        check("releasing on the symbols key itself neither types nor switches the layer",
              ctl.layer == "letters" and ctl.composer.text.endswith("#!"))
        QTest.mousePress(keys, Qt.MouseButton.RightButton, pos=start)
        settle(40)   # far shorter than the hold time
        check("the right button opens the quick symbols at once, most used first",
              keys._popup is not None and "".join(keys._popup[1][:3]) == "@'\"")
        cell = keys._popup[2][0].center().toPoint()
        QTest.mouseMove(keys, cell)
        settle(40)
        QTest.mouseRelease(keys, Qt.MouseButton.RightButton, pos=cell)
        expect("and releasing on a symbol types it", f"dom {other} dobrze #!@")
        for _ in range(3):
            click(keys, "back")
        from_menu("qwerty")
        check("QWERTY is back", keys.key_rect("c:q") is not None and keys.key_rect("t9:2") is None)
        swipe("dom")
        expect("QWERTY swipe works as before after the switch", f"dom {other} dobrze dom ")

        # an unknown word can be added with the button in the bar, without the quarantine
        click(keys, "mod:ctrl")
        type_keys("a")
        type_keys("zzpies")
        check("the bar offers to add an unknown word", bar.key_rect("sug:add") is not None)
        click(bar, "sug:add")
        check("the added word is usable at once", ctl.personal.uses.get("zzpies", 0) >= 2
              and ctl.predictor.suggest("zzp")[:1] == ["zzpies"] and bar.key_rect("sug:add") is None)

        # a word typed earlier is deleted from the text preview; the field is read (UI Automation) first
        click(keys, "mod:ctrl")
        type_keys("a")                     # all selected: the next letters replace the editor's text
        type_keys("ala ma xqzw psa ")
        expect("a line to edit is typed", "ala ma xqzw psa ")
        handle = ctl.window.handle
        check("the text preview can be clicked to edit", not handle._click_area.isEmpty())
        QTest.mouseClick(handle, Qt.MouseButton.LeftButton, pos=handle._click_area.center().toPoint())
        settle(100)
        at = ctl.composer.text.index("xqzw")
        check("a click on it lists its words", bar.key_rect(f"edit:word:{at}") is not None)
        click(bar, f"edit:word:{at}")
        click(bar, "edit:delete")
        expect("the word goes from the middle of the text", "ala ma psa ")
        type_keys("kot")
        expect("and typing goes on at the end", "ala ma psa kot")
        click(keys, "space")

        # the suggestion bar holds more words than fit; the wheel and a sideways drag scroll it
        click(keys, "space")
        type_keys("do")
        settle(300)
        typed_so_far = sink.read_bytes().decode("utf-16-le", "surrogatepass")
        cells = len(bar._cells)
        last = bar._cells[-1][1]
        check("the bar holds many suggestions, each as wide as its word",
              cells >= 10 and bar._content > bar.width() and bar.key_rect(last.id).left() > bar.width())
        middle = bar.rect().center()
        QApplication.sendEvent(bar, QWheelEvent(QPointF(middle), QPointF(bar.mapToGlobal(middle)), QPoint(0, 0),
                                                QPoint(0, -120 * 30), Qt.MouseButton.NoButton,
                                                Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
        settle(60)
        check("the wheel scrolls to the last suggestion", bar.key_rect(last.id).right() <= bar.width() + 1)
        QTest.mousePress(bar, Qt.MouseButton.LeftButton, pos=middle)
        for step in range(1, 9):
            QTest.mouseMove(bar, QPoint(middle.x() + step * 90, middle.y()))
            settle(10)
        QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=QPoint(middle.x() + 720, middle.y()))
        expect("dragging the bar scrolls it back and picks nothing", typed_so_far)
        check("  and the first suggestion is in view again", bar._scroll < 1 and bar.key_rect("sug:0").left() >= 0)
        for _ in range(3):
            click(keys, "back")

        # a right click on a suggestion removes that word from the suggestions for good
        click(keys, "space")
        type_keys("dob")
        unwanted = ctl.composer.suggestions(5)[0][0]
        click(bar, "sug:0", right=True)
        check("a right click blocks a suggested word", unwanted.lower() in ctl.personal.blocked
              and unwanted not in ctl.composer.suggestions(5)[0])
        ctl.personal.unblock(unwanted)
        check("and it can be restored", unwanted in ctl.composer.suggestions(5)[0])

        # privacy: the private mode (its key on the top strip) and the list of excluded programs
        click(ctl.window.tools, "private")
        check("the private mode stops suggestions and learning", settings.get("privacy.private") is True
              and ctl.composer.secret and bar.key_rect("sug:secret") is not None
              and ctl.window.tools.states.get("private") == "on")
        click(ctl.window.tools, "private")
        check("and the strip's key ends it", settings.get("privacy.private") is False and not ctl.composer.secret)
        ctl._foreground = winapi.foreground_window()
        settings.set("privacy.excluded_apps", [winapi.process_name(ctl._foreground)])
        check("an excluded program gets no suggestions", ctl.composer.secret and bar.key_rect("sug:secret") is not None)
        settings.set("privacy.excluded_apps", [])
        check("removing it from the list restores them", not ctl.composer.secret)

        # diver mode: the keyboard dives into its icon once the cursor stays away, and comes back by the icon,
        # the hotkey or a click into a text field, with what was typed still known. The real cursor is the
        # user's, so where it is gets stood in for; show() restarts the poll, which must stay off here.
        from wodzik.app import DIVE_MS, SURFACE_MS
        from wodzik.ui import layouts
        tools = ctl.window.tools
        click(tools, layouts.DIVER_KEY)
        check("the strip's key switches the diver mode on", settings.get("diver.enabled") is True
              and tools.states.get(layouts.DIVER_KEY) == "on")
        settings.set("diver.delay_ms", 300)
        settings.set("diver.unseen_ms", 1000)
        cursor_near = [False]
        ctl.window.near_cursor = lambda margin: cursor_near[0]

        def watch(seconds: float) -> None:
            end = time.time() + seconds
            while time.time() < end and not ctl._dived:
                ctl._watch_dive()
                settle(20)

        def surfaced(name: str) -> None:
            ctl._poll.stop()
            settle(SURFACE_MS + 200)
            check(name, not ctl._dived and ctl.window.isVisible() and ctl.window.windowOpacity() > 0.99
                  and not ctl.diver_icon.isVisible())

        def dive() -> None:
            ctl._dive()
            settle(DIVE_MS + 200)

        try:
            click(keys, "mod:ctrl")
            type_keys("a")
            type_keys("zolw")
            expect("a word is begun before the dive", "zolw")
            click(keys, "mod:ctrl")
            ctl._diver.reset()
            watch(0.6)
            check("away from a keyboard the cursor never reached, it waits the longer delay", not ctl._dived)
            cursor_near[0] = True
            ctl._watch_dive()
            cursor_near[0] = False
            started = time.time()
            watch(2.0)
            check("once the cursor was on it, it dives after the short delay",
                  ctl._dived and 0.25 <= time.time() - started < 0.9, f"{time.time() - started:.2f} s")
            settle(DIVE_MS + 200)
            icon = ctl.diver_icon
            check("the keyboard fades out and its icon comes up", not ctl.window.isVisible() and icon.isVisible())
            check("  the icon never takes the focus", winapi.is_non_activating(int(icon.winId())))
            check("  Ctrl is let go on the way down", ctl.logic.mods["ctrl"] == 0
                  and not ctypes.windll.user32.GetAsyncKeyState(0x11) & 0x8000)
            check("  what was typed stays known", ctl.composer.text == "zolw")
            QTest.mouseClick(icon, Qt.MouseButton.LeftButton, pos=icon.rect().center())
            surfaced("a click on the icon brings the keyboard back")
            click(bar, "sug:0")
            expect("and the begun word is finished from the bar", "żółw ")

            dive()
            ctl.toggle_visible()
            surfaced("the hotkey and the tray bring a dived keyboard back instead of hiding it")
            settings.set("window.auto_show", True)
            dive()
            ctl._focus_from_outside = True
            ctl._on_focus_seen(False, False)
            check("with auto show a click on something else leaves it under water", ctl._dived)
            ctl._focus_from_outside = True
            ctl._on_focus_seen(True, False)
            surfaced("and a click into a text field brings it up")
            settings.set("window.auto_show", False)
            dive()
            settings.set("diver.enabled", False)
            surfaced("switching the mode off under water brings the keyboard back")
            check("  and the strip's key is off", tools.states.get(layouts.DIVER_KEY) != "on")
            check("  focus stays in the editor", window_title(winapi.foreground_window()) == TARGET_TITLE)
        finally:
            del ctl.window.near_cursor
            settings.set("diver.enabled", False)
            ctl._poll.stop()

        # a password field: nothing is suggested, corrected or learned
        secret = subprocess.Popen([sys.executable, "-c", PASSWORD_TARGET])
        try:
            deadline = time.time() + 15
            while window_title(winapi.foreground_window()) != PASSWORD_TITLE and time.time() < deadline:
                settle(100)
            if window_title(winapi.foreground_window()) == PASSWORD_TITLE:
                ctl.watcher.check()
                deadline = time.time() + 5
                while not ctl.composer.secret and time.time() < deadline:
                    settle(50)
                check("password field is detected", ctl.composer.secret)
                check("the bar says so", bar.key_rect("sug:secret") is not None)
                type_keys("zzhaslo pozno zzhaslo ")
                settle(300)
                check("nothing typed there is learned", "zzhaslo" not in ctl.personal.uses)
                check("nothing typed there is corrected", ctl.composer.options == TypingOptions(False, False, False, False, False))
                check("nor kept in memory", ctl.composer.text == "")
            else:
                check("password window got the focus", False)
        finally:
            secret.terminate()
        deadline = time.time() + 5
        while ctl.composer.secret and time.time() < deadline:
            ctl.watcher.check()
            settle(200)
        check("leaving the password field restores suggestions", not ctl.composer.secret)

        if shots:
            settings.set("appearance.theme", "light")
            settle(400)
            QGuiApplication.primaryScreen().grabWindow(0, geo.x(), geo.y(), geo.width(), geo.height()).save(
                str(shots / "e2e-light.png"))
    finally:
        target.terminate()
        ctl.tray.hide()
    print(f"{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
