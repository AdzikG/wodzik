"""Performance check of Wodzik.

  python tools/perf.py bench          synthetic benchmark in this process (types into a buffer, not into windows)
  python tools/perf.py watch [secs]   samples the Wodzik that is running now while you use it (default 60 s)

CPU figures are percent of ONE core. Memory is private bytes (what only this process holds).
"""
import ctypes
import statistics
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
PROCESS_QUERY_LIMITED_INFORMATION, TH32CS_SNAPPROCESS = 0x1000, 0x2


class _MEMORY(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
            "PrivateUsage")]


class _ENTRY(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260)]


kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
kernel32.GetCurrentProcess.restype = wintypes.HANDLE
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(_MEMORY), wintypes.DWORD)


def memory_mb(handle) -> tuple[float, float]:
    """(private, working set) of a process in MB."""
    info = _MEMORY()
    info.cb = ctypes.sizeof(info)
    psapi.GetProcessMemoryInfo(handle, ctypes.byref(info), info.cb)
    return info.PrivateUsage / 2 ** 20, info.WorkingSetSize / 2 ** 20


def cpu_seconds(handle) -> float:
    """Kernel + user CPU time a process has used so far."""
    times = [wintypes.FILETIME() for _ in range(4)]
    kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times])
    return sum((t.dwHighDateTime << 32 | t.dwLowDateTime) for t in times[2:]) / 1e7


def percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


def report(name: str, seconds: list[float]) -> None:
    ms = [s * 1000 for s in seconds]
    print(f"  {name:<34} median {statistics.median(ms):6.2f} ms   p95 {percentile(ms, 0.95):6.2f} ms   "
          f"max {max(ms):6.1f} ms   total {sum(ms):7.0f} ms / {len(ms)}")


# --- watch: the running keyboard --------------------------------------------------

def running_keyboard() -> int | None:
    """Process id of the running Wodzik: the pythonw.exe that holds the most memory."""
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    entry = _ENTRY()
    entry.dwSize = ctypes.sizeof(entry)
    best, best_size = None, 0.0
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        if entry.szExeFile.lower() == "pythonw.exe":
            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, entry.th32ProcessID)
            if handle:
                private, _ = memory_mb(handle)
                kernel32.CloseHandle(handle)
                if private > best_size:
                    best, best_size = entry.th32ProcessID, private
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    return best


def watch(seconds: int) -> None:
    pid = running_keyboard()
    if pid is None:
        print("Wodzik is not running (no pythonw.exe found).")
        return
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    print(f"watching Wodzik, process {pid}, for {seconds} s; use the keyboard now", flush=True)
    samples, memory = [], []
    last_cpu, last_time = cpu_seconds(handle), time.perf_counter()
    for second in range(1, seconds + 1):
        time.sleep(1.0)
        cpu, now = cpu_seconds(handle), time.perf_counter()
        samples.append(100 * (cpu - last_cpu) / (now - last_time))
        memory.append(memory_mb(handle)[0])
        last_cpu, last_time = cpu, now
        if second % 10 == 0:
            recent = samples[-10:]
            print(f"  {second - 9:>3}-{second:<3} s   cpu mean {statistics.mean(recent):5.1f}%   "
                  f"peak second {max(recent):5.1f}%   memory {memory[-1]:5.0f} MB", flush=True)
    kernel32.CloseHandle(handle)
    busy = [s for s in samples if s >= 1.0]
    print(f"cpu: mean {statistics.mean(samples):.1f}%, median {statistics.median(samples):.1f}%, "
          f"p95 {percentile(samples, 0.95):.1f}%, peak second {max(samples):.1f}%")
    print(f"seconds with activity (cpu >= 1%): {len(busy)} of {len(samples)}"
          + (f", mean in those {statistics.mean(busy):.1f}%" if busy else ""))
    print(f"memory: {min(memory):.0f}-{max(memory):.0f} MB private")


# --- bench: synthetic ---------------------------------------------------------------

