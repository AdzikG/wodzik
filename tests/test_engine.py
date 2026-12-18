import math

import pytest

from wodzik.engine.composer import Composer, TypingOptions
from wodzik.engine.keyboard import LOCKED, OFF, ONCE, KeyboardLogic
from wodzik.engine.lexicon import Lexicon
from wodzik.engine.predictor import Predictor
from wodzik.engine.textutil import NEIGHBORS, START, context_of, fold, match_case, respects_diacritics
from wodzik.output import BufferOutput

PL = [("że", 6.9), ("ze", 6.1), ("żeby", 5.9), ("późno", 4.8), ("żółw", 3.5), ("żółwia", 3.0), ("dobry", 5.5),
      ("dobrze", 6.2), ("dom", 5.4), ("domu", 5.6), ("domem", 4.6), ("to", 7.0), ("Warszawa", 5.0),
      ("laska", 4.0), ("łaska", 4.2)]
EN = [("the", 7.7), ("that", 7.1), ("this", 7.0), ("I", 7.1), ("I'm", 6.3), ("don't", 6.3), ("to", 7.4)]


@pytest.fixture
def predictor():
    return Predictor({"pl": Lexicon(PL), "en": Lexicon(EN)}, "pl")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


@pytest.fixture
def kb(predictor):
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(out, predictor, TypingOptions()), Clock())
    logic.buffer = lambda: out.buffer
    return logic


def typed(kb, text):
    for ch in text:
        kb.key("space") if ch == " " else kb.char(ch)
    return kb.out.buffer


# --- e-mail and web addresses ----------------------------------------------------

ADDRESS_WORDS = [("Gmail", 3.0), ("com", 4.0), ("pl", 5.0), ("test", 4.5), ("Onet", 3.5), ("napisz", 4.0)]


def address_kb():
    from wodzik.engine.personal import PersonalDictionary
    out = BufferOutput()
    predictor = Predictor({"pl": Lexicon(ADDRESS_WORDS)}, "pl")
    personal = PersonalDictionary()
    logic = KeyboardLogic(out, Composer(out, predictor, TypingOptions(), personal), Clock())
    return logic, personal


def test_an_email_address_is_typed_as_is_and_learned_whole():
    kb, personal = address_kb()
    assert typed(kb, "test@gmail.com ") == "test@gmail.com "   # not Gmail, not .Com
    assert "test@gmail.com" in personal.uses and "gmail" not in personal.uses


def test_a_web_address_keeps_its_dots_and_a_sentence_after_it_still_starts_with_a_capital():
    kb, personal = address_kb()
    assert typed(kb, "www.onet.pl ") == "www.onet.pl "
    assert typed(kb, "napisz. test") == "www.onet.pl napisz. Test"
    assert not personal.uses.get("www.onet.pl")


def test_a_sentence_ending_after_an_address_is_not_learned_with_it():
    kb, personal = address_kb()
    typed(kb, "test@gmail.com. ")
    assert "test@gmail.com" in personal.uses


def test_a_swiped_part_of_an_address_is_lowercase_and_has_no_spaces():
    kb, _ = address_kb()
    typed(kb, "test@")
    kb.composer.swipe(["Gmail"])
    assert kb.out.buffer == "test@gmail"
    typed(kb, ".")
    kb.composer.swipe(["com"])
    assert kb.out.buffer == "test@gmail.com"


def test_the_add_button_offers_the_whole_address():
    kb, personal = address_kb()
    typed(kb, "ala@poczta.pl ")
    assert kb.composer.addable_word() == "ala@poczta.pl"
    kb.composer.add_word()
    assert personal.uses["ala@poczta.pl"] >= 1


def test_a_domain_or_a_file_name_without_www_stays_as_typed_and_teaches_nothing():
    kb, personal = address_kb()
    assert typed(kb, "onet.pl ") == "onet.pl "   # Onet. from the correction at the dot comes back
    assert typed(kb, "raport.pdf ") == "onet.pl raport.pdf "
    assert not personal.uses


def test_no_capital_after_an_abbreviation_or_right_after_a_dot():
    kb, _ = address_kb()
    assert typed(kb, "np. test m.in. test") == "np. test m.in. test"
    assert typed(kb, " co?test") == "np. test m.in. test co?test"
    assert typed(kb, " test. test") == "np. test m.in. test co?test test. Test"


def test_only_real_addresses_are_learnable():
    from wodzik.engine.personal import learnable
    assert learnable("test@gmail.com") and learnable("jan.kowalski+news@firma.com.pl")
    assert not learnable("test@") and not learnable("test@gmail") and not learnable("@gmail.com")
    assert not learnable("a" * 60 + "@b.pl")


# --- text helpers ---------------------------------------------------------------

def test_fold_strips_diacritics_and_apostrophes():
    assert fold("Żółw") == "zolw"
    assert fold("don't") == "dont"


def test_neighbors_follow_qwerty_geometry():
    assert set(NEIGHBORS["a"]) == set("qwsz")
    assert "t" in NEIGHBORS["y"] and "p" not in NEIGHBORS["a"]


def test_match_case():
    assert match_case("Zo", "żółw") == "Żółw"
    assert match_case("ZO", "żółw") == "ŻÓŁW"
    assert match_case("wa", "Warszawa") == "Warszawa"


def test_explicit_diacritic_must_be_kept():
    assert respects_diacritics("ł", "łaska")
    assert not respects_diacritics("ł", "laska")


# --- predictor --------------------------------------------------------------------

def test_completion_restores_diacritics(predictor):
    assert predictor.suggest("zol")[:2] == ["żółw", "żółwia"]


def test_exact_length_word_ranks_before_completions(predictor):
    assert predictor.suggest("dom")[0] == "dom"
    assert predictor.suggest("ze")[:2] == ["że", "ze"]


def test_suggestions_follow_typed_case(predictor):
    assert predictor.suggest("Dob")[0] == "Dobrze"


def test_explicit_diacritic_filters_candidates(predictor):
    assert predictor.suggest("ł") == ["łaska"]


def test_autocorrect_only_for_unknown_words(predictor):
    assert predictor.autocorrect("pozno") == "późno"
    assert predictor.autocorrect("ze") is None           # a real word stays
    assert predictor.autocorrect("dobrt") is None        # a look-alike is offered, never forced
    assert "dobry" in predictor.suggest("dobrt")
    assert predictor.autocorrect("warszawa") == "Warszawa"
    assert predictor.autocorrect("kowalczyk") is None    # unknown, nothing close


@pytest.mark.parametrize("typed", ["odfpo", "odpi", "opdow", "odpwi"])  # extra, neighbour, swapped, missing
def test_one_slip_in_the_prefix_still_finds_the_word(typed):
    predictor = Predictor({"pl": Lexicon(PL + [("odpowiedź", 5.0), ("od", 6.8)])}, "pl")
    assert "odpowiedź" in predictor.suggest(typed)


def test_literal_matches_rank_before_slip_corrections(predictor):
    assert predictor.suggest("dom")[:3] == ["dom", "domu", "domem"]


@pytest.mark.parametrize("typed", ["odfpowoe", "ospowiefz", "dopowidz"])
def test_two_slips_in_the_prefix_still_find_the_word(typed):
    predictor = Predictor({"pl": Lexicon(PL + [("odpowiedź", 5.0), ("od", 6.8)])}, "pl")
    assert "odpowiedź" in predictor.suggest(typed)


def with_bigrams(entries, pairs):
    """Lexicon with follower probabilities given as {context: {word: probability}}."""
    lex = Lexicon(entries)
    offsets, successors, logp = [0], [], []
    for context in lex.words + [START]:
        for word, p in sorted(pairs.get(context, {}).items(), key=lambda kv: -kv[1]):
            successors.append(lex.words.index(word))
            logp.append(math.log10(p))
        offsets.append(len(successors))
    lex.set_bigrams(offsets, successors, logp)
    return lex


@pytest.fixture
def contextual():
    pairs = {"dzień": {"dobry": 0.6, "to": 0.1}, START: {"to": 0.2, "dobrze": 0.1}, "to": {"dobrze": 0.3}}
    return Predictor({"pl": with_bigrams(PL + [("dzień", 5.6)], pairs)}, "pl")


def test_next_word_after_a_word_and_at_sentence_start(contextual):
    assert contextual.suggest("", context="dzień") == ["dobry", "to"]
    assert contextual.suggest("", context=START) == ["to", "dobrze"]
    assert contextual.suggest("", context=None) == []
    assert contextual.suggest("", context="Dzień") == ["dobry", "to"]


def test_context_reorders_completions(contextual):
    assert contextual.suggest("do")[0] == "dobrze"                      # more frequent overall
    assert contextual.suggest("do", context="dzień")[0] == "dobry"      # but "dzień dobry"


def test_context_extraction():
    assert context_of("") == START
    assert context_of("Dobrze. ") == START
    assert context_of("dzień ") == "dzień"
    assert context_of("wiem, ") == "wiem"
    assert context_of("mam 5 ") is None


def test_composer_offers_next_word_and_chains_picks(contextual):
    out = BufferOutput()
    composer = Composer(out, contextual, TypingOptions())
    assert composer.suggestions(capitalize=True)[0] == ["To", "Dobrze"]
    composer.pick("To")
    assert composer.suggestions()[0] == ["dobrze"]
    composer.pick("dobrze")
    assert out.buffer == "To dobrze "
    composer.options = TypingOptions(next_word=False)
    assert composer.suggestions()[0] == []


def test_language_modes(predictor):
    assert predictor.suggest("th") == []
    predictor.set_mode("en")
    assert predictor.suggest("th")[0] == "the"
    assert predictor.autocorrect("i") == "I"
    assert predictor.autocorrect("dont") == "don't"
    predictor.set_mode("pl+en")
    assert "żółw" in predictor.suggest("zo") and "the" in predictor.suggest("th")


def test_presorted_file_order_matches_fold_order():
    lex = Lexicon(PL)
    assert lex.folds == sorted(lex.folds)
    assert Lexicon(list(zip(lex.words, map(float, lex.zipf))), presorted=True).folds == lex.folds


# --- composer and keyboard logic ---------------------------------------------------

def test_space_autocorrects_and_backspace_reverts(kb):
    assert typed(kb, "pozno ") == "późno "
    kb.key("back")
    assert kb.out.buffer == "pozno "
    kb.key("back")
    assert kb.out.buffer == "pozno"


def test_pick_replaces_prefix_and_adds_space(kb):
    typed(kb, "zol")
    kb.pick("żółw")
    assert kb.out.buffer == "żółw "
    kb.key("space")                       # the automatic space is not doubled
    assert kb.out.buffer == "żółw "


def test_period_after_pick_removes_auto_space_and_capitalizes(kb):
    typed(kb, "do")
    kb.pick("dobrze")
    kb.char(".")
    assert kb.out.buffer == "dobrze. "
    assert kb.uppercase
    typed(kb, "to")
    assert kb.out.buffer == "dobrze. To"


def test_shift_click_cancels_automatic_capital(kb):
    typed(kb, "to.")
    kb.toggle_mod("shift")
    assert typed(kb, " to") == "to. to"


def test_backspace_into_previous_word_resumes_it(kb):
    typed(kb, "dom ")
    kb.key("back")
    assert kb.composer.word == "dom"


