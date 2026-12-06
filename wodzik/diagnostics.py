"""Diagnostic log: %APPDATA%\\Wodzik\\wodzik.log, plain text, so it can be read and sent as it is.

It holds no typed text: errors are written as their type and code location only (an exception's
message may quote a word), Qt messages without what they quote (qt_message), crash stacks as file,
line and function names without variables. Start, exit, a heartbeat every HEARTBEAT_S with the private memory, and
the Python stack of every thread if the process dies hard (an access violation in native code).
A session with a start and no exit ended without the program's knowledge: killed, Windows ending it,
or a crash the filter below never sees (a fail fast from abort(), a stack overflow, an exception in a
window procedure). The next start then adds what Windows Error Reporting recorded of it (explain_end).

Hard crashes go through SetUnhandledExceptionFilter, not faulthandler.enable(): on Windows that one
also writes every first-chance exception other code handles itself (COM's 0x8001010d at each start)."""
import calendar
import ctypes
import faulthandler
import os
import re
import sys
import threading
import time
import traceback
from ctypes import wintypes
from pathlib import Path
from typing import Callable

LOG_NAME = "wodzik.log"
MAX_BYTES = 512_000        # at start, a longer log is cut to its second half
HEARTBEAT_S = 15 * 60
START, EXIT = "start", "exit"
QT_MAX = 160
_QUOTED = re.compile(r'"[^"]*"|\'[^\']*\'')


class _Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
            "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
            "PrivateUsage")]


def private_mb() -> int:
    counters = _Counters()
    counters.cb = ctypes.sizeof(counters)
    process = ctypes.windll.kernel32.GetCurrentProcess()
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(process), ctypes.byref(counters),
                                                    counters.cb):
        return 0
    return counters.PrivateUsage // (1 << 20)


def describe(kind: type, tb) -> str:
    """An exception without its message: type and the code lines it went through."""
    frames = "".join(f"    {Path(f.filename).name}:{f.lineno} {f.name}\n" for f in traceback.extract_tb(tb))
    return f"{kind.__module__}.{kind.__qualname__}\n{frames}".rstrip("\n")


def qt_message(message: str) -> str:
    """A Qt warning without what it quotes: Qt puts values ("...", '...') in quotes, and one may be text
    the user typed or copied. The class and the complaint stay, cut to QT_MAX characters."""
    masked = _QUOTED.sub(lambda m: m.group(0)[0] * 2, message.replace("\n", " "))
    return masked[:QT_MAX] + ("..." if len(masked) > QT_MAX else "")


def last_session(text: str) -> tuple[str, str] | None:
    """(start line, last line) of the last session in a log when it has no exit line, else None."""
    lines = text.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        word = lines[i].split(" ", 3)[2:3]   # after the date and the time
        if word == [EXIT]:
            return None
        if word == [START]:
            return lines[i], lines[-1]
    return None


