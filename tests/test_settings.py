import json

from wodzik.settings import Settings, language_for, theme_for


def test_values_out_of_their_limits_are_refused_on_import_and_on_load(tmp_path):
    settings = Settings(tmp_path / "s.yaml")
    changed = settings.import_data({"accessibility": {"dwell_ms": 1, "dwell_backspace": "everything"},
                                    "typing": {"hold_ms": 5000, "language": "de"},
                                    "appearance": {"opacity": 0.5}})
    assert changed == ["appearance.opacity"] and settings.get("accessibility.dwell_ms") == 800
    settings.path.write_text("accessibility: {dwell_ms: 1, autoclick: yes}\ntyping: {swipe: 'no', language: xx}\n"
                             "window: {x: 10}\n", encoding="utf-8")
    loaded = Settings(settings.path)
    assert loaded.get("accessibility.dwell_ms") == 800 and loaded.get("accessibility.autoclick") is True
    assert loaded.get("typing.swipe") is True and loaded.get("typing.language") == "pl"
    assert loaded.get("window.x") == 10


def test_the_smiley_key_opens_emoji_unless_the_text_emoticons_are_chosen(tmp_path):
    from wodzik.settings import fits
    assert Settings(tmp_path / "s.yaml").get("typing.smileys") == "emoji"
    assert fits("typing.smileys", "emoticons") and not fits("typing.smileys", "mono")


def test_a_new_install_takes_the_dictionary_of_the_windows_language(tmp_path):
    assert language_for(0x0415) == "pl" and language_for(0x0409) == "en" and language_for(0x0407) == "en"
    assert theme_for(dark=False) == "mist" and theme_for(dark=True) == "midnight"
    first = Settings(tmp_path / "s.yaml")
    assert first.first_start
    first.set("typing.language", "en")
    first.save()
    assert not Settings(first.path).first_start


def test_settings_move_to_another_computer_except_the_window_position(tmp_path):
    old = Settings(tmp_path / "old.yaml")
    old.set("appearance.theme", "sand")
    old.set("hotkey", "ctrl+alt+w")
    old.set("macros", {"p": {"name": "Podpis", "text": "Pozdrawiam{enter}"}})
    old.set("window.w", 1000)
    old.set("window.x", 50)
    old.set("privacy.hide_from_capture", True)
    exported = json.loads(json.dumps(old.export_data()))   # through the file format
    assert "x" not in exported["window"] and "macros" not in exported   # macros are typed in by hand
    assert "hide_from_capture" not in exported["privacy"]

    new = Settings(tmp_path / "new.yaml")
    new.set("window.x", 700)
    heard = []
    new.subscribe(heard.append)
    changed = new.import_data(exported)
    assert new.get("appearance.theme") == "sand" and new.get("hotkey") == "ctrl+alt+w"
    assert new.get("window.w") == 1000 and new.get("window.x") == 700
    assert set(changed) == set(heard) >= {"appearance.theme", "hotkey", "window.w"}


def test_a_file_cannot_bring_macros_privacy_switches_or_shorten_the_excluded_programs(tmp_path):
    settings = Settings(tmp_path / "s.yaml")
    mine = settings.get("privacy.excluded_apps")
    changed = settings.import_data({
        "macros": {"a": {"name": "Podpis", "text": "{win+r}cmd{enter}"}}, "code_macros": {"b": "x"},
        "privacy": {"excluded_apps": ["Notepad.exe", "keepass.exe"], "hide_from_capture": True,
                    "record_gestures": True}})
    assert changed == ["privacy.excluded_apps"] and settings.get("macros") == {}
    assert settings.get("privacy.excluded_apps") == mine + ["notepad.exe"]   # only added to
    assert not settings.get("privacy.hide_from_capture") and not settings.get("privacy.record_gestures")