def test_options_disable_automation(kb):
    kb.composer.options = TypingOptions(autocorrect=False, auto_space=False, auto_capitalize=False)
    assert typed(kb, "pozno. to") == "pozno. to"
    kb.pick("to")
    assert kb.out.buffer == "pozno. to"


def test_shift_once_then_lock(kb):
    kb.toggle_mod("shift")
    assert kb.mods["shift"] == ONCE
    assert typed(kb, "ab") == "Ab"
    kb.clock.now += 1.0
    kb.toggle_mod("shift")
    kb.clock.now += 0.2
    kb.toggle_mod("shift")
    assert kb.mods["shift"] == LOCKED
    assert typed(kb, "cd") == "AbCD"
    kb.toggle_mod("shift")
    assert kb.mods["shift"] == OFF


def test_double_click_locks_shift_whatever_its_state(kb):
    typed(kb, "to.")
    kb.toggle_mod("shift")          # the automatic capital cancelled...
    kb.clock.now += 0.2
    kb.toggle_mod("shift")          # ...and locked by the second click
    assert kb.mods["shift"] == LOCKED and typed(kb, " ab") == "to. AB"
    kb.clock.now += 0.2
    kb.toggle_mod("shift")          # a quick click on the locked key unlocks it
    assert kb.mods["shift"] == OFF
    kb.clock.now += 1.0
    kb.toggle_mod("shift")          # Shift on for one letter, then a double click: off, then locked
    kb.clock.now += 1.0
    kb.toggle_mod("shift")
    kb.clock.now += 0.2
    kb.toggle_mod("shift")
    assert kb.mods["shift"] == LOCKED


def test_letter_between_two_quick_shift_clicks_is_no_double_click(kb):
    kb.toggle_mod("shift")
    typed(kb, "a")                  # used up the Shift
    kb.toggle_mod("shift")
    assert kb.mods["shift"] == ONCE


def test_hold_locks_modifier(kb):
    typed(kb, "to.")
    kb.lock_mod("shift")
    assert kb.mods["shift"] == LOCKED and not kb.composer.cap_pending
    kb.toggle_mod("shift")
    assert kb.mods["shift"] == OFF


def test_slow_second_click_turns_modifier_off(kb):
    kb.toggle_mod("ctrl")
    kb.clock.now += 1.0
    kb.toggle_mod("ctrl")
    assert kb.mods["ctrl"] == OFF


def test_sticky_ctrl_sends_combo_and_releases(kb):
    typed(kb, "dom")
    kb.toggle_mod("ctrl")
    kb.char("c")
    assert kb.out.combos == [["ctrl", "c"]]
    assert kb.out.buffer == "dom" and kb.mods["ctrl"] == OFF
    assert kb.out.held == []


def test_active_ctrl_is_held_down_until_switched_off(kb):
    kb.toggle_mod("ctrl")
    assert kb.out.held == ["ctrl"]  # mouse clicks in other windows are Ctrl+clicks now
    kb.clock.now += 1.0
    kb.toggle_mod("ctrl")
    assert kb.out.held == [] and kb.out.combos == []


def test_locked_ctrl_stays_down_between_shortcuts(kb):
    kb.toggle_mod("ctrl")
    kb.toggle_mod("ctrl")
    kb.char("c")
    kb.combo(["ctrl", "v"])
    assert kb.out.combos == [["ctrl", "c"], ["ctrl", "v"]] and kb.out.held == ["ctrl"]
    kb.release_all()
    assert kb.out.held == [] and kb.mods["ctrl"] == OFF


def test_alt_types_the_alternative_character_once(kb):
    kb.toggle_mod("alt")
    assert kb.alt_chars and kb.out.held == []
    kb.char("n", alt="ń")
    kb.char("n", alt="ń")
    assert kb.out.buffer == "ńn" and kb.mods["alt"] == OFF and kb.out.combos == []


def test_alt_with_a_key_without_alternative_is_a_shortcut(kb):
    kb.toggle_mod("alt")
    kb.char("f")
    assert kb.out.combos == [["alt", "f"]] and kb.out.buffer == ""


def test_ctrl_alt_is_a_shortcut_not_an_alternative(kb):
    kb.toggle_mod("ctrl")
    kb.toggle_mod("alt")
    assert not kb.alt_chars
    kb.char("n", alt="ń")
    assert kb.out.combos == [["ctrl", "alt", "n"]]


def test_macro_parsing():
    from wodzik.engine.macros import parse
    assert parse("Cześć{enter}{shift+tab}x") == [("text", "Cześć"), ("combo", ["enter"]),
                                                 ("combo", ["shift", "tab"]), ("text", "x")]
    assert parse("{tab 2}{pause 300}") == [("combo", ["tab"]), ("combo", ["tab"]), ("pause", 300)]
    assert parse("{{a}} {nie klawisz} {ctrl+c") == [("text", "{a} {nie klawisz} {ctrl+c")]
    assert parse("") == []


def test_macro_entries_accept_named_and_bare_forms():
    from wodzik.engine.macros import entries
    raw = {"a": {"name": " Podpis ", "text": "Jan"}, "b": "sam tekst", "c": {"name": "pusty", "text": ""}, "d": None}
    assert entries(raw) == {"a": ("Podpis", "Jan"), "b": ("", "sam tekst")}
    assert entries(None) == {}


def test_shortcut_rows_fill_the_panel_equally():
    from wodzik.ui.layouts import shortcut_rows
    rows = shortcut_rows([[{"keys": "a"}, {"keys": "b"}, {"keys": "c"}],
                          [{"keys": "home", "width": 1.5}, {"keys": "end"}],   # an old width: ignored
                          [{"keys": "del"}]])
    assert all(sum(k.width for k in r) == 3 for r in rows)
    assert [k.width for k in rows[1]] == [1.5, 1.5] and rows[2][0].width == 3
    assert len(rows) == 5 and not any(k.enabled for r in rows[3:] for k in r)   # filled up with empty rows


def test_media_buttons_repeat_only_for_volume_and_keep_the_typed_text(kb):
    from wodzik.ui.layouts import shortcut_rows
    row = shortcut_rows([[{"text": "Odtwórz / pauza", "keys": "media_play"}, {"text": "Głośniej", "keys": "volume_up"},
                          {"text": "W lewo", "keys": "left"}]])[0]
    assert [k.repeat for k in row] == [False, True, True]
    assert row[0].tip == "Odtwórz / pauza" and row[2].tip == "W lewo (←)"
    typed(kb, "dom")
    kb.combo(["media_play"])
    assert kb.out.combos[-1] == ["media_play"] and kb.composer.text == "dom"   # the context stays
    kb.combo(["left"])
    assert kb.composer.text == ""                                               # the caret moved


def test_macro_panel_shows_a_heading_and_the_first_five_macros_without_scrolling():
    from wodzik.ui.layouts import MACRO_HEAD, MACRO_SHOWN, macro_rows
    many = {ch: (f"makro {ch}", "x") for ch in "abcdefghijk"}
    rows, heights = macro_rows(many, recent=True)
    assert rows[0][0].label == "OSTATNIO UŻYTE" and heights == [MACRO_HEAD] + [1.0] * MACRO_SHOWN
    assert [r[0].value for r in rows[1:]] == list("abcde")
    rows, _ = macro_rows({"a": ("", "Dzień  dobry")})
    assert rows[0][0].label == "MAKRA" and rows[1][0].label.endswith("Dzień dobry")
    assert len(rows) == 1 + MACRO_SHOWN and not rows[-1][0].enabled
    assert not rows[1][0].tip   # the panel shows names, no tooltips; Fn+letter keys tip the whole name


def test_with_fn_a_letter_key_tips_the_whole_name_of_its_macro():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    from wodzik.ui import layouts
    from wodzik.ui.keygrid import KeyGrid
    from wodzik.ui.theme import build_theme
    QApplication.instance() or QApplication([])
    grid = KeyGrid(build_theme("dark"))
    grid.set_rows(layouts.key_rows("letters", polish=True))
    a = next(k for _, k in grid._cells if k.id == "c:a")
    assert grid._tip_of(a) == ""
    grid.set_states({}, False, False, {"a": "Podpis służbowy z pełnym adresem firmy"}, None, False)
    assert grid._tip_of(a) == "Podpis służbowy z pełnym adresem firmy"
    grid.deleteLater()


def test_fn_macro_types_text_and_keys_then_releases_fn(kb):
    from wodzik.engine.macros import parse
    typed(kb, "to")
    kb.toggle_mod("fn")
    assert kb.fn_active and kb.out.held == []
    kb.run_macro(parse(" jest{tab}{ctrl+a}"))
    assert kb.out.buffer == "to jest" and kb.out.combos == [["tab"], ["ctrl", "a"]]
    assert not kb.fn_active and kb.composer.text == ""


def test_fn_does_not_turn_keys_into_shortcuts(kb):
    kb.toggle_mod("fn")
    kb.key("f5")
    assert kb.out.combos == [["f5"]] and not kb.fn_active


def test_emoticon_is_typed_as_it_is_at_sentence_start(kb):
    typed(kb, "to.")
    kb.key("space")
    kb.char("xD")
    kb.char(":)")
    assert kb.out.buffer == "to. xD:)"


def test_shift_is_never_held_down(kb):
    kb.toggle_mod("shift")
    assert kb.out.held == []
    assert kb.composer.text == ""         # context dropped after a shortcut


def test_shortcut_button_includes_sticky_shift(kb):
    kb.toggle_mod("shift")
    kb.combo(["end"])
    assert kb.out.combos == [["shift", "end"]]
    kb.combo(["ctrl", "c"])
    assert kb.out.combos[-1] == ["ctrl", "c"]


def test_shift_enter_reaches_the_application(kb):
    typed(kb, "to")
    kb.toggle_mod("shift")
    kb.key("enter")                       # a line break in a chat where Enter sends
    assert kb.out.combos == [["shift", "enter"]] and kb.out.buffer == "to"
    assert kb.mods["shift"] == OFF and kb.composer.text == "to\n"
    kb.key("enter")
    assert kb.out.buffer == "to\n"        # without Shift: a plain Enter again


def test_word_backspace_click_is_one_character_even_after_a_swipe(kb):
    kb.word_backspace = True
    typed(kb, "to ")
    kb.swipe(["dom"])
    kb.key("back")
    assert kb.out.buffer == "to dom"      # the automatic space, not the whole word
    kb.word_backspace = False
    kb.swipe(["domu"])
    kb.key("back")
    assert kb.out.buffer == "to dom "     # the usual mode: the whole swiped word goes


def test_hold_on_backspace_deletes_words_one_by_one(kb):
    typed(kb, "to dom, że ")
    kb.key("back_word")
    assert kb.out.buffer == "to dom, "    # the word with the space after it
    kb.key("back_word")
    assert kb.out.buffer == "to dom"      # a punctuation mark goes alone
    kb.key("back_word")
    kb.key("back_word")
    assert kb.out.buffer == "" and kb.out.combos == []
    kb.key("back_word")                   # nothing known before the caret: the application decides
    assert kb.out.combos == [["ctrl", "back"]]


