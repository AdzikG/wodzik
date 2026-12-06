from wodzik.settings import SHORTCUTS
from wodzik.shortcut_edit import (CATALOG, DEFAULT_GROUP, MAX_PER_ROW, MAX_ROWS, add, can_add, combo_label,
                                  group_rows, move, normalize_groups, remove, valid_groups, with_rows)
from wodzik.ui.keygrid import panel_icon

A, B, C, D = ({"text": t, "keys": t.lower()} for t in "ABCD")


def names(panel):
    return [[item["text"] for item in row] for row in panel]


def test_left_right_swap_within_the_row():
    panel, pos = move([[A, B, C]], (0, 0), "right")
    assert names(panel) == [["B", "A", "C"]] and pos == (0, 1)
    assert move(panel, (0, 0), "left")[1] == (0, 0)                  # already first: stays


def test_up_down_go_to_the_neighbouring_row_and_past_the_edge_to_a_new_one():
    panel, pos = move([[A, B], [C]], (0, 1), "down")
    assert names(panel) == [["A"], ["C", "B"]] and pos == (1, 1)
    panel, pos = move([[A], [C, B]], (0, 0), "down")                 # the emptied row goes
    assert names(panel) == [["A", "C", "B"]] and pos == (0, 0)
    panel, pos = move([[A, B]], (0, 1), "down")                       # past the last row: its own row
    assert names(panel) == [["A"], ["B"]] and pos == (1, 0)
    assert move([[A]], (0, 0), "up")[1] == (0, 0)                     # alone: nowhere to go
    full = [[A, B, C, D], [A]]
    assert move(full, (1, 0), "up")[1] == (1, 0)                      # a full row takes nothing


def test_add_and_remove():
    panel, pos = add([[A, B]], (0, 0), C, new_row=False)
    assert names(panel) == [["A", "C", "B"]] and pos == (0, 1)
    panel, pos = add(panel, (0, 1), D, new_row=True)
    assert names(panel) == [["A", "C", "B"], ["D"]] and pos == (1, 0)
    panel, pos = remove(panel, (1, 0))
    assert names(panel) == [["A", "C", "B"]] and pos == (0, 0)
    assert not can_add([[A, B, C, D]], (0, 0), new_row=False)
    assert not can_add([[A]] * MAX_ROWS, None, new_row=True)


def test_catalog_icons_exist_and_defaults_come_from_it():
    items = [item for _, group in CATALOG for item in group]
    assert len(items) >= 30 and len({i["keys"] for i in items}) == len(items)
    for item in items:
        icon = item.get("icon", "")
        assert not icon or panel_icon(icon).startswith("panel:")   # every one drawn from the panel's set
    keys = {i["keys"] for i in items}
    assert all(i["keys"] in keys for row in SHORTCUTS for i in row)
    assert all(len(row) <= MAX_PER_ROW for row in SHORTCUTS) and len(SHORTCUTS) <= MAX_ROWS


def test_groups_come_from_an_older_panel_and_follow_the_shown_one():
    groups, active = normalize_groups([], [[A]], "")
    assert groups == [{"name": DEFAULT_GROUP, "rows": [[A]]}] and active == DEFAULT_GROUP
    two = [{"name": "Edycja", "rows": [[A]]}, {"name": "Multimedia", "rows": [[B]]}]
    groups, active = normalize_groups(two, [[C]], "Multimedia")      # the panel shown wins for the active one
    assert group_rows(groups, "Multimedia") == [[C]] and group_rows(groups, "Edycja") == [[A]]
    assert normalize_groups(two, [[A]], "nie ma")[1] == "Edycja"
    assert not valid_groups([{"name": "x", "rows": []}, {"name": "x", "rows": []}])   # names are unique
    assert with_rows(two, "Edycja", [[D]])[0]["rows"] == [[D]] and two[0]["rows"] == [[A]]


def test_settings_of_an_older_version_get_one_group(tmp_path):
    import yaml
    from wodzik.settings import Settings
    path = tmp_path / "s.yaml"
    path.write_text(yaml.safe_dump({"shortcuts": [[{"keys": "ctrl+z"}]]}), encoding="utf-8")
    s = Settings(path)
    assert s.get("shortcut_groups") == [{"name": DEFAULT_GROUP, "rows": [[{"keys": "ctrl+z"}]]}]
    s.set("shortcut_groups", s.get("shortcut_groups") + [{"name": "Multimedia", "rows": [[{"keys": "media_play"}]]}])
    s.set("shortcut_group", "Multimedia")
    s.set("shortcuts", [[{"keys": "media_play"}]])
    s.save()
    again = Settings(path)
    assert again.get("shortcut_group") == "Multimedia" and len(again.get("shortcut_groups")) == 2
    # an export of an older version, without groups: its panel goes into the active group
    again.import_data({"shortcuts": [[{"keys": "volume_up"}]]})
    assert group_rows(again.get("shortcut_groups"), "Multimedia") == [[{"keys": "volume_up"}]]


def test_combo_label():
    assert combo_label("ctrl+shift+v") == "Ctrl+Shift+V"
    assert combo_label("win+.") == "Win+." and combo_label("f5") == "F5" and combo_label("ctrl+back") == "Ctrl+Backspace"


def test_rows_longer_than_the_panel_split_in_order_or_do_not_fit():
    from wodzik.shortcut_edit import reflow
    rows = [[{"keys": "a"}, {"keys": "b"}, {"keys": "c"}], [{"keys": "d"}]]
    assert reflow(rows, 2) == [[{"keys": "a"}, {"keys": "b"}], [{"keys": "c"}], [{"keys": "d"}]]
    assert reflow(rows, 3) == rows
    assert reflow(SHORTCUTS, 1) is None   # 19 buttons, 7 rows at most


def test_each_group_has_its_own_width_three_by_default():
    from wodzik.shortcut_edit import group_columns, with_rows
    groups = [{"name": "a", "rows": [[{"keys": "x"}] * 4]}, {"name": "b", "rows": [], "columns": 1},
              {"name": "c", "rows": [], "columns": "?"}, {"name": "d", "rows": [], "columns": 9}]
    assert group_columns(groups, "a") == 3   # an older group: 3 as before, even with a row of 4
    assert group_columns(groups, "b") == 1 and group_columns(groups, "c") == 3 and group_columns(groups, "d") == 4
    assert group_columns(groups, "none") == 3
    changed = with_rows(groups, "b", [[{"keys": "y"}]])
    assert changed[1] == {"name": "b", "rows": [[{"keys": "y"}]], "columns": 1}   # the width stays
    assert with_rows(groups, "a", [], columns=2)[0]["columns"] == 2


def test_a_narrow_panel_takes_no_button_into_a_full_row():
    rows = [[{"keys": "a"}], [{"keys": "b"}]]
    assert not can_add(rows, (0, 0), new_row=False, per_row=1)
    assert can_add(rows, (0, 0), new_row=False, per_row=2)
