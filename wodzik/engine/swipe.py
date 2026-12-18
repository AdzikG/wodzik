"""Swipe decoding: which word was meant by a cursor path dragged over the letter keys.

Template matching in the spirit of SHARK2 (Kristensson & Zhai): the path is compared
with the ideal polyline through the key centres of every plausible word, and the
geometric fit is combined with how likely the word is in its context.

Coordinates are in key units: x counts key widths, y counts rows.
"""
import re
from math import log10

import numpy as np

from .lexicon import Lexicon, load_cached, save_cached
from .spell import LetterModel
from .spell import spell as spell_letters
from .textutil import _ROWS, fold

POINTS = 24             # every path is resampled to this many equidistant points
MAX_LETTERS = 20        # longer words are not swiped
MIN_LENGTH = 0.6        # shorter drags are slips of a click, not swipes
END_RADIUS = 1.6        # the path must start and end this close to the word's first and last key
SIGMA = 0.40            # geometric tolerance: mean distance that costs one unit of score
END_WEIGHT = 0.5        # extra weight of the two end points
LANGUAGE_WEIGHT = 0.55  # how much one zipf step counts against geometric cost
SHORTLIST = 80          # letter sequences that go on to word-level scoring
GROUP_WORDS = 12        # most frequent words considered per sequence
CHUNK = 6000            # templates built at once, bounds peak memory
# Building a template costs far more than comparing it, and a gesture between crowded keys has
# tens of thousands of candidates. So every sequence keeps a coarse template, built once per
# layout, and only the candidates that look best on it get the full comparison.
COARSE_POINTS = 6       # points of the coarse template, the two ends among them
COARSE_KEEP = 3000      # candidates that go on to the full comparison
# The network (swipe_net.py) has a say among the best candidates: on recorded gestures it took the first reading
# from 88.6% to 91.4% right (2026-12-04, weights 0.1 to 0.2 alike)
NET_WEIGHT = 0.15
NET_WORDS = 25
# A reading without a dictionary (engine/spell.py) is offered when the network finds it this much likelier
# (-log) than the best word. On the user's swipes, simulating a missing word (2026-12-11): at 4 it came up
# on 19% of ordinary swipes and gave the right word for 31% of missing ones; at 0, 26% and 44%; at 8, 10% and 17%.
SPELL_GAP = 2.0
SPELL_MIN_KEYS = 3
# A swipe this slow (key widths a second) asks for its letters: the user slows down for a word the dictionary
# lacks. Recorded swipes went 13.4 at the median, 1.4% under 6 (2026-12-11). Timing did not help the decoder
# itself: weighting slow stretches or pulling pauses to keys left the readings as they were or worse.
SLOW_SWIPE = 6.0
# In a slow swipe the pauses pull the letter reading towards their keys (_pull_pauses): asked by the user,
# who stops on the letters of such a word; measured neutral on ordinary swipes.
SPELL_PAUSE = 1.5
SPELL_PULL = 0.5
# How far the best reading leads the second (score units, after the network) for a swipe to count as sure.
# On 2298 recorded gestures (2026-12-05) 58% were sure and only 3.8% of those misread, against 33% of the rest:
# the bar offers fewer other readings after a sure swipe.
SURE_MARGIN = 2.0
UNIGRAM_WEIGHT, BIGRAM_WEIGHT = 0.3, 0.7
# Other forms of the best reading (przykładu: przykłady, przykład) are what the user most often
# meant instead, so they compete for the remaining places with a head start over look-alike paths.
FORM_STEM = 3           # letters a form must share with the best reading at the very least
FORM_ENDING = 2         # ... and how many of its last letters may differ
FORM_WORDS = 12         # most frequent forms considered
FORM_BONUS = 2.0
NAME_PENALTY = 1.0      # zipf steps off a capitalised dictionary word: subtitles inflate names (Adler for alert)
# A swipe over two or three keys says little by its shape: a path that stops short of "ma" ends on "ms", of "jak"
# on "jaj". Of 24 recorded readings of two keys rarer than zipf 4.5 only 3 were meant (2026-12-04).
SHORT_ZIPF = 5.5
SHORT_PENALTY = {2: 2.5, 3: 0.5}   # keys on the path -> score taken off per zipf step below SHORT_ZIPF
# While the swipe goes on: longer words whose path begins like the one drawn so far (longer_words)
LONGER_ZIPF = 3.6       # only words at least this frequent: rarer ones cost time and found fewer words
LONGER_REST = 1.0       # ... that go on at least this far, in key widths, past the cursor
LONGER_START = 0.8      # ... and start this close to where the swipe started
LONGER_POINTS = 8
LONGER_SHORTLIST = 60
# A swipe repeated after its word was deleted: recorded gestures (2026-12-04) closer than this that read the
# same again were wrong again in 10 of 11 cases; further apart the user often did mean the same word
RETRY_DISTANCE = 0.6

