"""Controller logic without a window: the &123 layer of number fields, shortcut names on the keys."""
from types import SimpleNamespace

from wodzik.app import Controller


class Stub(SimpleNamespace):
    _digits_for_field = Controller._digits_for_field
    _on_focus_seen = Controller._on_focus_seen
    _moves_focus = Controller._moves_focus
    _update_terminal = Controller._update_terminal
    _apply_options = lambda self: None


def stub() -> Stub:
    s = Stub(layer="letters", _auto_digits=False, _letters_by_hand=False, _focus_from_outside=False, _focus_moved=False,
             _dived=False,
             settings=SimpleNamespace(get=lambda key: key == "typing.auto_digits"),
             _taskbar=SimpleNamespace(isVisible=lambda: True), rebuilt=0,
             logic=SimpleNamespace(fn_active=False, shortcut_held=False), number_row=False,
             _terminal_app=False, _terminal=False, watcher=SimpleNamespace(terminal=False))
    s._rebuild_static_rows = lambda layer_switch=False: setattr(s, "rebuilt", s.rebuilt + 1)
    s.refresh = lambda: None
    return s


def test_minimize_goes_to_the_taskbar_or_to_the_tray_as_set():
    for where, on_taskbar in (("taskbar", True), ("tray", False)):
        shown = []
        s = SimpleNamespace(settings=SimpleNamespace(get=lambda key, w=where: w),
                            window=SimpleNamespace(capture_hidden=True),
                            _taskbar=SimpleNamespace(set_preview=lambda image: None,
                                                     showMinimized=lambda: shown.append(True)))
        s._hide_window = lambda: None
        Controller._on_tool(s, "minimize")
        assert bool(shown) == on_taskbar


def test_a_typed_digit_keeps_the_digits_even_if_the_field_looks_different():
    s = stub()
    s._on_focus_seen(True, True)
    assert s.layer == "sym1"
    # the browser no longer reports the field as numeric once it holds a digit
    s._on_focus_seen(True, False)
    assert s.layer == "sym1"


def test_letters_picked_by_hand_stay_in_a_field_taken_for_a_number_field():
    s = stub()
    s._on_focus_seen(True, True)
    assert s.layer == "sym1"
    s.layer, s._letters_by_hand = "letters", True   # the ABC key, as on_key does it
    s._on_focus_seen(True, True, False)   # the look after the key: the same field, still "numeric"
    assert s.layer == "letters"
    s._focus_from_outside = True          # a click in the same field to move the caret
    s._on_focus_seen(True, True, False)
    assert s.layer == "letters"
    s._focus_moved = True                 # Tab to the next number field: digits again
    s._on_focus_seen(True, True, True)
    assert s.layer == "sym1" and not s._letters_by_hand


def test_the_private_mode_closes_an_open_voice_panel_with_esc(tmp_path, monkeypatch):
    from wodzik import app as app_module
    from wodzik.settings import Settings
    panel, sent = {"open": True}, []
    monkeypatch.setattr(app_module.winapi, "voice_typing_open", lambda: panel["open"])
    monkeypatch.setattr(app_module.winapi, "send_combo", lambda keys: sent.append(keys))
    resets = []
    s = SimpleNamespace(settings=Settings(tmp_path / "s.yaml"), composer=SimpleNamespace(reset=lambda: resets.append(1)))
    Controller._on_tool(s, "private")
    assert sent == [["esc"]] and resets          # on, with the panel up: closed
    Controller._on_tool(s, "private")
    assert sent == [["esc"]]                     # off: nothing sent
    panel["open"] = False
    Controller._on_tool(s, "private")
    assert sent == [["esc"]]                     # on, no panel: nothing sent


def test_a_barred_microphone_says_so_in_the_bar_while_its_panel_is_up():
    from wodzik.ui import layouts
    assert "zamknij" in layouts.secret_row(password=True, voice=True)[0][0].label
    assert "zamknij" in layouts.secret_row(password=False, private=True, voice=True)[0][0].label
    assert "zamknij" not in layouts.secret_row(password=False, voice=True)[0][0].label   # an excluded program
    assert "zamknij" not in layouts.secret_row(password=True)[0][0].label