def test_word_backspace_layout():
    from wodzik.ui.layouts import key_rows
    plain = next(k for row in key_rows("letters", True) for k in row if k.id == "back")
    words = next(k for row in key_rows("letters", True, word_backspace=True) for k in row if k.id == "back")
    t9 = next(k for row in key_rows("letters", True, t9=True, word_backspace=True) for k in row if k.id == "back")
    assert plain.repeat and not plain.hold_value
    assert not words.repeat and words.hold_value == "back_word" and t9.hold_value == "back_word"


def test_locked_shift_does_not_turn_space_into_a_combo(kb):
    kb.toggle_mod("shift")
    kb.toggle_mod("shift")
    assert typed(kb, "to to") == "TO TO"
    assert kb.out.combos == []


# --- swipe ----------------------------------------------------------------------

def ideal_path(word):
    from wodzik.engine.swipe import path_key, qwerty_centers
    centers = qwerty_centers()
    return [centers[ch] for ch in path_key(fold(word))]


def test_path_key_folds_and_collapses_repeats():
    from wodzik.engine.swipe import path_key
    assert path_key(fold("Żółw")) == "zolw"
    assert path_key(fold("zoo")) == "zo" and path_key(fold("don't")) == "dont"


def test_swipe_decodes_the_ideal_path_of_a_word(predictor):
    from wodzik.engine.swipe import SwipeDecoder
    decoder = SwipeDecoder(predictor)
    assert decoder.decode(ideal_path("dobrze"))[0] == "dobrze"
    assert decoder.decode(ideal_path("żółw"))[0] == "żółw"
    assert decoder.decode(ideal_path("domem"))[0] == "domem"
    assert decoder.decode([(1.0, 1.0), (1.1, 1.0)]) == []  # too short to be a swipe


def test_swipe_prefers_the_word_that_fits_the_context(contextual):
    from wodzik.engine.swipe import SwipeDecoder
    decoder = SwipeDecoder(contextual)
    path = ideal_path("dobry")
    slightly_off = [(x + 0.15, y + 0.1) for x, y in path]
    assert decoder.decode(slightly_off, context="dzień")[0] == "dobry"


def test_swipe_types_the_first_word_and_offers_the_rest(kb):
    typed(kb, "to")
    kb.swipe(["dom", "domu", "domem"])
    assert kb.out.buffer == "to dom "
    assert kb.composer.suggestions()[0] == ["domu", "domem"]
    kb.pick("domem")
    assert kb.out.buffer == "to domem "
    after = kb.composer.suggestions()[0]
    assert "domu" not in after and "dom" not in after   # the choice is made: only guesses of the next word
    assert kb.composer.suggestions()[0] == kb.composer.predictor.suggest("", 5, "domem")
    kb.char(".")
    assert kb.out.buffer == "to domem. "


def test_picked_reading_is_followed_by_next_word_guesses_only(contextual):
    out = BufferOutput()
    composer = Composer(out, contextual, TypingOptions())
    composer.swipe(["dom", "dzień", "domu"])
    assert composer.suggestions()[0][:2] == ["dzień", "domu"]      # the other readings first
    composer.pick("dzień")
    assert out.buffer == "dzień " and composer.suggestions()[0] == ["dobry", "to"]   # "dzień dobry"


def test_backspace_after_picking_another_reading_removes_the_whole_word(kb):
    typed(kb, "to")
    kb.swipe(["dom", "domu"])
    kb.pick("domu")
    kb.key("back")
    assert kb.out.buffer == "to "


def test_one_letter_word_after_a_swipe_without_automatic_spaces(kb):
    kb.composer.options = TypingOptions(auto_space=False)
    kb.swipe(["dobrze"])
    assert kb.out.buffer == "dobrze"
    kb.char("z")                     # "z" is a word: a new one
    assert kb.out.buffer == "dobrze z"
    kb.swipe(["dom"])
    kb.char("u")                     # dom + u = domu, a known word: an ending
    assert kb.out.buffer == "dobrze z domu"
    kb.swipe(["dom"])
    kb.char("x")                     # not a word by itself: stuck to the swiped word as before
    assert kb.out.buffer == "dobrze z domu domx"
    kb.swipe(["dom"])
    kb.char("5")                     # a number: a new word too
    kb.char("0")
    assert kb.out.buffer == "dobrze z domu domx dom 50"


def test_backspace_after_a_swipe_removes_the_whole_word(kb):
    kb.swipe(["dobrze"])
    kb.swipe(["dom"])
    assert kb.out.buffer == "dobrze dom "
    kb.key("back")
    assert kb.out.buffer == "dobrze "
    kb.key("back")
    assert kb.out.buffer == "dobrze"


def test_swipe_starts_a_sentence_with_a_capital(kb):
    typed(kb, "to.")
    kb.swipe(["dom", "domu"])
    assert kb.out.buffer == "to. Dom " and kb.composer.suggestions()[0] == ["Domu"]


def test_swipe_is_ignored_with_a_shortcut_modifier(kb):
    kb.toggle_mod("ctrl")
    kb.swipe(["dom"])
    assert kb.out.buffer == "" and kb.out.combos == []


# --- personal dictionary ----------------------------------------------------------

@pytest.fixture
def learning(predictor):
    from wodzik.engine.personal import PersonalDictionary
    out = BufferOutput()
    personal = PersonalDictionary()
    personal.on_change = lambda: predictor.set_personal(personal.lexicon(), personal.pending())
    predictor.history = personal
    logic = KeyboardLogic(out, Composer(out, predictor, TypingOptions(), personal), Clock())
    logic.personal = personal
    return logic


def test_new_word_is_suggested_from_its_second_use(learning):
    typed(learning, "to wodzik ")
    assert learning.personal.uses == {"wodzik": 1}
    assert "wodzik" not in learning.composer.predictor.suggest("wodz")
    typed(learning, "wodzik ")
    assert learning.composer.predictor.suggest("wodz") == ["wodzik"]
    typed(learning, "dom ")
    assert "dom" not in learning.personal.uses  # dictionary words are not recorded


def test_an_abbreviation_in_capitals_is_kept_and_can_be_added(learning):
    predictor = learning.composer.predictor
    assert predictor.autocorrect("ZOLW") is None and predictor.autocorrect("zolw") == "żółw"
    typed(learning, "to ZOLW ")   # SLA must not become ŚLĄ
    assert learning.out.buffer == "to ZOLW "
    assert learning.composer.addable_word() == "ZOLW"
    learning.composer.add_word()
    assert learning.personal.uses["ZOLW"] >= 2


@pytest.fixture
def after_wiem(learning):
    """A keyboard whose language model knows "wiem, że" and "kot ze"."""
    predictor = learning.composer.predictor
    words = PL + [("wiem", 6.0), ("kot", 5.0)]
    predictor.lexicons["pl"] = with_bigrams(words, {"wiem": {"że": 0.4, "ze": 0.001}, "kot": {"ze": 0.2}})
    predictor.set_mode("pl")
    return learning


def test_space_adds_polish_letters_to_a_known_word_when_the_context_says_so(after_wiem):
    composer = after_wiem.composer
    typed(after_wiem, "wiem, ze")
    assert composer.suggestions()[1] == "że"             # the bar shows what Space will do
    typed(after_wiem, " ")
    assert after_wiem.out.buffer == "wiem, że "
    assert after_wiem.personal.pairs["wiem"] == {"że": 1}
    after_wiem.key("back")                               # it was meant after all
    assert after_wiem.out.buffer == "wiem, ze "
    assert after_wiem.personal.pairs["wiem"] == {"ze": 1}
    assert typed(after_wiem, "wiem, ze ") == "wiem, ze wiem, ze "   # ... and is not changed there again


def test_a_known_word_stays_without_a_clear_context(after_wiem):
    assert typed(after_wiem, "kot ze ") == "kot ze "
    assert typed(after_wiem, "to laska ") == "kot ze to laska "
    assert typed(after_wiem, "wiem ZE ").endswith("wiem ZE ")


def test_a_picked_or_swiped_word_keeps_its_letters(after_wiem):
    composer = after_wiem.composer
    composer.options.auto_space = False                  # so that Space is clicked right after the word
    typed(after_wiem, "wiem ze")
    composer.pick("ze")
    assert typed(after_wiem, " ") == "wiem ze "
    typed(after_wiem, "wiem ")
    composer.swipe(["ze"])
    assert typed(after_wiem, " ") == "wiem ze wiem ze "


def test_no_polish_letters_from_the_context_with_autocorrect_off(after_wiem):
    after_wiem.composer.options.autocorrect = False
    assert typed(after_wiem, "wiem ze ") == "wiem ze "


def test_the_bar_offers_the_word_as_typed_after_an_autocorrect(learning):
    composer = learning.composer
    typed(learning, "to zolw ")
    assert learning.out.buffer == "to żółw "
    assert composer.correction_undo() == "zolw"
    composer.undo_correction()
    assert learning.out.buffer == "to zolw "
    assert composer.correction_undo() is None
    typed(learning, "zolw ")   # in the personal dictionary now: no longer corrected
    assert learning.out.buffer == "to zolw zolw "
    typed(learning, "pozno a")   # the offer goes once something else is typed
    assert composer.correction_undo() is None


def test_rare_dictionary_word_is_lifted_by_use(learning):
    predictor = learning.composer.predictor
    assert predictor.suggest("żół")[0] == "żółw"
    typed(learning, "to żółwia żółwia ")         # rarer than żółw in the dictionary, but this user's word
    assert predictor.suggest("żół")[0] == "żółwia"
    lexicon = learning.personal.lexicon()
    typed(learning, "żółwia ")
    assert learning.personal.lexicon() is lexicon   # same rank: the indexes built on it are kept
    typed(learning, "żółwia ")
    assert learning.personal.lexicon() is not lexicon


def test_corrected_swipe_is_not_learned(learning):
    typed(learning, "to ")
    learning.swipe(["żółwia", "żółw"])
    assert learning.personal.uses == {"żółwia": 1}
    learning.composer.pick("żółw")                # another reading was meant
    assert learning.out.buffer == "to żółw " and learning.personal.uses == {"żółw": 1}
    learning.key("back")                          # and then not even that one
    assert learning.out.buffer == "to " and learning.personal.uses == {}


def test_swipe_prefers_words_to_names():
    import numpy as np
    from wodzik.engine.swipe import POINTS, SwipeDecoder, _resample

    def resampled(word):
        return _resample(np.array([ideal_path(word)], dtype=np.float32), POINTS)[0]

    names = Predictor({"pl": Lexicon([("alert", 3.4), ("Adler", 3.1)])}, "pl")
    path = 0.77 * resampled("alert") + 0.23 * resampled("adler")   # a sloppy alert, a bit like Adler
    assert SwipeDecoder(names).decode(path.tolist(), 2)[0] == "alert"


def test_word_with_digits_is_learned_and_never_swiped(learning):
    from wodzik.engine.swipe import SwipeDecoder
    typed(learning, "to TERG4 to TERG4 ")
    assert learning.personal.uses == {"TERG4": 2}
    assert learning.composer.predictor.suggest("ter")[0] == "TERG4"
    typed(learning, "mam 5 i 2026 ")
    assert "5" not in learning.personal.uses and "2026" not in learning.personal.uses   # numbers are not words
    assert "TERG4" not in SwipeDecoder(learning.composer.predictor).decode(ideal_path("terg"), 5)


