"""SendInputOutput: text and plain keys go as messages where a program needs them (Notepad), key
events everywhere else and for every shortcut. winapi is replaced: nothing is sent anywhere."""
import pytest

from wodzik import output, winapi


class Calls(list):
    target = 0   # what posted_text_target answers: 0 elsewhere, a control in Notepad


@pytest.fixture
def sent(monkeypatch):
    calls = Calls()
    monkeypatch.setattr(winapi, "send_text", lambda text: calls.append(("keys-text", text)))
    monkeypatch.setattr(winapi, "send_combo", lambda keys, repeat=1: calls.append(("keys", tuple(keys), repeat)))
    monkeypatch.setattr(winapi, "post_text", lambda control, text: calls.append(("post-text", control, text)))
    monkeypatch.setattr(winapi, "post_keys", lambda control, key, repeat=1: calls.append(("post", control, key, repeat)))
    clock = [1000.0]   # a sleep moves the clock on, nothing else does

    def sleep(s):
        calls.append(("sleep", round(s, 2)))
        clock[0] += s
    monkeypatch.setattr(output.time, "sleep", sleep)
    monkeypatch.setattr(output.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(winapi, "posted_text_target", lambda: calls.target)
    return calls


def test_elsewhere_everything_goes_as_key_events(sent):
    out = output.SendInputOutput()
    out.text("ala")
    out.backspace(2)
    out.move(-3)
    out.combo(["enter"])
    assert [c[0] for c in sent] == ["keys-text", "keys", "sleep", "keys", "keys"]


def test_editing_after_arrows_waits_for_the_caret(sent):
    """A web editor (Teams) takes the arrows into its model a moment later: Backspace sent at once
    would still delete at the old place."""
    out = output.SendInputOutput()
    out.move(-5)
    out.backspace(2)
    out.text("ok")
    out.move(5)
    assert sent == [("keys", ("left",), 5), ("sleep", output.MOVE_GAP_S), ("keys", ("back",), 2),
                    ("sleep", output.REPLACE_GAP_S), ("keys-text", "ok"),
                    ("sleep", round(output.MOVE_GAP_S - output.REPLACE_GAP_S, 2)),   # that pause counts
                    ("keys", ("right",), 5)]
    sent.clear()
    out._changed_at = out._moved_at = 0.0   # long ago: typing alone never waits
    out.text("a")
    out.backspace(1)
    out.text("b")
    assert [c[0] for c in sent] == ["keys-text", "keys", "keys-text"]


def test_in_notepad_text_and_plain_keys_are_posted_shortcuts_are_not(sent):
    sent.target = 77
    out = output.SendInputOutput()
    out.text("ala ma kota")
    out.backspace(3)
    out.text("psa")
    out.move(-4)
    out.combo(["enter"])
    assert sent == [("post-text", 77, "ala ma kota"), ("post", 77, "back", 3), ("post-text", 77, "psa"),
                    ("sleep", output.MOVE_GAP_S), ("post", 77, "left", 4), ("post", 77, "enter", 1)]
    sent.clear()
    out._moved_at = 0.0                          # the arrows long ago
    out.combo(["ctrl", "a"])                     # a shortcut: a key event, then the text waits for it
    out.text("nowy")
    assert sent[0] == ("keys", ("ctrl", "a"), 1) and sent[1][0] == "sleep" and sent[2] == ("post-text", 77, "nowy")
