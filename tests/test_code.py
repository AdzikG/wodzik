import pytest

from wodzik.engine import code
from wodzik.engine.composer import Composer, TypingOptions
from wodzik.engine.lexicon import Lexicon
from wodzik.engine.personal import PersonalDictionary
from wodzik.engine.predictor import Predictor
from wodzik.output import BufferOutput

PL = [("dobry", 5.5), ("dom", 5.4), ("komentarz", 4.0), ("to", 7.0)]
CODE_OPTIONS = TypingOptions(autocorrect=False, auto_capitalize=False)


@pytest.fixture
def py():
    """A composer typing Python, as the app sets it up for the code mode."""
    predictor = Predictor({"pl": Lexicon(PL)}, "pl")
    predictor.history = PersonalDictionary()
    lang = code.LANGUAGES["python"]
    names = PersonalDictionary(accepts=code.learnable_identifier)
    predictor.set_code(code.lexicon(lang), names)
    composer = Composer(BufferOutput(), predictor, CODE_OPTIONS, predictor.history)
    composer.set_code(lang, names)
    return composer


def typed(composer, text):
    for ch in text:
        composer.space() if ch == " " else composer.type_char(ch)


def test_every_language_has_a_full_symbol_row_and_its_words():
    for lang in code.LANGUAGES.values():
        assert len(lang.symbols) == 14 and len(set(lang.symbols)) == 14, lang.id
        assert lang.style in code.STYLES
        assert len(code.lexicon(lang)) > 80


def test_names_are_joined_in_every_style():
    assert [code.join(["get", "user", "name"], s) for s in code.STYLES] == [
        "get_user_name", "getUserName", "GetUserName", "GET_USER_NAME", "get-user-name"]


def test_comments_and_open_strings_are_prose():
    lang = code.LANGUAGES["python"]
    assert code.in_prose("x = 1  # to jest ", lang)
    assert code.in_prose('print("ala ma ', lang)
    assert not code.in_prose('print("a", ', lang)
    assert not code.in_prose("s = '#' + ", lang)              # a hash inside a string is no comment
    assert code.in_prose("SELECT 1 -- komentarz ", code.LANGUAGES["sql"])


def test_code_words_are_suggested_instead_of_polish(py):
    typed(py, "ret")
    assert py.suggestions()[0][0] == "return"
    assert "dom" not in py.suggestions(15)[0]


def test_a_keyword_gets_its_space_and_a_name_does_not(py):
    typed(py, "ret")
    py.pick("return")
    assert py.out.buffer == "return "
    typed(py, "le")
    py.pick("len")
    typed(py, "(")
    assert py.out.buffer == "return len("        # no space between a name and its bracket


def test_a_dot_is_member_access_not_the_end_of_a_sentence(py):
    typed(py, "sel")
    py.pick("self")
    typed(py, ".")
    assert py.out.buffer == "self." and not py.cap_pending


def test_a_whole_identifier_is_one_word_and_is_learned(py):
    typed(py, "user_id2 ")
    assert py.code_personal.uses == {"user_id2": 1}
    assert py.personal.uses == {}                 # not in the Polish personal dictionary


def test_a_comment_gets_polish_suggestions_and_learns_as_text(py):
    typed(py, "x = 1  # kom")
    assert py.suggestions()[0][0] == "komentarz"
    typed(py, "entarzyk ")
    assert "komentarzyk" in py.personal.uses and not py.code_personal.uses


def test_swiped_name_after_a_dot_gets_no_space(py):
    typed(py, "self.")
    py.swipe(["append"])
    assert py.out.buffer == "self.append"
    py.swipe(["len"])                             # a new word after a name
    assert py.out.buffer == "self.append len"


def test_next_word_after_a_keyword(py):
    typed(py, "import ")
    assert py.suggestions()[0][:3] == ["os", "sys", "re"]


def test_leaving_the_code_mode_restores_text(py):
    py.predictor.set_code(None)
    py.set_code(None)
    typed(py, "do")
    assert py.suggestions()[0][0] in ("dobry", "dom")


@pytest.mark.parametrize("style, name", [("snake", "get_user_name"), ("camel", "getUserName"),
                                         ("pascal", "GetUserName"), ("upper", "GET_USER_NAME"),
                                         ("kebab", "get-user-name")])
def test_typed_words_join_into_one_name(py, style, name):
    py.start_join(style)
    typed(py, "get user name")
    py.type_char("(")                       # a symbol ends the name
    assert py.out.buffer == name + "(" and not py.joining
    assert name in py.code_personal.uses    # learned as one word


def test_a_word_in_progress_becomes_the_first_part_and_space_twice_ends(py):
    typed(py, "max")
    py.start_join("pascal")                 # the next word joins max
    typed(py, "value  x")
    assert py.out.buffer == "MaxValue x" and not py.joining
    py.start_join("snake")
    typed(py, "y")
    assert py.out.buffer == "MaxValue x_y"