def test_the_private_mode_is_one_switch_that_works_as_a_password_field(tmp_path, monkeypatch):
    from wodzik import app as app_module
    monkeypatch.setattr(app_module.winapi, "voice_typing_open", lambda: False)
    from wodzik.settings import Settings, LOCAL_PRIVACY
    settings = Settings(tmp_path / "s.yaml")
    assert settings.get("privacy.private") is False and "privacy.private" in LOCAL_PRIVACY   # never imported
    applied = []
    s = SimpleNamespace(settings=settings, _password_field=False, _excluded_app=False,
                        composer=SimpleNamespace(secret=False, reset=lambda: None),
                        _apply_options=lambda: applied.append(1), refresh=lambda: None)
    Controller._on_tool(s, "private")   # the strip's key
    Controller._update_secret(s)
    assert settings.get("privacy.private") and s.composer.secret
    Controller._on_tool(s, "private")
    Controller._update_secret(s)
    assert not settings.get("privacy.private") and not s.composer.secret


def test_no_swipe_trail_in_a_password_field_or_in_the_private_mode(tmp_path):
    from wodzik.settings import Settings
    settings = Settings(tmp_path / "s.yaml")
    settings.set("typing.swipe", True)
    grid = lambda: SimpleNamespace()
    keys = grid()
    s = SimpleNamespace(settings=settings, composer=SimpleNamespace(secret=False), code_language=None, _terminal=False,
                        window=SimpleNamespace(keys=keys, suggestions=grid(), shortcuts=grid(), tools=grid(),
                                               handle=grid()),
                        bubble=SimpleNamespace(grid=grid()), menu=SimpleNamespace(grid=grid()),
                        _autoclick_paused=False, logic=SimpleNamespace(), gestures=SimpleNamespace())
    Controller._apply_options(s)
    assert keys.swipe_enabled
    s.composer.secret = True   # the drag would draw a trail and type nothing: it is a plain click instead
    Controller._apply_options(s)
    assert not keys.swipe_enabled and not keys.dwell_swipe


def test_no_dictation_into_a_password_field_or_in_the_private_mode():
    private = {"on": False}
    s = SimpleNamespace(_password_field=False,
                        settings=SimpleNamespace(get=lambda key: private["on"] if key == "privacy.private" else None))
    assert not Controller._voice_barred(s)
    s._password_field = True
    assert Controller._voice_barred(s)
    s._password_field, private["on"] = False, True
    assert Controller._voice_barred(s)


def test_the_microphone_key_is_win_h_and_is_lit_while_the_voice_panel_is_up(monkeypatch):
    from wodzik import app as app_module
    panel = {"open": False}
    monkeypatch.setattr(app_module.winapi, "voice_typing_open", lambda: panel["open"])
    sent, timer = [], SimpleNamespace(running=False)
    timer.start = lambda ms: setattr(timer, "running", True)
    timer.stop = lambda: setattr(timer, "running", False)
    s = SimpleNamespace(_voice_open=False, _voice_wait=0.0, _voice_timer=timer, refresh=lambda: None,
                        logic=SimpleNamespace(combo=sent.append), composer=SimpleNamespace(reset=lambda: None))
    Controller._toggle_voice(s)
    assert sent == [["win", "h"]] and s._voice_open and timer.running   # lit at once
    Controller._check_voice(s)   # the panel is not up yet: still waiting for it
    assert s._voice_open and timer.running
    panel["open"] = True
    Controller._check_voice(s)
    Controller._toggle_voice(s)   # a second click: Win+H again (stops listening), never an Esc
    assert sent == [["win", "h"], ["win", "h"]] and s._voice_open and timer.running
    panel["open"] = False         # closed with its own X or Esc
    Controller._check_voice(s)
    assert not s._voice_open and not timer.running


def test_tab_or_a_click_elsewhere_brings_the_letters_back():
    s = stub()
    s._on_focus_seen(True, True)
    tab = SimpleNamespace(kind="key", value="tab")
    assert s._moves_focus(tab)
    s._focus_moved = True
    s._on_focus_seen(True, False)
    assert s.layer == "letters"
    s._on_focus_seen(True, True)
    s._focus_from_outside = True
    s._on_focus_seen(True, False)
    assert s.layer == "letters"


def test_symbols_chosen_by_hand_give_way_to_letters_in_another_text_field():
    for layer in ("sym1", "sym2"):
        s = stub()
        s.layer = layer   # picked with the &123 or #+= key
        s._focus_from_outside = True
        s._on_focus_seen(True, False, True)
        assert s.layer == "letters"


