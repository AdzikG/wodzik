"""T9 has its own digits, symbol and smiley layers in the width of its grid: the window keeps its width."""
from wodzik.ui import layouts


def test_every_t9_layer_and_page_is_as_wide_as_the_t9_grid_with_the_fixed_keys_in_place():
    for layer in ("sym1", "sym2", "emoji", "emoticons"):
        for page in range(layouts.t9_pages(layer)):
            rows = layouts.key_rows(layer, polish=True, t9=True, language="pl", page=page)
            assert len(rows) == 4
            for row in rows:
                assert abs(sum(k.width for k in row) - layouts.T9_UNITS) < 1e-9, (layer, page)
            assert [rows[0][0].id, rows[0][-1].id, rows[1][0].id, rows[1][-1].id] == ["esc", "back", "tab", "enter"]
            chars = [k.id for row in rows for k in row if k.kind == "char"]
            assert len(chars) == len(set(chars)), (layer, page)


def test_pages_hold_every_symbol_and_smiley_once_and_the_page_key_counts_them():
    shown = []
    for page in range(layouts.t9_pages("sym2")):
        rows = layouts.key_rows("sym2", polish=True, t9=True, page=page)
        shown += [k.value for row in rows[:3] for k in row if k.kind == "char"]
        assert rows[2][0].label == f"{page + 1}/{layouts.t9_pages('sym2')}"
    assert shown == list("".join(layouts.T9_SYMBOL_PAGES))
    smileys = [k.value for page in range(layouts.t9_pages("emoji"))
               for row in layouts.key_rows("emoji", polish=True, t9=True, page=page)[:3] for k in row if k.kind == "char"]
    assert smileys == [s for row in layouts._SMILEYS["emoji"] for s in row.split()]


def test_the_space_bar_knows_its_language_in_short_for_a_narrow_space_with_gesture_hints():
    space = next(k for row in layouts.key_rows("letters", polish=True, t9=True, language="pl+en") for k in row
                 if k.id == "space")
    assert (space.label, space.short) == ("Polski + English", "PL + EN")
    code = next(k for row in layouts.key_rows("letters", polish=False, language="pl", space="Python") for k in row
                if k.id == "space")
    assert code.short == ""   # a code language keeps its name


def test_the_t9_digits_are_a_keypad_with_comma_point_and_plus():
    rows = layouts.key_rows("sym1", polish=True, t9=True)
    values = [k.value for row in rows[:3] for k in row if k.kind == "char"]
    assert values == list("123,456.7890+")
    assert rows[3][0].id == "mod:ctrl" and rows[3][2].value == "letters"   # Ctrl in the corner, ABC back to the letters