_REPEAT = re.compile(r"(.)\1+")
_DIGIT = re.compile(r"\d")   # a word with a digit cannot be swiped (TERG4 is not terg)
_A = ord("a")


def qwerty_centers() -> dict[str, tuple[float, float]]:
    """Key centres of a bare QWERTY block; the application passes those of its real layout."""
    return {ch: (x + off + 0.5, y + 0.5) for y, (row, off) in enumerate(_ROWS) for x, ch in enumerate(row)}


def path_key(folded: str) -> str:
    """The keys a swipe of this word visits: its letters with repeats collapsed (zoo -> zo)."""
    if not (folded.isascii() and folded.isalpha()):
        folded = "".join(ch for ch in folded if "a" <= ch <= "z")
    return _REPEAT.sub(r"\1", folded)


THIN_STEP = 0.2   # a swipe made by resting (auto-click) keeps one point per this many key widths


def thin(points: list[tuple[float, float]], step: float = THIN_STEP) -> list[tuple[float, float]]:
    """A path without its tremble: a point only once the cursor is `step` key widths from the last one kept,
    and the last point always. A slow, shaky path (a swipe made by resting the cursor, a hand that trembles)
    otherwise piles up length in small zigzags, which the even resampling takes for the shape of the word:
    in simulation that cost 40 points of top-1 accuracy, thinned it is back to that of a plain swipe."""
    if not points:
        return []
    kept = [points[0]]
    for x, y in points[1:-1]:
        if np.hypot(x - kept[-1][0], y - kept[-1][1]) >= step:
            kept.append((x, y))
    if len(points) > 1:
        kept.append(points[-1])
    return kept


def _fit(templates: np.ndarray, gesture: np.ndarray) -> np.ndarray:
    """How far each (C, n, 2) template lies from the (n, 2) gesture: mean distance, the ends counted extra."""
    diff = templates - gesture[None]
    dist = np.hypot(diff[:, :, 0], diff[:, :, 1])
    return dist.mean(axis=1) + END_WEIGHT * (dist[:, 0] + dist[:, -1]) / 2


def _slow(points, times: list[float] | None) -> bool:
    """The swipe went slower than SLOW_SWIPE key widths a second."""
    if not times or len(points) < 2 or times[-1] <= times[0]:
        return False
    path = np.asarray(points, dtype=np.float64)
    length = float(np.hypot(*np.diff(path, axis=0).T).sum())
    return length / (times[-1] - times[0]) < SLOW_SWIPE


def _resample(paths: np.ndarray, n: int) -> np.ndarray:
    """(C, L, 2) polylines -> (C, n, 2) points spaced evenly along each line."""
    count, length = paths.shape[:2]
    step = np.diff(paths, axis=1)
    seg = np.hypot(step[:, :, 0], step[:, :, 1])
    cum = np.concatenate([np.zeros((count, 1), dtype=seg.dtype), np.cumsum(seg, axis=1)], axis=1)
    total = cum[:, -1:]
    grid = np.linspace(0.0, 1.0, n)
    # the segment each point falls on, for all lines in one binary search: line i owns [2i, 2i + 1]
    base = 2.0 * np.arange(count, dtype=np.float64)[:, None]
    marks = (cum[:, 1:] / np.where(total > 0, total, 1.0) + base).ravel()
    idx = np.searchsorted(marks, (grid[None, :] + base).ravel(), side="right").reshape(count, n)
    idx -= np.arange(count)[:, None] * (length - 1)
    np.clip(idx, 0, length - 2, out=idx)
    targets = total * grid.astype(seg.dtype)[None, :]
    rows = np.arange(count)[:, None]
    seg_len = seg[rows, idx]
    t = np.clip((targets - cum[rows, idx]) / np.where(seg_len > 0, seg_len, 1.0), 0.0, 1.0)
    start = paths[rows, idx]
    return start + (paths[rows, idx + 1] - start) * t[:, :, None]


