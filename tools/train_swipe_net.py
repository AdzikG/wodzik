"""Trains the network that reads letters from a swipe (wodzik/data/swipe_net.npz, used by engine/swipe_net.py).

It learns only from paths simulated over the shipped dictionary: no recorded gesture goes into the file.
Needs PyTorch and numpy, which the application does not: run it from a separate environment, best with a CUDA card
(about a minute). The key centres and words come from a file written by the application's own environment:

    .venv/Scripts/python.exe tools/train_swipe_net.py words build/swipe_words.npz [qwerty|t9]
    <torch env>/python.exe tools/train_swipe_net.py train build/swipe_words.npz [steps] [out.npz]

On T9 the network reads fields, not letters: field n of T9_KEYS is the letter a + n, as SwipeDecoder codes them.

More than 3000 steps fit the simulation better and recorded gestures worse (2026-12-04: 8000 steps, 1 point less).
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = {"qwerty": ROOT / "wodzik" / "data" / "swipe_net.npz", "t9": ROOT / "wodzik" / "data" / "swipe_net_t9.npz"}
# how far the aim strays from a key, across and along the rows: T9 fields are 2.4 keys wide and one row tall
AIM = {"qwerty": (1.15, 0.85), "t9": (1.9, 0.6)}
LETTERS, POINTS, WIDTH = 20, 64, 96
DILATIONS = (1, 2, 4, 8, 16, 1)
DENSE = 160   # points of a simulated path while it is bent


def write_words(target: str, layout: str = "qwerty") -> None:
    sys.path.insert(0, str(ROOT))
    import wodzik  # noqa: F401  (before numpy)
    import numpy as np
    from wodzik.engine.lexicon import Lexicon
    from wodzik.engine.swipe import path_key
    from wodzik.engine.textutil import fold
    from wodzik.engine.t9 import T9_KEYS
    from wodzik.ui.layouts import letter_centers, t9_centers
    fields = str.maketrans({ch: chr(97 + n) for n, key in enumerate(T9_KEYS) for ch in T9_KEYS[key]})
    best: dict[str, float] = {}
    for lang in ("pl", "en"):
        lex = Lexicon.load(lang)
        for word, zipf in zip(lex.words, lex.zipf.tolist()):
            key = path_key(fold(word))
            if layout == "t9":
                key = path_key(key.translate(fields))
            if 2 <= len(key) <= LETTERS and zipf > 1.5:
                best[key] = max(best.get(key, 0.0), zipf)
    centers = [t9_centers()[key] for key in T9_KEYS] if layout == "t9" else [letter_centers()[chr(97 + i)] for i in range(26)]
    np.savez_compressed(target, keys=np.array(list(best)), zipf=np.array(list(best.values()), dtype=np.float32),
                        centers=np.array(centers, dtype=np.float32), layout=np.array(layout))
    print(len(best), "paths")


def train(source: str, steps: int, out: str | None) -> None:
    import numpy as np
    import torch
    import torch.nn.functional as F
    from torch import nn
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(0)
    data = np.load(source)
    layout = str(data["layout"]) if "layout" in data.files else "qwerty"
    out = out or str(OUT[layout])
    centers = torch.tensor(data["centers"], device=dev)
    classes = len(centers) + 1   # no letter, then each key
    keys = data["keys"].tolist()
    codes = torch.tensor([[ord(c) - 97 for c in k.ljust(LETTERS, k[-1])] for k in keys], device=dev)
    lengths = torch.tensor([len(k) for k in keys], device=dev)
    weight = torch.tensor(10 ** ((data["zipf"] - 3) * 0.35), device=dev)   # frequent words more often, not only they
    low, high = data["centers"].min(0), data["centers"].max(0)
    middle, half = (low + high) / 2, np.maximum((high - low) / 3, 1.0)   # QWERTY: (6, 1.5) and (3, 1)
    origin, spread = torch.tensor(middle, device=dev), torch.tensor(half, device=dev)

    def resample(path, n):
        seg = (path[:, 1:] - path[:, :-1]).norm(dim=2)
        cum = F.pad(seg.cumsum(1), (1, 0))
        at = torch.linspace(0, 1, n, device=dev)[None] * cum[:, -1:]
        i = torch.searchsorted(cum, at.contiguous(), right=True).clamp(1, path.shape[1] - 1) - 1
        t = ((at - cum.gather(1, i)) / seg.gather(1, i).clamp_min(1e-6)).clamp(0, 1)[:, :, None]
        a = path.gather(1, i[:, :, None].expand(-1, -1, 2))
        b = path.gather(1, (i + 1)[:, :, None].expand(-1, -1, 2))
        return a + (b - a) * t

    def simulate(count):
        """Hand-like paths: aim near each key, a common drift, corners cut by a varying amount, a slow wobble."""
        pick = torch.multinomial(weight, count, replacement=True)
        k, n = codes[pick], lengths[pick]
        sd = torch.rand(count, 1, 1, device=dev) * 0.22 + 0.12
        aim = centers[k] + torch.randn(count, LETTERS, 2, device=dev) * sd * torch.tensor(AIM[layout], device=dev)
        aim = aim + torch.randn(count, 1, 2, device=dev) * 0.08
        last = (n - 1)[:, None]
        inside = torch.arange(LETTERS, device=dev)[None] <= last
        aim = torch.where(inside[:, :, None], aim, aim.gather(1, last[:, :, None].expand(-1, -1, 2)))
        path = resample(aim, DENSE)
        total = (path[:, 1:] - path[:, :-1]).norm(dim=2).sum(1)
        blur = (torch.rand(count, device=dev) * 0.4 + 0.08) / total.clamp_min(0.5) * DENSE
        r = torch.arange(-30, 31, device=dev)[None]
        kernel = torch.exp(-0.5 * (r / blur[:, None].clamp_min(0.5)) ** 2)
        kernel = kernel / kernel.sum(1, keepdim=True)
        wide = F.pad(path.transpose(1, 2), (30, 30), mode="replicate").reshape(1, count * 2, -1)
        path = F.conv1d(wide, kernel.repeat_interleave(2, 0)[:, None], groups=count * 2)
        path = path.reshape(count, 2, -1).transpose(1, 2)
        wobble = F.interpolate(torch.randn(count, 2, 14, device=dev), DENSE, mode="linear", align_corners=True)
        return resample(path + wobble.transpose(1, 2) * 0.05, POINTS), k, n

    def features(path):
        step = F.pad(path[:, 1:] - path[:, :-1], (0, 0, 1, 0))
        size = step.norm(dim=2, keepdim=True)
        return torch.cat([(path - origin) / spread, step / (size + 1e-4), size * 4], 2).transpose(1, 2)

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.first = nn.Conv1d(5, WIDTH, 5, padding=2)
            self.layers = nn.ModuleList(nn.Conv1d(WIDTH, WIDTH, 5, padding=2 * d, dilation=d) for d in DILATIONS)
            self.last = nn.Conv1d(WIDTH, classes, 1)

        def forward(self, path):
            x = F.relu(self.first(features(path)))
            for layer in self.layers:
                x = x + F.relu(layer(x))
            return self.last(x).transpose(1, 2).log_softmax(2)

    net = Net().to(dev)
    print(sum(p.numel() for p in net.parameters()), "parameters on", dev)
    opt = torch.optim.AdamW(net.parameters(), 1e-3)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, 3e-3, total_steps=steps)
    began = time.time()
    for step in range(1, steps + 1):
        path, k, n = simulate(768)
        loss = F.ctc_loss(net(path).transpose(0, 1), k + 1, torch.full((len(n),), POINTS, device=dev), n,
                          zero_infinity=True, reduction="none").mean()
        opt.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        plan.step()
        if step % max(1, steps // 5) == 0:
            print(f"step {step}: loss {loss.item():.3f}, {time.time() - began:.0f} s", flush=True)
    arrays = {name.replace(".", "_"): value.detach().cpu().numpy().astype(np.float16)
              for name, value in net.state_dict().items()}
    np.savez_compressed(out, dilations=np.array(DILATIONS), points=np.array(POINTS), origin=middle.astype(np.float32),
                        spread=half.astype(np.float32), **arrays)
    print("written", out, Path(out).stat().st_size // 1024, "kB")


if __name__ == "__main__":
    if sys.argv[1] == "words":
        write_words(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "qwerty")
    else:
        train(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 3000, sys.argv[4] if len(sys.argv) > 4 else None)
