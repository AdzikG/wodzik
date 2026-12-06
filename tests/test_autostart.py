import winreg

import pytest

from wodzik import autostart

TEST_KEY = r"Software\WodzikTest\Run"


@pytest.fixture
def run_key(monkeypatch):
    """A throw-away key in place of the real Run key, removed afterwards."""
    winreg.CreateKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
    monkeypatch.setattr(autostart, "RUN_KEY", TEST_KEY)
    yield
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, TEST_KEY)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\WodzikTest")


def test_turning_start_with_windows_on_and_off(run_key):
    assert not autostart.enabled()
    assert autostart.set_enabled(True) and autostart.enabled()
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY) as key:
        value, _ = winreg.QueryValueEx(key, autostart.VALUE)
    assert value == autostart.command() and "-m wodzik" in value   # run from source in the tests
    assert autostart.set_enabled(False) and not autostart.enabled()
    assert autostart.set_enabled(False)   # already off: still fine


def test_the_program_path_is_quoted(monkeypatch):
    """Unquoted, C:\\Program Files\\... would let Windows try C:\\Program.exe first."""
    exe = r"C:\Program Files\Moje Programy\Wodzik.exe"
    monkeypatch.setattr(autostart.sys, "frozen", True, raising=False)
    monkeypatch.setattr(autostart.sys, "executable", exe)
    assert autostart.command() == f'"{exe}" --minimized'
    assert autostart.command(minimized=False) == f'"{exe}"'
    monkeypatch.setattr(autostart.sys, "frozen", False)
    assert autostart.command().startswith('"') and autostart.command().endswith('" -m wodzik --minimized')


def write(value: str) -> None:
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, TEST_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, autostart.VALUE, 0, winreg.REG_SZ, value)


def test_an_entry_of_an_earlier_version_starts_minimized_from_now_on(run_key):
    assert not autostart.update_old_entry()   # no entry: none is made
    assert not autostart.enabled()
    write(autostart.command(minimized=False))
    assert autostart.update_old_entry()
    assert autostart._value() == autostart.command()
    assert not autostart.update_old_entry()   # already new


def test_an_entry_for_another_copy_is_left_alone(run_key):
    other = r'"C:\Users\x\AppData\Local\Programs\Wodzik\Wodzik.exe"'
    write(other)
    assert not autostart.update_old_entry()
    assert autostart._value() == other
