"""The bar during a swipe, a swipe dropped on one of its words, and a swipe repeated after its word was deleted."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from wodzik.app import Controller
from wodzik.engine.gestures import GestureLog
from wodzik.engine.lexicon import Lexicon
from wodzik.engine.predictor import Predictor
from wodzik.engine.swipe import SURE_MARGIN, Retry, SwipeDecoder, qwerty_centers
from wodzik.ui import layouts
from wodzik.ui.keygrid import KeyGrid
from wodzik.ui.theme import build_theme

app = QApplication.instance() or QApplication([])


def path_of(letters: str, part: float = 1.0) -> list:
    centers = qwerty_centers()
    stops = np.array([centers[ch] for ch in letters])
    line = np.concatenate([a + (b - a) * np.linspace(0, 1, 20)[:, None] for a, b in zip(stops, stops[1:])])
    return line[:int(len(line) * part)].tolist()


def test_longer_words_begin_like_the_path_and_go_on():
    lex = Lexicon([("klawiatura", 4.5), ("klawisz", 4.5), ("pogoda", 5.0), ("kla", 4.0)])
    found = SwipeDecoder(Predictor({"pl": lex}, "pl")).longer_words(path_of("klawiatura", 0.5), 4)
    assert found[0] == "klawiatura" and "pogoda" not in found and "kla" not in found


def test_a_deleted_reading_goes_last_when_the_swipe_is_repeated():
    retry, path, words = Retry(), path_of("ikona"), ["Ilona", "ikona", "ikony"]
    assert retry.reorder(path, "moja", words) == words
    retry.begin(path, "moja", "Ilona")
    retry.settle(None)
    assert retry.reorder(path, "moja", words) == ["ikona", "ikony", "Ilona"]
    assert retry.reorder(path, "inna", words) == words            # elsewhere in the text
    assert retry.reorder(path_of("pogoda"), "moja", words) == words   # another word
    retry.begin(path, "moja", "ikona")
    retry.settle("ikona")   # this one stayed
    assert retry.reorder(path, "moja", words) == words


def test_the_bar_stays_put_while_the_cursor_heads_for_it():
    heads = Controller._heads_for_bar
    assert heads((4, 1.5), (4.5, 1.0))
    assert heads((3, 0.5), (4, 0.4))            # nearly level, towards a word further right
    assert not heads((4, 0.5), (4.5, 1.0))      # down
    assert not heads((9, 2.5), (10, 2.4))       # to the next letter: it would leave the keys far to the side
    assert not heads((4, 1.5), (4.0, 1.45))     # stands still


def test_the_bar_reads_the_swipe_only_where_the_cursor_stands_still():
    from types import SimpleNamespace as NS
    reads = []
    s = NS(_preview_held=False, _preview_in_bar=False, _reads_swipes=lambda: True, _preview_seen=None,
           _preview_rest=None, _preview=None, _heads_for_bar=Controller._heads_for_bar, _preview_busy=False,
           _preview_points=0, _swipe_points=lambda p: p, composer=NS(swipe_context=lambda: None), decoder=None,
           _preview_id=0, t9_mode=False, _previewer=NS(submit=reads.append))
    look = lambda points: Controller.on_swipe_moved(s, points)
    look([(1.0, 1.5)])
    look([(1.0, 1.5), (2.0, 1.5)])                       # on the move: the bar keeps its words
    assert reads == []
    look([(1.0, 1.5), (2.0, 1.5), (2.05, 1.5)])          # it stops
    assert len(reads) == 1


def test_a_swipe_released_above_the_keys_goes_to_the_drop_target():
    grid = KeyGrid(build_theme("graphite"))
    grid.set_rows(layouts.key_rows("letters", polish=True))
    grid.resize(1000, 280)
    grid.swipe_enabled = grid.preview_swipe = True
    grid.grab()
    swiped, seen, take = [], [], [True]
    grid.swiped.connect(swiped.append)
    grid.drop_target = lambda pos, released: seen.append(released) or (released and take[0])

    def send(kind, pos, buttons=Qt.MouseButton.LeftButton):
        button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
        QApplication.sendEvent(grid, QMouseEvent(kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier))

    for taken in (True, False):
        take[0] = taken
        start = grid.key_rect("c:s").center()
        send(QEvent.Type.MouseButtonPress, start)
        send(QEvent.Type.MouseMove, grid.key_rect("c:r").center())
        send(QEvent.Type.MouseMove, QPointF(300, -20))
        send(QEvent.Type.MouseButtonRelease, QPointF(300, -20), Qt.MouseButton.NoButton)
        assert seen[-1] is True and not grid._preview.isActive()
        assert len(swiped) == (0 if taken else 1)
    assert len(grid.swipe_times) == len(swiped[0])
    grid.deleteLater()


def test_a_swipe_begun_on_a_symbol_beside_a_letter_starts_on_that_letter():
    grid = KeyGrid(build_theme("graphite"))
    grid.set_rows(layouts.key_rows("letters", polish=True))
    grid.resize(1000, 280)
    grid.swipe_enabled = True
    grid.grab()
    swiped, clicked = [], []
    grid.swiped.connect(swiped.append)
    grid.activated.connect(lambda key, right: clicked.append(key.value))

    def send(kind, pos, buttons=Qt.MouseButton.LeftButton):
        button = Qt.MouseButton.NoButton if kind == QEvent.Type.MouseMove else Qt.MouseButton.LeftButton
        QApplication.sendEvent(grid, QMouseEvent(kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier))

    comma, m, a = (grid.key_rect(k).center() for k in ("c:,", "c:m", "c:a"))
    send(QEvent.Type.MouseButtonPress, comma)
    send(QEvent.Type.MouseMove, a)
    send(QEvent.Type.MouseButtonRelease, a, Qt.MouseButton.NoButton)
    assert len(swiped) == 1 and not clicked
    assert swiped[0][0] == grid._swipe_path([m])[0]   # the decoder sees it start on m
    send(QEvent.Type.MouseButtonPress, comma)             # a click on the comma still types it
    send(QEvent.Type.MouseButtonRelease, comma, Qt.MouseButton.NoButton)
    assert clicked == [","] and len(swiped) == 1
    grid.set_rows(layouts.key_rows("sym1", polish=True))  # no letters near: a drag starts no swipe
    grid.grab()
    send(QEvent.Type.MouseButtonPress, grid.key_rect("c:,").center())
    send(QEvent.Type.MouseMove, QPointF(100, 100))
    send(QEvent.Type.MouseButtonRelease, QPointF(100, 100), Qt.MouseButton.NoButton)
    assert len(swiped) == 1
    grid.deleteLater()


def test_a_recorded_swipe_keeps_when_each_point_was_drawn():
    log = GestureLog()
    log.enabled = True
    points = [(i / 50, 0.5) for i in range(300)]
    log.begin("qwerty", "pl", points, ["kot"], None, [10 + i / 100 for i in range(300)])
    log.settle("kot")
    record = next(log.records())
    assert len(record["times"]) == len(record["points"]) and record["times"][0] == 0 and record["times"][-1] == 2990


def test_the_network_reads_the_letters_of_a_path():
    from wodzik.engine.swipe import _resample
    from wodzik.engine.swipe_net import SwipeNet
    net, centers = SwipeNet(), layouts.letter_centers()
    path = np.array([centers[ch] for ch in "klawiatura"], dtype=np.float32)
    chances = net.letters(_resample(path[None], net.points)[0])
    assert chances.shape == (net.points, 27) and np.allclose(chances.sum(axis=1), 1, atol=1e-4)
    costs = net.costs(chances, ["kosztowna", "klawiatura", "kla", "klatura"])
    assert costs.argmin() == 1


def test_spell_reads_letters_the_network_is_sure_of_under_the_letter_model():
    from wodzik.engine.spell import LetterModel, spell
    model = LetterModel.load("pl")
    chances = np.zeros((4 * len("numpy") + 2, 27), dtype=np.float32)
    chances[:, 0] = 1.0
    for i, ch in enumerate("numpy"):   # each letter sure for two points, no letter between
        row = 4 * i + 1
        chances[row:row + 2] = 0.02 / 26
        chances[row:row + 2, ord(ch) - 96] = 0.98
    assert spell(chances, model) == ["numpy"]
    after = model.row((16, 18, 26))   # after "prz" a "y" is far likelier than a "q"
    assert after[ord("y") - 96] > after[ord("q") - 96] + 3


def test_a_swipe_no_dictionary_word_fits_offers_its_letters_after_the_readings():
    from wodzik.engine.swipe_net import SwipeNet
    words = [("pisz", 5.0), ("psie", 4.0), ("pyszne", 4.0), ("sie", 6.0), ("dom", 5.0)]
    centers = layouts.letter_centers()
    stops = np.array([centers[ch] for ch in "pyside"])
    line = np.concatenate([a + (b - a) * np.linspace(0, 1, 8)[:, None] for a, b in zip(stops, stops[1:])])
    # "pysie" and "psie" both fit: the decoder is unsure, so it spells
    decoder = SwipeDecoder(Predictor({"pl": Lexicon(words + [("pysie", 3.0)])}, "pl"), centers, net=SwipeNet())
    found, margin = decoder.read(line.tolist(), 4, spell=True)
    assert found and margin < SURE_MARGIN and decoder.spelled == "pyside"
    decoder.read(line.tolist(), 4)   # not asked: nothing read
    assert decoder.spelled == ""
    # only "psie" fits: a sure reading is not second-guessed
    decoder = SwipeDecoder(Predictor({"pl": Lexicon(words)}, "pl"), centers, net=SwipeNet())
    found, margin = decoder.read(line.tolist(), 4, spell=True)
    assert found[0] == "psie" and margin >= SURE_MARGIN and decoder.spelled == ""
    # ... unless the swipe was slow: the user slows down for a word the dictionary lacks
    length = float(np.hypot(*np.diff(line, axis=0).T).sum())
    quick = np.linspace(0, length / 12, len(line)).tolist()   # 12 key widths a second, as usual
    decoder.read(line.tolist(), 4, spell=True, times=quick)
    assert decoder.spelled == ""
    slow = np.linspace(0, length / 4, len(line)).tolist()
    decoder.read(line.tolist(), 4, spell=True, times=slow)
    assert decoder.spelled == "pyside"


def test_a_pause_of_a_slow_swipe_pulls_the_letter_reading_towards_its_key():
    from wodzik.engine.swipe_net import SwipeNet
    centers = layouts.letter_centers()
    decoder = SwipeDecoder(Predictor({"pl": Lexicon([("dom", 5.0)])}, "pl"), centers, net=SwipeNet())
    a, g = np.array(centers["a"]), np.array(centers["g"])
    path = a + (g - a) * np.linspace(0, 1, 41)[:, None]
    times = np.linspace(0, 1, 41)
    times[21:] += 1.0   # a second's stop on the middle point, over "d"
    chances = np.full((32, 27), 1 / 27)
    pulled = decoder._pull_pauses(chances, path.tolist(), times.tolist())
    d = 1 + ord("d") - 97
    assert pulled[:, d].max() > 0.5 > chances[:, d].max()
    assert np.allclose(pulled.sum(axis=1), 1.0)
    assert (pulled[:, d] > chances[:, d]).sum() == 1   # only where it stopped


def test_spelled_letters_come_last_in_the_bar_and_replace_the_word_when_picked():
    from wodzik.engine.composer import Composer, TypingOptions
    from wodzik.engine.keyboard import KeyboardLogic
    from wodzik.output import BufferOutput
    out = BufferOutput()
    predictor = Predictor({"pl": Lexicon([("psie", 4.0), ("pisz", 5.0)])}, "pl")
    composer = Composer(out, predictor, TypingOptions())
    logic = KeyboardLogic(out, composer, lambda: 0.0)
    logic.swipe(["psie", "pisz"])
    composer.offer_spelled("pyside")
    assert composer.swipe_alternatives() == ["pisz", "pyside"]
    composer.offer_spelled("pisz")   # a reading already offered: nothing new
    assert composer.swipe_alternatives() == ["pisz", "pyside"]
    logic.pick("pyside")
    assert out.buffer == "pyside " and composer.swipe_alternatives() == []


def test_the_t9_network_reads_the_fields_of_a_path():
    from wodzik.engine.swipe import _resample
    from wodzik.engine.swipe_net import T9_NET_FILE, SwipeNet
    net, centers = SwipeNet(T9_NET_FILE), layouts.t9_centers()
    fields = [centers[k] for k in "2846"]   # "atmo" goes through fields 2 8 4 6
    path = np.array(fields, dtype=np.float32)
    chances = net.letters(_resample(path[None], net.points)[0])
    assert chances.shape == (net.points, 1 + len(centers))
    costs = net.costs(chances, ["bdhf", "ageh", "agh"])   # field n of T9_KEYS is the letter a + n
    assert costs.argmin() == 1


def test_the_bar_shows_again_the_words_the_cursor_set_off_for():
    from types import SimpleNamespace
    seen_at_rest, read_on_the_way = (["prze"], ["przed", "przez"]), (["przed"], ["przepis"])

    def arrive(gone: float) -> tuple:
        s = SimpleNamespace(_preview=read_on_the_way, _preview_seen=(4.0, 0.8), refresh=lambda: None,
                            _preview_rest=((3.0, 0.5), gone, seen_at_rest))
        Controller._recall_preview(s, (5.5, -0.4))
        return s._preview

    assert arrive(1.1) == seen_at_rest       # a small dip on the way
    assert arrive(4.0) == read_on_the_way    # more letters were swiped since it rested


def short_words() -> Predictor:
    return Predictor({"pl": Lexicon([("jak", 6.9), ("jaj", 4.3), ("ma", 6.5), ("ms", 4.2), ("o", 7.2), ("i", 7.5),
                                     ("ich", 6.2), ("na", 7.4)])}, "pl")


def test_a_path_that_stops_short_of_a_common_short_word_still_reads_as_it():
    centers = qwerty_centers()
    j, a, k = (np.array(centers[ch]) for ch in "jak")
    end = k - (k - a) / np.linalg.norm(k - a) * 0.52   # just past the middle between k and j
    path = np.concatenate([j + (a - j) * np.linspace(0, 1, 25)[:, None], a + (end - a) * np.linspace(0, 1, 25)[:, None]])
    assert SwipeDecoder(short_words()).decode(path.tolist(), 3)[0] == "jak"


def test_a_missed_click_in_a_short_word_offers_the_common_word():
    predictor = short_words()
    assert "o" in predictor.suggest("i", 8) and predictor.suggest("ns", 8)[0] == "na"
    assert "ms" not in predictor.suggest("ma", 8)   # only common words


def test_a_short_rare_swiped_word_is_not_learned_unless_picked():
    from wodzik.engine.composer import Composer, TypingOptions
    from wodzik.engine.personal import PersonalDictionary
    from wodzik.output import BufferOutput
    predictor, personal = short_words(), PersonalDictionary()
    predictor.history = personal
    composer = Composer(BufferOutput(), predictor, TypingOptions(), personal)
    composer.swipe(["na"])
    composer.swipe(["jaj", "jak"])
    assert personal.uses == {} and "na" not in personal.pairs
    composer.pick("jak")
    assert personal.pairs["na"] == {"jak": 1}
    composer.backspace()
    assert "na" not in personal.pairs
    composer.swipe(["jak", "jaj"])
    composer.pick("jaj")
    assert personal.uses == {"jaj": 1} and personal.pairs["na"] == {"jaj": 1}


def swipe_of(key: str, centers, shift=(0.0, 0.0), short: float = 0.0) -> np.ndarray:
    stops = np.array([centers[ord(ch) - 97] for ch in key], dtype=np.float32)
    way = stops[-1] - stops[-2]
    stops[-1] -= way / np.linalg.norm(way) * short
    parts = [a + (b - a) * np.linspace(0, 1, 20, dtype=np.float32)[:, None] for a, b in zip(stops, stops[1:])]
    return np.concatenate(parts) + np.array(shift, dtype=np.float32)


def taught(shift=(0.0, 0.0), short: float = 0.0, noise: float = 0.1, swipes: int = 120):
    from wodzik.engine.hand import Hand
    hand, centers, rng = Hand(), SwipeDecoder(short_words()).centers, np.random.default_rng(3)
    keys = ["jak", "ma", "ich", "na", "przez", "dom"]
    for i in range(swipes):
        path = swipe_of(keys[i % len(keys)], centers, shift, short)
        path[0] += rng.normal(0, noise, 2)
        path[-1] += rng.normal(0, noise, 2)
        hand.learn(path, keys[i % len(keys)], centers)
    return hand, centers


def test_a_steady_habit_of_the_hand_is_taken_out_of_the_path():
    hand, centers = taught(shift=(-0.4, 0.2))
    assert np.abs(hand.correct(swipe_of("jak", centers, (-0.4, 0.2))) - swipe_of("jak", centers)).max() < 0.06
    hand, centers = taught(short=0.5)
    straight = swipe_of("na", centers, short=0.5)
    assert np.linalg.norm(hand.correct(straight)[-1] - centers[0]) < 0.1
    assert (hand.correct(straight, ended=False) == straight).all()


def test_a_hand_that_aims_well_or_is_not_known_yet_changes_nothing():
    for hand, centers in (taught(), taught(shift=(-0.4, 0.0), swipes=20), taught(short=0.15)):
        path = swipe_of("jak", centers)
        assert hand.correct(path) is path and hand.tolerance == 1.0


def test_a_hand_that_scatters_gets_more_tolerance():
    assert taught(noise=0.45)[0].tolerance > 1.5


def test_the_hand_survives_a_restart_stays_out_of_a_backup_and_is_cleared(tmp_path):
    from wodzik.engine.personal import PersonalDictionary
    hand, centers = taught(shift=(-0.4, 0.0))
    personal = PersonalDictionary(tmp_path / "personal.dat")
    for _ in range(40):
        personal.note_swipe(swipe_of("jak", centers, (-0.4, 0.0)), "jak", centers)
    personal.save()
    again = PersonalDictionary(tmp_path / "personal.dat")
    path = swipe_of("jak", centers, (-0.4, 0.0))
    assert np.allclose(again.hand.correct(path), swipe_of("jak", centers), atol=0.02)
    assert "hand" not in again.export_data()
    kept = again.hand
    again.clear()
    assert again.hand is kept and kept.correct(path) is path   # the decoder holds the same object
    kept.load([["x"], [0, 0, 0, 0, float("nan")], None])       # a damaged file
    assert not kept.dump()


def test_the_hand_learns_only_settled_words_and_only_with_learning_on():
    from types import SimpleNamespace as NS
    learned = []

    def settle(final, learn=True, secret=False, path=((0, 0), (1, 1))):
        s = NS(gestures=NS(settle=lambda f: None), _retry=NS(settle=lambda f: None), _swiped_path=path,
               composer=NS(options=NS(learn=learn), secret=secret), swipe=NS(centers=None),
               personal=NS(note_swipe=lambda path, key, centers: learned.append(key)))
        Controller._swipe_settled(s, final)
        assert s._swiped_path is None

    settle(None)
    settle("żółć", learn=False)
    settle("żółć", secret=True)
    settle("żółć", path=None)   # T9, or dropped on a word in the bar
    assert learned == []
    settle("Żółć")
    assert learned == ["zolc"]


def test_a_sure_swipe_offers_fewer_other_readings():
    from wodzik.app import readings_shown
    from wodzik.engine.swipe import SURE_MARGIN, SwipeDecoder
    read = ["kot", "kit", "kat", "kąt", "lot", "kos"]
    assert readings_shown(read, read, SURE_MARGIN) == 3
    assert readings_shown(read, read, SURE_MARGIN - 0.1) == 5
    # a repeated swipe put the deleted reading last: the word now first was not the sure one
    assert readings_shown(read, read[1:] + read[:1], SURE_MARGIN + 5) == 5
    decoder = SwipeDecoder(short_words())
    assert decoder.read([(1.0, 1.0), (1.1, 1.0)]) == ([], 0.0)   # too short to be a swipe
    words, margin = decoder.read(path_of("jak"), 3)
    assert words == decoder.decode(path_of("jak"), 3) and margin > 0