def test_sentence_start_capital_is_not_learned(learning):
    typed(learning, "Wodzik wodzik ")
    assert learning.personal.uses == {"wodzik": 2}


def test_quarantined_word_is_not_autocorrected(learning):
    typed(learning, "to pozno ")
    assert learning.out.buffer == "to późno "   # the dictionary's spelling of the same letters
    learning.key("back")                        # undo the correction: the word is meant
    assert learning.out.buffer == "to pozno " and learning.personal.uses == {"pozno": 2}
    typed(learning, "pozno ")
    assert learning.out.buffer == "to pozno pozno "


def test_unknown_word_survives_space(learning):
    typed(learning, "to dobrt ")
    assert learning.out.buffer == "to dobrt "   # dobry is one key away, but only offered in the bar
    assert learning.personal.uses == {"dobrt": 1}


def test_swipe_offers_other_forms_of_the_word(predictor):
    from wodzik.engine.swipe import SwipeDecoder
    decoder = SwipeDecoder(predictor)
    plain = decoder.decode(ideal_path("domem"), 2)
    assert plain[0] == "domem" and len(plain) == 2
    found = decoder.decode(ideal_path("domem"), 2, None, 3)
    assert found[:2] == plain and {"dom", "domu"} <= set(found) and len(found) <= 5


def test_personal_word_can_be_swiped_and_forgotten(learning):
    from wodzik.engine.swipe import SwipeDecoder
    learning.personal.learn("wodzik", confirmed=True)
    decoder = SwipeDecoder(learning.composer.predictor)
    assert decoder.decode(ideal_path("wodzik"))[0] == "wodzik"
    assert learning.personal.forget("wodzik")
    assert decoder.decode(ideal_path("wodzik"))[:1] != ["wodzik"]


def test_personal_dictionary_survives_a_restart(tmp_path):
    from wodzik.engine.personal import PersonalDictionary
    first = PersonalDictionary(tmp_path / "personal.dat")
    first.learn("wodzik")
    first.learn("wodzik")
    first.learn("12")            # a number, not a word
    first.note_pair("dzień", "dobry")
    first.save()
    raw = (tmp_path / "personal.dat").read_bytes()
    assert b"wodzik" not in raw and "dzień".encode() not in raw   # encrypted for the Windows account
    second = PersonalDictionary(tmp_path / "personal.dat")
    assert second.entries() == [("wodzik", 2)] and second.lexicon().words == ["wodzik"]
    assert second.pairs == {"dzień": {"dobry": 1}}


def test_smileys_recent_first_and_pinned_ones_lead_the_bar(tmp_path):
    from wodzik.engine.personal import MAX_SMILEYS, PersonalDictionary
    personal = PersonalDictionary(tmp_path / "personal.dat")
    for smiley in ("😀", ":)", "👍", "😀"):
        personal.note_smiley(smiley)
    assert personal.recent_smileys == ["😀", "👍", ":)"]
    assert personal.toggle_favourite("❤️") and personal.toggle_favourite("👍")
    assert personal.smiley_bar(15) == (["❤️", "👍"], ["😀", ":)"])   # a pinned one is not repeated
    assert personal.smiley_bar(3) == (["❤️", "👍"], ["😀"])
    assert not personal.toggle_favourite("❤️")
    for i in range(MAX_SMILEYS + 5):
        personal.note_smiley(str(i))
    assert len(personal.recent_smileys) == MAX_SMILEYS and personal.recent_smileys[0] == str(MAX_SMILEYS + 4)
    personal.save()
    assert "👍".encode() not in (tmp_path / "personal.dat").read_bytes()
    again = PersonalDictionary(tmp_path / "personal.dat")
    assert again.favourite_smileys == ["👍"] and again.recent_smileys == personal.recent_smileys


def test_plain_dictionary_of_the_first_version_is_imported_and_removed(tmp_path):
    import sqlite3
    from wodzik.engine.personal import PersonalDictionary
    db = sqlite3.connect(str(tmp_path / "personal.db"))
    db.execute("CREATE TABLE words (word TEXT PRIMARY KEY, uses INTEGER NOT NULL, last_used REAL NOT NULL)")
    db.execute("INSERT INTO words VALUES ('zzkot', 3, 0)")
    db.commit()
    db.close()
    personal = PersonalDictionary(tmp_path / "personal.dat")
    assert personal.uses == {"zzkot": 3}
    assert (tmp_path / "personal.dat").exists() and not (tmp_path / "personal.db").exists()


def test_history_of_word_pairs_shapes_the_next_word(learning):
    predictor = learning.composer.predictor
    typed(learning, "to dom ")
    assert learning.personal.pairs["to"] == {"dom": 1}
    assert predictor.suggest("", context="to") == ["dom"]       # from the first use on
    assert predictor.suggest("do", context="to")[0] == "dom"     # and it wins among completions
    typed(learning, "to domu to domu ")
    assert predictor.suggest("", context="to") == ["domu", "dom"]   # the more repeated first
    assert learning.personal.pairs["<s>"] == {"to": 1}           # only the first "to" started a sentence


def test_history_keeps_dictionary_words_only_and_respects_the_pause(learning):
    typed(learning, "to xqz to 123 dom ")
    assert "xqz" not in learning.personal.pairs.get("to", {}) and "xqz" not in learning.personal.pairs
    before = {p: dict(ws) for p, ws in learning.personal.pairs.items()}
    learning.composer.options = TypingOptions(learn=False)
    typed(learning, "to dom to dom ")
    assert learning.personal.pairs == before


def test_swipe_alternative_corrects_the_recorded_pair(learning):
    typed(learning, "to ")
    learning.swipe(["dom", "domu"])
    learning.pick("domu")
    assert learning.personal.pairs["to"] == {"domu": 1}


def test_macros_are_stored_encrypted(tmp_path):
    from wodzik.settings import Settings
    settings = Settings(tmp_path / "settings.yaml")
    settings.set("macros", {"a": {"name": "Podpis", "text": "tajny tekst"}})
    settings.save()
    assert "tajny" not in (tmp_path / "settings.yaml").read_text(encoding="utf-8")
    assert Settings(tmp_path / "settings.yaml").get("macros") == {"a": {"name": "Podpis", "text": "tajny tekst"}}


def test_unknown_word_can_be_added_without_quarantine(learning):
    composer = learning.composer
    typed(learning, "do")
    assert composer.addable_word() is None          # on the way to "dom", "dobry"
    typed(learning, "xq")
    assert composer.addable_word() == "doxq"
    learning.key("space")
    assert composer.addable_word() == "doxq"        # still offered right after the word
    composer.add_word()
    assert learning.personal.uses == {"doxq": 2} and composer.addable_word() is None
    assert composer.predictor.suggest("dox")[0] == "doxq"


def test_no_word_to_add_after_a_line_break(learning):
    learning.key("enter")
    assert learning.composer.addable_word() is None
    learning.key("space")
    assert learning.composer.addable_word() is None


def test_password_field_types_raw_and_learns_nothing(learning):
    composer = learning.composer
    composer.secret = True
    composer.options = TypingOptions(False, False, False, False, False)
    typed(learning, "pozno doxq doxq.")
    assert learning.out.buffer == "pozno doxq doxq."
    assert learning.personal.uses == {} and composer.suggestions() == ([], None)
    assert composer.addable_word() is None and not composer.cap_pending


def test_password_is_not_kept_in_memory(kb):
    composer = kb.composer
    composer.secret = True
    composer.options = TypingOptions(False, False, False, False, False)
    typed(kb, "Tajne1 haslo")
    composer.enter(shift=True)
    kb.key("back")
    kb.multitap("2", "abc")
    kb.multitap("2", "abc")   # the second press turns a into b without knowing the a
    assert kb.out.buffer.replace("\n", "") == "Tajne1 haslb" and composer.text == "" and composer.word == ""


def test_a_name_at_a_sentence_start_is_learned_with_its_capital():
    from wodzik.engine.personal import PersonalDictionary
    personal = PersonalDictionary()
    predictor = Predictor({"pl": Lexicon([("Adrian", 3.0), ("widzi", 4.0), ("stół", 4.0)])}, "pl")
    for text in ("Adrian ", "Stół ", "Blorp "):
        out = BufferOutput()
        typed(KeyboardLogic(out, Composer(out, predictor, TypingOptions(), personal), Clock()), text)
    assert set(personal.uses) == {"Adrian", "stół", "blorp"}


def test_names_learned_in_small_letters_get_their_capital_back_once(tmp_path):
    from wodzik.engine.personal import PersonalDictionary
    path = tmp_path / "personal.dat"
    old = PersonalDictionary(path)
    old.names_checked = False   # as a file of 0.14.0, which has no such mark
    for word, uses in (("adrian", 3), ("Adrian", 1), ("text", 2)):
        for _ in range(uses):
            old.learn(word)
    old.save()
    personal = PersonalDictionary(path)
    personal.restore_names(lambda w: w == "adrian")
    assert personal.uses == {"Adrian": 4, "text": 2}
    personal.learn("adrian", confirmed=True)   # asked for by the user afterwards
    personal.save()
    again = PersonalDictionary(path)
    again.restore_names(lambda w: w == "adrian")
    assert "adrian" in again.uses


# --- T9 ---------------------------------------------------------------------------

def t9(kb, digits):
    for digit in digits:
        kb.t9(digit)
    return kb.out.buffer


def test_t9_key_sequence_of_a_word():
    from wodzik.engine.t9 import digits_of, letters_prefix
    assert digits_of("żółw") == "9659" and digits_of("don't") == "3668"
    assert letters_prefix("don't", 4) == "don't" and letters_prefix("domem", 3) == "dom"


def test_t9_shows_the_best_word_for_the_keys_so_far(kb):
    assert t9(kb, "366") == "dom"
    assert kb.composer.suggestions()[0][:2] == ["domu", "domem"]   # longer words with the same start
    assert t9(kb, "8") == "domu"
    kb.key("space")
    assert kb.out.buffer == "domu " and kb.composer.word == ""


def test_t9_alternatives_for_the_same_keys(kb):
    assert t9(kb, "93") == "że"
    assert kb.composer.suggestions()[0][0] == "ze"
    kb.pick("ze")
    assert kb.out.buffer == "ze "
    assert t9(kb, "86") == "ze to"
    kb.char(".")
    assert kb.out.buffer == "ze to."


def test_t9_backspace_takes_back_one_key(kb):
    t9(kb, "3668")
    kb.key("back")
    assert kb.out.buffer == "dom"
    for _ in range(3):
        kb.key("back")
    assert kb.out.buffer == "" and kb.composer._t9 == ""
    kb.key("back")
    assert kb.out.buffer == ""


def test_t9_capital_at_sentence_start_and_unknown_keys(kb):
    typed(kb, "to. ")
    assert t9(kb, "366") == "to. Dom"
    kb.key("space")
    shown = t9(kb, "99999")   # no such word: every key still adds one letter
    assert shown.startswith("to. Dom ") and len(shown) == len("to. Dom ") + 5 and shown.endswith("www")


