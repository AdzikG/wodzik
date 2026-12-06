import pytest

from wodzik.engine.composer import Composer, TypingOptions
from wodzik.engine.emoji import EmojiIndex
from wodzik.engine.lexicon import Lexicon
from wodzik.engine.predictor import Predictor
from wodzik.output import BufferOutput
from wodzik.ui.layouts import emoji_set, suggestion_row


@pytest.fixture(scope="module")
def index():
    return EmojiIndex()


def test_polish_words_find_their_emoji(index):
    familiar = frozenset(emoji_set())
    assert index.search("serce", 3, familiar)[0] == "❤️"      # with the variation selector, as keyboards send it
    assert index.search("kocham", 3, familiar)[0] == "❤️"
    assert index.search("dom", 3)[0] == "🏠"                  # the name is the word
    assert "🍺" in index.search("piwo", 3)
    assert "☕" in index.search("kawa", 3)


def test_diacritics_are_optional_and_small_words_find_nothing(index):
    assert index.search("slonce", 3) == index.search("słońce", 3) and index.search("slonce", 3)
    assert index.search("się", 3) == [] and index.search("w", 3) == []


def test_a_beginning_finds_words_only_when_nothing_matches_whole(index):
    assert index.search("kotek", 3)[0] in ("🐈", "🐱")
    assert index.search("xyzq", 3) == []


def test_emoji_come_after_three_words_in_the_bar():
    row = suggestion_row(["serce", "sercem", "sercu", "serca"], None, 15, emoji=("❤️", "💖"))[0]
    assert [k.kind for k in row] == ["suggestion"] * 3 + ["emoji"] * 2 + ["suggestion"]


def test_picking_an_emoji_right_after_a_swipe_replaces_the_swiped_word():
    out = BufferOutput()
    composer = Composer(out, Predictor({"pl": Lexicon([("serce", 5.0), ("to", 7.0)])}, "pl"), TypingOptions())
    composer.swipe(["to"])
    composer.swipe(["serce", "serca"])
    assert composer.swiped_word() == "serce"      # what the bar looks emoji up by
    composer.pick_emoji("❤️")
    assert out.buffer == "to ❤️ " and composer.swiped_word() == ""


def test_picking_an_emoji_replaces_the_word():
    out = BufferOutput()
    composer = Composer(out, Predictor({"pl": Lexicon([("serce", 5.0), ("to", 7.0)])}, "pl"), TypingOptions())
    for ch in "to serce":
        composer.space() if ch == " " else composer.type_char(ch)
    composer.pick_emoji("❤️")
    assert out.buffer == "to ❤️ "