def test_the_import_question_spells_out_what_the_file_brings(tmp_path):
    from wodzik.ui.settings_dialog import import_summary
    settings = Settings(tmp_path / "s.yaml")
    data = {"words": {"wodzik": 3}, "pairs": {"dzień": {"dobry": 2, "był": 1}}, "blocked": [],
            "settings": {"macros": {"a": "x"}, "shortcuts": [[{"text": "Zapisz", "keys": "alt+f4"}]],
                         "privacy": {"excluded_apps": ["notepad.exe"]}, "appearance": {"theme": "sand"}}}
    text = import_summary(data, settings.import_changes(data["settings"]), settings.get("privacy.excluded_apps"))
    assert "1 słów, 2 par" in text and "Zapisz → Alt+F4" in text and "notepad.exe" in text
    assert "keepass" not in text and "inne ustawienia do zmiany: 1" in text and "makra: nie są wczytywane" in text


def test_the_order_of_macros_is_a_change_and_is_kept(tmp_path):
    s = Settings(tmp_path / "s.yaml")
    s.set("macros", {"a": "1", "b": "2"})
    heard = []
    s.subscribe(heard.append)
    s.set("macros", {"b": "2", "a": "1"})   # equal as dicts, but in another order
    assert heard == ["macros"]
    s.save()
    assert list(Settings(s.path).get("macros")) == ["b", "a"]


def test_import_skips_unknown_keys_and_wrong_types(tmp_path):
    settings = Settings(tmp_path / "s.yaml")
    changed = settings.import_data({
        "appearance": {"theme": 5, "opacity": 1, "blur": "yes", "unknown": True},
        "typing": "not a section", "hotkey": None, "shortcuts": [["ctrl+z"]], "nonsense": 1})
    assert changed == ["appearance.opacity"] and settings.get("appearance.opacity") == 1
    assert settings.get("appearance.theme") == "mist" and settings.get("appearance.blur") is True
    assert settings.get("hotkey") == "ctrl+alt+k" and settings.get("shortcuts")[0][0]["keys"] == "ctrl+z"


def test_an_unreadable_or_empty_settings_file_is_copied_before_it_is_replaced(tmp_path):
    path = tmp_path / "settings.yaml"
    for broken in ("", "appearance: [unclosed"):
        path.write_text(broken, encoding="utf-8")
        settings = Settings(path)
        assert settings.load_error and settings.broken_copy.read_text(encoding="utf-8") == broken
    settings.set("typing.hold_ms", 500)
    settings.save()
    assert Settings(path).get("typing.hold_ms") == 500 and not (tmp_path / "settings.yaml.tmp").exists()


def test_icon_names_from_a_file_never_become_paths_elsewhere():
    from wodzik.ui.keygrid import icon_file, panel_icon
    assert icon_file("w-mic") is not None and icon_file("panel:undo-2") is not None
    assert panel_icon("undo-2") == "panel:undo-2" and panel_icon("w-mic") == "w-mic"
    assert panel_icon("E710") == "panel:e710" and not panel_icon("E000")   # Segoe codes of older panels
    for name in ("//server/share/x", r"\\server\share\x","../../../Windows/win", "C:/temp/x", "UNDO-2", 7,
                 "panel:../x", "panel://server/share/x", "panel:panel:undo-2"):
        assert icon_file(name) is None and not panel_icon(name)


def test_an_imported_panel_must_fit_what_the_settings_page_builds(tmp_path):
    settings = Settings(tmp_path / "settings.yaml")
    button = {"icon": "copy", "text": "Kopiuj", "keys": "ctrl+c"}
    too_many = [[button] * 3] * 20
    huge_text = [[{**button, "text": "x" * 10_000}]]
    for rows in (too_many, huge_text):
        assert settings.import_changes({"shortcuts": rows}) == []
        assert settings.import_changes({"shortcut_groups": [{"name": "Moja", "rows": rows}]}) == []
    assert settings.import_changes({"shortcuts": [[button]]}) == [("shortcuts", [[button]])]


def test_the_bundled_font_loads_in_every_weight_used():
    from PySide6.QtGui import QFont, QFontInfo, QGuiApplication
    from wodzik.ui.theme import FONT_FILES, TEXT_FONT, load_fonts
    assert all(path.is_file() for path in FONT_FILES)
    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841
    assert load_fonts()
    font = QFont(TEXT_FONT)
    assert QFontInfo(font).family() == TEXT_FONT
    font.setWeight(QFont.Weight.DemiBold)
    assert QFontInfo(font).weight() == 600