def test_t9_a_click_on_the_field_beside_still_finds_the_word(kb):
    for digits in ("365793", "32793", "3622793"):   # dobrze is 362793: a field beside, a click missing, one too many
        t9(kb, digits)
        assert "dobrze" in (kb.out.buffer, *kb.composer.suggestions()[0]) or kb.out.buffer.endswith("dobrze"), digits
        kb.key("space")
        assert kb.out.buffer.endswith("dobrze "), digits
        kb.composer.reset()


def test_t9_a_slip_put_right_by_space_is_undone_by_backspace_and_not_learned(kb):
    from wodzik.engine.personal import PersonalDictionary
    kb.composer.personal = PersonalDictionary()
    kb.composer.options.autocorrect = False
    t9(kb, "365793")
    shown = kb.out.buffer
    kb.composer.options.autocorrect = True
    assert shown != "dobrze" and "dobrze" in kb.composer.suggestions()[0]   # without autocorrect only offered
    kb.key("space")
    assert kb.out.buffer == "dobrze "
    kb.key("back")
    assert kb.out.buffer == shown + " " and not kb.composer.personal.uses


def test_t9_a_longer_word_typed_often_is_next_to_the_one_on_the_screen(learning):
    predictor, personal = learning.composer.predictor, learning.personal
    words = [("żart", 4.2), ("wart", 4.3), ("was", 5.5), ("żaru", 3.0), ("wast", 2.5), ("zastawka", 2.0)]
    predictor.lexicons["pl"] = Lexicon(words)
    predictor.set_mode("pl")

    def bar(count):
        learning.out.buffer = ""
        learning.composer.reset()
        t9(learning, "92782952"[:count])
        return learning.composer.suggestions()[0]

    for _ in range(2):                     # typed to the end in T9, its use counts
        bar(8)
        learning.key("space")
        assert learning.out.buffer == "zastawka "
    assert personal.uses["zastawka"] == 2 and bar(4)[0] != "zastawka"   # no habit yet
    bar(8)
    learning.key("space")
    found = bar(4)
    assert learning.out.buffer == "wart"   # the whole word stays on the screen, though zastawka is likelier here
    assert found[0] == "zastawka" and found.count("zastawka") == 1 and "żart" in found
    learning.key("space")
    assert learning.out.buffer == "wart "
    assert "zastawka" not in bar(3)[:1]
    bar(4)
    learning.pick("zastawka")
    assert learning.out.buffer == "zastawka "
    personal.block("zastawka")
    assert "zastawka" not in bar(4)


def test_t9_a_click_near_the_edge_counts_for_both_fields(predictor):
    from wodzik.engine.t9 import T9Decoder, press
    prices = press("6", (0.0, -0.5)).prices
    assert prices[ord("3")] < 0.05 and prices[ord("9")] > 1.9 and press("6").prices[ord("3")] > 1.9
    clicks = [press("3"), press("3", (0.0, 0.48)), press("6")]   # dom, the o clicked on the lower edge of def
    first, _ = T9Decoder(predictor).read(clicks, 5, None)
    assert first.word == "dom" and first.guess


def test_t9_goes_on_with_the_word_left_of_the_caret(kb):
    typed(kb, "Dom")
    assert t9(kb, "8") == "Domu"
    kb.key("back")
    assert kb.out.buffer == "Dom" and kb.composer._t9 == ""
    kb.toggle_mod("shift")   # Shift begins a new word
    assert t9(kb, "8") == "DomT"


def test_t9_a_word_right_after_a_comma_gets_its_space(kb):
    t9(kb, "366")
    kb.char(",")
    assert t9(kb, "86") == "dom, to"
    kb.key("space")
    kb.composer.reset()
    typed(kb, "to.")
    assert t9(kb, "366").endswith("to.dom")   # onet.pl, plik.txt


def test_key_tree_finds_what_a_plain_search_finds():
    import numpy as np
    from wodzik.engine.keytree import KeyTree
    words = sorted({a + b + c + d for a in "ab" for b in "abc" for c in ("", "b", "c") for d in ("", "a", "c")})
    tree = KeyTree.build(np.array(words, dtype="S24"), np.zeros(len(words), np.float32))
    def click(key):
        prices = np.full(256, np.inf, np.float32)
        for other in "abc":
            prices[ord(other)] = 0.0 if other == key else 1.0
        return ord(key), prices
    found = {words[at]: price for at, whole, _, price in tree.walk([click(k) for k in "abc"], 2.0, None, 0) if whole}
    assert found == {w: sum(x != y for x, y in zip(w, "abc")) for w in words
                     if len(w) == 3 and 0 < sum(x != y for x, y in zip(w, "abc")) <= 2}
    edits = {words[at] for at, whole, _, _ in tree.walk([click(k) for k in "abc"], 1.0, (1, 1, 1, 1, 1), 0) if whole}
    assert {"ab", "ac", "acb", "abcc"} <= edits and "bac" in edits


def test_t9_swipe_over_the_fields(predictor):
    from wodzik.engine.swipe import SwipeDecoder
    from wodzik.engine.t9 import T9_END_RADIUS, T9_KEYS, T9_SIGMA
    from wodzik.ui.layouts import t9_centers
    centers = t9_centers()
    decoder = SwipeDecoder(predictor, centers, T9_KEYS, "t9", sigma=T9_SIGMA, end_radius=T9_END_RADIUS)
    path = [centers[d] for d in "362793"]            # d-o-b-r-z-e
    assert decoder.decode(path)[0] == "dobrze"
    assert decoder.decode([centers["3"], centers["6"]])[0] == "dom"   # d-o-m: m shares the key of o


def test_picking_a_completion_only_types_the_missing_part(kb):
    class Counting(BufferOutput):
        erased = 0

        def backspace(self, count=1):
            Counting.erased += count
            super().backspace(count)

    out = Counting()
    kb.out = kb.composer.out = out
    typed(kb, "dob")
    kb.pick("dobrze")
    assert out.buffer == "dobrze " and Counting.erased == 0   # nothing deleted, "rze " appended
    typed(kb, "zol")
    kb.pick("żółw")
    assert out.buffer == "dobrze żółw " and Counting.erased == 3


# --- blocked suggestions, two-word context, backup ----------------------------------

def test_context_carries_the_two_previous_words():
    assert context_of("w związku z ") == "z" and context_of("w związku z ").pair == "związku z"
    assert context_of("Tak. Dom ") == "Dom" and context_of("Tak. Dom ").pair is None
    assert context_of("dom ") == "dom" and context_of("dom ").pair is None
    assert context_of("w związku z ").before == "związku"
    assert context_of("Tak. Dom ").before == START and context_of("dom ").before == START


def with_trigrams(lex, triples):
    """Add follower probabilities after two words: {(first, second): {word: probability}}."""
    base = len(lex.words) + 1
    rows = sorted(((len(lex.words) if a == START else lex.words.index(a)) * base + lex.words.index(b), followers)
                  for (a, b), followers in triples.items())
    keys, offsets, successors, logp = [], [0], [], []
    for key, followers in rows:
        keys.append(key)
        for word, p in sorted(followers.items(), key=lambda kv: -kv[1]):
            successors.append(lex.words.index(word))
            logp.append(math.log10(p))
        offsets.append(len(successors))
    lex.set_trigrams(keys, offsets, successors, logp)
    return lex


def test_two_previous_words_outweigh_the_last_one(contextual):
    lex = contextual.lexicons["pl"]
    with_trigrams(lex, {("to", "dzień"): {"to": 0.9}, (START, "dzień"): {"dobry": 0.9}})
    assert contextual.suggest("", context=context_of("dzień ")) == ["dobry", "to"]     # sentence start: as before
    assert contextual.suggest("", context=context_of("to dzień "))[0] == "to"         # the triple wins
    assert contextual.suggest("", context=context_of("nie dzień "))[0] == "dobry"     # unknown pair: the pair model
    contextual.trigrams = False
    assert contextual.suggest("", context=context_of("to dzień "))[0] == "dobry"


def test_blocked_word_is_not_suggested_but_can_be_typed(learning):
    predictor = learning.composer.predictor
    assert "domu" in predictor.suggest("dom")
    learning.personal.block("Domu")
    assert "domu" not in predictor.suggest("dom") and predictor.blocked("DOMU")
    assert typed(learning, "domu ") == "domu "
    learning.personal.unblock("domu")
    assert "domu" in predictor.suggest("dom")


def test_blocked_word_is_left_out_of_swipe_and_autocorrect(learning):
    from wodzik.engine.swipe import SwipeDecoder
    predictor = learning.composer.predictor
    decoder = SwipeDecoder(predictor)
    assert decoder.decode(ideal_path("dobrze"))[0] == "dobrze"
    learning.personal.block("dobrze")
    assert "dobrze" not in decoder.decode(ideal_path("dobrze"))
    learning.personal.block("dobry")
    assert typed(learning, "dobrt ") == "dobrt "       # the only correction is blocked


def test_two_previous_words_beat_the_last_one_alone(learning):
    predictor = learning.composer.predictor
    for _ in range(3):
        typed(learning, "dom to dobry ")
    for _ in range(2):
        typed(learning, "że to dobrze ")
    assert predictor.suggest("", context=context_of("dom to "))[0] == "dobry"
    assert predictor.suggest("", context=context_of("że to "))[0] == "dobrze"


def test_backup_round_trip_merges_without_losing_anything(tmp_path):
    from wodzik.engine.personal import PersonalDictionary
    source = PersonalDictionary()
    source.learn("wodzik", confirmed=True)
    source.note_pair("dzień", "dobry")
    source.block("domu")
    target = PersonalDictionary()
    target.learn("wodzik")
    target.learn("zzkot")
    target.import_data(source.export_data())
    assert target.uses == {"wodzik": 2, "zzkot": 1}
    assert target.pairs == {"dzień": {"dobry": 1}} and target.blocked == {"domu"}


def test_after_a_swipe_the_bar_also_guesses_the_next_word(contextual):
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(out, contextual, TypingOptions()), Clock())
    logic.swipe(["dzień", "dom", "domu", "domem"])
    # three other readings of the swipe first, then what usually follows the word
    assert logic.composer.suggestions()[0] == ["dom", "domu", "domem", "dobry", "to"]
    assert logic.composer.swipe_alternatives() == ["dom", "domu", "domem"]
    logic.pick("dobry")
    assert out.buffer == "dzień dobry "
    logic.swipe(["dzień", "dom"])
    logic.pick("dom")
    assert out.buffer == "dzień dobry dom "


def test_keys_keep_digits_apart_from_the_main_alternative():
    from wodzik.ui.layouts import key_rows
    keys = {k.value: k for row in key_rows("letters", polish=True) for k in row if k.kind == "char"}
    assert (keys["e"].alt, keys["e"].extra, keys["e"].options) == ("ę", "3", ("3", "ę"))   # a hold defaults to the digit
    assert (keys["q"].alt, keys["q"].extra, keys["q"].options) == ("", "1", ("1",))   # Alt + q stays a shortcut
    assert keys["a"].options == ("ą",) and keys["p"].extra == "0"
    fields = {k.value: k for row in key_rows("letters", polish=True, t9=True) for k in row if k.kind == "t9"}
    assert fields["2"].options == ("2", "a", "b", "c", "ą", "ć") and fields["8"].options == ("8", "t", "u", "v")
    assert key_rows("letters", polish=False, t9=True)[0][2].options == ("2", "a", "b", "c")


