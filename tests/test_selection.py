from wodzik.focusguard import Selection
from wodzik.engine.personal import MIN_USES, PersonalDictionary, learnable
from wodzik.selection import WRAP_MAX, actions_for, can_wrap, missing_words, next_case, preview, wrapped
from wodzik.ui.layouts import IMAGE, selection_row, suggestion_row
from wodzik.winapi import PRIVATE, UNLISTED, ClickWatcher, clipboard_privacy


class Mouse:
    """A left button and a cursor that the test moves; the watcher reads them as it would the system."""

    def __init__(self):
        self.down, self.pos, self.now = False, (100, 100), 0.0

    def state(self, vk):
        return 0x8000 if vk == 0x01 and self.down else 0

    def watcher(self):
        return ClickWatcher(self.state, lambda: self.pos, lambda: self.now, double_ms=500, drag_px=12)


def press_release(mouse, watcher, move=(0, 0)):
    mouse.down = True
    assert watcher.clicked() and not watcher.selected
    mouse.pos = (mouse.pos[0] + move[0], mouse.pos[1] + move[1])
    mouse.down = False
    watcher.clicked()
    return watcher.selected


def test_aa_is_offered_where_the_selection_can_be_retyped():
    always, never = (lambda w: True), (lambda w: False)
    field = Selection(readable=True, text="ala ma kota", editable=True)
    assert "recase" in actions_for(field, always, never, never, wrap=True)[0]
    assert "recase" not in actions_for(field, always, never, never)[0]                         # code mode
    digits = Selection(readable=True, text="123", editable=True)
    assert "recase" not in actions_for(digits, always, never, never, wrap=True)[0]           # no letters


def test_aa_cycles_the_case_of_a_selection():
    steps = ["ala ma kota"]
    for _ in range(3):
        steps.append(next_case(steps[-1]))
    assert steps == ["ala ma kota", "Ala ma kota", "ALA MA KOTA", "ala ma kota"]
    assert next_case("ala Ma") == "Ala ma"                  # mixed: the sentence form first
    assert next_case("„żółw”") == "„Żółw”"                  # the first letter, after punctuation
    assert next_case("a") == "A" and next_case("A") == "a"  # one letter: two steps
    assert next_case("123 !") == "123 !"                    # no letters: Shift is plain Shift


def test_aa_retypes_the_selection_and_selects_it_again():
    from types import SimpleNamespace
    from wodzik.app import Controller
    from wodzik.output import BufferOutput
    out = BufferOutput()
    s = SimpleNamespace(_wrap_text="żółw", _selection=(["copy"], "", []), output=out,
                        composer=SimpleNamespace(reset=lambda: None), bubble=SimpleNamespace(isVisible=lambda: False))
    Controller._recase_selection(s)
    assert out.buffer == "Żółw" and out.combos == [["shift", "left"]] * 4 and s._wrap_text == "Żółw"


def test_a_drag_selects_and_a_click_does_not():
    mouse = Mouse()
    watcher = mouse.watcher()
    assert not press_release(mouse, watcher)                # a click
    mouse.now = 2.0
    assert not press_release(mouse, watcher, move=(7, 3))   # a click with a shaky hand
    mouse.now = 5.0
    assert press_release(mouse, watcher, move=(40, 0))      # a drag over text


def test_a_double_click_selects():
    mouse = Mouse()
    watcher = mouse.watcher()
    assert not press_release(mouse, watcher)
    mouse.now = 0.2
    assert press_release(mouse, watcher)                    # the second click soon after, in the same place
    mouse.now = 2.0
    assert not press_release(mouse, watcher)                # long after: a click again


def test_gesture_tells_where_it_was_made():
    mouse = Mouse()
    watcher = mouse.watcher()
    press_release(mouse, watcher, move=(40, 5))
    assert watcher.gesture == (False, (100, 100), (140, 105))
    mouse.now = 2.0
    press_release(mouse, watcher)
    mouse.now = 2.2
    press_release(mouse, watcher)
    assert watcher.gesture == (True, (140, 105), (140, 105))
    assert watcher.busy                                     # a third click may follow
    mouse.now = 3.0
    assert not watcher.busy