class SwipeIndex:
    """Words of one lexicon grouped by the key sequence they are swiped with.

    fields: for layouts where several letters share a key (T9), a str.translate table from
    letters to the key's code letter ('a' for the first key, 'b' for the second...).
    """

    def __init__(self, lex: Lexicon, fields: dict | None = None, name: str = "qwerty"):
        self.lex = lex
        self.name = name
        self.lengths: np.ndarray | None = None
        self.coarse: np.ndarray | None = None   # (groups, COARSE_POINTS, 2) template points as uint8
        self.coarse_scale = 1.0                 # ... in units of 1 / coarse_scale key widths
        self._centers: np.ndarray | None = None
        self._frequent: tuple | None = None     # see frequent()
        saved = load_cached(lex, f"swipe-{name}")
        if saved is not None and len(saved.get("members", ())) and int(saved["size"]) == len(lex):
            # built on an earlier start from this same dictionary file: no need to build it again
            self.members, self.starts, self.codes = saved["members"], saved["starts"], saved["codes"]
            self.zipf, self.pair_start = saved["zipf"], saved["pair_start"]
            return
        entries = []
        for i, folded in enumerate(lex.folds):
            if _DIGIT.search(folded):
                continue
            key = path_key(folded)
            if fields is not None:
                key = _REPEAT.sub(r"\1", key.translate(fields))  # letters on one key are one stop
            if 2 <= len(key) <= MAX_LETTERS:
                entries.append((key[0], key[-1], key, i))
        entries.sort()  # by first and last letter, so each such pair is one contiguous range of groups
        keys: list[str] = []
        starts: list[int] = []
        for pos, entry in enumerate(entries):
            if not keys or entry[2] != keys[-1]:
                keys.append(entry[2])
                starts.append(pos)
        self.members = np.array([e[3] for e in entries], dtype=np.int32)       # word indices, grouped
        self.starts = np.array(starts + [len(entries)], dtype=np.int32)       # group g = members[starts[g]:starts[g+1]]
        # letters of each group, padded with the last one: the padding adds nothing to the polyline
        padded = "".join(k + k[-1] * (MAX_LETTERS - len(k)) for k in keys)
        self.codes = (np.frombuffer(padded.encode("ascii"), dtype=np.uint8).reshape(len(keys), MAX_LETTERS)
                      - _A).astype(np.int8)
        if keys:
            self.zipf = np.maximum.reduceat(lex.zipf[self.members], self.starts[:-1])   # best word of each group
            pair = self.codes[:, 0].astype(np.int32) * 26 + self.codes[:, -1]
        else:
            self.zipf = np.zeros(0, dtype=np.float32)
            pair = np.zeros(0, dtype=np.int32)
        self.pair_start = np.searchsorted(pair, np.arange(26 * 26 + 1)).astype(np.int32)
        save_cached(lex, f"swipe-{name}", members=self.members, starts=self.starts, codes=self.codes,
                    zipf=self.zipf, pair_start=self.pair_start, size=np.int64(len(lex)))

    def set_centers(self, centers: np.ndarray) -> None:
        """Length and coarse template of every group's ideal path on this layout: the two cheap filters."""
        if self._centers is not None and np.array_equal(self._centers, centers):
            return
        self._frequent = None
        saved = load_cached(self.lex, f"swipe-{self.name}-layout")
        if (saved is not None and np.array_equal(saved.get("centers"), centers)
                and len(saved.get("lengths", ())) == len(self.codes)
                and saved["coarse"].shape == (len(self.codes), COARSE_POINTS, 2)):
            self.lengths, self.coarse, self.coarse_scale = saved["lengths"], saved["coarse"], float(saved["scale"])
            self._centers = centers.copy()
            return
        lengths = np.empty(len(self.codes), dtype=np.float32)
        coarse = np.empty((len(self.codes), COARSE_POINTS, 2), dtype=np.uint8)
        used = centers[centers[:, 0] < 1e5]
        scale = 255.0 / max(float(used.max()), 1.0) if len(used) else 1.0
        for lo in range(0, len(self.codes), 50000):
            pts = centers[self.codes[lo:lo + 50000]]
            lengths[lo:lo + 50000] = np.linalg.norm(np.diff(pts, axis=1), axis=2).sum(axis=1)
            coarse[lo:lo + 50000] = np.clip(np.rint(_resample(pts, COARSE_POINTS) * scale), 0, 255)
        self.lengths, self.coarse, self.coarse_scale, self._centers = lengths, coarse, scale, centers.copy()
        save_cached(self.lex, f"swipe-{self.name}-layout", centers=centers, lengths=lengths, coarse=coarse,
                    scale=np.float64(scale))

    def frequent(self) -> tuple[np.ndarray, np.ndarray]:
        """Groups of frequent words in index order, and how far along its ideal path each of their stops lies;
        kept after the first use (under 2 MB in Polish)."""
        if self._frequent is None:
            groups = np.flatnonzero(self.zipf >= LONGER_ZIPF)
            steps = np.linalg.norm(np.diff(self._centers[self.codes[groups]], axis=1), axis=2)
            reach = np.zeros((len(groups), MAX_LETTERS), dtype=np.float32)
            np.cumsum(steps, axis=1, out=reach[:, 1:])
            self._frequent = groups, reach
        return self._frequent


