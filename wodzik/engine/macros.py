"""Macros: text with keys and shortcuts in braces.

    Z poważaniem{enter}Jan{tab 2}{shift+tab}{ctrl+a}{pause 300}{{dosłowna klamra}}

{key} or {mod+key} presses a key, {key 3} repeats it, {pause 300} waits 300 ms (all pauses together 10 s at most),
{{ and }} are literal braces. Anything in braces that is not a key stays as text.
"""
import re

KEY_NAMES = frozenset(
    ("ctrl", "shift", "alt", "win", "tab", "enter", "esc", "space", "back", "del", "ins",
     "home", "end", "pgup", "pgdn", "left", "right", "up", "down",
     "volume_mute", "volume_down", "volume_up", "media_next", "media_prev", "media_stop", "media_play")
    + tuple(f"f{n}" for n in range(1, 13)))
MAX_PAUSE_MS = 5000
MAX_TOTAL_PAUSE_MS = 10_000   # the keyboard does not answer during a pause: all of a macro's pauses together
MAX_REPEAT = 100

_TOKEN = re.compile(r"\{\{|\}\}|\{([^{}\n]+)\}")

Step = tuple[str, object]  # ("text", str) | ("combo", list[str]) | ("pause", int)


def entries(raw: object) -> dict[str, tuple[str, str]]:
    """Macros from settings as key -> (name, text).

    Stored as {"a": {"name": "Podpis", "text": "..."}}; a bare string is a macro without a name.
    """
    out: dict[str, tuple[str, str]] = {}
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        if isinstance(value, dict):
            name, text = str(value.get("name") or ""), str(value.get("text") or "")
        else:
            name, text = "", str(value or "")
        if text:
            out[str(key)] = (name.strip(), text)
    return out


def _command(body: str) -> list[Step] | None:
    """Steps for the inside of one pair of braces, or None when it is not a command."""
    name, _, count = body.strip().lower().partition(" ")
    count = count.strip()
    if count and not count.isdigit():
        return None
    if name == "pause":
        return [("pause", min(int(count), MAX_PAUSE_MS))] if count else None
    keys = name.split("+")
    if not all(k in KEY_NAMES or len(k) == 1 for k in keys):
        return None
    return [("combo", keys)] * max(1, min(int(count or 1), MAX_REPEAT))


def parse(macro: str) -> list[Step]:
    steps: list[Step] = []

    def text(part: str) -> None:
        if not part:
            return
        if steps and steps[-1][0] == "text":
            steps[-1] = ("text", steps[-1][1] + part)
        else:
            steps.append(("text", part))

    pos = 0
    for match in _TOKEN.finditer(macro):
        text(macro[pos:match.start()])
        pos = match.end()
        token = match.group(0)
        if token in ("{{", "}}"):
            text(token[0])
            continue
        command = _command(match.group(1))
        if command is None:
            text(token)
        else:
            steps.extend(command)
    text(macro[pos:])
    left, kept = MAX_TOTAL_PAUSE_MS, []
    for kind, value in steps:
        if kind == "pause":
            value = min(value, left)
            left -= value
            if not value:
                continue
        kept.append((kind, value))
    return kept