def test_only_a_selection_where_the_gesture_was_is_offered():
    word = Selection(readable=True, text="kota", editable=True, rects=[(200, 300, 40, 20)])
    assert actions_for(word, always, never, never, gesture=(True, (210, 310), (210, 310)))[0]
    # a title bar double-clicked, a window dragged: the selection is an old one somewhere else
    assert actions_for(word, always, never, never, gesture=(True, (210, 100), (210, 100))) == ([], "")
    assert actions_for(word, always, never, never, gesture=(False, (500, 10), (900, 40))) == ([], "")
    # a drag that ended beside the line, past the text
    assert actions_for(word, always, never, never, gesture=(False, (205, 305), (600, 312)))[0]
    # nothing known of the text: the drag must at least be on the field
    blind = Selection(readable=False, editable=True, bounds=(0, 200, 800, 400))
    assert actions_for(blind, always, never, never, gesture=(False, (10, 250), (300, 260)))[0] == ["copy", "cut"]
    assert actions_for(blind, always, never, never, gesture=(False, (10, 20), (300, 30))) == ([], "")


def always(_):
    return True


def never(_):
    return False


def test_actions_for_text_in_a_field_and_on_a_page():
    field = Selection(readable=True, text="kota i psa", editable=True)
    assert actions_for(field, always, never, never) == (["copy", "cut", "delete"], "")
    page = Selection(readable=True, text="kota i psa")
    assert actions_for(page, always, never, never) == (["copy"], "")


def test_one_word_can_be_learned_blocked_or_unblocked():
    word = Selection(readable=True, text=" Wodzikiem, ", editable=True)
    assert actions_for(word, always, never, never) == (["copy", "cut", "delete", "learn"], "Wodzikiem")
    assert actions_for(word, always, always, never)[0][-1] == "block"
    assert actions_for(word, always, always, always)[0][-1] == "unblock"
    assert actions_for(Selection(readable=True, text="x2"), never, never, never) == (["copy"], "")


def test_unknown_selection_in_a_field_offers_copy_and_cut_only():
    assert actions_for(Selection(readable=False, editable=True), always, never, never) == (["copy", "cut"], "")
    # a click in a field that reports its selection: nothing selected, nothing offered
    assert actions_for(Selection(readable=True, text="", editable=True), always, never, never) == ([], "")
    # VS Code reports an empty selection always
    assert actions_for(Selection(readable=True, text="", editable=True), always, never, never,
                       blind=True) == (["copy", "cut"], "")
    assert actions_for(Selection(readable=False), always, never, never) == ([], "")   # a file list, a button
    assert actions_for(None, always, never, never) == ([], "")                       # a password field


def test_wrap_actions_for_one_line_in_a_field():
    field = Selection(readable=True, text="kota i psa", editable=True)
    assert actions_for(field, always, never, never, wrap=True)[0] == ["copy", "cut", "delete", "wrap_paren", "wrap_quote",
                                                                      "recase"]
    assert "wrap_paren" not in actions_for(field, always, never, never)[0]                        # code mode
    page = Selection(readable=True, text="kota i psa")
    assert actions_for(page, always, never, never, wrap=True)[0] == ["copy"]
    for text in ("kot\r\npies", "kot\tpies", "a" * (WRAP_MAX + 1), "  ", "kot \U0001F600"):
        assert not can_wrap(text)
    # VS Code: the text is not known, so it cannot be retyped
    assert "wrap_paren" not in actions_for(Selection(readable=True, text="", editable=True), always, never, never,
                                           blind=True, wrap=True)[0]


def test_wrapped_keeps_spaces_outside():
    assert wrapped("kot ", "wrap_paren") == "(kot) "
    assert wrapped(" Ala ma kota", "wrap_quote") == " „Ala ma kota”"