TEXT = ("dzień dobry, piszę w sprawie zamówienia. czy mogę prosić o potwierdzenie terminu dostawy? "
        "bardzo dziękuję za szybką odpowiedź i pozdrawiam serdecznie. ") * 2


def bench() -> None:
    import wodzik  # noqa: F401  first: it limits the numeric library to one thread before numpy loads

    import numpy as np
    from PySide6.QtWidgets import QApplication

    from wodzik.app import Controller
    from wodzik.engine.t9 import digits_of
    from wodzik.output import BufferOutput
    from wodzik.settings import Settings
    from wodzik.ui import layouts
    from tools.swipe_sim import simulate, stops_of

    me = kernel32.GetCurrentProcess()
    app = QApplication(sys.argv)
    settings = Settings(Path(tempfile.mkdtemp()) / "settings.yaml")
    settings.set("typing.t9_available", True)   # off on a new install; the bench times T9 too
    started = time.perf_counter()
    ctl = Controller(app, settings)
    out = BufferOutput()
    ctl.output = ctl.composer.out = ctl.logic.out = out
    ctl.window.resize(860, 300)
    ctl.window.grab()

    def pump(seconds: float) -> None:
        end = time.perf_counter() + seconds
        while time.perf_counter() < end:
            app.processEvents()
            time.sleep(0.005)

    while not ctl.swipe.ready():
        pump(0.02)
    print(f"start to ready: {time.perf_counter() - started:.2f} s (indexes cached on disk after the first start)")
    pump(0.5)
    print("memory after start (QWERTY): private %.0f MB, working set %.0f MB" % memory_mb(me))

    # idle: the poll timer runs as in the real application, nothing is pressed
    ctl._poll.start(100)
    cpu, wall = cpu_seconds(me), time.perf_counter()
    while time.perf_counter() - wall < 15:
        app.processEvents()
        time.sleep(0.02)
    print(f"idle: {100 * (cpu_seconds(me) - cpu) / (time.perf_counter() - wall):.2f}% of one core over 15 s")
    ctl._poll.stop()

    keys = {k.id: k for row in layouts.key_rows("letters", True) for k in row}
    by_char = {k.value: k for k in keys.values() if k.kind == "char"}

    def press(key) -> float:
        begin = time.perf_counter()
        ctl.on_key(key, False)
        return time.perf_counter() - begin

    print("QWERTY")
    clicks = []
    for ch in TEXT:
        key = keys["space"] if ch == " " else by_char.get(ch) or by_char.get(
            {"ą": "a", "ć": "c", "ę": "e", "ł": "l", "ń": "n", "ó": "o", "ś": "s", "ź": "x", "ż": "z"}.get(ch, ""))
        if key is not None:
            clicks.append(press(key))
    report("click: logic + suggestions", clicks)
    paints = []
    for _ in range(60):
        begin = time.perf_counter()
        ctl.window.grab()
        paints.append(time.perf_counter() - begin)
    report("repaint of the whole window", paints)

    words = [w.strip(",.?") for w in TEXT.split()]
    words = [w for w in words if len(stops_of(w, False)) >= 2][:120]
    rng = np.random.default_rng(3)
    centers = layouts.letter_centers()
    swipes = []
    for word in words:
        path = simulate(stops_of(word, False), centers, rng, 0.22)
        begin = time.perf_counter()
        ctl.on_swipe([tuple(p) for p in path])
        swipes.append(time.perf_counter() - begin)
    report("swipe: decode + type", swipes)

    print("T9")
    settings.set("typing.mode", "t9")
    begin = time.perf_counter()
    while not ctl.swipe_t9.ready():
        pump(0.02)
    print(f"  switch to T9 ready after {time.perf_counter() - begin:.2f} s")
    fields = {k.value: k for row in layouts.key_rows("letters", True, t9=True) for k in row if k.kind == "t9"}
    space = next(k for row in layouts.key_rows("letters", True, t9=True) for k in row if k.id == "space")
    presses = []
    for word in words:
        for digit in digits_of(word):
            if digit in fields:
                presses.append(press(fields[digit]))
        presses.append(press(space))
    report("T9 press: lookup + retype", presses)
    centers9 = layouts.t9_centers()
    swipes9 = []
    for word in [w for w in words if len(stops_of(w, True)) >= 2]:
        path = simulate(stops_of(word, True), centers9, rng, 0.35, flat=True)
        begin = time.perf_counter()
        ctl.on_swipe([tuple(p) for p in path])
        swipes9.append(time.perf_counter() - begin)
    report("T9 swipe: decode + type", swipes9)
    print("memory with both modes loaded: private %.0f MB, working set %.0f MB" % memory_mb(me))

    # what steady typing costs: CPU time per character against the time a typist needs for it
    for label, per_char, wpm in (("clicking at 30 wpm", statistics.mean(clicks), 30),
                                 ("swiping at 40 wpm", statistics.mean(swipes) / 6, 40)):
        share = 100 * per_char / (60 / (wpm * 6))   # 6 characters per word including the space
        print(f"{label}: about {share:.1f}% of one core while typing")
    ctl.tray.hide()


