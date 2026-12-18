"""Editing the shortcut panel: the catalog of ready shortcuts and the moves of the settings page.
No Qt here. A panel is a list of rows, a row a list of items {"icon", "text", "keys"} (see settings.SHORTCUTS);
a position is (row, column)."""
import copy

MAX_ROWS = 7       # as many as the default panel and the macro panel: buttons never get lower than there
MAX_PER_ROW = 4    # more buttons make them too narrow for an icon
DEFAULT_PER_ROW = 3   # a group's panel width in buttons ("columns", 1 to MAX_PER_ROW) when it names none
MAX_GROUPS = 100   # groups taken from an import file
MAX_FIELD = 60     # characters of a button's text, keys or icon name taken from an import file


def group_columns(groups: list[dict] | None, name: str) -> int:
    """How many buttons wide the panel is while group `name` is shown: its own "columns", 1 to
    MAX_PER_ROW; DEFAULT_PER_ROW for a group that has none (older files, a new group). A row that is
    longer (from an older version) is drawn squeezed into that width, as before."""
    group = next((g for g in groups or [] if g.get("name") == name), {})
    try:
        return max(1, min(MAX_PER_ROW, int(group.get("columns", DEFAULT_PER_ROW))))
    except (TypeError, ValueError):
        return DEFAULT_PER_ROW


def reflow(rows: list, per_row: int) -> list | None:
    """The panel with rows longer than per_row split into consecutive rows, in the same order;
    None when that makes more than MAX_ROWS rows (the user has to remove buttons first)."""
    out = []
    for row in rows:
        out += [copy.deepcopy(row[i:i + per_row]) for i in range(0, len(row), per_row)] if row else []
    return out if len(out) <= MAX_ROWS else None


def panel_fits(rows: list) -> bool:
    """A panel within what the settings page lets one build: an import file may not bring thousands
    of buttons or texts of megabytes."""
    return len(rows) <= MAX_ROWS and all(
        len(row) <= MAX_PER_ROW and all(len(str(button.get(field, ""))) <= MAX_FIELD
                                        for button in row for field in ("text", "keys", "icon"))
        for row in rows)