def test_symbols_stay_in_the_same_field_and_outside_text_fields():
    s = stub()
    s.layer = "sym1"
    s._focus_from_outside = True   # a click in the same field, to move the caret
    s._on_focus_seen(True, False, False)
    assert s.layer == "sym1"
    s._focus_from_outside = True   # a click on a file list or a button: no text field
    s._on_focus_seen(False, False, True)
    assert s.layer == "sym1"
    s._on_focus_seen(True, False, True)   # a look after a typed character: no focus change reported
    assert s.layer == "sym1"


def test_which_keys_may_move_the_focus():
    s = stub()
    key = lambda kind, value="": SimpleNamespace(kind=kind, value=value)
    assert not s._moves_focus(key("char", "5"))
    assert not s._moves_focus(key("key", "back"))
    assert not s._moves_focus(key("key", "space"))
    assert not s._moves_focus(key("suggestion", "dom"))
    assert s._moves_focus(key("key", "enter"))
    assert s._moves_focus(key("shortcut", "ctrl+l"))
    assert s._moves_focus(key("macro", "a"))
    s.logic.shortcut_held = True   # Ctrl + a key
    assert s._moves_focus(key("char", "l"))


def test_shortcut_names_show_with_ctrl_or_win_only():
    from wodzik.ui.layouts import shortcut_labels
    assert shortcut_labels(set()) is None
    assert shortcut_labels({"shift"}) is None
    assert shortcut_labels({"alt"}) is None   # Alt alone types Polish letters
    assert shortcut_labels({"ctrl"})["c"] == "Kopiuj"
    assert shortcut_labels({"ctrl", "shift"})["t"] == "Przywróć kartę"
    assert shortcut_labels({"win"})["d"] == "Pulpit"
    assert shortcut_labels({"ctrl", "alt"}) == {}   # no names known: plain letters


def test_ctrl_v_is_told_from_other_keys():
    s = stub()
    s._is_paste = lambda key: __import__("wodzik.app", fromlist=["Controller"]).Controller._is_paste(s, key)
    s.logic = SimpleNamespace(mods={"ctrl": 0, "alt": 0, "win": 0, "shift": 0}, fn_active=False)
    key = lambda kind, value: SimpleNamespace(kind=kind, value=value)
    assert s._is_paste(key("shortcut", "ctrl+v"))
    assert not s._is_paste(key("shortcut", "ctrl+c"))
    assert not s._is_paste(key("char", "v"))
    s.logic.mods["ctrl"] = 1
    assert s._is_paste(key("char", "v"))
    s.logic.mods["alt"] = 1
    assert not s._is_paste(key("char", "v"))


def test_with_the_number_row_a_number_field_keeps_the_letters():
    s = stub()
    s.number_row = True   # the digits are in sight already
    s._on_focus_seen(True, True)
    assert s.layer == "letters"


def test_a_terminal_in_vs_code_is_found_by_the_look_at_the_focus():
    s = stub()
    s.watcher.terminal = True
    s._on_focus_seen(True, False)
    assert s._terminal
    s.watcher.terminal = False
    s._on_focus_seen(True, False)
    assert not s._terminal


def test_a_window_of_this_program_or_none_is_not_above_our_level():
    from wodzik import winapi
    assert winapi._integrity_level(winapi.kernel32.GetCurrentProcess()) >= 0x2000   # medium or more
    assert not winapi.above_our_level(0)


def test_the_bar_says_why_nothing_is_typed_into_an_administrator_window():
    from wodzik.ui import layouts
    (key,), = layouts.elevated_row()
    assert "administratora" in key.label and not key.enabled


def test_the_administrator_notice_comes_only_after_typing(monkeypatch):
    from wodzik import winapi
    s = stub()
    s._foreground, s._elevated, s._elevated_notice = 5, True, False
    s.refreshed = 0
    s.refresh = lambda: setattr(s, "refreshed", s.refreshed + 1)
    s.resets = 0
    s.composer = SimpleNamespace(reset=lambda: setattr(s, "resets", s.resets + 1))
    monkeypatch.setattr(winapi, "foreground_window", lambda: 5)
    Controller._catch_up_with_focus(s, typing=False)   # a tool key: settings, hide
    assert not s._elevated_notice
    Controller._catch_up_with_focus(s)
    assert s._elevated_notice and s.refreshed == 1
    Controller._catch_up_with_focus(s)
    assert s.refreshed == 1   # said once
    assert s.resets == 2      # every key: nothing reached the window, nothing to preview or learn
    s._elevated = False
    s._elevated_notice = False
    Controller._catch_up_with_focus(s)
    assert not s._elevated_notice