def test_clipboard_preview_is_one_short_line():
    assert preview("\n  Dzień   dobry\nPozdrawiam") == "Dzień dobry"
    assert preview("a" * 40) == "a" * 23 + "…"
    assert preview(None) == "" and preview(" \n ") == ""


def test_selection_row_labels():
    keys = selection_row(["copy", "block"], "kot")[0]
    assert [k.label for k in keys] == ["Kopiuj", "Zablokuj „kot”"] and keys[1].special


def test_clipboard_privacy_levels():
    assert clipboard_privacy({"ExcludeClipboardContentFromMonitorProcessing": None}) == PRIVATE
    # Chrome, VS Code and Bitwarden alike: kept out of the history, which says nothing about passwords
    assert clipboard_privacy({"CanIncludeInClipboardHistory": 0, "CanUploadToCloudClipboard": 0}) == UNLISTED
    assert clipboard_privacy({"CanIncludeInClipboardHistory": 1}) == "" and clipboard_privacy({}) == ""


def test_the_end_of_a_clipboard_text_is_read_without_the_rest():
    import ctypes
    from wodzik.winapi import _text_tail
    for text, end in (("abcdef", "cdef"), ("ab", "ab"), ("", "")):
        buffer = ctypes.create_unicode_buffer(text + "\0junk")   # memory after the zero is not text
        assert _text_tail(4)(ctypes.addressof(buffer), ctypes.sizeof(buffer)) == end


def test_paste_button_hides_withheld_text():
    assert suggestion_row([], None, paste="Dzień dobry")[0][0].label == "Wklej: „Dzień dobry”"
    assert suggestion_row([], None, paste="")[0][0].label == "Wklej"
    assert not suggestion_row([], None, paste=None)[0]
    assert [k.kind for k in suggestion_row(["kot"], None, paste="x")[0]] == ["paste", "paste_off", "suggestion"]


def test_missing_words_of_a_selection():
    known = {"ala", "ma", "kota", "i"}.__contains__
    text = "Wodzik ma kota, Ala ma psa i wodzik 2026 TERG4 x zablokowane. Psa!"
    blocked = {"zablokowane"}.__contains__
    found = missing_words(text, learnable, lambda w: known(w.lower()), blocked)
    # in order, once; "Wodzik" taken in lowercase since it appears so too; no number, no 1-letter word
    assert found == ["wodzik", "psa", "TERG4"]


def test_learn_all_button():
    row = selection_row(["copy", "learn_all"], "", ["wodzik", "psa", "TERG4"])[0]
    assert row[1].label == "+ 3 słowa" and "wodzik, psa, TERG4" in row[1].tip


def test_learn_many_skips_the_quarantine():
    d = PersonalDictionary()
    d.learn_many(["wodzik", "psa", "x"])
    assert d.uses == {"wodzik": MIN_USES, "psa": MIN_USES}


def test_paste_button_for_an_image():
    assert suggestion_row([], None, paste=IMAGE)[0][0].label == "Wklej obraz"


def test_text_preview_shows_the_current_sentence():
    from wodzik.ui.window import current_sentence
    assert current_sentence("Ala ma kota. Jutro rano ") == "Jutro rano"
    assert current_sentence("Ala ma kota. ") == "Ala ma kota."       # just finished: still shown
    assert current_sentence("Czy tak? Tak! Na pewno") == "Na pewno"
    assert current_sentence("wersja 3.5 na onet.pl jest") == "wersja 3.5 na onet.pl jest"
    assert current_sentence("Dzień dobry,\nwczoraj ") == "wczoraj"
    assert current_sentence("Wczoraj, kiedy padało, poszedłem") == "poszedłem"
    assert current_sentence("Wczoraj, kiedy padało, ") == "kiedy padało,"   # just finished: still shown
    assert current_sentence("Uwaga: jutro; potem 3,5 kg") == "potem 3,5 kg"
