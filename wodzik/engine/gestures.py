"""Recording of the user's swipes, for tuning the decoder on real gestures instead of simulated ones.

Off unless the user turns it on. A record holds the path, what the decoder read from it and
which word stayed in the text, so the decoder can later be replayed against it (tools/gestures.py).
The file is append-only: each save adds one block encrypted for the Windows account (see
protect.py), so the cost of a save does not grow with the size of the log.
"""
import json
import struct
from pathlib import Path
from typing import Iterator

from ..protect import protect, unprotect

MAX_GESTURES = 3000   # recording stops here; a few hundred are enough for tuning
MAX_POINTS = 128      # longer paths are thinned out evenly
_HEADER = struct.Struct("<II")   # bytes of the block, records in it


class GestureLog:
    def __init__(self, path: Path | None = None):
        """path=None keeps the records in memory only."""
        self.path = path
        self.enabled = False
        self.count = 0                      # records on disk and waiting to be written
        self._pending: dict | None = None   # the last swipe, until it is known what became of its word
        self._queue: list[dict] = []        # finished records not yet written
        self._count_stored()

    def _count_stored(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            total = self.path.stat().st_size
            end = 0   # where the last whole block ends
            with open(self.path, "rb") as fh:
                while len(header := fh.read(_HEADER.size)) == _HEADER.size:
                    size, records = _HEADER.unpack(header)
                    if end + _HEADER.size + size > total:
                        break   # cut short by a crash during a save
                    self.count += records
                    end += _HEADER.size + size
                    fh.seek(size, 1)
            if end < total:   # the torn tail goes, or blocks appended after it could not be found
                with open(self.path, "r+b") as fh:
                    fh.truncate(end)
        except OSError:
            pass

    def begin(self, layout: str, language: str, points: list, words: list[str], context: str | None,
              times: list[float] | None = None) -> None:
        """A swipe was typed as words[0]; the record waits for settle(). times: of each point, in seconds."""
        self._pending = None
        if not self.enabled or not words or self.count >= MAX_GESTURES:
            return
        step = max(1, -(-len(points) // MAX_POINTS))
        at = list(range(0, len(points), step))
        if at[-1] != len(points) - 1:
            at.append(len(points) - 1)   # where the path ends matters most
        kept = [points[i] for i in at]
        # the word before the context, so a replay sees the two words the decoder saw (textutil.Context)
        before = getattr(context, "before", None)
        self._pending = {"layout": layout, "language": language, "context": None if context is None else str(context),
                         "before": None if before is None else str(before),
                         "points": [[round(float(x), 2), round(float(y), 2)] for x, y in kept], "words": list(words)}
        if times is not None and len(times) == len(points):   # ms since the press: where the hand slowed down
            self._pending["times"] = [round((times[i] - times[0]) * 1000) for i in at]

    def settle(self, final: str | None) -> None:
        """The word of the last swipe is final: `final` is what stayed in the text, None if it was deleted."""
        record, self._pending = self._pending, None
        if record is None:
            return
        record["final"] = final
        self._queue.append(record)
        self.count += 1

    def save(self) -> None:
        if not self._queue or self.path is None:
            return
        block = protect(json.dumps(self._queue, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "ab") as fh:
                fh.write(_HEADER.pack(len(block), len(self._queue)) + block)
            self._queue = []
        except OSError:
            pass  # try again at the next save

    def clear(self) -> None:
        self._pending, self._queue, self.count = None, [], 0
        if self.path is not None:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass

    def records(self) -> Iterator[dict]:
        """Everything recorded, oldest first; blocks that cannot be read are skipped."""
        if self.path is not None and self.path.exists():
            data = self.path.read_bytes()
            at = 0
            while at + _HEADER.size <= len(data):
                size, _ = _HEADER.unpack_from(data, at)
                raw = unprotect(data[at + _HEADER.size:at + _HEADER.size + size])
                at += _HEADER.size + size
                try:
                    yield from json.loads(raw.decode("utf-8")) if raw is not None else ()
                except ValueError:
                    continue
        yield from self._queue