class Diagnostics:
    def __init__(self, folder: Path, version: str = "") -> None:
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / LOG_NAME
        self._lock = threading.Lock()
        before = self._read_and_trim()
        self._file = open(self.path, "a", encoding="utf-8", buffering=1)
        unclean = last_session(before)
        self.unclean = bool(unclean)   # the previous session ended without exit (killed, crashed, power cut)
        self.on_crash: Callable[[], None] | None = None   # called first when the process dies of an exception
        if unclean:
            started, last = unclean
            self.write(f"note the session of {started[:19]} ended without exit; its last line: {last}")
            # what Windows knows of its end; wevtutil takes a moment, the start does not wait for it
            threading.Thread(target=self._explain, args=(started, last), daemon=True, name="crash-record").start()
        self.write(f"{START} {version} pid {_pid()} python {sys.version.split()[0]}")
        self._filter = _CRASH_FILTER(self._on_crash)   # kept: Windows holds only its address
        self._previous_filter = _kernel32.SetUnhandledExceptionFilter(self._filter)
        # a crash or hang report of Windows (which may be sent to Microsoft) leaves out the heap,
        # where the typed text, the dictionary and the clipboard preview live
        _kernel32.WerSetFlags(WER_FAULT_REPORTING_FLAG_NOHEAP)
        self._previous_hook, self._previous_thread_hook = sys.excepthook, threading.excepthook
        sys.excepthook = self._excepthook
        threading.excepthook = self._thread_excepthook

    def _read_and_trim(self) -> str:
        try:
            text = self.path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        if len(text) > MAX_BYTES:
            text = text[len(text) - MAX_BYTES // 2:]
            text = text[text.find("\n") + 1:]
            self.path.write_text(text, encoding="utf-8")
        return text

    def write(self, line: str) -> None:
        with self._lock:
            try:
                self._file.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")
            except (OSError, ValueError):
                pass

    def _explain(self, started: str, last: str) -> None:
        """Why a session ended without exit, as far as Windows can tell: a restart of Windows after its last
        line, or the crash (or hang) Windows Error Reporting recorded for its process."""
        try:
            self.write("note " + explain_end(started, last, read_crash_events()))
        except Exception:
            pass   # only an explanation; never a reason to fail

    def heartbeat(self) -> None:
        self.write(f"alive {private_mb()} MB")

    def exit(self, code: int) -> None:
        self.write(f"{EXIT} {code} after {private_mb()} MB")
        _kernel32.SetUnhandledExceptionFilter(self._previous_filter)
        sys.excepthook, threading.excepthook = self._previous_hook, self._previous_thread_hook
        self._file.close()

    def _on_crash(self, pointers) -> int:
        """The process is about to die of an exception nobody handled: its code, the module it
        happened in, and the Python stack of every thread. Windows then ends the process as before."""
        try:
            if self.on_crash:
                self.on_crash()   # first: let go of held Ctrl and Win, whatever fails after
        except Exception:
            pass
        try:
            record = ctypes.c_void_p.from_address(pointers).value   # EXCEPTION_POINTERS.ExceptionRecord
            code = ctypes.c_uint32.from_address(record).value
            address = ctypes.c_void_p.from_address(record + 16).value
            self.write(f"crash 0x{code:08x} in {_module_of(address)}")
            with self._lock:
                self._file.flush()
                faulthandler.dump_traceback(self._file, all_threads=True)
                self._file.flush()
        except Exception:
            pass
        return 0   # EXCEPTION_CONTINUE_SEARCH

    def _excepthook(self, kind, value, tb) -> None:
        self.write("error " + describe(kind, tb))
        if sys.stderr is not None:   # run from a console: the full traceback there too
            self._previous_hook(kind, value, tb)

    def _thread_excepthook(self, args) -> None:
        name = args.thread.name if args.thread else "?"
        self.write(f"error in thread {name}: " + describe(args.exc_type, args.exc_traceback))
        if sys.stderr is not None:
            self._previous_thread_hook(args)


CRASH_PROVIDERS = ("Application Error", "Application Hang")   # event 1000 a crash, 1002 a hang
CRASH_QUERY_DAYS = 30
_EVENT = re.compile(r"<Event .*?</Event>", re.S)
_DATA = re.compile(r"<Data(?: Name='(\w*)')?>([^<]*)</Data>")


def read_crash_events() -> list[dict]:
    """Crash and hang records of the last CRASH_QUERY_DAYS in the Windows Application log, newest first:
    {'id', 'time' (epoch), 'pid', 'app', 'module', 'code', 'offset'}. Local only: wevtutil reads the log
    of this machine. Empty if it cannot be read."""
    import subprocess
    providers = " or ".join(f"@Name='{name}'" for name in CRASH_PROVIDERS)
    query = (f"*[System[Provider[{providers}] and "
             f"TimeCreated[timediff(@SystemTime) <= {CRASH_QUERY_DAYS * 86_400_000}]]]")
    # the full path: by name alone Windows would look in the program's folder and the current one first
    wevtutil = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "wevtutil.exe")
    try:
        out = subprocess.run([wevtutil, "qe", "Application", f"/q:{query}", "/rd:true", "/c:200", "/f:xml"],
                             capture_output=True, timeout=20, creationflags=0x08000000)   # CREATE_NO_WINDOW
    except (OSError, subprocess.SubprocessError):
        return []
    return [event for event in map(parse_crash_event, _EVENT.findall(out.stdout.decode("utf-8", "replace")))
            if event]