# icon: a file in ui/icons/panel (Phosphor) or a Segoe Fluent Icons code point; no icon: the text is the label
CATALOG: list[tuple[str, list[dict]]] = [
    ("Edycja", [
        {"icon": "undo-2", "text": "Cofnij", "keys": "ctrl+z"},
        {"icon": "redo-2", "text": "Ponów", "keys": "ctrl+y"},
        {"icon": "save", "text": "Zapisz", "keys": "ctrl+s"},
        {"icon": "scissors", "text": "Wytnij", "keys": "ctrl+x"},
        {"icon": "copy", "text": "Kopiuj", "keys": "ctrl+c"},
        {"icon": "clipboard-paste", "text": "Wklej", "keys": "ctrl+v"},
        {"icon": "E77F", "text": "Wklej bez formatowania", "keys": "ctrl+shift+v"},
        {"icon": "clipboard-list", "text": "Historia schowka", "keys": "win+v"},
        {"icon": "text-select", "text": "Zaznacz wszystko", "keys": "ctrl+a"},
        {"icon": "search", "text": "Znajdź", "keys": "ctrl+f"},
        {"icon": "eraser", "text": "Usuń słowo", "keys": "ctrl+back"},
        {"icon": "E74D", "text": "Usuń znak za kursorem", "keys": "del"},
    ]),
    ("Kursor", [
        {"icon": "arrow-left", "text": "W lewo", "keys": "left"},
        {"icon": "arrow-right", "text": "W prawo", "keys": "right"},
        {"icon": "arrow-up", "text": "W górę", "keys": "up"},
        {"icon": "arrow-down", "text": "W dół", "keys": "down"},
        {"icon": "E892", "text": "Słowo w lewo", "keys": "ctrl+left"},
        {"icon": "E893", "text": "Słowo w prawo", "keys": "ctrl+right"},
        {"icon": "arrow-left-to-line", "text": "Początek wiersza", "keys": "home"},
        {"icon": "arrow-right-to-line", "text": "Koniec wiersza", "keys": "end"},
        {"icon": "arrow-up-to-line", "text": "Strona w górę", "keys": "pgup"},
        {"icon": "arrow-down-to-line", "text": "Strona w dół", "keys": "pgdn"},
        {"icon": "E898", "text": "Początek dokumentu", "keys": "ctrl+home"},
        {"icon": "E896", "text": "Koniec dokumentu", "keys": "ctrl+end"},
    ]),
    ("Klawisze", [
        {"icon": "E751", "text": "Enter", "keys": "enter"},
        {"icon": "E7FD", "text": "Tab", "keys": "tab"},
        {"text": "Esc", "keys": "esc"},
        {"text": "F2", "keys": "f2"},
    ]),
    ("Formatowanie", [
        {"icon": "E8DD", "text": "Pogrubienie", "keys": "ctrl+b"},
        {"icon": "E8DB", "text": "Kursywa", "keys": "ctrl+i"},
        {"icon": "E8DC", "text": "Podkreślenie", "keys": "ctrl+u"},
    ]),
    ("Przeglądarka i dokumenty", [
        {"icon": "E72B", "text": "Wstecz", "keys": "alt+left"},
        {"icon": "E72A", "text": "Dalej", "keys": "alt+right"},
        {"icon": "E72C", "text": "Odśwież", "keys": "f5"},
        {"icon": "E710", "text": "Nowa karta", "keys": "ctrl+t"},
        {"icon": "E711", "text": "Zamknij kartę", "keys": "ctrl+w"},
        {"icon": "E7A7", "text": "Przywróć zamkniętą kartę", "keys": "ctrl+shift+t"},
        {"icon": "E8AB", "text": "Następna karta", "keys": "ctrl+tab"},
        {"icon": "E8A3", "text": "Powiększ", "keys": "ctrl+="},
        {"icon": "E71F", "text": "Pomniejsz", "keys": "ctrl+-"},
        {"icon": "E8A5", "text": "Nowy", "keys": "ctrl+n"},
        {"icon": "E8E5", "text": "Otwórz", "keys": "ctrl+o"},
        {"icon": "E749", "text": "Drukuj", "keys": "ctrl+p"},
    ]),
    ("Multimedia", [
        {"icon": "E768", "text": "Odtwórz / pauza", "keys": "media_play"},
        {"icon": "F8AC", "text": "Poprzedni utwór", "keys": "media_prev"},
        {"icon": "F8AD", "text": "Następny utwór", "keys": "media_next"},
        {"icon": "E71A", "text": "Stop", "keys": "media_stop"},
        {"icon": "E993", "text": "Ciszej", "keys": "volume_down"},
        {"icon": "E995", "text": "Głośniej", "keys": "volume_up"},
        {"icon": "E74F", "text": "Wycisz", "keys": "volume_mute"},
    ]),
    ("Okna i pulpity", [
        {"icon": "E8A0", "text": "Okno do lewej połowy", "keys": "win+left"},
        {"icon": "E89F", "text": "Okno do prawej połowy", "keys": "win+right"},
        {"icon": "E922", "text": "Maksymalizuj okno", "keys": "win+up"},
        {"icon": "E921", "text": "Minimalizuj okno", "keys": "win+down"},
        {"icon": "E8AD", "text": "Okno na drugi monitor", "keys": "win+shift+right"},
        {"icon": "F5ED", "text": "Widok zadań", "keys": "win+tab"},
        {"icon": "E76B", "text": "Poprzedni pulpit", "keys": "ctrl+win+left"},
        {"icon": "E76C", "text": "Następny pulpit", "keys": "ctrl+win+right"},
        {"icon": "E710", "text": "Nowy pulpit", "keys": "ctrl+win+d"},
    ]),
    ("Rozmowy (Teams)", [
        {"icon": "E720", "text": "Wycisz mikrofon", "keys": "ctrl+shift+m"},
        {"icon": "E714", "text": "Kamera", "keys": "ctrl+shift+o"},
        {"icon": "E778", "text": "Rozłącz", "keys": "ctrl+shift+h"},
    ]),
    ("Okna i system", [
        {"icon": "E7C4", "text": "Poprzednie okno", "keys": "alt+tab"},
        {"icon": "E8BB", "text": "Zamknij okno", "keys": "alt+f4"},
        {"icon": "E7F4", "text": "Pokaż pulpit", "keys": "win+d"},
        {"icon": "E8B7", "text": "Eksplorator plików", "keys": "win+e"},
        {"icon": "camera", "text": "Screenshot", "keys": "win+shift+s"},
        {"icon": "E76E", "text": "Panel emoji", "keys": "win+."},
        {"icon": "E713", "text": "Ustawienia Windows", "keys": "win+i"},
        {"icon": "E9D9", "text": "Menedżer zadań", "keys": "ctrl+shift+esc"},
    ]),
]


DEFAULT_GROUP = "Podstawowa"


def valid_groups(value) -> bool:
    """A non-empty list of {"name": a unique non-empty name, "rows": a list of rows of buttons}."""
    if not isinstance(value, list) or not value:
        return False
    names = []
    for group in value:
        if not isinstance(group, dict) or not isinstance(group.get("name"), str) or not group["name"].strip():
            return False
        rows = group.get("rows")
        if not isinstance(rows, list) or not all(
                isinstance(row, list) and all(isinstance(b, dict) and isinstance(b.get("keys"), str) for b in row)
                for row in rows):
            return False
        names.append(group["name"])
    return len(set(names)) == len(names)