# --- mouse: what moving the cursor over a visible keyboard costs ------------------------

def mouse(rate_hz: int = 500) -> None:
    """Shows a keyboard for a few seconds and drives it with synthetic mouse moves at `rate_hz`."""
    import wodzik  # noqa: F401

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from wodzik.app import Controller
    from wodzik.output import BufferOutput
    from wodzik.settings import Settings

    me = kernel32.GetCurrentProcess()
    app = QApplication(sys.argv)
    settings = Settings(Path(tempfile.mkdtemp()) / "settings.yaml")
    settings.set("window.x", 40)
    settings.set("window.y", 40)
    ctl = Controller(app, settings)
    out = BufferOutput()
    ctl.output = ctl.composer.out = ctl.logic.out = out
    ctl.window.show()
    while not ctl.swipe.ready() or ctl.window.busy.isVisible():
        app.processEvents()
        time.sleep(0.01)
    keys = ctl.window.keys
    a, b = QPointF(keys.key_rect("c:q").center()), QPointF(keys.key_rect("c:m").center())
    c = QPointF(keys.key_rect("c:p").center())
    route = [a, b, c, a]

    def sweep(seconds: float, pressed: bool) -> float:
        """Move along the route for `seconds`; returns the share of one core used, in percent."""
        if pressed:
            QTest.mousePress(keys, Qt.MouseButton.LeftButton, pos=a.toPoint())
        cpu, begin = cpu_seconds(me), time.perf_counter()
        step, moves = 0, 0
        while (now := time.perf_counter()) - begin < seconds:
            target = begin + moves / rate_hz
            if now < target:
                time.sleep(min(0.002, target - now))
                continue
            leg, t = divmod(step / 120, 1.0)   # 120 moves per leg of the route
            p, q = route[int(leg) % 3], route[int(leg) % 3 + 1]
            QTest.mouseMove(keys, (p + (q - p) * t).toPoint())
            app.processEvents()
            step += 1
            moves += 1
        used = 100 * (cpu_seconds(me) - cpu) / (time.perf_counter() - begin)
        if pressed:
            QTest.mouseRelease(keys, Qt.MouseButton.LeftButton, pos=c.toPoint())
            app.processEvents()
        return used

    print(f"mouse at {rate_hz} moves per second over a visible keyboard, percent of one core:")
    print(f"  moving over the keys (hover):      {sweep(4, False):5.1f}%")
    print(f"  swiping (button down, trail drawn): {sweep(4, True):5.1f}%")
    ctl.tray.hide()
    ctl.window.hide()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "watch":
        watch(int(sys.argv[2]) if len(sys.argv) > 2 else 60)
    elif len(sys.argv) > 1 and sys.argv[1] == "mouse":
        mouse(int(sys.argv[2]) if len(sys.argv) > 2 else 500)
    else:
        bench()
