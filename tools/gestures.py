"""What the recorded swipes say (Settings -> Prywatność -> "Nagrywaj moje gesty").

Prints how often the first reading stayed, was replaced from the bar or was deleted, then replays
every gesture through the current decoder. With "sweep" it also tries other decoder settings.
The word that stayed counts as the word that was meant; after a deleted word, the next swipe does.
The replay uses the shipped dictionaries only; with "own" also the user's words and history, read only.
That history already holds the pairs of the recorded swipes, so "own" flatters the decoder somewhat.
Records made since the log keeps "before" replay with both previous words (word triples, own pairs).
Usage: python tools/gestures.py [sweep] [own]
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wodzik.engine import swipe  # noqa: E402
from wodzik.engine.gestures import GestureLog  # noqa: E402
from wodzik.engine.personal import PersonalDictionary  # noqa: E402
from wodzik.engine.predictor import Predictor  # noqa: E402
from wodzik.engine.textutil import START, Context  # noqa: E402
from wodzik.engine.swipe import SwipeDecoder  # noqa: E402
from wodzik.engine.swipe_net import T9_NET_FILE, SwipeNet  # noqa: E402
from wodzik.engine.t9 import T9_END_RADIUS, T9_KEYS, T9_SIGMA  # noqa: E402
from wodzik.settings import APP_DIR  # noqa: E402
from wodzik.ui.layouts import letter_centers, t9_centers  # noqa: E402


def meant_words(records: list[dict]) -> list[tuple[dict, str]]:
    """(record, the word the user wanted) for every record where that is known."""
    out = []
    for i, record in enumerate(records):
        final = record.get("final")
        if final is None and i + 1 < len(records):   # deleted and swiped again
            final = records[i + 1].get("final")
        if final:
            out.append((record, final.lower()))
    return out


def context_of(record: dict) -> str | None:
    """The context the decoder saw: the previous word and, when recorded, the one before it."""
    word = record.get("context")
    if word is None or word == START:
        return word
    context = Context(word)
    before = record.get("before")
    if before is not None:
        context.before = before
        if before != START:
            context.pair = f"{before} {word}".lower()
    return context


class Replay:
    def __init__(self, own: bool = False) -> None:
        self.predictor = Predictor.load()
        if own:
            personal = PersonalDictionary(APP_DIR / "personal.dat")
            personal.path = None   # read only: the replay never writes the user's file
            self.predictor.history = personal
            self.predictor.set_personal(personal.lexicon(), personal.pending())
        self.decoders = {
            "qwerty": SwipeDecoder(self.predictor, letter_centers(), net=SwipeNet()),
            "t9": SwipeDecoder(self.predictor, t9_centers(), T9_KEYS, "t9", sigma=T9_SIGMA, end_radius=T9_END_RADIUS,
                               net=SwipeNet(T9_NET_FILE) if T9_NET_FILE.exists() else None),
        }
        self.sigmas = {name: decoder.sigma for name, decoder in self.decoders.items()}

    def run(self, cases: list[tuple[dict, str]], sigma_scale: float = 1.0) -> tuple[int, int, int]:
        """How many meant words come out first, among the first three, anywhere among the readings."""
        first = three = listed = 0
        for record, meant in cases:
            decoder = self.decoders[record["layout"]]
            decoder.sigma = self.sigmas[record["layout"]] * sigma_scale
            self.predictor.set_mode(record["language"])
            if not decoder.ready():
                decoder.prepare(self.predictor.active)
            found = [w.lower() for w in decoder.decode(record["points"], 6, context_of(record), 3)]
            first += found[:1] == [meant]
            three += meant in found[:3]
            listed += meant in found
        return first, three, listed


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    records = list(GestureLog(APP_DIR / "gestures.dat").records())
    if not records:
        print("No gestures recorded yet.")
        return
    kept = sum(r["final"] is not None and r["final"].lower() == r["words"][0].lower() for r in records)
    deleted = sum(r["final"] is None for r in records)
    print(f"{len(records)} gestures: first reading kept {kept / len(records):.1%}, "
          f"replaced from the bar {(len(records) - kept - deleted) / len(records):.1%}, deleted {deleted / len(records):.1%}")
    for layout in ("qwerty", "t9"):
        some = [r for r in records if r["layout"] == layout]
        if some:
            good = sum(r["final"] is not None and r["final"].lower() == r["words"][0].lower() for r in some)
            print(f"  {layout}: {len(some)} gestures, first reading kept {good / len(some):.1%}")
    cases = meant_words(records)
    replay = Replay("own" in sys.argv[1:])
    n = len(cases)

    def line(label: str, result: tuple[int, int, int]) -> None:
        print(f"{label:<34} top-1 {result[0] / n:.1%}   top-3 {result[1] / n:.1%}   in the bar {result[2] / n:.1%}")

    print(f"replay of {n} gestures with a known word:")
    line("current decoder", replay.run(cases))
    # after a deleted word the next swipe is often a different word, so that label is noisy;
    # the sweep uses only gestures whose word stayed (kept or picked from the bar)
    cases = [(r, r["final"].lower()) for r in records if r["final"]]
    n = len(cases)
    print(f"replay of {n} gestures whose word stayed:")
    line("current decoder", replay.run(cases))
    if "sweep" in sys.argv[1:]:
        for scale in (0.8, 0.9, 1.1, 1.25):
            line(f"sigma x {scale}", replay.run(cases, sigma_scale=scale))
        for name, values in (("LANGUAGE_WEIGHT", (0.4, 0.7, 0.85)), ("END_WEIGHT", (0.25, 1.0)), ("NET_WEIGHT", (0.0, 0.05, 0.2)), ("FORM_BONUS", (1.0, 3.0)), ("NAME_PENALTY", (0.0, 0.5, 2.0))):
            default = getattr(swipe, name)
            for value in values:
                setattr(swipe, name, value)
                line(f"{name} {value} (now {default})", replay.run(cases))
            setattr(swipe, name, default)
    misses = [(r, m) for r, m in meant_words(records) if r["words"][0].lower() != m][:15]
    if misses:
        print("examples of a wrong first reading (typed -> meant):")
        for record, meant in misses:
            print(f"  {record['words'][0]} -> {meant}")


if __name__ == "__main__":
    main()