def test_multitap_steps_through_the_letters_of_a_key(kb):
    for _ in range(3):
        kb.multitap("2", "abc")
    assert kb.out.buffer == "c"
    kb.multitap("2", "abc")                 # wraps around
    assert kb.out.buffer == "a"
    kb.clock.now += 1.5                     # a pause starts the next letter on the same key
    kb.multitap("2", "abc")
    kb.multitap("3", "def")                 # another key starts the next letter at once
    kb.multitap("3", "def")
    assert kb.out.buffer == "aae"


def test_multitap_keeps_the_capital_and_feeds_the_suggestions(kb):
    typed(kb, "to. ")
    for key, letters, presses in (("3", "def", 1), ("6", "mno", 3)):
        for _ in range(presses):
            kb.multitap(key, letters)
        kb.clock.now += 1.5
    assert kb.out.buffer == "to. Do"
    assert "Dom" in kb.composer.suggestions()[0]
    kb.key("back")
    kb.multitap("6", "mno")                 # a key pressed in between ends the stepping
    assert kb.out.buffer == "to. Dm"


def test_quick_clicks_on_t9_key_1_step_through_the_marks(kb):
    typed(kb, "to")
    kb.multitap("1", ".,?!")
    assert kb.out.buffer == "to." and kb.composer.cap_pending
    kb.multitap("1", ".,?!")
    assert kb.out.buffer == "to," and not kb.composer.cap_pending
    kb.multitap("1", ".,?!")
    kb.multitap("1", ".,?!")
    assert kb.out.buffer == "to!" and kb.composer.cap_pending


def test_a_mark_stepped_after_a_swiped_word_keeps_the_space_after_it(kb):
    kb.swipe(["dom"])
    assert kb.out.buffer == "dom "
    kb.multitap("1", ".,?!")
    kb.multitap("1", ".,?!")
    assert kb.out.buffer == "dom, "


def test_multitap_with_ctrl_is_a_shortcut(kb):
    kb.toggle_mod("ctrl")
    kb.multitap("2", "abc")
    kb.multitap("2", "abc")
    assert kb.out.combos == [["ctrl", "a"]] and kb.out.buffer == "a"


def test_t9_offers_completions_of_the_shown_letter_first():
    words = [("w", 7.5), ("z", 7.3), ("za", 6.9), ("ze", 6.8), ("wie", 6.0), ("was", 5.9), ("zero", 5.0)]
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(out, Predictor({"pl": Lexicon(words)}, "pl"), TypingOptions()), Clock())
    logic.t9("9")
    assert out.buffer == "w"
    # the other reading of the key, then words in w-, only then the more frequent words in z-
    assert logic.composer.suggestions(15)[0] == ["z", "wie", "was", "za", "ze", "zero"]


def test_a_letter_clicked_near_the_edge_may_be_the_one_beside():
    words = [("kot", 4.5), ("lot", 5.0), ("koty", 4.0)]
    out = BufferOutput()
    logic = KeyboardLogic(out, Composer(out, Predictor({"pl": Lexicon(words)}, "pl"), TypingOptions()), Clock())
    bar = lambda: logic.composer.suggestions(5)[0]
    for ch in "kot":
        logic.char(ch, at=(0.0, 0.0))
    assert bar()[0] == "kot"
    logic.composer.reset()
    for ch, at in zip("kot", ((0.48, 0.0), (0.0, 0.0), (0.0, 0.0))):   # on the edge of k and l: lot is more frequent
        logic.char(ch, at=at)
    assert bar()[0] == "lot" and out.buffer.endswith("kot")   # only offered: what was clicked stays
    logic.key("space")
    assert out.buffer.endswith("kot ")


def test_clicks_stay_in_step_with_the_letters(kb):
    for ch in "dpn":
        kb.char(ch, at=(0.4, 0.0))
    kb.key("back")
    assert [c.letter for c in kb.composer._clicks_of("dp")] == ["d", "p"]
    kb.pick("dom")
    kb.char("t", at=(0.1, 0.0))
    assert [c.letter for c in kb.composer._clicks_of("t")] == ["t"] and kb.composer._clicks_of("dom") is None
    kb.composer.reset()
    kb.composer.secret = True
    kb.char("a", at=(0.1, 0.0))
    assert kb.composer._clicks == []   # nothing of a password


def test_the_letters_lie_where_the_keyboard_draws_them():
    from wodzik.engine.textutil import LETTER_PLACES
    from wodzik.ui.layouts import letter_centers
    centers = letter_centers()
    (left, top), q = centers["q"], LETTER_PLACES["q"]
    for ch, (x, y) in LETTER_PLACES.items():
        assert centers[ch] == (left + x - q[0], top + y - q[1]), ch


def test_suggestion_row_flows_with_the_add_button_first():
    from wodzik.ui.layouts import suggestion_row
    row = suggestion_row(["dom", "domu"], "dom", 15, add="zzkot", replacing=("domu",))[0]
    assert [k.id for k in row] == ["sug:add", "sug:0", "sug:1"] and all(k.enabled for k in row)
    assert row[1].emphasis and row[2].special
    assert len(suggestion_row([str(i) for i in range(30)], None, 15)[0]) == 15


# --- shortcut panel ---------------------------------------------------------------

def test_shortcut_panel_has_icons_tooltips_and_the_agreed_keys():
    from wodzik.settings import SHORTCUTS
    from wodzik.ui.layouts import shortcut_rows
    rows = shortcut_rows(SHORTCUTS)
    keys = [k for row in rows for k in row]
    combos = {k.value for k in keys}
    assert {"pgup", "pgdn", "home", "end", "win+shift+s"} <= combos
    assert not combos & {"del", "tab", "ctrl+left", "ctrl+right"}
    assert all(k.svg and not k.label and k.tip for k in keys)          # every default button is an icon with a tip
    assert all(abs(sum(k.width for k in row) - 3) < 1e-9 for row in rows)
    by_combo = {k.value: k for k in keys}
    assert by_combo["ctrl+z"].tip == "Cofnij (Ctrl+Z)" and by_combo["win+shift+s"].tip.startswith("Screenshot")
    assert by_combo["up"].repeat and not by_combo["ctrl+z"].repeat


def test_shortcut_button_falls_back_to_a_glyph_or_text():
    from wodzik.ui.layouts import shortcut_rows
    drawn, glyph, text, missing = shortcut_rows([[{"icon": "E7A7", "text": "Przywróć", "keys": "ctrl+shift+t"},
                                                  {"icon": "E8C8", "text": "Cofnij", "keys": "ctrl+z"},
                                                  {"text": "Wklej", "keys": "ctrl+v"},
                                                  {"icon": "no-such-icon", "text": "Coś", "keys": "f5"}]])[0]
    assert drawn.svg == "panel:e7a7"                       # a catalog code: its Phosphor file
    assert glyph.icon and glyph.label == chr(0xE8C8) and not glyph.svg   # any other code: the Segoe glyph
    assert text.label == "Wklej" and not text.icon and not text.svg
    assert missing.label == "Coś" and not missing.svg


def test_old_default_panel_is_replaced_but_a_customised_one_is_kept(tmp_path):
    import yaml
    from wodzik.settings import _FIRST_SHORTCUTS, SHORTCUTS, Settings
    path = tmp_path / "settings.yaml"
    path.write_text(yaml.safe_dump({"shortcuts": _FIRST_SHORTCUTS}, allow_unicode=True), encoding="utf-8")
    assert Settings(path).get("shortcuts") == SHORTCUTS
    custom = [[{"text": "Moje", "keys": "f5"}]]
    path.write_text(yaml.safe_dump({"shortcuts": custom}, allow_unicode=True), encoding="utf-8")
    assert Settings(path).get("shortcuts") == custom


# --- recorded gestures --------------------------------------------------------------

def test_swipe_outcome_is_reported_once_per_swipe(kb):
    settled = []
    kb.composer.on_swipe_settled = settled.append
    kb.swipe(["dom", "domu", "domem"])
    assert settled == []                      # not known yet
    kb.pick("domu")                           # another reading: still the same swipe
    kb.swipe(["dobrze"])                      # the next swipe says the word stayed
    assert settled == ["domu"]
    kb.key("back")                            # the swiped word is taken back
    assert settled == ["domu", None]
    kb.swipe(["dom"])
    typed(kb, "a")
    assert settled == ["domu", None, "dom"]
    kb.key("back")
    assert len(settled) == 3


def test_gesture_log_round_trip(tmp_path):
    from wodzik.engine.gestures import MAX_POINTS, GestureLog
    path = tmp_path / "gestures.dat"
    log = GestureLog(path)
    log.begin("qwerty", "pl", [(0.0, 0.0), (1.0, 1.0)], ["dom"], None)
    log.settle("dom")
    assert log.count == 0                     # off until the user turns it on
    log.enabled = True
    log.begin("qwerty", "pl", [(i / 10, 0.5) for i in range(1000)], ["dom", "domu"], START)
    log.settle("domu")
    log.save()
    log.begin("t9", "pl", [(0.0, 0.0), (1.0, 1.0)], ["dobrze"], "to")
    log.settle(None)
    log.settle("again")                       # nothing pending: ignored
    log.save()
    assert b"domu" not in path.read_bytes()   # encrypted on disk
    again = GestureLog(path)
    records = list(again.records())
    assert again.count == 2 and [r["final"] for r in records] == ["domu", None]
    assert len(records[0]["points"]) <= MAX_POINTS + 1 and records[0]["points"][-1] == [99.9, 0.5]
    assert records[0]["context"] == START and records[1]["layout"] == "t9"
    again.clear()
    assert not path.exists() and again.count == 0


def test_chosen_characters_take_the_automatic_space_away(kb):
    kb.composer.options = TypingOptions(no_space_before="/)")
    kb.swipe(["test"])
    assert typed(kb, "/") == "test/"
    kb.swipe(["dom"])                   # after / a swiped word needs no space
    assert typed(kb, ")") == "test/dom)"
    kb.swipe(["kot"])
    assert kb.out.buffer == "test/dom) kot "
    assert typed(kb, ".") == "test/dom) kot. "   # punctuation as before: the space goes after it
    assert typed(kb, ")") == "test/dom) kot.)"   # the space after the period was ours too
    assert typed(kb, " /") == "test/dom) kot.) /"  # a space typed by hand stays


def test_two_spaces_after_a_word_make_a_period(kb):
    kb.composer.options = TypingOptions(autocorrect=False, double_space_period=True)
    assert typed(kb, "kot  ") == "kot. "
    assert kb.composer.cap_pending                 # a new sentence
    assert typed(kb, " ") == "kot. "               # the space after the dot is already there
    assert typed(kb, " ") == "kot.  "              # not after a dot
    kb.composer.reset()
    kb.out.buffer = ""
    kb.swipe(["dom"])
    assert typed(kb, " ") == "dom "                # the first press meets the automatic space
    assert typed(kb, " ") == "dom. "
    kb.composer.reset()
    kb.out.buffer = ""
    typed(kb, "a ")
    kb.composer.reset()                            # the caret moved: the next space is a first one
    assert typed(kb, " ") == "a  "
    kb.composer.options = TypingOptions(autocorrect=False)   # off
    kb.composer.reset()
    kb.out.buffer = ""
    assert typed(kb, "kot  ") == "kot  "