def normalize_groups(groups, rows: list, active: str) -> tuple[list[dict], str]:
    """The groups with the active one holding `rows` (the panel as it is shown), and the active name.
    Without valid groups (an older settings file) the panel becomes the one group there is."""
    if not valid_groups(groups):
        return [{"name": DEFAULT_GROUP, "rows": copy.deepcopy(rows)}], DEFAULT_GROUP
    groups = copy.deepcopy(groups)
    names = [g["name"] for g in groups]
    if active not in names:
        active = names[0]
    for group in groups:
        if group["name"] == active:
            group["rows"] = copy.deepcopy(rows)
    return groups, active


def group_rows(groups: list[dict], name: str) -> list:
    return copy.deepcopy(next((g["rows"] for g in groups if g["name"] == name), []))


def with_rows(groups: list[dict], name: str, rows: list, columns: int | None = None) -> list[dict]:
    """A copy of the groups where `name` holds `rows` (and, if given, is `columns` buttons wide)."""
    out = []
    for g in groups:
        g = copy.deepcopy(g)
        if g["name"] == name:
            g["rows"] = copy.deepcopy(rows)
            if columns is not None:
                g["columns"] = columns
        out.append(g)
    return out


def _copy(panel: list) -> list[list[dict]]:
    return [[dict(item) for item in row] for row in copy.deepcopy(panel) if row]


def remove(panel: list, pos: tuple[int, int]) -> tuple[list, tuple[int, int] | None]:
    """The panel without the item at pos (an emptied row goes too), and the position to select next."""
    rows = _copy(panel)
    r, c = pos
    del rows[r][c]
    if not rows[r]:
        del rows[r]
        if not rows:
            return rows, None
        r = min(r, len(rows) - 1)
        return rows, (r, 0)
    return rows, (r, min(c, len(rows[r]) - 1))


def move(panel: list, pos: tuple[int, int], direction: str,
         per_row: int = MAX_PER_ROW) -> tuple[list, tuple[int, int]]:
    """Move the item at pos one step left, right, up or down. Up and down take it to the row above or
    below, at the same place; past the first or last row a button that is not alone gets a row of its
    own. A full row does not take it. Returns the panel and the item's new position (unchanged if it
    cannot go there)."""
    rows = _copy(panel)
    r, c = pos
    if direction in ("left", "right"):
        to = c + (-1 if direction == "left" else 1)
        if 0 <= to < len(rows[r]):
            rows[r][c], rows[r][to] = rows[r][to], rows[r][c]
            return rows, (r, to)
        return rows, pos
    step = -1 if direction == "up" else 1
    target = r + step
    item = rows[r][c]
    if 0 <= target < len(rows):
        if len(rows[target]) >= per_row:
            return rows, pos
        del rows[r][c]
        at = min(c, len(rows[target]))
        rows[target].insert(at, item)
        if not rows[r]:
            del rows[r]
            target -= 1 if step > 0 else 0
        return rows, (target, at)
    if len(rows[r]) == 1 or len(rows) >= MAX_ROWS:
        return rows, pos
    del rows[r][c]
    if step < 0:
        rows.insert(0, [item])
        return rows, (0, 0)
    rows.append([item])
    return rows, (len(rows) - 1, 0)


def can_add(panel: list, pos: tuple[int, int] | None, new_row: bool, per_row: int = MAX_PER_ROW) -> bool:
    if new_row or not panel:
        return len([row for row in panel if row]) < MAX_ROWS
    r = pos[0] if pos else len(panel) - 1
    return len(panel[r]) < per_row


def add(panel: list, pos: tuple[int, int] | None, item: dict, new_row: bool) -> tuple[list, tuple[int, int]]:
    """Put an item after the selected one (or at the end of the last row), or into a new row under the
    selected row (or at the bottom). Check can_add first."""
    rows = _copy(panel)
    item = {k: v for k, v in item.items() if k in ("icon", "text", "keys")}
    if new_row or not rows:
        at = (pos[0] + 1) if pos else len(rows)
        rows.insert(at, [item])
        return rows, (at, 0)
    r, c = pos if pos else (len(rows) - 1, len(rows[-1]) - 1)
    rows[r].insert(c + 1, item)
    return rows, (r, c + 1)


def combo_label(keys: str) -> str:
    """'ctrl+shift+v' as people write it: Ctrl+Shift+V."""
    names = {"media_play": "Odtwórz/pauza", "media_prev": "Poprzedni utwór", "media_next": "Następny utwór",
             "media_stop": "Stop", "volume_down": "Ciszej", "volume_up": "Głośniej", "volume_mute": "Wycisz",
             "back": "Backspace", "del": "Delete", "pgup": "PgUp", "pgdn": "PgDn", "esc": "Esc",
             "left": "←", "right": "→", "up": "↑", "down": "↓", "space": "Spacja", "ins": "Insert"}
    def one(part: str) -> str:
        if part in names:
            return names[part]
        return part.upper() if len(part) == 1 or (part[0] == "f" and part[1:].isdigit()) else part.capitalize()
    return "+".join(one(part) for part in keys.split("+"))