def test_a_second_start_brings_the_keyboard_out():
    import ctypes
    import threading
    import time
    from wodzik import app
    shown = threading.Event()
    controller = SimpleNamespace(show_requested=SimpleNamespace(emit=shown.set))
    event = ctypes.windll.kernel32.CreateEventW(None, False, False, None)
    threading.Thread(target=app._wait_for_show, args=(event, controller), daemon=True).start()
    time.sleep(0.05)
    assert not shown.is_set()
    ctypes.windll.kernel32.SetEvent(event)
    assert shown.wait(2)


def test_delete_everything_reaches_the_names_of_every_programming_language(tmp_path):
    from wodzik.engine.code_names import CodeNames
    from wodzik.engine.personal import PersonalDictionary
    store = CodeNames(tmp_path)
    names = store.get("python")
    names.learn("get_user", confirmed=True)
    names.save()
    (tmp_path / "code-rust.dat").write_bytes(b"not opened in this session")
    store.clear()
    assert not names.uses and not (tmp_path / "code-rust.dat").exists()
    assert not PersonalDictionary(tmp_path / "code-python.dat").uses


class ClipStub(SimpleNamespace):
    _on_clipboard_seen = Controller._on_clipboard_seen
    _offer_paste = Controller._offer_paste
    _paste_timed_out = Controller._paste_timed_out


def clip_stub() -> ClipStub:
    starts = []
    s = ClipStub(_clip=None, _clip_offered=False, _pasted="", starts=starts,
                 composer=SimpleNamespace(secret=False), settings=SimpleNamespace(get=lambda key: True),
                 _paste_timer=SimpleNamespace(start=lambda ms: starts.append(ms), stop=lambda: starts.append(0)))
    s.refresh = lambda: None
    return s


def test_the_same_clipboard_set_again_does_not_keep_the_paste_button():
    s = clip_stub()
    s._on_clipboard_seen("Dzień dobry")
    assert s._clip_offered and s.starts == [30_000]
    s._on_clipboard_seen("Dzień dobry")   # a clipboard manager or a remote desktop sets it again
    assert s.starts == [30_000]           # the time does not start over
    s._on_clipboard_seen("Coś nowego")
    assert s._clip == "Coś nowego" and s.starts == [30_000, 30_000]


def test_an_emptied_or_private_clipboard_takes_the_paste_button_away():
    s = clip_stub()
    s._on_clipboard_seen("Dzień dobry")
    s._on_clipboard_seen(None)
    assert not s._clip_offered and s._clip is None


def test_macros_run_last_come_first_and_a_password_field_records_nothing():
    from wodzik.settings import Settings
    import tempfile
    from pathlib import Path
    settings = Settings(Path(tempfile.mkdtemp()) / "settings.yaml")
    settings.set("macros", {ch: {"name": ch.upper(), "text": ch} for ch in "abc"})
    s = SimpleNamespace(settings=settings, code_language=None, composer=SimpleNamespace(secret=False))
    s._macro_set = lambda: Controller._macro_set(s)
    order = lambda: list(Controller._macros(s))
    assert order() == ["a", "b", "c"]
    Controller._note_macro(s, "c")
    Controller._note_macro(s, "b")
    assert order() == ["b", "c", "a"]
    s.composer.secret = True
    Controller._note_macro(s, "a")
    assert order() == ["b", "c", "a"]
    assert "macro_recent" not in settings.export_data()


def test_a_macro_name_on_a_key_takes_two_lines_and_breaks_a_long_word():
    from wodzik.ui.keygrid import _two_lines
    width = len   # one unit per character
    assert _two_lines("Zapisz i zamknij", 8, width) == ["Zapisz i", "zamknij"]
    assert _two_lines("Pozdrowienia", 6, width) == ["Pozdro", "wienia"]
    assert _two_lines("Kopiuj", 5, width) == ["Kopiuj"]           # short: shrunk or cut, never "Kopiu / j"
    assert _two_lines("Zaznaczenie", 10, width) == ["Zaznacze", "nie"]   # at least 3 letters go down
    assert _two_lines("Adres", 6, width) == ["Adres"]
    assert _two_lines("raz dwa trzy cztery", 7, width) == ["raz dwa", "trzy cztery"]   # cut by the caller
