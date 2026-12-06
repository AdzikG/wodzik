"""A small network that reads letters from the movement of a swipe, in plain numpy.

It sees the whole path at once, so it can tell a corner made for a letter from a letter passed on the way, which
comparing the path with the ideal line of a word cannot. The decoder uses it to choose among its best candidates.
Trained by tools/train_swipe_net.py on simulated paths only."""
from pathlib import Path

import numpy as np

NET_FILE = Path(__file__).resolve().parent.parent / "data" / "swipe_net.npz"
T9_NET_FILE = NET_FILE.with_name("swipe_net_t9.npz")   # reads T9 fields: field n of T9_KEYS is the letter a + n
ORIGIN, SPREAD = np.array([6.0, 1.5], dtype=np.float32), np.array([3.0, 1.0], dtype=np.float32)
IMPOSSIBLE = 40.0   # the cost of a word the network rules out


class SwipeNet:
    def __init__(self, path: Path = NET_FILE):
        with np.load(path) as saved:
            self.points = int(saved["points"])
            self.dilations = saved["dilations"].tolist()
            # where the keys lie: older files hold none and were trained on QWERTY
            self.origin = saved["origin"] if "origin" in saved.files else ORIGIN
            self.spread = saved["spread"] if "spread" in saved.files else SPREAD
            weights = {name: saved[name].astype(np.float32) for name in saved.files if name.endswith(("weight", "bias"))}
        self.first = weights["first_weight"], weights["first_bias"]
        self.layers = [(weights[f"layers_{i}_weight"], weights[f"layers_{i}_bias"]) for i in range(len(self.dilations))]
        self.last = weights["last_weight"][:, :, 0].T.copy(), weights["last_bias"]

    def letters(self, path: np.ndarray) -> np.ndarray:
        """(points, 1 + keys) chances of no letter (column 0) or each key (a-z on QWERTY) at each of the path's
        equidistant points."""
        step = np.diff(path, axis=0, prepend=path[:1])
        size = np.hypot(step[:, 0], step[:, 1])[:, None]
        x = np.concatenate([(path - self.origin) / self.spread, step / (size + 1e-4), size * 4], axis=1).astype(np.float32)
        x = np.maximum(_convolve(x, *self.first, 1), 0)
        for (weight, bias), dilation in zip(self.layers, self.dilations):
            x += np.maximum(_convolve(x, weight, bias, dilation), 0)
        x = x @ self.last[0] + self.last[1]
        x = np.exp(x - x.max(axis=1, keepdims=True))
        return x / x.sum(axis=1, keepdims=True)

    @staticmethod
    def costs(chances: np.ndarray, keys: list[str]) -> np.ndarray:
        """-log of the chance that a path with these letters() spells each of the words, given as the keys
        they visit (path_key)."""
        count, longest = len(keys), max(map(len, keys))
        # CTC: between letters and around them there may be stretches of no letter; no letter comes twice in a row
        states = np.zeros((count, 2 * longest + 1), dtype=np.int64)
        for i, key in enumerate(keys):
            states[i, 1:2 * len(key):2] = np.frombuffer(key.encode("ascii"), dtype=np.uint8) - 96
        emitted = chances.astype(np.float64)[:, states]                 # (points, words, states)
        is_letter = np.zeros(states.shape[1])
        is_letter[3::2] = 1.0                        # a letter may follow the one before it directly
        reach = np.zeros(states.shape)
        reach[:, :2] = emitted[0, :, :2]
        log = np.zeros(count)
        for now in emitted[1:]:
            step = reach.copy()
            step[:, 1:] += reach[:, :-1]
            step[:, 2:] += reach[:, :-2] * is_letter[2:]
            reach = step * now
            total = reach.sum(axis=1) + 1e-300
            reach /= total[:, None]
            log += np.log(total)
        ends = 2 * np.array([len(key) for key in keys])
        rows = np.arange(count)
        return np.minimum(-(log + np.log(reach[rows, ends] + reach[rows, ends - 1] + 1e-300)), IMPOSSIBLE)


def _convolve(x: np.ndarray, weight: np.ndarray, bias: np.ndarray, dilation: int) -> np.ndarray:
    """(points, in) through a Conv1d of (out, in, size) weights that keeps the length."""
    size, n = weight.shape[2], len(x)
    reach = dilation * (size // 2)
    padded = np.zeros((n + 2 * reach, x.shape[1]), dtype=np.float32)
    padded[reach:reach + n] = x
    out = np.tile(bias, (n, 1))
    for j in range(size):
        out += padded[j * dilation:j * dilation + n] @ weight[:, :, j].T
    return out
