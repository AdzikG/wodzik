"""Swipe simulator: draws noisy cursor paths for frequent words and measures decoder accuracy.

Usage: python tools/swipe_sim.py [pl|en|pl+en] [words] [noise] [qwerty|t9] [--context [NAME]] [--net FILE|none]
noise: standard deviation of the aim at each key, in key widths (default 0.22, on T9 0.5).
--context: the words of held-out text in reading order, each decoded with the words before it
(build/<lang>.heldout.txt or build/<lang>.<NAME>.heldout.txt, written by build_ngrams.py),
instead of frequent words without a context.
"""
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import wodzik  # noqa: E402,F401  (before numpy)
import numpy as np  # noqa: E402
from wodzik.engine.predictor import Predictor  # noqa: E402
from wodzik.engine.swipe import SwipeDecoder, path_key  # noqa: E402
from wodzik.engine.swipe_net import T9_NET_FILE, SwipeNet  # noqa: E402
from wodzik.engine.t9 import T9_END_RADIUS, T9_KEYS, T9_SIGMA, digits_of  # noqa: E402
from wodzik.engine.textutil import context_of, fold  # noqa: E402

WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")


def heldout(lang: str, name: str | None, limit: int, t9: bool) -> list[tuple[str, object]]:
    """(word, context) of held-out lines in reading order, words that can be swiped only."""
    out = []
    path = ROOT / "build" / (f"{lang}.{name}.heldout.txt" if name else f"{lang}.heldout.txt")
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip().lstrip("-– ")
        for match in WORD.finditer(line):
            if len(stops_of(match.group(), t9)) >= 2:
                out.append((match.group(), context_of(line[:match.start()])))
                if len(out) >= limit:
                    return out
    return out
from wodzik.ui.layouts import letter_centers, t9_centers  # noqa: E402


def stops_of(word: str, t9: bool) -> str:
    """The keys a swipe of the word visits, repeats collapsed."""
    return path_key(fold(word)) if not t9 else "".join(
        d for i, d in enumerate(digits_of(word)) if d.isdigit() and (i == 0 or digits_of(word)[i - 1] != d))


def simulate(stops: str, centers: dict, rng: np.random.Generator, noise: float, flat: bool = False) -> np.ndarray:
    """A hand-like path: aim near each key, cut the corners, tremble a little."""
    aims = np.array([centers[ch] for ch in stops]) + rng.normal(0, noise, (len(stops), 2)) * (1.0, 0.45 if flat else 1.0)
    dense = []
    for a, b in zip(aims[:-1], aims[1:]):
        steps = max(2, int(np.linalg.norm(b - a) * 6))
        dense.extend(a + (b - a) * t for t in np.linspace(0, 1, steps, endpoint=False))
    dense.append(aims[-1])
    path = np.array(dense)
    for _ in range(2):  # smoothing rounds the corners the way a moving hand does
        path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
    return path + rng.normal(0, 0.03, path.shape)


def main() -> None:
    args = sys.argv[1:]
    in_context, source = "--context" in args, None
    if in_context:
        at = args.index("--context")
        if at + 1 < len(args) and not args[at + 1].startswith("-"):
            source = args.pop(at + 1)
        args.pop(at)
    net_file = None   # the shipped network of the layout
    if "--net" in args:
        at = args.index("--net")
        net_file = args.pop(at + 1)
        args.pop(at)
    sys.argv[1:] = args
    mode = sys.argv[1] if len(sys.argv) > 1 else "pl"
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 1500
    t9 = len(sys.argv) > 4 and sys.argv[4] == "t9"
    noise = float(sys.argv[3]) if len(sys.argv) > 3 else (0.35 if t9 else 0.22)
    predictor = Predictor.load(mode)
    shipped = T9_NET_FILE if t9 else None
    net = None if net_file == "none" else SwipeNet(Path(net_file)) if net_file else (
        SwipeNet(shipped) if shipped else SwipeNet()) if shipped is None or shipped.exists() else None
    if t9:
        centers = t9_centers()
        sigma = float(sys.argv[5]) if len(sys.argv) > 5 else T9_SIGMA
        decoder = SwipeDecoder(predictor, centers, T9_KEYS, "t9", sigma=sigma, end_radius=T9_END_RADIUS, net=net)
    else:
        centers = letter_centers()
        decoder = SwipeDecoder(predictor, centers, net=net)
    started = time.perf_counter()
    decoder.prepare(predictor.active)
    print(f"index built in {time.perf_counter() - started:.2f} s")

    rng = np.random.default_rng(7)
    if in_context:
        sample = heldout(mode.split("+")[0], source, count, t9)
        words = sample
    else:
        lex = predictor.active[0]
        order = np.argsort(-lex.zipf)
        words = [lex.words[i] for i in order if len(stops_of(lex.words[i], t9)) >= 2][:count * 4]
        chosen = sorted(rng.choice(len(words), size=min(count, len(words)), replace=False))
        sample = [(words[i], None) for i in chosen]

    top1 = top3 = top5 = 0
    times = []
    misses = []
    for word, context in sample:
        path = simulate(stops_of(word, t9), centers, rng, noise, flat=t9)  # T9 fields are wide but one row tall
        started = time.perf_counter()
        found = decoder.decode(path, 5, context)
        times.append(time.perf_counter() - started)
        if in_context:   # the text's capitals: a sentence start, not a different word
            found, word = [w.lower() for w in found], word.lower()
        rank = found.index(word) if word in found else 99
        top1 += rank == 0
        top3 += rank < 3
        top5 += rank < 5
        if rank >= 3 and len(misses) < 12:
            misses.append(f"{word} -> {found[:3]}")
    n = len(sample)
    times.sort()
    what = "of held-out text in context" if in_context else f"from the {len(words)} most frequent"
    print(f"{mode} {'t9' if t9 else 'qwerty'}, {n} words {what}, noise {noise}, network {'on' if net else 'off'}")
    print(f"top-1 {top1 / n:.1%}   top-3 {top3 / n:.1%}   top-5 {top5 / n:.1%}")
    print(f"decode median {times[n // 2] * 1000:.1f} ms, p95 {times[int(n * 0.95)] * 1000:.1f} ms, "
          f"max {times[-1] * 1000:.1f} ms")
    for miss in misses:
        print("  miss:", miss)


if __name__ == "__main__":
    main()