def parse_crash_event(xml: str) -> dict | None:
    event_id = re.search(r"<EventID[^>]*>(\d+)</EventID>", xml)
    when = re.search(r"SystemTime='(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", xml)
    if not event_id or not when:
        return None
    data = _DATA.findall(xml)
    named = {name: value for name, value in data if name}
    values = [value for _, value in data]
    # 1000 names its fields; 1002 (hang) lists them in order: name, version, process id (hex), ...
    pid = named.get("ProcessId") or (values[2] if len(values) > 2 else "")
    try:
        pid_number = int(pid, 16)
    except ValueError:
        return None
    return {"id": int(event_id.group(1)), "time": calendar.timegm(time.strptime(when.group(1), "%Y-%m-%dT%H:%M:%S")),
            "pid": pid_number, "app": named.get("AppName") or (values[0] if values else ""),
            "module": named.get("ModuleName", ""), "code": named.get("ExceptionCode", ""),
            "offset": named.get("FaultingOffset", "")}


def _line_time(line: str) -> float | None:
    try:
        return time.mktime(time.strptime(line[:19], "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


def boot_time() -> float:
    return time.time() - _kernel32.GetTickCount64() / 1000


def explain_end(started: str, last: str, events: list[dict], booted: float | None = None) -> str:
    """One line on how the session that began with `started` and ended after `last` came to its end."""
    pid = re.search(r" pid (\d+)", started)
    since = _line_time(started)
    for event in events:
        if pid and event["pid"] == int(pid.group(1)) and since is not None and event["time"] >= since - 60:
            when = time.strftime("%H:%M:%S", time.localtime(event["time"]))
            if event["id"] == 1002:
                return f"windows recorded at {when}: {event['app']} stopped responding and was closed"
            code = event["code"].lower().removeprefix("0x")
            return (f"windows recorded at {when}: crash 0x{code} ({EXCEPTION_NAMES.get(code, 'see the code')}) "
                    f"in {event['module']}+0x{event['offset'].lstrip('0') or '0'} of {event['app']}")
    booted = boot_time() if booted is None else booted
    ended = _line_time(last)
    if ended is not None and booted > ended:
        return (f"windows started at {time.strftime('%Y-%m-%d %H:%M', time.localtime(booted))}, after the last "
                f"line: shut down or restarted")
    return "windows recorded no crash of it: ended from outside (Task Manager, logoff) or error reporting is off"


EXCEPTION_NAMES = {
    "c0000005": "access violation", "c0000409": "fail fast: abort, std::terminate or a stack buffer overrun",
    "c00000fd": "stack overflow", "c0000374": "heap corruption", "c000041d": "exception in a window procedure",
    "80000003": "breakpoint", "e06d7363": "C++ exception", "c000001d": "illegal instruction",
    "c0000094": "integer division by zero", "c0000017": "out of memory",
}


def _pid() -> int:
    return _kernel32.GetCurrentProcessId()


_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_CRASH_FILTER = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)
_kernel32.SetUnhandledExceptionFilter.argtypes = (ctypes.c_void_p,)
_kernel32.SetUnhandledExceptionFilter.restype = ctypes.c_void_p
WER_FAULT_REPORTING_FLAG_NOHEAP = 1
_kernel32.WerSetFlags.argtypes = (wintypes.DWORD,)
_kernel32.WerGetFlags.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
_kernel32.GetModuleHandleExW.argtypes = (wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.HMODULE))
_kernel32.GetModuleFileNameW.argtypes = (wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD)
_kernel32.GetTickCount64.restype = ctypes.c_ulonglong


def _module_of(address: int | None) -> str:
    """File name of the module that holds a code address ('Qt6Gui.dll'), with the offset into it."""
    module = wintypes.HMODULE()
    # FROM_ADDRESS | UNCHANGED_REFCOUNT
    if not address or not _kernel32.GetModuleHandleExW(0x4 | 0x2, ctypes.c_void_p(address), ctypes.byref(module)):
        return f"0x{address or 0:x}"
    name = ctypes.create_unicode_buffer(260)
    _kernel32.GetModuleFileNameW(module, name, 260)
    return f"{Path(name.value).name}+0x{address - (module.value or 0):x}"