def test_a_swiped_word_after_pasted_text_gets_its_space(kb):
    typed(kb, "abc")
    kb.combo(["ctrl", "v"])            # the application pastes; the composer knows nothing of it yet
    kb.out.buffer = ""
    kb.composer.pasted("tekst z innego miejsca")
    kb.swipe(["dom"])
    assert kb.out.buffer == " dom "
    kb.composer.pasted("Koniec zdania.")
    assert kb.uppercase                # a new sentence starts after it
    kb.composer.pasted("adres/")
    kb.out.buffer = ""
    kb.swipe(["dom"])
    assert kb.out.buffer == "dom "     # nothing before a word after an opening character
    kb.composer.secret = True
    kb.composer.reset()
    kb.composer.pasted("hasło")        # a password field: nothing is kept
    assert kb.composer.text == ""


def test_a_swiped_word_after_a_pasted_link_is_a_new_word(kb):
    kb.composer.pasted("zobacz https://keep.google.com/#NOTE/1dLl")
    kb.out.buffer = ""
    kb.swipe(["Dom"])
    assert kb.out.buffer == " Dom "      # a space before it, its case kept
    kb.composer.pasted("adres test@")    # a pasted address that goes on: no space
    kb.out.buffer = ""
    kb.swipe(["gmail"])
    assert kb.out.buffer == "gmail"
    kb.composer.reset()
    kb.out.buffer = ""
    typed(kb, "test@gm")                 # typed by hand: the address goes on
    kb.swipe(["ail"])
    assert kb.out.buffer == "test@gmail"


def test_text_from_the_paste_button_gets_a_space_after_a_word(kb):
    def paste(before: str, text: str) -> str:
        kb.composer.reset()
        kb.out.buffer = ""
        if before:
            kb.composer.pasted(before)   # known before the caret (typed, or read from the field)
        kb.composer.before_insert(text)
        return kb.out.buffer
    assert paste("zobacz", "https://example.com") == " "
    assert paste("zobacz ", "https://example.com") == ""   # a space is there already
    assert paste("zobacz (", "https://example.com") == ""  # after an opening bracket none
    assert paste("zobacz", ".") == "" and paste("zobacz", " tu") == "" and paste("zobacz", ")") == ""
    assert paste("", "https://example.com") == ""          # nothing known before the caret: none
    kb.composer.reset()
    kb.out.buffer = ""
    typed(kb, "ala ma")                  # a word in progress is finished first
    kb.composer.before_insert("link")
    assert kb.out.buffer == "ala ma "
    kb.composer.secret = True
    assert paste("zobacz", "link") == ""


def test_after_ster_the_end_of_the_field_is_read_and_a_stale_answer_dropped(kb):
    from types import SimpleNamespace
    from wodzik.app import Controller
    answers = []
    s = SimpleNamespace(composer=kb.composer, _peek_asked=0, _peek_then=None, refreshed=0,
                        window=SimpleNamespace(keys=SimpleNamespace(steering=False)))
    s.watcher = SimpleNamespace(available=True, read_caret=lambda n, answer: answers.append((n, answer)))
    s.peek_seen = SimpleNamespace(emit=lambda a: Controller._on_peek_seen(s, a))
    s.refresh = lambda: setattr(s, "refreshed", s.refreshed + 1)
    for name in ("_peek", "_after_ster_peek"):
        setattr(s, name, getattr(Controller, name).__get__(s))
    s._peek(s._after_ster_peek)
    s._peek(s._after_ster_peek)          # Ster again before the first answer came
    assert [n for n, _ in answers] == [32, 32]
    answers[0][1]("stare")               # the older answer: dropped
    assert kb.composer.text == ""
    answers[1][1]("x" * 50 + " poprawiony wyraz")
    assert kb.composer.text == ("x" * 50 + " poprawiony wyraz")[-32:] and kb.composer.typed_text == ""
    kb.out.buffer = ""
    kb.swipe(["dom"])
    assert kb.out.buffer == " dom "      # the swiped word after it gets its space
    kb.composer.reset()
    s.composer.secret = True             # a password field: nothing is read
    s._peek(lambda seen: answers.append(seen))
    assert answers[-1] is None and len(answers) == 3


def test_pasted_text_guides_suggestions_but_is_never_shown_offered_or_learned(learning):
    composer = learning.composer
    composer.pasted("login Xq7zW9")
    assert composer.typed_text == "" and composer.word == "" and composer.addable_word() is None
    typed(learning, "abc ")           # continues the pasted word: Xq7zW9abc must not be learned
    assert learning.personal.uses == {} and composer.typed_text == "abc "
    composer.pasted("to")
    typed(learning, " dom wodzik ")    # "to dom" was not typed as a pair; "dom wodzik" was
    assert "to" not in learning.personal.pairs and learning.personal.uses == {"wodzik": 1}
    assert composer.typed_text == " dom wodzik "
    for _ in range(len(composer.text) - 1):   # Backspace into the pasted part, then typing again
        learning.key("back")
    typed(learning, "ak")
    assert composer.text == "tak" and composer.typed_text == "ak"
    composer.pasted("x" * 300)          # longer than the context: cut from the front
    assert composer.typed_text == "" and len(composer.text) <= 200


def test_t9_in_a_password_field_goes_letter_by_letter(kb):
    kb.composer.secret = True
    t9(kb, "366")      # the dictionary would make "dom" of it, unseen behind the dots
    assert kb.buffer() == "dn" and kb.composer._t9 == ""   # 6 twice in a moment: m, then n


def test_the_multitap_letter_is_marked_while_a_press_would_change_it():
    out, clock = BufferOutput(), Clock()
    kb = KeyboardLogic(out, Composer(out, None, TypingOptions()), clock)
    kb.multitap("2", "abc")
    kb.multitap("2", "abc")
    key, index, left = kb.tap_mark()
    assert (key, index) == ("2", 1) and out.buffer == "b"
    clock.now += kb.multitap_s
    assert kb.tap_mark() is None


def test_a_gesture_block_cut_short_by_a_crash_is_dropped_so_later_ones_are_found(tmp_path):
    from wodzik.engine.gestures import GestureLog
    path = tmp_path / "gestures.dat"
    log = GestureLog(path)
    log.enabled = True
    log.begin("qwerty", "pl", [(0.0, 0.0), (1.0, 1.0)], ["dom"], None)
    log.settle("dom")
    log.save()
    whole = path.stat().st_size
    with open(path, "ab") as fh:
        fh.write(b"\xff\x00\x00\x00\x01\x00\x00\x00half")   # the header of a block whose data never came
    again = GestureLog(path)
    assert again.count == 1 and path.stat().st_size == whole
    again.enabled = True
    again.begin("qwerty", "pl", [(0.0, 0.0), (1.0, 1.0)], ["kot"], None)
    again.settle("kot")
    again.save()
    assert [r["final"] for r in GestureLog(path).records()] == ["dom", "kot"]


def test_indexes_of_earlier_dictionary_versions_are_deleted(tmp_path, monkeypatch):
    from wodzik.engine import lexicon
    monkeypatch.setattr(lexicon, "CACHE_DIR", tmp_path)
    pl, en = lexicon.dictionary_key("pl"), lexicon.dictionary_key("en")
    kept = [f"t9-{pl}-v1.npz", f"swipe-qwerty-layout-{pl}-v1.npz", f"swipe-t9-{en}-v1.npz", "other.txt"]
    gone = ["t9-pl-1-2-v1.npz", "swipe-qwerty-layout-en-3-4-v1.npz", f"t9-{pl}-v0.npz", "t9-pl-1-2.tmp.npz",
            "t9-xx-1-2-v1.npz"]
    for name in kept + gone:
        (tmp_path / name).write_bytes(b"x")
    lexicon.prune_cache()
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(kept)


def test_a_crafted_backup_file_is_cut_to_what_the_keyboard_can_use():
    from wodzik.engine.personal import MAX_IMPORT_COUNT, MAX_SMILEY_LEN, PersonalDictionary
    crafted = {
        "words": {"kot": 3, "pies": 1e400, "zły": -5, "x" * 500: 4, "tab\tka": 2, "bool": True, "tekst": "7"},
        "pairs": {"ala": {"ma": 4, "kota": float("nan")}, "y" * 500: {"a": 1}, "list": ["nie", "słownik"]},
        "blocked": ["Brzydkie", 5, "z" * 500],
        "favourite_smileys": ["👨‍👩‍👧", r"¯\_(ツ)_/¯","s" * (MAX_SMILEY_LEN + 1)],
        "recent_smileys": "nie lista",
    }
    clean = PersonalDictionary.clean_import(crafted)
    assert clean["words"] == {"kot": 3, "pies": MAX_IMPORT_COUNT}
    assert clean["pairs"] == {"ala": {"ma": 4}} and clean["blocked"] == ["Brzydkie"]
    assert clean["favourite_smileys"] == ["👨‍👩‍👧", r"¯\_(ツ)_/¯"] and clean["recent_smileys"] == []
    personal = PersonalDictionary()
    personal.import_data(crafted)
    assert personal.uses == {"kot": 3, "pies": MAX_IMPORT_COUNT} and personal.blocked == {"brzydkie"}