class Retry:
    """A swipe whose word was deleted and that is drawn again: the deleted reading goes last this time.

    begin() after every swipe, settle() when its word is final (None: it was deleted)."""

    def __init__(self) -> None:
        self._last: tuple | None = None     # (outline, context, word) of the last swipe
        self._rejected: tuple | None = None   # (outline, context, the words deleted)

    def begin(self, points, context: str | None, word: str) -> None:
        outline = self._outline(points)
        if self._rejected is not None and not self._again(outline, context):
            self._rejected = None
        self._last = outline, context, word.lower()

    def settle(self, final: str | None) -> None:
        last, self._last = self._last, None
        if final is not None or last is None:
            self._rejected = None
            return
        outline, context, word = last
        earlier = self._rejected[2] if self._rejected is not None else frozenset()
        self._rejected = outline, context, earlier | {word}

    def reorder(self, points, context: str | None, words: list[str]) -> list[str]:
        if self._rejected is None or not words or not self._again(self._outline(points), context):
            return words
        return sorted(words, key=lambda w: w.lower() in self._rejected[2])   # stable: the rest keep their order

    @staticmethod
    def _outline(points) -> np.ndarray:
        return _resample(np.asarray(points, dtype=np.float32)[None], POINTS)[0]

    def _again(self, outline: np.ndarray, context: str | None) -> bool:
        before, where, _ = self._rejected
        return context == where and float(np.hypot(*(outline - before).T).mean()) < RETRY_DISTANCE