def test_picked_and_swiped_words_are_parts_of_the_name(py):
    py.start_join("camel")
    typed(py, "us")
    py.pick("user")                         # the part typed so far is replaced
    py.swipe(["name"])                      # a swiped word is the next part
    assert py.out.buffer == "userName"
    py.end_join()
    assert not py.joining


def test_the_bar_completes_the_current_part_of_the_name(py):
    py.start_join("snake")
    typed(py, "get ret")
    assert py.suggestions()[0][0] == "return"


def test_backspace_back_to_an_earlier_part_and_past_the_start(py):
    py.start_join("snake")
    typed(py, "ab cd")
    for _ in range(3):
        py.backspace()                      # "ab" is left, one part
    typed(py, "x")
    assert py.out.buffer == "abx" and py.joining
    for _ in range(3):
        py.backspace()
    assert not py.joining


def test_code_layout_symbols_operators_git_key_and_no_polish_letters():
    from wodzik.ui import layouts
    lang = code.LANGUAGES["python"]
    rows = layouts.key_rows("letters", polish=False, code_symbols=lang.symbols, style="a_b", space="Python")
    keys = {k.id: k for row in rows for k in row}
    assert len(rows) == 5 and abs(sum(k.width for k in rows[0]) - layouts.ROW_UNITS) < 1e-9
    assert keys["code:="].options[:3] == ("=", "==", "!=")       # hold: the operators
    assert "git" in keys and "voice" not in keys and keys["style"].label == "a_b"
    assert keys["c:a"].alt == "" and keys["space"].label == "Python"


def test_the_strip_has_the_menu_and_the_window_buttons_and_the_autoclick_pause_when_on():
    from wodzik.ui import layouts
    ids = lambda row: [k.id for k in row[0] if k.kind != "spacer"]
    assert ids(layouts.tool_row()) == ["private", "diver", "menu", "minimize", "hide"]
    assert ids(layouts.tool_row(autoclick=True)) == ["autoclick", "private", "diver", "menu", "minimize", "hide"]


def test_the_minimize_button_says_where_it_puts_the_keyboard():
    from wodzik.ui import layouts
    tip = lambda **kw: next(k.tip for k in layouts.tool_row(**kw)[0] if k.id == "minimize")
    assert "pasek zadań" in tip()
    assert "zasobnika" in tip(minimize_to_tray=True)


def test_the_menu_offers_the_modes_switched_on_the_language_toggles_and_settings():
    from wodzik.ui import layouts
    names = [("python", "Python"), ("js", "JS"), ("java", "Java"), ("go", "Go")]
    rows, heights = layouts.menu_rows("pl", "", names, t9_available=True, code_available=True)
    labels = [[k.label for k in row] for row in rows if row[0].kind != "menu_sep"]
    assert labels[:4] == [["Klawiatura"], ["QWERTY", "T9", "</>"], ["Język słownika"], ["PL", "EN", "PL+EN"]]
    assert labels[4:] == [["Zablokuj rozmiar"], ["Panel skrótów"], ["Wszystkie ustawienia"]]   # private: on the strip
    assert [row[0].kind for row in rows].count("menu_sep") == 2   # lines before the toggles and the settings
    assert all(row[0].svg for row in rows[-5:] if row[0].kind == "tool")   # every item has its icon
    assert len(heights) == len(rows) and heights[0] < 1
    assert all(abs(sum(k.width for k in row) - 3) < 1e-9 for row in rows)   # every row is as wide
    only, _ = layouts.menu_rows("en", "", names, t9_available=False, code_available=False)
    assert only[0][0].label == "Język słownika"   # one mode: nothing to choose
    code, _ = layouts.menu_rows("pl", "python", names, t9_available=False, code_available=True)
    assert [k.label for k in code[3]] == ["Python", "JS", "Java"] and [k.label for k in code[4]] == ["Go"]
    assert code[3][0].kind == "codelang" and code[3][0].value == "python"


def test_comments_in_code_get_polish_and_english(py):
    py.predictor.lexicons["en"] = Lexicon([("komentarz", 3.0), ("comment", 5.0)])
    py.predictor.set_mode("pl")
    typed(py, "# com")
    assert py.suggestions()[0][0] == "comment"


def test_git_commands_are_macros_that_run_or_wait():
    from wodzik.engine.macros import parse
    runs = dict(code.GIT_COMMANDS)
    assert runs["status"].endswith("{enter}") and not runs["switch -c"].endswith("{enter}")
    assert parse(runs["commit -m"])[-1] == ("combo", ["left"])   # the caret lands between the quotes
    assert not any("reset --hard" in text or "push --force" in text for _, text in code.GIT_COMMANDS)
    # only the commands that just show something run at once; the rest wait for the user's Enter
    assert [label for label, text in code.GIT_COMMANDS if text.endswith("{enter}")] == list(code.GIT_SHOWS_ONLY)