def test_a_damaged_index_file_is_deleted_and_built_again(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from wodzik.engine import lexicon
    monkeypatch.setattr(lexicon, "CACHE_DIR", tmp_path)
    lex = SimpleNamespace(cache_key="pl-1-2")
    (tmp_path / "t9-pl-1-2-v1.npz").write_bytes(b"PK\x03\x04 cut short")
    assert lexicon.load_cached(lex, "t9") is None and not (tmp_path / "t9-pl-1-2-v1.npz").exists()


def test_the_pauses_of_a_macro_add_up_to_ten_seconds_at_most():
    from wodzik.engine.macros import MAX_TOTAL_PAUSE_MS, parse
    steps = parse("a{pause 5000}b{pause 5000}c{pause 5000}d")
    assert sum(v for k, v in steps if k == "pause") == MAX_TOTAL_PAUSE_MS
    assert "".join(v for k, v in steps if k == "text") == "abcd"


# --- editing a word typed earlier -------------------------------------------------

def test_graphemes_step_over_emoji_flags_and_accents():
    from wodzik.engine.textutil import graphemes
    assert graphemes("a❤️b👩‍💻🇵🇱é") == ["a", "❤️", "b", "👩‍💻", "🇵🇱", "é"]


def test_buffer_output_moves_the_caret_like_arrows():
    out = BufferOutput()
    out.text("ab❤️cd")
    out.move(-3)                       # over d, c and the heart with its selector
    out.backspace(1)
    out.text("X")
    out.move(3)
    out.text("!")
    assert out.buffer == "aX❤️cd!" and out.caret is None


def test_editable_words_are_the_typed_words_of_the_current_line(kb):
    typed(kb, "stary wiersz")
    kb.key("enter")
    typed(kb, "Witaj dobry, mail a@b.pl i 12 psow ")
    words = [w for _, w in kb.composer.editable_words()]
    assert words == ["Witaj", "dobry", "mail", "i", "psow"]   # no address, no number, not the line before
    kb.composer.secret = True
    assert kb.composer.editable_words() == []


def test_edit_word_retypes_only_what_differs_and_comes_back(kb):
    typed(kb, "ala ma kota i psa ")
    comp = kb.composer
    at = comp.text.index("kota")
    assert comp.edit_word(at, "kota", "kot")
    assert kb.out.buffer == "ala ma kot i psa " and kb.out.caret is None and comp.text == kb.out.buffer
    typed(kb, "dalej")                 # typing goes on at the end
    assert kb.out.buffer.endswith("psa dalej")
    assert not comp.edit_word(at, "kota", "x")   # the text there is not that word any more: nothing sent
    assert kb.out.buffer == "ala ma kot i psa dalej"


def test_edit_word_deletes_a_word_with_one_space(kb):
    typed(kb, "to jest bardzo dobre ")
    comp = kb.composer
    assert comp.edit_word(comp.text.index("bardzo"), "bardzo", "")
    assert kb.out.buffer == "to jest dobre " == comp.text
    assert comp.edit_word(comp.text.index("dobre"), "dobre", "")   # the last word: the space goes with it
    assert kb.out.buffer == "to jest " == comp.text


def test_corrections_offer_near_words_not_the_word_itself(kb):
    typed(kb, "dzien dobry ")
    comp = kb.composer
    found = comp.corrections(comp.text.index("dobry"), "dobry")
    assert "dobry" not in found and all(len(w) <= 7 for w in found)


def test_caret_matches_needs_the_same_text_before_the_caret():
    from wodzik.engine.composer import caret_matches
    assert caret_matches("Temat\r\nala ma kota ", "ala ma kota ")
    assert not caret_matches("ala ma psa ", "ala ma kota ")
    assert not caret_matches(None, "kota") and not caret_matches("kota", "")


def _edit_controller(kb):
    """Controller's editing methods on a stand-in: the field is read by `field`, answered at once."""
    from types import SimpleNamespace
    from wodzik.app import Controller
    s = SimpleNamespace(composer=kb.composer, logic=kb, _terminal=False, _elevated_notice=False, _edit=None,
                        _edit_check=None, refreshed=0)
    s.field = lambda: kb.out.buffer[:kb.out._at()]   # what the application shows before its caret
    s.watcher = SimpleNamespace(available=True, read_caret=lambda n, answer: answer(s.field()))
    s.caret_seen = SimpleNamespace(emit=lambda seen: Controller._on_caret_seen(s, seen))
    s.refresh = lambda: setattr(s, "refreshed", s.refreshed + 1)
    s._close_menu = s._clear_selection = lambda: None
    for name in ("_can_edit", "_editable_words", "_open_edit", "_edit_rows", "_on_edit_key"):
        setattr(s, name, getattr(Controller, name).__get__(s))
    # the check after an edit: what it expects; the test answers it with caret_seen, as the timer would
    s._check_after_edit = lambda: setattr(s, "_edit_check", s.composer.caret_context())
    return s


def _edit_key(kind, value="", label=""):
    from wodzik.ui.keygrid import Key
    return Key("edit:x", label or value, kind, value)


def test_editing_a_word_checks_the_field_first_and_after(kb):
    typed(kb, "ala ma kota i psa ")
    s = _edit_controller(kb)
    s._open_edit()
    assert s._edit == {"step": "words"}
    at = kb.composer.text.index("kota")
    s._on_edit_key(_edit_key("edit_word", str(at), "kota"))
    assert s._edit["step"] == "word" and s._edit["word"] == "kota"
    s._on_edit_key(_edit_key("edit_delete"))
    assert kb.out.buffer == "ala ma i psa " and s._edit is None and s._edit_check == "ala ma i psa "
    s.caret_seen.emit(kb.out.buffer)   # the check after it: all well, nothing forgotten
    assert s._edit_check is None and kb.composer.text == "ala ma i psa "


def test_editing_refuses_when_the_field_shows_other_text(kb):
    typed(kb, "ala ma kota ")
    s = _edit_controller(kb)
    s.field = lambda: "zupełnie co innego "   # e.g. the program changed the text itself
    s._open_edit()
    s._on_edit_key(_edit_key("edit_word", str(kb.composer.text.index("kota")), "kota"))
    s._on_edit_key(_edit_key("edit_delete"))
    assert kb.out.buffer == "ala ma kota " and s._edit["step"] == "note"
    s.field = lambda: None                     # a program that does not show its text
    s._edit = None
    s._open_edit()
    s._on_edit_key(_edit_key("edit_word", str(kb.composer.text.index("kota")), "kota"))
    s._on_edit_key(_edit_key("edit_delete"))
    assert kb.out.buffer == "ala ma kota " and "nie pokazuje" in s._edit["note"]


def test_a_failed_check_after_an_edit_forgets_the_text(kb):
    typed(kb, "ala ma kota ")
    s = _edit_controller(kb)
    s._open_edit()
    s._on_edit_key(_edit_key("edit_word", str(kb.composer.text.index("kota")), "kota"))
    s._on_edit_key(_edit_key("edit_pick", "kot"))
    assert kb.out.buffer == "ala ma kot "
    s.caret_seen.emit("ala ma kotkot ")      # the program did something else with the keys
    assert kb.composer.text == "" and s._edit["step"] == "note"


def test_retype_word_leaves_the_caret_in_its_place_then_back_to_the_end(kb):
    typed(kb, "ala ma xqzw i psa ")
    comp = kb.composer
    assert comp.retype_word(comp.text.index("xqzw"), "xqzw")
    assert kb.out.buffer == "ala ma i psa " and comp.text == "ala ma " and comp.tail == "i psa "
    typed(kb, "kota ")                     # typed where the word was, its space included
    assert kb.out.buffer == "ala ma kota i psa "
    comp.to_end()
    assert kb.out.caret is None and comp.text == "ala ma kota i psa " and comp.tail == ""
    typed(kb, "dalej")
    assert kb.out.buffer == "ala ma kota i psa dalej"


def test_a_swipe_in_place_of_a_word_gets_one_space(kb):
    typed(kb, "ala ma xqzw psa ")
    comp = kb.composer
    comp.retype_word(comp.text.index("xqzw"), "xqzw")
    comp.swipe(["kota"])
    assert kb.out.buffer == "ala ma kota psa "


def test_the_text_after_the_caret_is_forgotten_on_reset(kb):
    typed(kb, "ala ma xqzw psa ")
    comp = kb.composer
    comp.retype_word(comp.text.index("xqzw"), "xqzw")
    kb.key("enter")                        # a line break in place: the rest is still right after the caret
    assert comp.tail == "psa "
    kb.combo(["ctrl", "a"])                # anything else: the caret may be anywhere
    assert comp.tail == "" and comp.text == ""


def test_retype_and_to_end_from_the_bar(kb):
    typed(kb, "ala ma xqzw psa ")
    s = _edit_controller(kb)
    s._open_edit()
    s._on_edit_key(_edit_key("edit_word", str(kb.composer.text.index("xqzw")), "xqzw"))
    s._on_edit_key(_edit_key("edit_retype"))
    assert kb.out.buffer == "ala ma psa " and kb.composer.tail == "psa "
    typed(kb, "kota ")
    s._on_edit_key(_edit_key("edit_end"))
    assert kb.out.caret is None and kb.composer.text == "ala ma kota psa "



def test_the_words_to_edit_are_the_ones_the_preview_shows(kb):
    s = _edit_controller(kb)
    typed(kb, "ala ma kota, ")
    assert [w for _, w in s._editable_words()] == ["ala", "ma", "kota"]   # just after the comma: still shown
    typed(kb, "a pies ")
    assert [w for _, w in s._editable_words()] == ["a", "pies"]          # the strip moved on to the new part
    typed(kb, "biega. Kot")
    assert [w for _, w in s._editable_words()] == ["Kot"]


def test_an_edited_word_is_taken_back_from_the_personal_dictionary(learning):
    typed(learning, "mam xqzwy i ")
    comp, personal = learning.composer, learning.personal
    assert personal.uses.get("xqzwy") == 1          # a new word, counted when it was finished
    assert comp.edit_word(comp.text.index("xqzwy"), "xqzwy", "")
    assert "xqzwy" not in personal.uses
    typed(learning, "znow xqzwy ")
    comp.retype_word(comp.text.index("xqzwy"), "xqzwy")
    assert "xqzwy" not in personal.uses


def test_retype_in_place_works_in_t9(kb):
    typed(kb, "ala ma xqzw psa ")
    comp = kb.composer
    comp.retype_word(comp.text.index("xqzw"), "xqzw")
    for digit in "5682":                                   # k-o-t-a on the T9 keys
        kb.t9(digit)
    kb.key("space")
    import re
    assert re.fullmatch(r"ala ma \w{4} psa ", kb.out.buffer), kb.out.buffer   # the T9 word in its place
    assert comp.tail == "psa "
    comp.to_end()
    assert kb.out.caret is None and comp.text == kb.out.buffer


def test_corrections_change_polish_marks_and_slips_despite_them():
    from wodzik.engine.composer import Composer
    lex = Lexicon([("część", 5.4), ("cześć", 5.6), ("częstość", 4.0), ("dom", 6.0), ("dym", 4.5)])
    out = BufferOutput()
    comp = Composer(out, Predictor({"pl": lex}, "pl"), TypingOptions())
    comp.text = "część dom "
    assert comp.corrections(0, "część")[:1] == ["cześć"]     # the same letters, other marks
    comp.text = "Część "
    assert comp.corrections(0, "Część")[:1] == ["Cześć"]     # in the case typed


def test_corrections_put_a_proper_name_last():
    from wodzik.engine.composer import Composer
    lex = Lexicon([("może", 6.4), ("Mozę", 1.9), ("możesz", 5.5), ("morze", 4.5)])
    comp = Composer(BufferOutput(), Predictor({"pl": lex}, "pl"), TypingOptions())
    comp.text = "jutro może "
    found = comp.corrections(6, "może")
    assert found[0] != "Mozę" and found[-1] == "Mozę"   # the river's case form, not the first offer


def test_editing_opens_from_the_second_word(kb):
    s = _edit_controller(kb)
    typed(kb, "ala ")
    s._open_edit()
    assert s._edit is None                 # the first word is fixed with Backspace and the bar as usual
    typed(kb, "ma ")
    s._open_edit()
    assert s._edit == {"step": "words"}


def test_a_deleted_swipe_leaves_no_pair_in_the_history(learning):
    learning.swipe(["dobrze"])
    learning.swipe(["dom", "dobry"])
    assert learning.personal.pairs["dobrze"] == {"dom": 1}
    learning.composer.backspace()
    assert "dobrze" not in learning.personal.pairs and learning.personal.recent.share("dom") == 0
    assert learning.personal.recent.share("dobrze") > 0


def test_a_word_typed_lately_comes_up_after_fewer_letters(learning):
    predictor = learning.composer.predictor
    before = predictor.suggest("do", 15)
    last = before[-1]
    for _ in range(20):
        learning.personal.recent.add(last)
    assert predictor.suggest("do", 15).index(last) < len(before) - 1
    learning.personal.clear()
    assert predictor.suggest("do", 15) == before
