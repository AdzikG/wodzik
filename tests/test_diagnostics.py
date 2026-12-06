import sys
import threading
import time

from wodzik.diagnostics import QT_MAX, Diagnostics, describe, last_session, qt_message


def test_an_error_is_logged_without_its_message(tmp_path):
    try:
        {}["tajne słowo"]
    except KeyError:
        kind, _, tb = sys.exc_info()
    text = describe(kind, tb)
    assert text.startswith("builtins.KeyError") and "test_diagnostics.py:" in text
    assert "tajne" not in text


def test_qt_message_drops_what_it_quotes():
    text = qt_message('QClipboard: cannot set "tajne hasło" for \'mój plik\'\nnext line ' + "x" * 300)
    assert text.startswith('QClipboard: cannot set "" for \'\' next line')
    assert "tajne" not in text and "plik" not in text and len(text) <= QT_MAX + 3


def test_unhandled_errors_reach_the_log_without_their_message(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)   # as under pythonw: the log is the only record
    hooks, thread_hooks = sys.excepthook, threading.excepthook
    log = Diagnostics(tmp_path, "1.0")
    try:
        try:
            raise ValueError("tajne słowo z pola")
        except ValueError:
            log._excepthook(*sys.exc_info())

        def fail():
            raise RuntimeError("drugie tajne")
        worker = threading.Thread(target=fail, name="worker")
        worker.start()
        worker.join()
    finally:
        log.exit(0)
        sys.excepthook, threading.excepthook = hooks, thread_hooks
    text = (tmp_path / "wodzik.log").read_text(encoding="utf-8")
    assert "error builtins.ValueError" in text and "error in thread worker: builtins.RuntimeError" in text
    assert "tajne" not in text


def test_a_session_without_exit_is_noted_at_the_next_start(tmp_path):
    hooks = sys.excepthook
    log = Diagnostics(tmp_path, "1.0")
    log.heartbeat()
    log._file.close()                       # killed: no exit line
    log2 = Diagnostics(tmp_path, "1.0")
    log2.exit(0)
    log._file = open(tmp_path / "x", "w")   # let the first one's hooks go too
    log.exit(0)
    sys.excepthook = hooks
    text = (tmp_path / "wodzik.log").read_text(encoding="utf-8")
    assert "ended without exit; its last line:" in text and "alive" in text
    assert last_session(text) is None


def test_last_session():
    assert last_session("2026-01-01 00:00:00 start 1\n2026-01-01 00:00:01 alive 200 MB") == (
        "2026-01-01 00:00:00 start 1", "2026-01-01 00:00:01 alive 200 MB")
    assert last_session("2026-01-01 00:00:00 start 1\n2026-01-01 00:00:01 exit 0") is None
    assert last_session("") is None


CRASH_XML = ("<Event xmlns='x'><System><Provider Name='Application Error'/><EventID>1000</EventID>"
             "<TimeCreated SystemTime='2026-11-20T08:50:00.1234Z'/></System><EventData>"
             "<Data Name='AppName'>Wodzik.exe</Data><Data Name='ModuleName'>Qt6Gui.dll</Data>"
             "<Data Name='ExceptionCode'>c0000409</Data><Data Name='FaultingOffset'>00000000001a2b3c</Data>"
             "<Data Name='ProcessId'>0x1f9c</Data></EventData></Event>")


def test_a_crash_windows_recorded_explains_the_unclean_end():
    from wodzik.diagnostics import explain_end, parse_crash_event
    event = parse_crash_event(CRASH_XML)
    assert event["pid"] == 0x1f9c and event["module"] == "Qt6Gui.dll"
    started = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(event["time"] - 3600)) + " start 0.4.0 pid 8092 python"
    line = explain_end(started, started, [event], booted=0)
    assert "crash 0xc0000409" in line and "Qt6Gui.dll+0x1a2b3c" in line and "Wodzik.exe" in line
    # the same process id long before this session is another process
    late = started.replace(started[:4], str(int(started[:4]) + 1), 1)
    assert "no crash" in explain_end(late, late, [event], booted=0)


def test_a_restart_of_windows_after_the_last_line_is_told():
    from wodzik.diagnostics import explain_end
    started = "2026-11-19 22:23:23 start 0.4.0 pid 37588 python 3.11.1"
    booted = time.mktime(time.strptime("2026-11-20 08:00", "%Y-%m-%d %H:%M"))
    assert "shut down or restarted" in explain_end(started, started, [], booted=booted)
    assert "no crash" in explain_end(started, started, [], booted=0)


def test_a_windows_crash_report_leaves_out_the_heap(tmp_path):
    import ctypes
    from ctypes import wintypes
    from wodzik.diagnostics import WER_FAULT_REPORTING_FLAG_NOHEAP, _kernel32
    hooks, thread_hooks = sys.excepthook, threading.excepthook
    log = Diagnostics(tmp_path, "1.0")
    flags = wintypes.DWORD()
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    hr = _kernel32.WerGetFlags(_kernel32.GetCurrentProcess(), ctypes.byref(flags))
    log.exit(0)
    sys.excepthook, threading.excepthook = hooks, thread_hooks
    assert hr == 0
    assert flags.value & WER_FAULT_REPORTING_FLAG_NOHEAP


def test_a_crash_lets_go_of_held_modifiers_first(tmp_path):
    hooks, thread_hooks = sys.excepthook, threading.excepthook
    log = Diagnostics(tmp_path, "1.0")
    released = []
    log.on_crash = lambda: released.append(True)
    import ctypes
    record = ctypes.create_string_buffer(64)                       # an empty EXCEPTION_RECORD
    pointers = (ctypes.c_void_p * 2)(ctypes.addressof(record), 0)  # EXCEPTION_POINTERS
    log._on_crash(ctypes.addressof(pointers))
    log.exit(0)
    sys.excepthook, threading.excepthook = hooks, thread_hooks
    assert released and not log.unclean