class SwipeDecoder:
    """Decoder for one key layout.

    centers: key -> (x, y). On QWERTY the keys are the letters. With `fields` (key -> its letters,
    e.g. {"2": "abc", ...} for T9) several letters share a key and the path visits keys, not letters.
    """

    def __init__(self, predictor, centers: dict[str, tuple[float, float]] | None = None,
                 fields: dict[str, str] | None = None, name: str = "qwerty",
                 sigma: float = SIGMA, end_radius: float = END_RADIUS, net=None, hand=None):
        """net: a SwipeNet, for the QWERTY layout it was trained on (layouts.letter_centers) only.
        hand: the Hand of the user, whose habits are taken out of the path."""
        self.predictor = predictor
        self.net = net
        self.hand = hand
        self.spelled = ""   # after read(spell=True): letters the dictionaries have no word for, or ""
        self._last: tuple | None = None   # (points, readings, network chances, times if slow) of the last read()
        self._letter_models: dict[str, LetterModel | None] = {}   # language -> its letter model, read on first use
        self.sigma, self.end_radius = sigma, end_radius
        self.name = name
        self._attr = f"_swipe_index_{name}"   # where the index is kept on a lexicon
        centers = centers or qwerty_centers()
        codes = list(fields) if fields else [chr(_A + i) for i in range(26)]
        self._fields = (str.maketrans({ch: chr(_A + n) for n, key in enumerate(codes) for ch in fields[key]})
                        if fields else None)
        table = np.full((26, 2), 1e6, dtype=np.float32)  # unused codes lie far away from every path
        for n, key in enumerate(codes):
            table[n] = centers[key]
        self.centers = table

    @property
    def reach(self) -> float:
        """How far from the keys a path may lie: more for a hand that scatters."""
        return self.sigma * (self.hand.tolerance if self.hand is not None else 1.0)

    def index_for(self, lex: Lexicon) -> SwipeIndex:
        """The index of a lexicon for this layout, built on first use (about a second for Polish)."""
        index = getattr(lex, self._attr, None)
        if index is None:
            index = SwipeIndex(lex, self._fields, self.name)
            index.set_centers(self.centers)
            setattr(lex, self._attr, index)
        return index

    def prepare(self, lexicons) -> None:
        """Build the indexes ahead of time (off the UI thread), so decoding never has to."""
        for lex in lexicons:
            self.index_for(lex)

    def ready(self) -> bool:
        """True when decoding will not have to build an index first."""
        active = self.predictor.active
        return bool(active) and all(getattr(lex, self._attr, None) is not None for lex in active)

    def decode(self, points, k: int = 5, context: str | None = None, forms: int = 0) -> list[str]:
        """Best words for a path of (x, y) points, most likely first; [] if it is not a swipe.
        forms: see read()."""
        return self.read(points, k, context, forms)[0]

    def read(self, points, k: int = 5, context: str | None = None, forms: int = 0,
             spell: bool = False, times: list[float] | None = None) -> tuple[list[str], float]:
        """decode(), and how far the best reading leads the second (inf when it has no rival, 0 for no swipe):
        at SURE_MARGIN or more it is seldom wrong.

        forms: up to this many other forms of the best word are appended when they are not
        among the k readings already, so the bar can always offer them. These are the likeliest
        forms, whatever their fit: those that fit the path have had their chance among the k.
        spell: also read the letters without a dictionary (self.spelled, see engine/spell.py).
        times: when each point was drawn, in seconds; a slow swipe (SLOW_SWIPE) has its letters offered
        whenever they differ from the readings.
        """
        self.spelled = ""
        found, margin, chances = self._read(points, k, context, forms)
        slow = _slow(points, times)
        # a sure reading gets no spelling unless slow: on the user's swipes that halved the needless ones, no hit lost
        self._last = ((points, found, chances, times if slow else None)
                      if found and (margin < SURE_MARGIN or slow) else None)
        if spell:
            self.spelled = self.spell_last()
        return found, margin

    def spell_last(self) -> str:
        """The letters of the last read() swipe without a dictionary (engine/spell.py), when no word of
        its readings fits them; "" otherwise. About 2 ms: the keyboard runs it after the word is typed."""
        last, self._last = self._last, None
        return self._spell(*last) if last else ""

    def _letter_model(self) -> "LetterModel | None":
        lang = "en" if self.predictor.mode == "en" else "pl"
        if lang not in self._letter_models:
            self._letter_models[lang] = LetterModel.load(lang)
        return self._letter_models[lang]

    def _spell(self, points, found: list[str], chances: np.ndarray | None, slow_times: list[float] | None = None) -> str:
        """The letters the network reads, kept to likely letter sequences, when they fit the path clearly
        better (SPELL_GAP; after a slow swipe just better) than the best word and are no word of the
        dictionaries; else "". slow_times: the times of a slow swipe, whose pauses pull towards their keys."""
        if self.net is None or self._fields is not None or self.predictor.coding:
            return ""
        model = self._letter_model()
        if model is None:
            return ""
        if chances is None:
            path = np.asarray(points, dtype=np.float32)
            if self.hand is not None:
                path = self.hand.correct(path)
            chances = self.net.letters(_resample(path[None], self.net.points)[0])
        slow = slow_times is not None
        if slow:
            chances = self._pull_pauses(chances, points, slow_times)
        readings = spell_letters(chances, model)
        if not readings or len(readings[0]) < SPELL_MIN_KEYS:
            return ""
        reading = readings[0]
        if reading in {self._stops(w) for w in found}:
            return ""
        best, spelled = self.net.costs(chances, [self._stops(found[0]), reading])
        if best - spelled <= (0.0 if slow else SPELL_GAP):
            return ""
        if any(self.predictor.in_languages(w) for w in (reading, reading.capitalize())):
            return ""   # a dictionary word: the decoder has had its chance at it
        return reading

    def _pull_pauses(self, chances: np.ndarray, points, times: list[float]) -> np.ndarray:
        """Network chances with each pause of the swipe (where it lingered SPELL_PAUSE times longer than on
        average) pulled by SPELL_PULL towards the key under it. The user's choice, against the measurement:
        on ordinary recorded swipes it changed nothing (51% exact either way, 2026-12-11)."""
        path = np.asarray(points, dtype=np.float64)
        when = np.asarray(times, dtype=np.float64)
        if len(when) != len(path) or len(path) < 2:
            return chances
        along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(path, axis=0).T))])
        along, first = np.unique(along, return_index=True)   # a point repeated in place: its first time
        when, path = when[first], path[first]
        if len(along) < 2:
            return chances
        frames = len(chances)   # the network reads equidistant points of the path
        grid = np.linspace(0.0, along[-1], frames)
        half = along[-1] / (frames - 1) / 2
        dwell = np.interp(grid + half, along, when) - np.interp(grid - half, along, when)
        at = np.stack([np.interp(grid, along, path[:, 0]), np.interp(grid, along, path[:, 1])], axis=1)
        peak = dwell > SPELL_PAUSE * dwell.mean()
        peak[1:] &= dwell[1:] >= dwell[:-1]
        peak[:-1] &= dwell[:-1] >= dwell[1:]
        pulled = chances.copy()
        for i in np.flatnonzero(peak):
            key = int(np.argmin(np.hypot(*(self.centers - at[i]).T)))
            pulled[i] *= 1.0 - SPELL_PULL
            pulled[i, 1 + key] += SPELL_PULL
        return pulled

    def _read(self, points, k: int, context: str | None, forms: int) -> tuple[list[str], float, np.ndarray | None]:
        path = np.asarray(points, dtype=np.float32)
        if path.ndim != 2 or len(path) < 2:
            return [], 0.0, None
        if self.hand is not None:
            path = self.hand.correct(path)
        gesture = _resample(path[None], POINTS)[0]
        outline = _resample(path[None], COARSE_POINTS)[0]
        length = float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum())
        if length < MIN_LENGTH:
            return [], 0.0, None
        firsts = np.flatnonzero(np.linalg.norm(self.centers - gesture[0], axis=1) < self.end_radius)
        lasts = np.flatnonzero(np.linalg.norm(self.centers - gesture[-1], axis=1) < self.end_radius)
        scores: dict[str, float] = {}
        following = []
        for lex in self.predictor.active:
            index = self.index_for(lex)
            ranges = [np.arange(index.pair_start[f * 26 + l], index.pair_start[f * 26 + l + 1])
                      for f in firsts for l in lasts]
            groups = np.concatenate(ranges) if ranges else np.zeros(0, dtype=np.int64)
            ideal = index.lengths[groups]
            groups = groups[np.abs(ideal - length) <= 0.4 * np.maximum(ideal, length) + 1.0]
            if not len(groups):
                continue
            if len(groups) > COARSE_KEEP:
                fit = _fit(index.coarse[groups].astype(np.float32) / np.float32(index.coarse_scale), outline)
                rough = LANGUAGE_WEIGHT * index.zipf[groups] - (fit / self.reach) ** 2
                groups = groups[np.argpartition(-rough, COARSE_KEEP)[:COARSE_KEEP]]
            cost = np.empty(len(groups), dtype=np.float32)
            for lo in range(0, len(groups), CHUNK):
                templates = _resample(self.centers[index.codes[groups[lo:lo + CHUNK]]], POINTS)
                cost[lo:lo + CHUNK] = (_fit(templates, gesture) / self.reach) ** 2
            rough = LANGUAGE_WEIGHT * index.zipf[groups] - cost
            best = np.argsort(-rough)[:SHORTLIST]
            followers = self.predictor.followers(lex, context)
            following.append((lex, followers))
            for j in best:
                members = index.members[index.starts[groups[j]]:index.starts[groups[j] + 1]]
                # padded with the last letter: after the last stop they are all the same
                stops = index.codes[groups[j]]
                rare = 0.0 if self._fields is not None or self.predictor.coding else SHORT_PENALTY.get(
                    2 if stops[1] == stops[2] else 3 if stops[2] == stops[3] else 4, 0.0)
                if len(members) > GROUP_WORDS:  # on T9 hundreds of words can share one path
                    members = members[np.argpartition(-lex.zipf[members], GROUP_WORDS)[:GROUP_WORDS]]
                for member in members.tolist():
                    word = lex.words[member]
                    if self.predictor.blocked(word):
                        continue
                    zipf = float(lex.zipf[member]) - (NAME_PENALTY if word[:1].isupper() else 0.0)
                    score = LANGUAGE_WEIGHT * _rate(zipf, followers, word) - float(cost[j])
                    if rare:   # by the dictionary: the user's own rank may come from misreadings nobody noticed
                        known = max((lang.frequency(word) for lang in self.predictor.languages), default=0.0) or zipf
                        score -= rare * max(0.0, SHORT_ZIPF - known)
                    if score > scores.get(word, float("-inf")):
                        scores[word] = score
        if not scores:
            return [], 0.0, None
        chances = None
        if self.net is not None and len(scores) > 1:
            chances = self.net.letters(_resample(path[None], self.net.points)[0])
            best = sorted(scores, key=lambda w: (-scores[w], w))[:NET_WORDS]
            costs = NET_WEIGHT * self.net.costs(chances, [self._stops(w) for w in best])
            # the rest were worse already: they keep their distance to the candidates the network has seen
            scores = {w: s - float(costs.max()) for w, s in scores.items()} | {
                w: scores[w] - float(cost) for w, cost in zip(best, costs)}
        first = min(scores, key=lambda w: (-scores[w], w))
        best_score = scores.pop(first)
        margin = best_score - max(scores.values()) if scores else float("inf")
        related = self._forms(first, gesture, following)
        if chances is not None and related:
            costs = NET_WEIGHT * self.net.costs(chances, [self._stops(w) for w in related])
            related = {w: (score - float(cost), likelihood)
                       for (w, (score, likelihood)), cost in zip(related.items(), costs)}
        scores.update({word: score for word, (score, _) in related.items()})
        found = [first] + sorted(scores, key=lambda w: (-scores[w], w))[:k - 1]
        extra = [w for w in sorted(related, key=lambda w: (-related[w][1], w)) if w not in found]
        return found + extra[:forms], margin, chances

    def _stops(self, word: str) -> str:
        """The keys a swipe of the word visits, as the letters that code them (a T9 field is one letter)."""
        key = path_key(fold(word))
        return key if self._fields is None else _REPEAT.sub(r"\1", key.translate(self._fields))

    def longer_words(self, points, k: int = 4, context: str | None = None) -> list[str]:
        """Frequent words whose path begins like this one and goes on: what a swipe under way may become."""
        path = np.asarray(points, dtype=np.float32)
        if path.ndim != 2 or len(path) < 2:
            return []
        if self.hand is not None:
            path = self.hand.correct(path, ended=False)
        length = float(np.linalg.norm(np.diff(path, axis=0), axis=1).sum())
        if length < MIN_LENGTH:
            return []
        gesture = _resample(path[None], LONGER_POINTS)[0]
        firsts = np.flatnonzero(np.linalg.norm(self.centers - gesture[0], axis=1) < LONGER_START)
        along = np.linspace(0.0, length, LONGER_POINTS, dtype=np.float32)
        scores: dict[str, float] = {}
        for lex in self.predictor.active:
            index = self.index_for(lex)
            groups, reach = index.frequent()
            # groups are in the order of their first letter, so each letter is one range
            spans = [np.searchsorted(groups, (index.pair_start[f * 26], index.pair_start[f * 26 + 26])) for f in firsts]
            rows = np.concatenate([np.arange(lo, hi) for lo, hi in spans]) if spans else np.zeros(0, dtype=np.int64)
            rows = rows[reach[rows, -1] > length + LONGER_REST]
            if not len(rows):
                continue
            groups, reach = groups[rows], reach[rows]
            stops = self.centers[index.codes[groups]]
            # each point of the gesture against the point as far along the word's ideal path
            at = np.clip((reach[:, None, :] <= along[None, :, None]).sum(axis=2) - 1, 0, MAX_LETTERS - 2)
            each = np.arange(len(rows))[:, None]
            step = reach[each, at + 1] - reach[each, at]
            part = np.clip((along[None] - reach[each, at]) / np.where(step > 0, step, 1.0), 0.0, 1.0)[:, :, None]
            ideal = stops[each, at] * (1 - part) + stops[each, at + 1] * part
            cost = (_fit(ideal, gesture) / self.reach) ** 2
            rough = LANGUAGE_WEIGHT * index.zipf[groups] - cost
            followers = self.predictor.followers(lex, context)
            for j in np.argsort(-rough)[:LONGER_SHORTLIST].tolist():
                members = index.members[index.starts[groups[j]]:index.starts[groups[j] + 1]]
                if len(members) > GROUP_WORDS:
                    members = members[np.argpartition(-lex.zipf[members], GROUP_WORDS)[:GROUP_WORDS]]
                for member in members.tolist():
                    word = lex.words[member]
                    if self.predictor.blocked(word):
                        continue
                    zipf = float(lex.zipf[member]) - (NAME_PENALTY if word[:1].isupper() else 0.0)
                    score = LANGUAGE_WEIGHT * _rate(zipf, followers, word) - float(cost[j])
                    if score > scores.get(word, float("-inf")):
                        scores[word] = score
        return sorted(scores, key=lambda w: (-scores[w], w))[:k]

    def _forms(self, best: str, gesture: np.ndarray, following: list) -> dict[str, tuple[float, float]]:
        """Other forms of `best` -> (score, likelihood); the score has FORM_BONUS on top of the fit to the path.

        They are scored whether or not the path ends near their last key, so a form the main
        search has dropped still gets its chance.
        """
        folded = fold(best)
        stem = folded[:max(FORM_STEM, len(folded) - FORM_ENDING)]
        if len(stem) < FORM_STEM:
            return {}
        found: dict[str, tuple[float, float]] = {}
        for lex, followers in following:
            forms, stops = [], []
            for word, zipf in lex.complete(stem, FORM_WORDS):
                key = path_key(fold(word))
                if self._fields is not None:
                    key = _REPEAT.sub(r"\1", key.translate(self._fields))
                if (word != best and abs(len(word) - len(best)) <= FORM_ENDING and 2 <= len(key) <= MAX_LETTERS
                        and not _DIGIT.search(word) and not self.predictor.blocked(word)):
                    forms.append((word, zipf))
                    stops.append(key + key[-1] * (MAX_LETTERS - len(key)))
            if not forms:
                continue
            codes = np.frombuffer("".join(stops).encode("ascii"), dtype=np.uint8).reshape(len(forms), MAX_LETTERS) - _A
            fit = _fit(_resample(self.centers[codes], POINTS), gesture)
            for (word, zipf), cost in zip(forms, ((fit / self.reach) ** 2).tolist()):
                likelihood = _rate(zipf, followers, word)
                score = LANGUAGE_WEIGHT * likelihood - cost + FORM_BONUS
                if word not in found or score > found[word][0]:
                    found[word] = (score, likelihood)
        return found


def _rate(zipf: float, followers: dict[str, float], word: str) -> float:
    """Zipf-scale likelihood of a word given the words that tend to follow the context."""
    if not followers:
        return zipf
    logp = followers.get(word)
    bigram = BIGRAM_WEIGHT * 10 ** logp if logp is not None else 0.0
    return log10(UNIGRAM_WEIGHT * 10 ** (zipf - 9) + bigram) + 9
