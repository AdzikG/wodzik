"""Application wiring: window, engine, tray icon and timers."""
import atexit
import ctypes
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from PySide6.QtCore import (QAbstractAnimation, QByteArray, QEasingCurve, QLibraryInfo, QLocale, QMimeData, QObject,
                            QPoint, QPointF, QRect, Qt, QtMsgType, QTimer, QTranslator, QVariantAnimation, Signal,
                            qInstallMessageHandler)
from PySide6.QtGui import QCursor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from . import __version__, autostart, winapi
from .diagnostics import HEARTBEAT_S, Diagnostics, qt_message
from .diver import NEAR_DIPS, Diver
from .engine import macros
from .engine.code import DEFAULT_LANGUAGE as DEFAULT_CODE_LANGUAGE
from .engine.code import GIT_COMMANDS, SHORT_NAMES, STYLE_LABELS, STYLES, CodeLanguage
from .engine.code_names import CodeNames
from .engine.code import LANGUAGES as CODE_LANGUAGES
from .engine.code import lexicon as code_lexicon
from .engine.composer import (MAX_CONTEXT, SWIPE_ALTERNATIVES, SWIPE_SURE_ALTERNATIVES, Composer, TypingOptions,
                              caret_matches)
from .engine.gestures import GestureLog
from .engine.keyboard import MULTITAP_S, OFF, ONCE, KeyboardLogic
from .engine.ster import SCROLL, TEXT, Steer
from .engine.personal import MIN_USES, PersonalDictionary, build_lexicon
from .engine.emoji import EmojiIndex
from .engine.lexicon import Lexicon, prune_cache
from .engine.predictor import LANGUAGE_MODES, LANGUAGES, Predictor
from .engine.swipe import SURE_MARGIN, Retry, SwipeDecoder, path_key
from .engine.swipe_net import T9_NET_FILE, SwipeNet
from .engine.t9 import T9_END_RADIUS, T9_KEYS, T9_SIGMA
from .engine.textutil import fold, graphemes
from .focusguard import PasswordWatcher
from .selection import WRAPS, BLIND_SELECTION_APPS, actions_for, missing_words, next_case, preview, wrapped
from .output import SendInputOutput
from .settings import APP_DIR, APP_NAME, SUPPORT_URL, Settings, language_for, theme_for
from .shortcut_edit import group_columns
from .ui import layouts
from .ui.keygrid import shift_symbol
from .ui.bubble import SelectionBubble
from .ui.diver_icon import DiverIcon
from .ui.menu import ToolMenu
from .ui.settings_dialog import SettingsDialog
from .ui.theme import system_is_dark, warm_emoji_font
from .ui.tray import TrayMenu
from .ui.window import APP_ICON, BASE_KEY_ROWS, PREVIEW_CHARS, KeyboardWindow, TaskbarButton, current_sentence

POLL_MS = 100
POLL_BUSY_MS = 25    # while the left button is down or a double click may follow
NEAR_SELECTION_DIPS = 16   # a selection this far from where it was dragged or double-clicked is an old one
SAVE_MS = 2000
VOICE_CHECK_MS = 400   # a look at the voice typing panel, only while it is up
VOICE_WAIT_S = 3.0     # after Win+H the panel may take this long to come up
EMOJI_WARM_MS = 3000   # the emoji font is loaded in the background this long after the start
SAVE_PAUSE_S = 1.5   # the files are written in a pause of typing: a full history takes 20 ms to write
SUGGESTIONS = 15       # the bar shows as many as fit and scrolls sideways for the rest
PREVIEW_READINGS = 4   # read during a swipe; the bar shows the first, the others come after the release
PREVIEW_LONGER = 6     # ... followed by this many longer words the swipe may become
PREVIEW_MOVE = 0.15    # key widths between two looks at a swipe; less and the cursor stands still
PREVIEW_DIRECT = 1.4   # a way to the bar at most this much longer than the straight line began where the cursor rested
PREVIEW_DEPTH = 0.8    # a word is picked only once the cursor is this far into the bar (of its height, from the top)
SWIPE_READINGS = SWIPE_ALTERNATIVES + 1   # the word typed plus the other readings offered
EMOJI_SUGGESTIONS = 3   # emoji offered for the word being typed
LOADING_TEXT = "Ładowanie słowników…"
EDIT_MIN_WORDS = 2     # the pencil and the editing from the second word: the first is still the one typed
EDIT_CHECK_MS = 250    # after an edit the field is read again this much later: the program has caught up
MACRO_RECENT = 20     # macros remembered as run last, per set
PASTE_OFFER_S = 30    # the paste button stays this long after a copy, whatever is typed meanwhile
BUBBLE_S = 8          # the bubble over a selection goes away by itself after this long
MAX_PASTE = 10_000_000   # characters the paste button takes from the clipboard
# Personal lexicons up to this size get their swipe and T9 indexes on the UI thread (a few ms, and the
# word is usable at once); larger ones off it: 2000 words take 50 ms, 5000 words 100 ms.
INDEX_AT_ONCE = 300
SYMBOL_LAYERS = ("sym1", "sym2")   # left for the letters when the focus moves to another text field
STER_TICK_MS = 30                  # Ster: the caret moves or the page scrolls this often while it steers
# Characters read before the caret after Ster moved it or before the paste button pastes: enough for the last
# word (its space, the next-word guess, an address), no more. Kept in memory only, never learned or shown.
PEEK_CHARS = 32
SPREADSHEETS = frozenset(("excel.exe", "scalc.exe", "soffice.bin", "et.exe"))   # Ster moves by cells there
STER_HINTS = {
    TEXT: "w bok przesuwa kursor po znakach, dalej po słowach, na końcu skacze na początek albo koniec wiersza; "
          "w górę i w dół po wierszach, dalej po stronach. Z Shiftem zaznacza.",
    SCROLL: "przewija okno, w które ostatnio kliknięto: w górę, w dół i na boki, tym szybciej, im dalej.",
}
DIVE_MS, SURFACE_MS = 180, 120     # the diver mode: the keyboard fades out into its icon, and back in
ICON_PREVIEW_MS = 2500             # the icon shown by the keyboard while its settings are looked at


def readings_shown(read: list[str], words: list[str], margin: float) -> int:
    """How many other readings of a swipe the bar offers: fewer when the decoder was sure (SwipeDecoder.read),
    unless a repeated swipe put another word first (Retry.reorder)."""
    return SWIPE_SURE_ALTERNATIVES if margin >= SURE_MARGIN and words[:1] == read[:1] else SWIPE_ALTERNATIVES


def _with_privacy(text: str | None, flags: dict) -> tuple[str | None, bool]:
    """(clipboard text, whether it is kept out of the clipboard history) for the paste button."""
    return text, winapi.clipboard_privacy(flags) == winapi.UNLISTED


def _tray_icon() -> QIcon:
    """The app icon (ui/app-icon.svg), pre-rendered at the sizes Windows asks for so none is rescaled."""
    renderer = QSvgRenderer(str(APP_ICON))
    icon = QIcon()
    for side in (16, 20, 24, 32, 40, 48, 64, 256):
        pix = QPixmap(side, side)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(p)
        p.end()
        icon.addPixmap(pix)
    return icon


class Controller(QObject):
    lexicons_loaded = Signal(object)
    secret_changed = Signal(bool)
    # after a look at the focused control: text can be typed, numbers only, another control than before
    focus_seen = Signal(bool, bool, bool)
    indexes_ready = Signal()
    lexicon_indexed = Signal(object)   # a personal lexicon's indexes are built: the callable that puts it to use
    swipe_previewed = Signal(object)   # (swipe id, path, readings, longer words, context) of a swipe under way
    selection_seen = Signal(object)   # focusguard.Selection after a drag or a double click elsewhere, None in a password field
    quit_requested = Signal()         # `wodzik --quit` from another process
    show_requested = Signal()         # a second start of the program: bring the keyboard out
    clipboard_seen = Signal(object)   # the start of the clipboard text after a change, IMAGE, or None
    plain_paste = Signal(object)      # the whole clipboard text for the paste button, None if private or not text
    paste_seen = Signal(object)       # the clipboard text after Ctrl+V, None if private or not text
    caret_seen = Signal(object)       # the text before the caret of the focused field (focusguard), None if unknown
    peek_seen = Signal(object)        # (request number, the last PEEK_CHARS before the caret or None); see _peek

    def __init__(self, app: QApplication, settings: Settings):
        super().__init__()
        self.app = app
        self.settings = settings
        self.output = SendInputOutput()
        self.predictor = Predictor({}, settings.get("typing.language"))
        self.personal = PersonalDictionary(settings.path.parent / "personal.dat")
        self.predictor.history = self.personal
        self.composer = Composer(self.output, self.predictor, TypingOptions(), self.personal)
        self.logic = KeyboardLogic(self.output, self.composer)
        self.gestures = GestureLog(settings.path.parent / "gestures.dat")
        self._retry = Retry()
        self._swiped_path: list | None = None   # of the word that may still be changed or deleted, QWERTY only
        self.composer.on_swipe_settled = self._swipe_settled
        # the swipe under way: ([what a release types], longer words) shown in the bar, None when there is none
        self._preview: tuple[list[str], list[str]] | None = None
        self._preview_id = 0              # of the current swipe: a result of an earlier one comes too late
        self._preview_busy = False        # a path is being read, off the UI thread
        self._preview_held = False        # the cursor is in the bar: its words must not change under it
        # where the cursor stood still last, how far it has gone since, and what the bar showed there
        self._preview_rest: tuple[tuple, float, tuple | None] | None = None
        self._preview_in_bar = False
        self._preview_seen: tuple | None = None   # where the cursor was at the last look
        self._preview_points = 0          # length of the path read last: a cursor that stands still is read once
        self._previewer = ThreadPoolExecutor(1, thread_name_prefix="swipe-preview")
        self.swipe_previewed.connect(self._on_swipe_previewed)
        self.layer = "letters"
        self._code_lexicons: dict[str, object] = {}   # language id -> Lexicon, built on first use
        self.code_names = CodeNames(settings.path.parent, self._on_code_names_changed)   # the user's names per language
        self._picking_language = False   # the suggestion bar lists the languages of the code mode
        self._t9_after_code = False      # T9 was on before the code mode and comes back after it
        self._git_panel = False          # the side panel shows the git commands (Git key, code mode)
        self._smileys = settings.get("typing.smileys")  # the smiley set shown last: emoji or text emoticons
        self._page, self._paged_layer = 0, "letters"   # T9: the page of a symbol or smiley layer
        self._fn_shown = False
        self._panel_shown: object = ()  # what the side panel was last built from; () = not built yet
        self.dialog: SettingsDialog | None = None

        self.window = KeyboardWindow(settings)
        for grid in (self.window.keys, self.window.suggestions, self.window.shortcuts, self.window.tools):
            grid.activated.connect(self.on_key)
        self.swipe = SwipeDecoder(self.predictor, layouts.letter_centers(), net=SwipeNet(), hand=self.personal.hand)
        # T9 fields are 3.5 keys wide, so the path may lie much further from their centres
        self.swipe_t9 = SwipeDecoder(self.predictor, layouts.t9_centers(), T9_KEYS, "t9", sigma=T9_SIGMA,
                                     end_radius=T9_END_RADIUS,
                                     net=SwipeNet(T9_NET_FILE) if T9_NET_FILE.exists() else None)
        self._lexicons: dict = {}
        self._loading: set[str] = set()   # languages being read in the background
        self._emoji: EmojiIndex | None = None   # Polish words -> emoji, built in the background at start
        self._familiar_emoji = layouts.emoji_set()
        self._indexing: dict[int, int] = {}   # id of a personal dictionary -> version being indexed
        self._indexer = ThreadPoolExecutor(1, thread_name_prefix="personal-index")
        self.lexicon_indexed.connect(lambda use: use())
        self.personal.on_change = self._on_personal_changed
        self._on_personal_changed()
        self._code_qwerty()   # started in the code mode with T9 saved from earlier
        self._apply_profile()
        self.secret_changed.connect(self._on_secret)
        # emitted from its thread, delivered here
        self.watcher = PasswordWatcher(self.secret_changed.emit, self.focus_seen.emit, self.selection_seen.emit)
        self.focus_seen.connect(self._on_focus_seen)
        self.selection_seen.connect(self._on_selection)
        # actions offered for the selection, its one word, the words of a longer one no dictionary knows
        self._selection: tuple[list[str], str, list[str]] = ([], "", [])
        self._wrap_text = ""   # the selected text while the wrap buttons are offered
        self.bubble = SelectionBubble(self.window.theme)
        self.bubble.activated.connect(self.on_key)
        self.menu = ToolMenu(self.window.theme)   # the ⋯ button's menu: mode, language, toggles, settings
        self.menu.activated.connect(self.on_key)
        # the diver mode: the icon the keyboard dives into, and the fade on the way in and out
        self.diver_icon = DiverIcon(self.window.theme)
        self.diver_icon.surface.connect(self._surface)
        self.diver_icon.moved.connect(self._diver_icon_moved)
        self._diver = Diver()
        self._dived = False
        self._dive_fade = QVariantAnimation(self)
        self._dive_fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._dive_fade.valueChanged.connect(lambda value: self.window.setWindowOpacity(float(value)))
        self._dive_fade.finished.connect(self._dive_faded)
        self._icon_preview_timer = QTimer(self)   # how long the icon shows while its settings are looked at
        self._icon_preview_timer.setSingleShot(True)
        self._icon_preview_timer.setInterval(ICON_PREVIEW_MS)
        self._icon_preview_timer.timeout.connect(self._end_icon_preview)
        self._bubble_timer = QTimer(self)
        self._bubble_timer.setSingleShot(True)
        self._bubble_timer.timeout.connect(self._selection_timed_out)
        # the start of the clipboard text, kept in memory only; "" when it must not be shown (it may be
        # a password), IMAGE for an image, None when there is nothing to paste
        self._clip: str | None = None
        # the paste button shows for PASTE_OFFER_S from a copy; another copy starts the time again
        self._clip_offered = False
        self._clip_read_lock = threading.Lock()
        self._clip_reading = self._clip_read_again = False
        self._paste_timer = QTimer(self)
        self._paste_timer.setSingleShot(True)
        self._paste_timer.setTimerType(Qt.PreciseTimer)
        self._paste_timer.timeout.connect(self._paste_timed_out)
        self._pasted = ""          # preview of the plain copy the paste button put on the clipboard
        self.clipboard_seen.connect(self._on_clipboard_seen)
        self._tap_timer = QTimer(self)   # multi-tap: the lit letter goes out when a press would add a new one
        self._tap_timer.setSingleShot(True)
        self._tap_timer.setTimerType(Qt.PreciseTimer)
        self._tap_timer.timeout.connect(self._show_tap_mark)
        self.plain_paste.connect(self._paste_plain)
        self.paste_seen.connect(self._after_paste)
        # editing a word typed earlier: None, or {"step": "words" | "word" | "note", ...}; see _open_edit
        self._edit: dict | None = None
        self._edit_check: str | None = None   # the text expected before the caret right after an edit
        self.caret_seen.connect(self._on_caret_seen)
        self._peek_asked = 0   # number of the last _peek; an older answer is dropped
        self._peek_then: Callable[[str | None], None] | None = None
        self.peek_seen.connect(self._on_peek_seen)
        self.window.handle.clicked.connect(self._open_edit)
        app.clipboard().dataChanged.connect(self._on_clipboard_changed)
        self._focus_from_outside = False   # the pending look was asked for by a click elsewhere or a new program
        self._focus_moved = False          # since the last look, something may have moved the focus to another field
        self._auto_digits = False          # the &123 layer was brought up by a number field
        self._letters_by_hand = False      # letters picked by hand in this field: no digits until another field
        self._digit_last = False           # the last key typed a digit on a symbol layer
        # Windows voice typing: the microphone key is lit while its panel is up; the timer runs only then
        self._voice_open = False
        self._voice_wait = 0.0   # time.monotonic() until which a panel just asked for may still be coming up
        self._voice_timer = QTimer(self)
        self._voice_timer.timeout.connect(self._check_voice)
        # the emoji font loads off the UI thread, after the start: the first emoji layer opens without a stall
        QTimer.singleShot(EMOJI_WARM_MS, lambda: threading.Thread(
            target=warm_emoji_font, args=(layouts.EMOJI_SAMPLE,), daemon=True, name="emoji-font").start())
        self._autoclick_paused = False     # auto-click is on in the settings but paused from its key
        self._foreground = 0
        self._field_password = False   # the focused control is a password field (UI Automation)
        self._own_password = False     # the settings ask for the password of an export file
        self._excluded_app = False     # the foreground program is on the privacy exclusion list
        self._terminal_app = False     # the foreground window is a terminal
        self._elevated = False         # the foreground program runs as administrator: typing there is dropped
        self._elevated_notice = False  # ... and something was typed there: the suggestion bar says so
        self._terminal = False         # a terminal has the focus (that window, or xterm.js in VS Code)
        self.window.keys.swiped.connect(self.on_swipe)
        self.window.keys.swipe_moved.connect(self.on_swipe_moved)
        self.window.keys.drop_target = self._swipe_over_bar
        self.window.keys.chosen.connect(self.on_choice)
        # Ster: the knob key steers the caret or scrolls (engine/ster.py); the timer runs only while it does
        self.ster = Steer(float(settings.get("typing.ster_text_speed")), float(settings.get("typing.ster_scroll_speed")))
        self.window.keys.ster_zones = self.ster.zones()
        self._focus_editable = False   # the last look found a text field
        self._spreadsheet = False      # the foreground program is a spreadsheet
        self._outside_press: tuple[int, int] | None = None   # where the last click outside the keyboard went
        self._ster_offset = (0.0, 0.0)
        self._ster_point: tuple[int, int] | None = None
        self._ster_clock = 0.0
        self._ster_timer = QTimer(self)
        self._ster_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._ster_timer.timeout.connect(self._ster_tick)
        self.window.keys.ster_started.connect(self._on_ster_started)
        self.window.keys.ster_moved.connect(self._on_ster_moved)
        self.window.keys.ster_ended.connect(self._on_ster_ended)
        self.window.geometry_changed.connect(self.window.store_geometry)
        self.window.moving.connect(self._close_menu)   # moved or resized: the menu would hang apart
        self.window.hotkey_pressed.connect(self.toggle_visible)

        self._apply_options()
        self._rebuild_static_rows()
        self.refresh()
        settings.subscribe(self.on_setting_changed)
        app.styleHints().colorSchemeChanged.connect(lambda _: self.window.apply_appearance())

        app.setWindowIcon(_tray_icon())   # every window: settings, message boxes, file dialogs
        self.tray = QSystemTrayIcon(_tray_icon(), self)
        self.tray.setToolTip(APP_NAME)
        menu = TrayMenu(lambda: self.window.theme, lambda: bool(self.settings.get("privacy.private")),
                        lambda: bool(self.settings.get("diver.enabled")))
        menu.set_version(f"{APP_NAME} {__version__}")
        menu.toggle_action.triggered.connect(self.toggle_visible)
        menu.settings_action.triggered.connect(self.open_settings)
        menu.private_action.triggered.connect(lambda: self._on_tool(layouts.PRIVATE_KEY))
        menu.diver_action.triggered.connect(lambda: self._on_tool(layouts.DIVER_KEY))
        menu.position_action.triggered.connect(self.reset_position)
        menu.log_action.triggered.connect(lambda: os.startfile(APP_DIR))   # Explorer, a local folder
        menu.support_action.triggered.connect(lambda: os.startfile(SUPPORT_URL))   # the default browser
        menu.quit_action.triggered.connect(self.quit)
        self._menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray)
        self.tray.show()
        self._taskbar = TaskbarButton(_tray_icon())   # the taskbar button while minimised
        self._taskbar.restored.connect(self._restore_from_taskbar)
        self._taskbar.closed.connect(self._close_from_taskbar)

        self._clicks = winapi.ClickWatcher()
        self._poll = QTimer(self)
        self._poll.timeout.connect(self.on_poll)
        self._last_key = 0.0   # time.monotonic() of the last key or swipe
        self._selection_asked = 0.0   # time.monotonic() of the last look for a selection elsewhere
        self._gesture: tuple | None = None   # the drag or double click that asked it (ClickWatcher.gesture)
        self._save = QTimer(self)
        self._save.timeout.connect(self._save_in_pause)
        self._save.start(SAVE_MS)

        # Dictionaries take about a second to read; the keyboard is usable meanwhile.
        self.lexicons_loaded.connect(self._on_lexicons)
        self.indexes_ready.connect(self._on_indexes_ready)
        # until the dictionaries and the index of the current mode are ready the keys are covered
        self.window.set_busy(LOADING_TEXT)
        threading.Thread(target=self._load_lexicons, daemon=True).start()

    # --- startup ----------------------------------------------------------------

    def _needed_languages(self) -> set[str]:
        """Dictionaries the current settings use: English only for EN, PL+EN and the code mode
        (comments there take both). Each one with its word pairs and triples costs tens of MB."""
        needed = set(LANGUAGE_MODES.get(self.settings.get("typing.language"), ("pl",)))
        if self.code_language is not None:
            needed |= {"pl", "en"}
        return needed

    def _load_lexicons(self) -> None:
        """The first load at start: the dictionaries needed now; others come when a setting asks for them."""
        needed = self._needed_languages()
        self._loading |= needed
        try:
            lexicons = {lang: Lexicon.load(lang) for lang in sorted(needed)}
        except Exception:   # unreadable data files: the keyboard must still open for plain typing
            self.indexes_ready.emit()
            raise
        # a word of any dictionary in small letters (text, mouse) is no name, whatever languages are in use
        words = set() if self.personal.names_checked else set().union(*map(Lexicon.shipped_words, LANGUAGES))
        self.lexicons_loaded.emit(lexicons)
        if words:
            self.lexicon_indexed.emit(lambda: self.personal.restore_names(
                lambda w: w.capitalize() in words and w not in words))
        self._prepare_indexes(lexicons)
        self._emoji = EmojiIndex()   # 20 ms; the bar shows emoji from the next key press on
        prune_cache()   # indexes of earlier dictionary versions, after this start's own are in place

    def _ensure_languages(self) -> None:
        """Load in the background the dictionaries a changed setting needs. The language joins the
        suggestions once its swipe index is ready, so a swipe never waits for it."""
        missing = self._needed_languages() - set(self._lexicons) - self._loading
        if not missing or not self._lexicons:   # the first load is still running: it reads the settings anew
            return
        self._loading |= missing

        def load() -> None:
            try:
                lexicons = {lang: Lexicon.load(lang) for lang in sorted(missing)}
                decoders = (self.composer.t9, self.swipe_t9) if self.t9_mode else (self.swipe,)
                for decoder in decoders:
                    decoder.prepare(lexicons.values())
                for lexicon in lexicons.values():
                    lexicon.tree()
            except Exception:
                self._loading -= missing
                raise
            self.lexicons_loaded.emit(lexicons)

        threading.Thread(target=load, daemon=True).start()

    def _prepare_indexes(self, lexicons: dict) -> None:
        """Build what the current input mode needs; runs off the UI thread."""
        try:
            if self.t9_mode:
                self.composer.t9.prepare(lexicons.values())
                self.swipe_t9.prepare(lexicons.values())
            else:
                self.swipe.prepare(lexicons.values())
                for lexicon in lexicons.values():
                    lexicon.tree()   # clicks that missed their letter
        finally:
            self.indexes_ready.emit()   # the overlay must come off even if something failed

    def _on_indexes_ready(self) -> None:
        self.window.set_busy(None)

    @property
    def t9_mode(self) -> bool:
        return self.settings.get("typing.mode") == "t9" and bool(self.settings.get("typing.t9_available"))

    @property
    def decoder(self) -> SwipeDecoder:
        return self.swipe_t9 if self.t9_mode else self.swipe

    def _on_lexicons(self, lexicons: dict) -> None:
        self._lexicons = {**self._lexicons, **lexicons}   # a new dict: background threads may iterate the old one
        self._loading -= set(lexicons)
        self.predictor.lexicons = self._lexicons
        self.predictor.set_mode(self.settings.get("typing.language"))
        self.refresh()
        self._ensure_languages()   # a setting may have changed while these were loading

    def _on_personal_changed(self) -> None:
        """A word was learned or forgotten: give the predictor and the swipe decoder the new list."""
        self.predictor.quarantine = self.personal.pending()   # at once: autocorrect must leave a new word alone
        self._update_learner(self.personal, self.predictor.personal,
                             lambda lex: self.predictor.set_personal(lex, self.personal.pending()))

    def _index(self, lexicon) -> None:
        if lexicon is not None:
            for index in (self.swipe, self.swipe_t9, self.composer.t9):
                index.prepare([lexicon])
            lexicon.tree()

    def _update_learner(self, learner: PersonalDictionary, active, use) -> None:
        """Give the predictor the learner's lexicon with its swipe and T9 indexes; `active` is the one
        it has now, `use(lexicon)` hands over a new one. A large lexicon is built and indexed off the
        UI thread (5000 words: 100 ms) while the old one serves, so typing never stalls on it."""
        if learner.lexicon_current or len(learner.uses) <= INDEX_AT_ONCE:
            lexicon = learner.lexicon()
            if lexicon is not active:
                self._index(lexicon)
                use(lexicon)
            return
        version, uses = learner.snapshot()
        if self._indexing.get(id(learner)) == version:
            return   # these very words are being indexed already

        def work() -> None:
            lexicon = build_lexicon(uses)
            self._index(lexicon)
            self.lexicon_indexed.emit(lambda: learner.adopt(version, lexicon) and use(lexicon))

        self._indexing[id(learner)] = version
        # one standing worker: starting a thread per change made the UI thread wait for it to run
        self._indexer.submit(work)

    # --- code mode ----------------------------------------------------------------

    @property
    def code_language(self) -> CodeLanguage | None:
        """The programming language in the code mode, None in the text mode."""
        if self.settings.get("typing.profile") != "code" or not self.settings.get("typing.code_available"):
            return None
        return CODE_LANGUAGES.get(self.settings.get("typing.code_language")) or CODE_LANGUAGES[DEFAULT_CODE_LANGUAGE]

    @property
    def symbol_row(self) -> bool:
        """The code mode's symbols stand above the QWERTY letters (T9 has no room for them)."""
        return self.code_language is not None and not self.t9_mode and self.layer == "letters"

    @property
    def number_row(self) -> bool:
        """The digits have a row of their own above the letters: chosen in the settings, QWERTY text only."""
        return bool(self.settings.get("typing.number_row")) and not self.t9_mode and self.code_language is None

    @property
    def code_style(self) -> str:
        lang = self.code_language
        if lang is None:
            return ""
        chosen = self.settings.get("typing.code_styles").get(lang.id)
        return chosen if chosen in STYLES else lang.style

    def _code_qwerty(self) -> None:
        """Code is typed on QWERTY: entering the code mode leaves T9, leaving it brings T9 back."""
        if self.code_language is not None and self.settings.get("typing.mode") == "t9":
            self._t9_after_code = True
            self.settings.set("typing.mode", "qwerty")
        elif self.code_language is None and self._t9_after_code:
            self._t9_after_code = False
            if self.settings.get("typing.t9_available"):
                self.settings.set("typing.mode", "t9")

    def _apply_profile(self) -> None:
        """Enter or leave the code mode: dictionaries, the user's names, the typing rules."""
        lang = self.code_language
        self.composer.reset()
        if lang is None:
            self._git_panel = False
            self.predictor.set_code(None)
            self.composer.set_code(None)
            return
        lex = self._code_lexicons.get(lang.id)
        if lex is None:
            lex = self._code_lexicons[lang.id] = code_lexicon(lang)
            for index in (self.swipe, self.swipe_t9, self.composer.t9):   # a hundred-odd words: instant
                index.prepare([lex])
            lex.tree()
        names = self.code_names.get(lang.id)
        self.predictor.set_code(lex, names)
        self.composer.set_code(lang, names)
        self._on_code_names_changed(lang.id)

    def _on_code_names_changed(self, lang_id: str) -> None:
        lang = self.code_language
        if lang is None or lang.id != lang_id:
            return
        names = self.code_names.get(lang_id)
        self.predictor.code_quarantine = names.pending()

        def use(lexicon) -> None:
            current = self.code_language
            if current is not None and current.id == lang_id:   # still in this language
                self.predictor.set_code_personal(lexicon, names.pending())

        self._update_learner(names, self.predictor.code_personal, use)

    def _on_secret(self, secret: bool) -> None:
        """The focus entered or left a password field."""
        self._field_password = secret
        self._update_secret()
        self.refresh()   # also when the secret state stayed (an excluded program): the microphone key changes

    def _on_own_password(self, open_: bool) -> None:
        """The settings opened or closed their password window, whatever UI Automation says of it."""
        self._own_password = open_
        self._update_secret()
        self.refresh()

    @property
    def _password_field(self) -> bool:
        return self._field_password or self._own_password

    def _update_secret(self) -> None:
        """In a password field, an excluded program or the private mode nothing is suggested, corrected or learned."""
        secret = self._password_field or self._excluded_app or bool(self.settings.get("privacy.private"))
        if secret == self.composer.secret:
            return
        self.composer.reset()
        self.composer.secret = secret
        self._apply_options()
        self.refresh()

    def _check_foreground(self) -> None:
        excluded = {str(name).lower() for name in self.settings.get("privacy.excluded_apps")}
        program = winapi.process_name(self._foreground)
        self._excluded_app = bool(excluded) and program in excluded
        self._spreadsheet = program in SPREADSHEETS
        self._terminal_app = winapi.is_terminal(self._foreground)
        self._elevated = winapi.above_our_level(self._foreground)
        self._elevated_notice = False   # said again only after typing into the next such window
        self._update_secret()
        self._update_terminal()

    def _update_terminal(self) -> None:
        """A password typed at a terminal prompt (ssh, git, sudo) is not marked as one: in a terminal
        nothing is corrected, capitalized, learned or previewed, so what is clicked is what is sent."""
        terminal = self._terminal_app or self.watcher.terminal
        if terminal == self._terminal:
            return
        self._terminal = terminal
        self._apply_options()
        self.refresh()

    def report_unreadable(self, log: Callable[[str], None]) -> None:
        """Say once at the start which data files could not be read (damaged, or from another Windows
        account): in the log by name only, and in a tray message, so nothing is lost in silence."""
        lines = []
        if self.settings.load_error:
            log("note settings.yaml unreadable")
            lines.append(f"Ustawienia: działają domyślne, kopia pliku w {self.settings.broken_copy.name}.")
        if self.personal.load_error:
            log("note personal.dat unreadable")
            lines.append("Słownik osobisty: plik zostaje nietknięty, w tej sesji nic nie zostanie zapisane.")
        if lines:
            self.tray.showMessage(f"{APP_NAME}: nie udało się odczytać danych", "\n".join(lines),
                                  QSystemTrayIcon.MessageIcon.Warning, 15000)

    def _save_in_pause(self) -> None:
        if time.monotonic() - self._last_key >= SAVE_PAUSE_S:
            self.save()

    def save(self) -> None:
        self.settings.save()
        self.personal.save()
        self.code_names.save()
        self.gestures.save()

    def show(self) -> None:
        self._leave_dive()
        self._taskbar.hide()
        self.window.show()
        self._poll.start(POLL_MS)

    # --- diver mode ---------------------------------------------------------------

    def _leave_dive(self) -> None:
        """Out of the diver mode's states: no icon, no fade, the window at full opacity. Showing or hiding
        the window is up to the caller."""
        self._dive_fade.stop()
        self._dived = False
        self.diver_icon.hide()
        self.window.setWindowOpacity(1.0)
        self._diver.reset()   # the cursor must come to the keyboard again before it dives

    def _diver_look(self) -> None:
        get = self.settings.get
        self.diver_icon.capture_hidden = self.window.capture_hidden
        self.diver_icon.set_look(self.window.theme, int(get("diver.icon_size")), float(get("diver.icon_opacity")),
                                 int(get("diver.return_ms")), bool(get("privacy.private")))
        if self.diver_icon.isVisible():
            winapi.set_capture_hidden(int(self.diver_icon.winId()), self.diver_icon.capture_hidden)

    def _diver_icon_centre(self) -> QPoint:
        """By the keyboard as chosen, or where the user dragged it on the screen (it stays there when the
        keyboard moves), if that is still on a screen."""
        get = self.settings.get
        x, y = get("diver.icon_x"), get("diver.icon_y")
        if get("diver.icon_place") == "custom" and all(isinstance(v, int) and not isinstance(v, bool)
                                                       for v in (x, y)):
            point = QPoint(x, y)
            if any(screen.availableGeometry().contains(point) for screen in QApplication.screens()):
                return point
        place = get("diver.icon_place")
        return self.window.icon_anchor(int(get("diver.icon_size")), place if place != "custom" else "right")

    def _diver_icon_moved(self, x: int, y: int) -> None:
        self.settings.set("diver.icon_x", x)
        self.settings.set("diver.icon_y", y)
        self.settings.set("diver.icon_place", "custom")   # the settings' list follows

    def _preview_diver_icon(self) -> None:
        """The icon for a moment by the keyboard while its settings are looked at or changed."""
        if self._dived or not self.settings.get("diver.enabled") or not self.window.isVisible():
            return
        self._diver_look()
        self.diver_icon.show_at(self._diver_icon_centre())
        self._icon_preview_timer.start()

    def _end_icon_preview(self) -> None:
        if self._dived:
            return
        if self.diver_icon.contains_cursor():   # being looked at or dragged: a while longer
            self._icon_preview_timer.start()
        else:
            self.diver_icon.hide()

    def _watch_dive(self) -> None:
        """On each poll while the keyboard is out: dive once the cursor has stayed away long enough (longer
        when it has not been on the keyboard yet), unless something is going on at the keyboard."""
        get = self.settings.get
        if not get("diver.enabled") or not self.window.isVisible():
            self._diver.reset()
            return
        near = (self.window.near_cursor(NEAR_DIPS) or self.menu.contains_cursor()
                or self.bubble.contains_cursor()   # nor while the settings are being changed
                or (self.dialog is not None and self.dialog.isVisible()
                    and self.dialog.frameGeometry().contains(QCursor.pos())))
        blocked = (self.menu.isVisible() or self.window.in_use() or self.window.busy.isVisible()
                   or self._picking_language)
        if self._diver.step(time.monotonic(), near, blocked, int(get("diver.delay_ms")) / 1000,
                            int(get("diver.unseen_ms")) / 1000):
            self._dive()

    def _dive(self) -> None:
        """The keyboard fades out and its icon comes up. What was typed stays known: nothing moved the caret."""
        self._close_menu()
        self.logic.release_all()   # Ctrl and Win are held down physically: not while the keyboard is away
        self._dived = True
        self._diver.reset()
        self._diver_look()
        self.diver_icon.show_at(self._diver_icon_centre())
        self._dive_fade.stop()
        self._dive_fade.setDuration(DIVE_MS)
        self._dive_fade.setStartValue(self.window.windowOpacity())
        self._dive_fade.setEndValue(0.0)
        self._dive_fade.start()
        self.refresh()

    def _dive_faded(self) -> None:
        if self._dived and self._dive_fade.endValue() == 0.0:
            self.window.hide()

    def _surface(self) -> None:
        """The keyboard comes back where it was and fades in; its icon goes."""
        if not self._dived:
            return
        start = self.window.windowOpacity() if self.window.isVisible() else 0.0
        self.show()
        self.window.setWindowOpacity(start)
        self._dive_fade.setDuration(SURFACE_MS)
        self._dive_fade.setStartValue(start)
        self._dive_fade.setEndValue(1.0)
        self._dive_fade.start()
        for grid in (self.window.keys, self.window.suggestions, self.window.shortcuts, self.window.tools):
            grid.rest_again()   # auto-click: the rest on the icon must not click the key the cursor lands on
        self.refresh()

    # --- key handling -------------------------------------------------------------

    def _catch_up_with_focus(self, typing: bool = True) -> None:
        """Before typing: a window that took the focus since the last poll is noticed now, not up to
        POLL_MS later, so nothing meant for the old window lands in it. Typing into a window of a program
        run as administrator gets nowhere: the suggestion bar then says so, until another window comes."""
        if winapi.foreground_window() != self._foreground:
            self.on_poll()
        if typing and self._elevated:
            # nothing reaches the window: no text to preview, correct or learn from
            self.composer.reset()
            if not self._elevated_notice:
                self._elevated_notice = True
                self.refresh()

    def on_key(self, key, right: bool) -> None:
        if key.kind == "ster":   # a right click on Ster: what it does here (a left one steers)
            self._ster_hint()
            return
        # a digit typed on the &123 layer: a space after it brings the letters back
        after_digit, self._digit_last = self._digit_last, False
        if not (key.kind == "tool" and key.value == layouts.MENU_KEY):
            self._close_menu()   # a choice in the menu, or any key of the keyboard: the menu has done its job
        if key.kind.startswith("edit_"):
            if not right:
                self._on_edit_key(key)
            return
        if self._edit is not None:
            self._edit = None   # typing or any other key: back to the suggestions
        self._catch_up_with_focus(typing=key.kind not in ("tool", "layer", "mod", "lock", "mod_lock", "codelang", "paste_off"))
        self._last_key = time.monotonic()
        if not right and self._moves_focus(key):
            self._focus_moved = True   # the next look may find another field: the digits may go
        if not right and self._is_paste(key):
            self.composer.reset()   # nothing of the old text counts until the pasted text is known
            # only the end is read; it guides the suggestions and is never shown or learned (Composer.pasted)
            threading.Thread(target=lambda: self.paste_seen.emit(
                winapi.read_clipboard(MAX_CONTEXT, unlisted=True, tail=True)[0]), daemon=True).start()
        if key.kind == "selection":
            if not right:
                self._run_selection_action(key.value)
            self.refresh()
            return
        if self._selection[0]:
            self._clear_selection()   # typing or any other key: the selection is no longer the point
        if key.kind == "paste":
            if not right:
                # the whole text is read off the UI thread, then pasted without its formatting
                threading.Thread(target=lambda: self.plain_paste.emit(_with_privacy(
                    *winapi.read_clipboard(MAX_PASTE, unlisted=True))), daemon=True).start()
            self.refresh()
            return
        if key.kind == "paste_off":
            if not right:
                self._paste_timed_out()   # put away unused; the next copy offers it again
            return
        if self._picking_language and not (key.kind == "codelang" or (key.kind == "tool" and key.value == "language")):
            self._picking_language = False   # any other key closes the choice of language
            self._fn_shown = None            # the bar must be built again
        if key.kind == "char" and self.logic.fn_active:
            if right:
                return
            self._run_macro(key.value)
        elif key.kind == "macro":
            if not right:
                self._run_macro(key.value)
        elif key.kind == "git":
            if not right:
                self._git_panel = False   # one command, then the shortcuts are back
                self.logic.run_macro(macros.parse(key.value))
        elif key.kind == "emoji":
            if not right:
                self.composer.pick_emoji(key.value)
                if self.settings.get("prediction.learn") and not self.composer.secret:
                    self.personal.note_smiley(key.value)   # it joins the recent ones in the emoji bar
        elif key.kind == "gitpanel":
            if not right:
                self._git_panel = not self._git_panel
        elif key.kind == "style":
            if not right:   # a right click opens the choice of style (KeyGrid), handled in on_choice
                if self.composer.joining:
                    self.composer.end_join()
                else:
                    self.composer.start_join(self.code_style)
        elif key.kind == "codelang":
            if not right:
                self._picking_language = False
                self._fn_shown = None
                self.settings.set("typing.code_language", key.value)
        elif key.kind == "t9":
            if self.logic.fn_active:
                pass   # a field (abc) cannot hold a macro: with Fn the macros run from the side panel
            elif right or self.logic.alt_chars:
                self.logic.char(key.alt, alt=key.alt)  # right click, hold or Alt: the digit itself
            elif self.settings.get("typing.t9_multitap"):
                self.logic.multitap(key.value, T9_KEYS[key.value])   # letter by letter, no dictionary guess
            else:
                self.logic.t9(key.value, self.window.keys.click_at)
        elif key.kind == "marks":   # T9's key 1
            if self.logic.fn_active:
                pass   # as a field: no macro on it
            elif right or self.logic.alt_chars:
                self.logic.char(key.alt, alt=key.alt)   # the digit 1
            else:
                self.logic.multitap(key.value, layouts.T9_MARKS)   # . then , ? ! on quick clicks
        elif key.kind == "add_word":
            if not right:
                self.composer.add_word()
        elif key.kind == "undo_correction":
            if not right:
                self.composer.undo_correction()
        elif key.kind == "suggestion" and right:
            # a right click removes the word from the suggestions: the user's own word is forgotten,
            # a dictionary word is blocked (it can be restored in the settings), also a rare one
            # the personal dictionary had lifted: forgotten, it would still be offered
            forgotten = self.personal.forget(key.value) or self.personal.forget(key.value.lower())
            if not forgotten or self.predictor.in_languages(key.value):
                self.personal.block(key.value)
            self.composer.drop_suggestion(key.value)
        elif key.kind == "smiley" or (key.kind == "char" and self.layer in layouts.SMILEY_LAYERS):
            if right:   # pin or unpin
                self.personal.toggle_favourite(key.value)
            else:
                self.logic.char(key.value)
                if self.settings.get("prediction.learn") and not self.composer.secret:
                    self.personal.note_smiley(key.value)
        elif (key.kind == "char" and shift_symbol(key) and not right and self.logic.mods["shift"]
              and not self.logic.shortcut_held):
            self.logic.char(key.alt)   # Shift + 1: !, Shift + (: [, as on a physical keyboard
        elif key.kind == "char":
            if right and not key.options:
                return
            # right click (or a hold on a key with one alternative): the letter variant if there is one,
            # else the digit; Alt + key: the letter variant only, never a digit or a symbol
            self.logic.char((key.alt or key.extra) if right else key.value,
                            alt="" if right or not key.alt.isalpha() else key.alt,
                            at=None if right else self.window.keys.click_at)
            self._digit_last = (not right and key.value.isdigit() and self.layer in SYMBOL_LAYERS
                                and not self.logic.fn_active)
        elif key.id == "space" and key.alt and (right or self.logic.alt_chars) and not self.logic.fn_active:
            self.logic.char(key.alt, alt=key.alt)   # T9: 0 on the space bar, as on a phone
        elif right:
            return
        elif key.kind == "key":
            self.logic.key(key.value)
            # not in a number field (its layer came by itself): there a space separates groups of digits
            if (key.value == "space" and after_digit and self.layer in SYMBOL_LAYERS and not self._auto_digits
                    and self.settings.get("typing.letters_after_digits")):
                self.layer = "letters"
                self._rebuild_static_rows(layer_switch=True)
        elif key.kind == "mod":
            self.logic.toggle_mod(key.value)
        elif key.kind == "caps":
            self.logic.toggle_caps()
        elif key.kind == "lock":   # auto-click rested on a modifier a second time: as a double click
            self.logic.toggle_mod(key.value, lock=True)
        elif key.kind == "mod_lock":   # held down: locked at once
            self.logic.lock_mod(key.value)
        elif key.kind == "suggestion":
            self.logic.pick(key.value)
        elif key.kind == "shortcut" and key.id == "voice":
            if not self._voice_barred():
                self._toggle_voice()
        elif key.kind == "shortcut":
            self.logic.combo(key.value.split("+"))
        elif key.kind == "layer":
            self._auto_digits = False   # the user picks the layer now; leaving the number field keeps it
            self.layer = self._smileys if key.value == "smileys" else key.value
            # a field named "Miejscowość / kod pocztowy" is taken for a number field: letters picked
            # by hand stay until the focus goes to another field
            self._letters_by_hand = self.layer == "letters"
            if self.layer in layouts.SMILEY_LAYERS:
                self._smileys = self.layer
            self._rebuild_static_rows(layer_switch=True)
        elif key.kind == "page":
            self._page = (self._page + 1) % layouts.t9_pages(self.layer)   # T9: the next page, then the first
            self._rebuild_static_rows(layer_switch=True)
        elif key.kind == "tool":
            self._on_tool(key.value)
        # Tab, Enter, shortcuts and macros can move the focus; a new word may start in a new field
        if key.kind != "char" or len(self.composer.word) <= 1:
            self.watcher.check()
        if self._terminal and key.kind == "key" and key.value == "enter":
            self.composer.reset()   # the line is sent: a password typed at a prompt is not kept as context
        self.refresh()

    def _voice_barred(self) -> bool:
        """No dictation into a password field or in the private mode: Windows may send the recording to its
        online speech recognition. The microphone key is dimmed then."""
        return self._password_field or bool(self.settings.get("privacy.private"))

    def _toggle_voice(self) -> None:
        """The microphone key is Win+H, as on a physical keyboard: it opens Windows voice typing, and with
        its panel up starts or stops the listening. The panel is closed with its own X or Esc. The key is lit
        while the panel is up: whether Windows is listening cannot be told (no UI Automation, no consent
        entry), and it stops by itself after a silence. Closing it from here sent Esc, which reached the
        program too and did not always close the panel."""
        self.logic.combo(["win", "h"])
        self.composer.reset()   # dictated text is not known to the composer
        if not self._voice_open:
            self._voice_open, self._voice_wait = True, time.monotonic() + VOICE_WAIT_S
            self._voice_timer.start(VOICE_CHECK_MS)

    def _check_voice(self) -> None:
        """While the panel is up (or still coming up): it may be closed with its own X or by Windows."""
        if winapi.voice_typing_open():
            self._voice_wait = 0.0
            if not self._voice_open:
                self._voice_open = True
                self.refresh()
        elif time.monotonic() >= self._voice_wait:
            self._voice_timer.stop()
            if self._voice_open:
                self._voice_open = False
                self.refresh()

    def _is_paste(self, key) -> bool:
        """Ctrl+V from the shortcut panel, or V with Ctrl on (Shift+Insert too)."""
        if key.kind == "shortcut":
            return key.value.lower().replace(" ", "") in ("ctrl+v", "ctrl+shift+v", "shift+insert", "shift+ins")
        mods = self.logic.mods
        return (key.kind == "char" and key.value.lower() == "v" and bool(mods["ctrl"]) and not mods["alt"]
                and not mods["win"] and not self.logic.fn_active)

    def _after_paste(self, text) -> None:
        """The clipboard text of a Ctrl+V: what it ends with is the text before the caret now, unless
        something was typed in the meantime."""
        if text and not self.composer.text:
            self.composer.pasted(text)
            self.refresh()

    def _moves_focus(self, key) -> bool:
        """A key that may take the focus to another field: Tab, Enter, arrows, shortcuts, macros, any
        key with Ctrl, Alt or Win held. Characters, Space, Backspace, suggestions and the keyboard's own
        keys never do."""
        if key.kind in ("char", "t9", "marks", "key") and (self.logic.fn_active or self.logic.shortcut_held):
            return True
        if key.kind == "key":
            return key.value not in ("space", "back", "back_word")
        return key.kind in ("shortcut", "macro", "git", "selection")

    def on_choice(self, key, char: str) -> None:
        """One of several alternatives of a held key was picked from its popup (e -> ę or 3)."""
        self._catch_up_with_focus()
        if key.kind == "style":   # a naming style was chosen: remembered for this language
            lang = self.code_language
            chosen = {label: style for style, label in STYLE_LABELS.items()}.get(char)
            if lang is not None and chosen:
                self.settings.set("typing.code_styles", {**self.settings.get("typing.code_styles"), lang.id: chosen})
                self.composer.start_join(chosen)   # the hold means: join now, in this style
            self.refresh()
            return
        if char in layouts.PAIRS:   # a bracket pair from the symbol row: the caret goes between them
            self.logic.run_macro(macros.parse(char.replace("{", "{{").replace("}", "}}") + "{left}"))
            self.refresh()
            return
        self.logic.char(char)
        self.refresh()

    def on_swipe(self, points: list) -> None:
        self._close_menu()
        self._catch_up_with_focus()
        previewed = self._end_preview()
        if not self._reads_swipes():
            if previewed:
                self.refresh()
            return
        points = self._swipe_points(points)
        self._last_key = time.monotonic()
        if self._selection[0]:
            self._clear_selection()   # a swiped word replaces the selection: the bar shows its readings
        context = self.composer.swipe_context()
        read, margin = self.decoder.read(points, SWIPE_READINGS, context, times=self.window.keys.swipe_times)
        words = self._retry.reorder(points, context, read)
        case = self.logic.swipe_cased(["ab"])[0]   # as Shift and Caps Lock have it before the swipe takes them
        self.logic.swipe(words[:1 + readings_shown(read, words, margin)])
        if words and self.composer.swiped_word() and self.settings.get("prediction.spell_swipes"):
            # letters no dictionary word fits: read once the word is typed (2 ms), offered last, never typed
            QTimer.singleShot(0, lambda word=self.composer.swiped_word(): self._offer_spelled(word, case))
        if words and self.composer.swiped_word():
            self._retry.begin(points, context, words[0])
            self._swiped_path = None if self.t9_mode else points
            self.gestures.begin("t9" if self.t9_mode else "qwerty", self.predictor.mode, points, words, context,
                                self.window.keys.swipe_times)
        self.refresh()

    def _offer_spelled(self, word: str, case: str) -> None:
        """After a swipe typed `word`: its letters read without a dictionary join the bar while the word is
        still the swipe's (nothing typed meanwhile). case: "ab" swiped as "ab", "Ab" or "AB" (Shift, Caps)."""
        spelled = self.decoder.spell_last()
        if not spelled or self.composer.swiped_word() != word or self.composer.secret:
            return
        if case == "AB":
            spelled = spelled.upper()
        elif case == "Ab":
            spelled = spelled[:1].upper() + spelled[1:]
        self.composer.offer_spelled(spelled)
        self.refresh()

    def _reads_swipes(self) -> bool:
        """Not while a shortcut is held or in a password field, nor in the first seconds after the start,
        while the indexes are being built."""
        return self.logic.can_swipe and self.decoder.ready() and not self.composer.secret

    def _swipe_points(self, points: list) -> list:
        """The decoder knows the letters as rows 0-2; the code mode's symbol row or the number row sits above them."""
        if self.symbol_row or (self.number_row and self.layer == "letters"):
            return [(x, y - 1) for x, y in points]
        return points

    def _swipe_settled(self, final: str | None) -> None:
        self.gestures.settle(final)
        self._retry.settle(final)
        path, self._swiped_path = self._swiped_path, None
        if path and final and self.composer.options.learn and not self.composer.secret:
            self.personal.note_swipe(path, path_key(fold(final)), self.swipe.centers)

    # --- the bar during a swipe ---------------------------------------------------

    def on_swipe_moved(self, points: list) -> None:
        """A swipe goes on: the bar shows what it reads as so far and the longer words it may become."""
        if not points:   # dropped without a release (the keys changed under it)
            if self._end_preview():
                self.refresh()
            return
        self._preview_held = self._preview_in_bar = False
        if not self._reads_swipes():
            return
        seen, self._preview_seen = self._preview_seen, points[-1]
        if seen is not None:
            moved = math.dist(seen, points[-1])
            if moved < PREVIEW_MOVE:
                self._preview_rest = points[-1], 0.0, self._preview
            elif self._preview_rest is not None:
                at, gone, shown = self._preview_rest
                self._preview_rest = at, gone + moved, shown
        if seen is not None and self._heads_for_bar(seen, points[-1]):
            self._preview_held = True   # the words there stay put until the cursor turns or stops
            return
        # read only where the cursor stands still: a bar that changed with every move distracted more than it helped
        if seen is None or math.dist(seen, points[-1]) >= PREVIEW_MOVE:
            return
        if self._preview_busy or len(points) == self._preview_points:
            return
        self._preview_busy, self._preview_points = True, len(points)
        path, context = self._swipe_points(points), self.composer.swipe_context()
        decoder, swipe_id, t9 = self.decoder, self._preview_id, self.t9_mode

        def read() -> None:
            words, longer = [], []
            try:
                words = decoder.decode(path, PREVIEW_READINGS, context)
                if not t9:   # its fields are too wide to tell a word by its beginning
                    longer = decoder.longer_words(path, PREVIEW_LONGER, context)
            except RuntimeError:
                pass   # the user's history changed while it was read; the next look is 0.1 s away
            finally:
                self.swipe_previewed.emit((swipe_id, path, words, longer, context))

        self._previewer.submit(read)

    @staticmethod
    def _heads_for_bar(seen: tuple, at: tuple) -> bool:
        """Whether the cursor, going on straight, leaves the keys through their top edge, under the bar."""
        dx, dy = at[0] - seen[0], at[1] - seen[1]
        if dy >= 0 or dx * dx + dy * dy < PREVIEW_MOVE ** 2:
            return False
        return 0 <= at[0] - dx * at[1] / dy <= layouts.ROW_UNITS

    def _on_swipe_previewed(self, result: tuple) -> None:
        swipe_id, path, words, longer, context = result
        self._preview_busy = False
        if swipe_id != self._preview_id or self._preview_held or not words or not self._reads_swipes():
            return
        words = self.logic.swipe_cased(self._retry.reorder(path, context, words))[:1]
        shown = words, [w for w in self.logic.swipe_cased(longer) if w not in words]
        if shown != self._preview:
            self._preview = shown
            if self._preview_rest is not None and not self._preview_rest[1]:
                self._preview_rest = self._preview_rest[0], 0.0, shown   # read while the cursor still stands there
            self.refresh()

    def _end_preview(self) -> bool:
        """The swipe is over; True if the bar was showing its words."""
        shown, self._preview = self._preview is not None, None
        self._preview_id += 1
        self._preview_held, self._preview_seen, self._preview_points = False, None, 0
        self._preview_rest, self._preview_in_bar = None, False
        return shown

    def _swipe_over_bar(self, pos: QPointF, released: bool) -> bool:
        """A swipe left the keys upwards: the word under the cursor in the bar lights up, a release types it."""
        bar = self.window.suggestions
        at = bar.mapFromGlobal(pos)
        if self._preview is None or at.y() >= bar.height() * PREVIEW_DEPTH:
            bar.point_at(None)
            return False
        self._preview_held = True
        if not self._preview_in_bar:
            self._preview_in_bar = True
            self._recall_preview(self.window.keys.in_units(pos))
        key = bar.point_at(at)
        if not released or key is None or key.kind != "suggestion":
            return False
        words = [key.value] + [w for w in self._preview[0] if w != key.value]
        self._close_menu()
        self._catch_up_with_focus()
        self._end_preview()
        if self._reads_swipes():
            self._last_key = time.monotonic()
            if self._selection[0]:
                self._clear_selection()
            self.logic.swipe(words)   # not recorded: the path ends in the bar, not on the word's last letter
        self.refresh()
        return True

    def _recall_preview(self, at: tuple) -> None:
        """The cursor came to the bar: if it came straight from where it last stood still, the words shown
        there are the ones it was sent for, whatever the way here was read as."""
        if self._preview_rest is None or self._preview_seen is None:
            return
        rest, gone, shown = self._preview_rest
        if shown is not None and shown != self._preview and (
                gone + math.dist(self._preview_seen, at) <= PREVIEW_DIRECT * math.dist(rest, at)):
            self._preview = shown
            self.refresh()

    def _open_menu(self) -> None:
        """The ⋯ menu under its button: the keyboard mode, the language, the toggles and the settings."""
        anchor = self.window.tools.key_rect(layouts.MENU_KEY)
        if anchor is None or not self.window.isVisible():
            return
        lang = self.code_language
        rows, heights = layouts.menu_rows(
            self.settings.get("typing.language"), lang.id if lang is not None else "", list(SHORT_NAMES.items()),
            t9_available=bool(self.settings.get("typing.t9_available")),
            code_available=bool(self.settings.get("typing.code_available")))
        top_left = self.window.tools.mapToGlobal(anchor.topLeft().toPoint())
        global_rect = QRect(top_left, anchor.size().toSize())
        # buttons a little lower than a letter key, so the menu fits over the keyboard
        row_h = max(32, min(42, round(self.window.keys.height() / BASE_KEY_ROWS * 0.62)))   # the design: 36
        self.menu.set_look(self.window.theme, float(self.settings.get("appearance.key_gap")),
                           float(self.settings.get("appearance.font_scale")))
        self.menu.capture_hidden = self.window.capture_hidden
        self.menu.show_under(rows, heights, self._menu_states(), global_rect, row_h)
        self.window.tools.set_states({**self.window.tools.states, layouts.MENU_KEY: "on"})

    def _close_menu(self) -> None:
        if self.menu.isVisible():
            self.menu.hide()
            self._apply_toggles()   # the ⋯ button is no longer lit

    def _menu_states(self) -> dict[str, str]:
        """What the menu lights: the mode, the language, and the toggles that are on."""
        lang = self.code_language
        states = {"code" if lang is not None else "t9" if self.t9_mode else "qwerty": "on",
                  f"lang:{lang.id}" if lang is not None else f"dict:{self.settings.get('typing.language')}": "on"}
        if self.settings.get("window.locked"):
            states["lock"] = "on"
        if self.settings.get("appearance.panel"):
            states["panel"] = "on"
        return states

    def _on_tool(self, name: str) -> None:
        if name == "menu":
            if self.menu.isVisible():
                self._close_menu()
            else:
                self._open_menu()
        elif name.startswith("dict:"):   # a dictionary language picked in the menu
            self.settings.set("typing.language", name.split(":", 1)[1])
        elif name in ("qwerty", "t9", "code"):   # the choice of mode: text on QWERTY or T9, or code
            self._picking_language = False
            self._t9_after_code = False        # an explicit choice, nothing to bring back
            self.settings.set("typing.profile", "code" if name == "code" else "text")
            if name != "code":
                self.settings.set("typing.mode", name)
        elif name == "language" and self.code_language is not None:
            # in code the language key offers the programming languages in the bar
            self._picking_language = not self._picking_language
            self._fn_shown = None
        elif name == "language":
            modes = list(LANGUAGE_MODES)
            current = self.settings.get("typing.language")
            index = modes.index(current) if current in modes else -1
            self.settings.set("typing.language", modes[(index + 1) % len(modes)])
        elif name == "multitap":
            self.composer.reset()
            self.settings.set("typing.t9_multitap", not self.settings.get("typing.t9_multitap"))
        elif name == layouts.DIVER_KEY:   # the strip's key, and the tray menu's item
            self.settings.set("diver.enabled", not self.settings.get("diver.enabled"))
        elif name == layouts.PRIVATE_KEY:   # the strip's key
            private = not self.settings.get("privacy.private")
            self.settings.set("privacy.private", private)
            if private and winapi.voice_typing_open():
                # dictation stops with the private mode: Esc closes the voice panel (the program with the
                # focus gets the Esc too; the user asked for that). Only for this key: in a password field
                # found by itself the bar asks to close the panel instead.
                winapi.send_combo(["esc"])
                self.composer.reset()
        elif name == "autoclick":
            self._autoclick_paused = not self._autoclick_paused
            self._apply_options()
            self._apply_toggles()
        elif name == "panel":
            self.settings.set("appearance.panel", not self.settings.get("appearance.panel"))
        elif name == "lock":
            self.settings.set("window.locked", not self.settings.get("window.locked"))
        elif name == "settings":
            self.open_settings()
        elif name == "hide":
            self.toggle_visible()
        elif name == "minimize" and self.settings.get("window.minimize") == "tray":
            self._hide_window()   # as X: only the tray icon, the hotkey or auto show bring it back
        elif name == "minimize":
            # the taskbar preview; none when the keyboard is to stay out of screenshots and recordings
            self._taskbar.set_preview(QImage() if self.window.capture_hidden else self.window.snapshot())
            self._hide_window()
            self._taskbar.showMinimized()

    def start_in_tray(self) -> None:
        """Started with Windows: only the tray icon, the keyboard comes out with a click on it or the
        hotkey. Auto show, when on, still brings it out in the next program's text field."""
        self._hide_window()
        if self.settings.get("window.auto_show"):
            self._poll.start(POLL_MS)   # as after hiding: auto show keeps watching

    def refresh(self) -> None:
        """Bring the suggestion bar and modifier highlights in line with the engine state."""
        fn = self.logic.fn_active
        if fn != self._fn_shown or not fn:  # the F-key row is static; rebuilding it would drop a pressed key
            if fn:
                self.window.suggestions.set_rows(layouts.function_row())
            elif self._picking_language:
                lang = self.code_language
                self.window.suggestions.set_rows(layouts.code_language_row(
                    lang.id if lang is not None else "", list(SHORT_NAMES.items())), flow=True)
            elif self._elevated_notice:
                self.window.suggestions.set_rows(layouts.elevated_row())
            elif self.composer.secret:
                self.window.suggestions.set_rows(layouts.secret_row(
                    password=self._password_field, private=bool(self.settings.get("privacy.private")),
                    voice=self._voice_open))
            elif self._preview is not None:
                words, longer = self._preview
                self.window.suggestions.set_rows(layouts.suggestion_row(
                    words + longer, words[0], SUGGESTIONS, replacing=tuple(longer)), flow=True)
            elif self._edit is not None and self._edit_rows() is not None:
                self.window.suggestions.set_rows(self._edit_rows(), flow=True)
            elif self._selection[0] and self.settings.get("selection.place") == "bar":
                self.window.suggestions.set_rows(layouts.selection_row(*self._selection), flow=True)
            elif self.layer in layouts.SMILEY_LAYERS:
                self.window.suggestions.set_rows(layouts.smiley_row(*self.personal.smiley_bar(SUGGESTIONS)), flow=True)
            else:
                items, auto = self.composer.suggestions(SUGGESTIONS, capitalize=self.logic.uppercase)
                self.window.suggestions.set_rows(layouts.suggestion_row(
                    items, auto, SUGGESTIONS, None if self._terminal else self.composer.addable_word(),
                    tuple(self.composer.swipe_alternatives()), self._emoji_for_word(), self._paste_preview(),
                    self.composer.correction_undo(), to_end=bool(self.composer.tail)),
                    flow=True)
            self._fn_shown = fn
        known = self._macros()
        git = self._git_panel and self.code_language is not None and not fn   # the Git key's commands
        # with Fn the side panel lists the macros run last
        recent = bool(known) and next(iter(known)) in self.settings.get("macro_recent").get(self._macro_set(), [])
        panel = "git" if git else (tuple(known.items()), recent) if fn else None
        if panel != self._panel_shown:
            if git:
                self.window.shortcuts.set_rows(layouts.git_rows(GIT_COMMANDS, self.panel_columns))
            elif fn:
                rows, heights = layouts.macro_rows(known, recent)
                self.window.shortcuts.set_rows(rows, heights=heights)
            else:
                self.window.shortcuts.set_rows(layouts.shortcut_rows(self.settings.get("shortcuts")))
            self._panel_shown = panel
        states = self.logic.mod_states()
        ids = {("shift" if m == "shift" else f"mod:{m}"): s for m, s in states.items()}
        if self.settings.get("typing.t9_multitap") or self.composer.secret:   # a password: letter by letter
            ids["multitap"] = "on"
        if self.composer.joining:
            ids["style"] = "on"
        if self.logic.caps:
            ids["caps"] = "locked"
        if self._git_panel:
            ids["git"] = "on"
        if self._voice_open and not self._voice_barred():
            ids["voice"] = "on"   # barred, it is dimmed even with the panel up: a lit key would not answer
        if self.layer in layouts.SMILEY_LAYERS:
            ids["emoji"] = "on"   # lit like an active modifier while the emoji (or emoticons) are shown
        held = {m for m in ("ctrl", "shift", "alt", "win") if self.logic.mods[m]}
        # with Fn the keys of macros show their names, as the keys of shortcuts do with Ctrl
        names = {ch: layouts.macro_title(name, text) for ch, (name, text) in known.items()} if fn else None
        # Alt shows the Polish letters (a T9 field: its digit); in the code mode and English it is a plain Alt
        alt_letters = self.logic.alt_chars and (self.t9_mode or (self.settings.get("typing.language") != "en"
                                                                 and self.code_language is None))
        self.window.keys.set_states(ids, self.logic.uppercase, alt_letters, names,
                                    None if fn else layouts.shortcut_labels(held),
                                    bool(self.logic.mods["shift"]))
        self.window.keys.set_dimmed(frozenset({"voice"}) if self._voice_barred() else frozenset())
        self._show_tap_mark()
        # what was typed, at the top: a check when the keyboard covers the field; never a password
        shown = (self.settings.get("appearance.text_preview") and not self.composer.secret and not self._terminal
                 and not self._elevated_notice)   # in a window run as administrator nothing was typed
        self.window.handle.set_preview(self.composer.typed_text if shown else "")   # never pasted text
        self.window.handle.set_editable(bool(shown) and self._can_edit() and len(self._editable_words()) >= EDIT_MIN_WORDS)

    # --- editing a word typed earlier (a click on the text preview) --------------------

    def _can_edit(self) -> bool:
        """Words may be edited here: not in a password field or excluded program, a terminal (arrows
        recall commands there) or a window run as administrator, and with no Fn or modifier on
        (a held Ctrl would make the arrows jump by words; Shift is only virtual). Without UI Automation the
        field cannot be checked, so nothing is edited."""
        mods = self.logic.mods
        return self.watcher.available and not (
            self.composer.secret or self._terminal or self._elevated_notice or self.logic.fn_active
            or self.logic.shortcut_held or any(mods[m] for m in ("ctrl", "alt", "win")))

    def _editable_words(self) -> list[tuple[int, str]]:
        """The words the text preview shows (the part of the sentence after the last , . ? and the like,
        as the strip cuts it: window.current_sentence), the ones a click on it offers to edit."""
        text = self.composer.text
        shown = current_sentence(self.composer.typed_text)[-PREVIEW_CHARS:]
        return self.composer.editable_words(since=len(text.rstrip()) - len(shown))

    def _open_edit(self) -> None:
        if self._can_edit() and len(self._editable_words()) >= EDIT_MIN_WORDS:
            self._close_menu()
            self._clear_selection()
            self._edit = {"step": "words"}
            self.refresh()

    def _edit_rows(self) -> list | None:
        """The bar while a word is edited; None (and the editing closed) when there is nothing left to edit,
        as after a click elsewhere that reset what the keyboard knows."""
        edit = self._edit
        if edit["step"] == "note":
            return layouts.edit_note_row(edit["note"])
        words = self._editable_words()
        if not words or not self._can_edit():
            self._edit = None
            return None
        if edit["step"] == "word" and (edit["at"], edit["word"]) in words:
            return layouts.edit_word_row(edit["word"], edit["choices"])
        return layouts.edit_words_row(words)

    def _on_edit_key(self, key) -> None:
        edit = self._edit or {"step": "words"}
        if key.kind == "edit_close":
            self._edit = None
        elif key.kind == "edit_back":
            self._edit = {"step": "words"}
        elif key.kind == "edit_word":
            at, word = int(key.value), key.label
            self._edit = {"step": "word", "at": at, "word": word, "choices": self.composer.corrections(at, word)}
        elif key.kind == "edit_end":
            self._edit = None
            self.composer.to_end()
            self._check_after_edit()
        elif (key.kind in ("edit_pick", "edit_delete", "edit_retype") and edit.get("step") == "word"
              and "pending" not in edit):
            # nothing is sent until the field is seen to hold what the keyboard typed (_on_caret_seen)
            expected = self.composer.caret_context()
            # the new word; "" deletes it, None takes it out to be typed again in its place
            new = key.value if key.kind == "edit_pick" else "" if key.kind == "edit_delete" else None
            self._edit = {**edit, "pending": (edit["at"], edit["word"], new, expected)}
            self.watcher.read_caret(len(expected) + 4, self.caret_seen.emit)
        self.refresh()

    def _on_caret_seen(self, seen) -> None:
        """The text before the caret, read for an edit about to be made or just made."""
        if self._edit_check is not None:   # after an edit: the field must show the edited text
            expected, self._edit_check = self._edit_check, None
            # typed on meanwhile: the field has moved past the check, and the typing carries on from there
            if self.composer.caret_context() == expected and not caret_matches(seen, expected):
                self.composer.reset()   # what the keyboard believes is not what is there: forget it
                self._edit = {"step": "note", "note": "Sprawdź tekst: po poprawce wygląda inaczej, niż powinien"}
                self.refresh()
            return
        edit = self._edit
        if not edit or "pending" not in edit:
            return
        at, word, new, expected = edit["pending"]
        if self.composer.caret_context() != expected or not self._can_edit():
            self._edit = None   # typed or moved on meanwhile: the edit is dropped
        elif not caret_matches(seen, expected):
            self._edit = {"step": "note", "note": (
                "Ten program nie pokazuje swojego tekstu – tu nie poprawię bezpiecznie" if seen is None else
                "Tekst w programie różni się od wpisanego – nic nie zmieniam")}
        else:
            done = self.composer.retype_word(at, word) if new is None else self.composer.edit_word(at, word, new)
            self._edit = None
            if done:
                self._check_after_edit()
        self.refresh()

    def _check_after_edit(self) -> None:
        """Read the field again a moment after an edit: it must show what the keyboard believes it does."""
        check = self.composer.caret_context()
        if check:
            self._edit_check = check
            QTimer.singleShot(EDIT_CHECK_MS, lambda: self.watcher.read_caret(len(check) + 4, self.caret_seen.emit))

    def _show_tap_mark(self) -> None:
        """Multi-tap: the letter on the T9 key that the next press of it would change."""
        mark = self.logic.tap_mark()
        self.window.keys.set_tap_mark((f"t9:{mark[0]}", mark[1]) if mark else None)
        if mark:
            self._tap_timer.start(max(1, int(mark[2] * 1000) + 10))

    def _paste_preview(self) -> str | None:
        """The clipboard text (or IMAGE) for the paste button, while it is offered."""
        if (self._clip is None or not self._clip_offered or self.composer.secret
                or not self.settings.get("selection.clipboard_preview")):
            return None
        return self._clip

    # --- selection in another program and the clipboard ---------------------------------

    def _on_selection(self, selection) -> None:
        """The answer to a look after a drag or a double click outside the keyboard."""
        place = self.settings.get("selection.place")
        if place == "off" or self.composer.secret:
            return
        if self._last_key > self._selection_asked:
            return   # typing began before the answer came: the new word replaces the selection
        learner = self.composer.learner

        def known(w: str) -> bool:
            return self.predictor.in_languages(w) or max(learner.uses.get(w, 0), learner.uses.get(w.lower(), 0)) >= MIN_USES

        actions, word = actions_for(selection, accepts=learner.accepts, known=known, blocked=self.predictor.blocked,
                                    blind=winapi.process_name(self._foreground) in BLIND_SELECTION_APPS,
                                    wrap=self.code_language is None, gesture=self._gesture,
                                    margin=NEAR_SELECTION_DIPS * winapi.system_dpi() / 96)
        # more than one word selected: its words no dictionary knows can be added at once
        missing = missing_words(selection.text, learner.accepts, known, self.predictor.blocked) if (
            actions and not word and selection and len(selection.text.split()) > 1) else []
        if missing:
            actions.append("learn_all")
        self._selection = (actions, word, missing)
        self._wrap_text = selection.text if any(a in WRAPS for a in actions) else ""
        if not actions:
            self._clear_selection()
        elif place == "bubble":
            self.bubble.set_look(self.window.theme, float(self.settings.get("appearance.key_gap")),
                                 float(self.settings.get("appearance.font_scale")))
            self.bubble.capture_hidden = self.window.capture_hidden
            self.bubble.show_at(layouts.selection_row(actions, word, missing), selection.rects if selection else [],
                                max(28, self.window.suggestions.height()))
            self._bubble_timer.start(BUBBLE_S * 1000)
        self.refresh()

    def _run_selection_action(self, action: str) -> None:
        if action == "recase":   # the selection stays, and its buttons with it: the next click goes on
            if self._wrap_text and not self.composer.secret:
                self._recase_selection()
            return
        _, word, missing = self._selection
        text = self._wrap_text
        self._clear_selection()
        learner = self.composer.learner
        if action in WRAPS and text and not self.composer.secret:
            # typed over the selection, which it replaces; the composer did not send this text
            self.composer.reset()
            self.output.text(wrapped(text, action))
        elif action == "copy":
            self.logic.combo(["ctrl", "c"])
        elif action == "cut":
            self.logic.combo(["ctrl", "x"])
        elif action == "delete":
            self.logic.combo(["del"])
        elif action == "learn" and word:
            learner.learn(word, confirmed=True)
        elif action == "learn_all" and missing:
            learner.learn_many(missing)
        elif action == "block" and word:
            learner.block(word)
        elif action == "unblock" and word:
            learner.unblock(word)
            learner.unblock(word.lower())

    def _recase_selection(self) -> None:
        """The selection retyped in its next case (selection.next_case) and selected again, so the next
        Shift goes on; its actions stay in the bar. One line only, like the wrap actions (can_wrap)."""
        old = self._wrap_text
        new = next_case(old)
        self.composer.reset()   # typed over the selection; the composer did not send this text
        self.output.text(new)
        self.output.select_back(len(graphemes(new)))
        self._wrap_text = new
        if self.bubble.isVisible():
            self._bubble_timer.start(BUBBLE_S * 1000)   # the bubble stays while it is in use

    def _clear_selection(self) -> None:
        self._selection = ([], "", [])
        self._wrap_text = ""
        self._bubble_timer.stop()
        self.bubble.hide()

    def _selection_timed_out(self) -> None:
        self._clear_selection()
        self.refresh()

    def _on_clipboard_changed(self) -> None:
        """Something was copied, here or elsewhere. Reading it may wait on the program that owns
        the data, so it is read on a thread; private content (a password manager) is not read at all."""
        if not self.settings.get("selection.clipboard_preview"):
            return
        # one reader at a time: changes that come while it reads make it read once more, so the last
        # answer is always the clipboard as it is now (parallel readers could answer out of order)
        with self._clip_read_lock:
            self._clip_read_again = True
            if self._clip_reading:
                return
            self._clip_reading = True

        def read():
            while True:
                with self._clip_read_lock:
                    if not self._clip_read_again:
                        self._clip_reading = False
                        return
                    self._clip_read_again = False
                text = winapi.read_clipboard()[0]
                self.clipboard_seen.emit(text if text is not None else layouts.IMAGE if winapi.clipboard_image() else None)
        threading.Thread(target=read, daemon=True, name="clipboard-reader").start()

    def _paste_plain(self, item) -> None:
        """The paste button: the clipboard becomes its text alone (no HTML, RTF or images), then Ctrl+V,
        so the text takes the formatting of the place it lands in. Ctrl+Shift+V would keep the clipboard
        as it was, but few programs know it (VS Code opens a Markdown preview with it).
        item: (text, unlisted). Text kept out of the clipboard history (a password, or anything copied in
        Chrome or VS Code) keeps that mark when we put it back, or it would land in Win+V history and
        the cloud clipboard."""
        text, unlisted = item
        if text and not self.composer.text and not self.composer.secret and self.watcher.available:
            # what is before the caret is not known (a click, Ster): read its end first, so that a link
            # pasted right after a word gets its space
            self._peek(lambda seen: self._paste_plain_after(item, seen))
            return
        self._paste_plain_after(item, None)

    def _paste_plain_after(self, item, seen: str | None) -> None:
        """_paste_plain once the text before the caret is known as well as it can be (seen: read from the field)."""
        text, unlisted = item
        if seen and not self.composer.text:
            self.composer.pasted(seen)
        if text:
            self.composer.before_insert(text)   # "zobacz" + a link: a space between them
            self._pasted = preview(text)
            mime = QMimeData()
            mime.setText(text)
            if unlisted:
                for name in winapi.CLIPBOARD_FLAGS[1:]:
                    mime.setData(f'application/x-qt-windows-mime;value="{name}"', QByteArray(bytes(4)))
            self.app.clipboard().setMimeData(mime)
        self.logic.combo(["ctrl", "v"])   # not text (an image, files): pasted as it is
        if text:
            self.composer.pasted(text[-MAX_CONTEXT:])   # a swiped word after it gets its space
        self.refresh()

    def _on_clipboard_seen(self, text) -> None:
        """text: the start of the new clipboard text, "" if withheld (see winapi.read_clipboard), IMAGE
        for an image and no text, None if there is neither or it is private. Copied in a password field
        or an excluded program: nothing offered."""
        clip = (None if self.composer.secret else text) if text is layouts.IMAGE else (
            None if text is None or self.composer.secret else preview(text) if text else "")
        if self._clip_offered and clip == self._clip:
            # the same content set again (a clipboard manager, a remote desktop, Excel): the time
            # does not start over, or the button would never go
            return
        self._clip = clip
        if clip is None:
            if self._clip_offered:
                self._paste_timed_out()   # nothing to paste any more (emptied, or private): the button goes now
            return
        if text is not layouts.IMAGE and clip and clip == self._pasted:
            return   # the plain copy the paste button made (Qt may report it twice)
        self._pasted = ""
        self._offer_paste()

    def _offer_paste(self) -> None:
        """Something was copied: the paste button shows for PASTE_OFFER_S, used or not, typed over or not."""
        if self._clip is None or not self.settings.get("selection.clipboard_preview"):
            return
        self._clip_offered = True
        self._paste_timer.start(PASTE_OFFER_S * 1000)
        self.refresh()

    def _paste_timed_out(self) -> None:
        self._paste_timer.stop()
        self._clip_offered = False
        self._clip = None   # its start is not kept in memory once the button is gone
        self.refresh()

    def _emoji_for_word(self) -> tuple[str, ...]:
        """Emoji for the word being typed in text, or the one just swiped (serce: ❤️); the user's own
        and the keyboard's first."""
        word = self.composer.word or self.composer.swiped_word()
        if (self._emoji is None or len(word) < 2 or self.composer.secret or self.code_language is not None
                or not self.settings.get("prediction.emoji")):
            return ()
        familiar = frozenset(self._familiar_emoji + self.personal.recent_smileys + self.personal.favourite_smileys)
        return tuple(self._emoji.search(word, EMOJI_SUGGESTIONS, familiar))

    def _macro_set(self) -> str:
        return "code_macros" if self.code_language is not None else "macros"

    def _macros(self) -> dict[str, tuple[str, str]]:
        """Character -> (name, macro text); entries without text do not count. The code mode has its own set.
        The ones run last come first (the Fn panel's order), the others in the user's order."""
        found = macros.entries(self.settings.get(self._macro_set()))
        recent = [ch for ch in self.settings.get("macro_recent").get(self._macro_set(), []) if ch in found]
        return {ch: found[ch] for ch in dict.fromkeys([*recent, *found])}

    def _note_macro(self, key: str) -> None:
        """The macro just run goes to the top of the Fn panel; not in a password field."""
        if self.composer.secret:
            return
        every = self.settings.get("macro_recent")
        recent = [key, *(ch for ch in every.get(self._macro_set(), []) if ch != key)][:MACRO_RECENT]
        self.settings.set("macro_recent", {**every, self._macro_set(): recent})

    def _run_macro(self, key: str) -> None:
        _, text = self._macros().get(key, ("", ""))
        if text:
            self._note_macro(key)
        self.logic.run_macro(macros.parse(text))

    @property
    def panel_columns(self) -> int:
        """The shortcut panel's width in buttons: that of the group shown (each group has its own)."""
        return group_columns(self.settings.get("shortcut_groups"), self.settings.get("shortcut_group"))

    def _rebuild_static_rows(self, layer_switch: bool = False) -> None:
        language = self.settings.get("typing.language")
        # the T9 grid has fewer columns; the window narrows with it so the keys keep their size.
        # Digits, symbols and smileys have T9 versions of the same width (pages of them): no jump in width.
        panel = bool(self.settings.get("appearance.panel"))
        narrow = self.t9_mode
        if self.layer != self._paged_layer:
            self._page, self._paged_layer = 0, self.layer   # another layer starts on its first page
        self.window.set_shape(layouts.T9_UNITS / layouts.ROW_UNITS if narrow else 1.0, panel, keep_left=layer_switch,
                              columns=self.panel_columns)
        lang = self.code_language
        symbols = lang.symbols if lang is not None and self.symbol_row else ""
        style = STYLE_LABELS[self.code_style] if lang is not None else ""
        # code: no Polish letters on the keys (Alt is then a plain Alt for the IDE), the language on the space bar
        rows = layouts.key_rows(self.layer, polish=language != "en" and lang is None, t9=self.t9_mode,
                                language=language, code_symbols=symbols, style=style,
                                space=lang.name if lang is not None else None,
                                word_backspace=bool(self.settings.get("typing.word_backspace")),
                                numbers=self.number_row, page=self._page,
                                digits=bool(self.settings.get("typing.hold_digits")),
                                ster=bool(self.settings.get("typing.ster")))
        heights = [layouts.NUMBER_ROW_HEIGHT] + [1.0] * (len(rows) - 1) if self.number_row else None
        # only the full layout has Caps Lock: there a double click on Shift turns it on, elsewhere it locks Shift
        self.logic.shift_caps = self.number_row
        if not self.number_row:
            self.logic.caps = False   # its key is gone: it could not be turned off
        # the symbol row and the number row add height, they do not shrink the keys
        self.window.set_key_rows(BASE_KEY_ROWS + (1 if symbols else 0)
                                 + (layouts.NUMBER_ROW_HEIGHT if self.number_row else 0))
        self.window.keys.set_rows(rows, heights=heights)
        self.window.tools.set_rows(layouts.tool_row(
            autoclick=bool(self.settings.get("accessibility.autoclick")),
            minimize_to_tray=self.settings.get("window.minimize") == "tray"))
        self.window.fit_tools()
        if self.menu.isVisible():
            self._open_menu()   # the mode, the language or a toggle changed: the menu shows it
        self._apply_toggles()

    # --- Ster -----------------------------------------------------------------------
    # The knob key: held (or rested on, with auto-click) and the mouse moved away from it, it moves the
    # caret in a text field or a spreadsheet's cells, and scrolls anything else: the window clicked last
    # gets wheel messages there, wherever the mouse is. The mode follows the focus; a click explains it.

    def _ster_mode(self) -> str:
        """Text where the caret can move: a field UI Automation calls editable, a spreadsheet's cells, or
        any window showing a Win32 caret (some fields tell UI Automation nothing: Qt's, older programs)."""
        if self._focus_editable or self.watcher.cells or self._spreadsheet:
            return TEXT
        return TEXT if winapi.has_caret(self._foreground or winapi.foreground_window()) else SCROLL

    def _on_ster_started(self, by_rest: bool) -> None:
        self._close_menu()
        mode = self._ster_mode()
        self.ster.start(mode)
        self.window.keys.ster_scroll = mode == SCROLL
        self.window.keys.ster_axis = ""
        self._ster_offset = (0.0, 0.0)
        self._ster_point = None
        if mode == TEXT:
            self.composer.reset()   # the caret moves: what was typed before it is no longer the context
        else:
            self._ster_point = winapi.scroll_point(self._outside_press, winapi.foreground_window())
        self._ster_clock = time.monotonic()
        self._ster_timer.start(STER_TICK_MS)
        self.window.keys.set_ster_label(self.ster.label(0.0, 0.0))

    def _on_ster_moved(self, dx: float, dy: float) -> None:
        self._ster_offset = (dx, dy)
        self.window.keys.ster_axis = self.ster.axis(dx, dy)
        self.window.keys.set_ster_label(self.ster.label(dx, dy))

    def _ster_tick(self) -> None:
        now = time.monotonic()
        dt, self._ster_clock = min(0.1, now - self._ster_clock), now
        shift = self.logic.mods["shift"] != OFF and self.ster.mode == TEXT
        for action in self.ster.step(*self._ster_offset, dt):
            if action.wheel:
                if self._ster_point is not None:
                    winapi.post_wheel(self._ster_point, action.wheel, action.horizontal)
            elif action.keys:
                keys = ["shift", *action.keys] if shift else list(action.keys)
                for _ in range(action.count):
                    self.output.combo(keys)

    def _on_ster_ended(self) -> None:
        self._ster_timer.stop()
        if not self.ster.moved:
            if not self.window.keys.ster_showed:   # a click; after a longer hold the indicator said enough
                self._ster_hint()
            return
        if self.ster.mode == TEXT:
            self.composer.reset()
            if self.logic.mods["shift"] == ONCE:   # one selection, as one letter takes a single Shift
                self.logic.mods["shift"] = OFF
            self.refresh()
            # the caret is somewhere else now: the end of the text before it tells whether a swiped word
            # there follows a word (and gets its space) and which word it follows
            self._peek(self._after_ster_peek)

    def _after_ster_peek(self, seen: str | None) -> None:
        if seen and not self.composer.text and not self.window.keys.steering:
            self.composer.pasted(seen)
            self.refresh()

    def _peek(self, then: Callable[[str | None], None]) -> None:
        """Read the last PEEK_CHARS before the caret of the focused field off the UI thread, then call
        `then` with them (None if the field does not tell, or in a password field) on the UI thread.
        A newer request replaces an older one that is still waiting."""
        if self.composer.secret or not self.watcher.available:
            then(None)
            return
        self._peek_asked += 1
        self._peek_then = then
        asked = self._peek_asked
        self.watcher.read_caret(PEEK_CHARS, lambda seen: self.peek_seen.emit((asked, seen)))

    def _on_peek_seen(self, answer) -> None:
        asked, seen = answer
        if asked != self._peek_asked or self._peek_then is None:
            return
        then, self._peek_then = self._peek_then, None
        then(None if self.composer.secret or seen is None else seen[-PEEK_CHARS:])

    def _ster_hint(self) -> None:
        how = ("Zatrzymaj kursor na Sterze, potem odsuń go: " if self.settings.get("accessibility.autoclick")
               else "Przytrzymaj Ster i odsuń mysz: ")
        end = (" Koniec: zatrzymaj kursor w środku albo odjedź daleko."
               if self.settings.get("accessibility.autoclick") else "")
        where = "Tu pole tekstowe" if self._ster_mode() == TEXT else "Tu nie ma pola tekstowego"
        if self.watcher.cells or self._spreadsheet:
            where = "Tu arkusz: kursor idzie po komórkach"
        self.window.keys.show_key_tip("ster", f"{where}. {how}{STER_HINTS[self._ster_mode()]}{end}")

    def _ster_stop(self) -> None:
        self.window.keys.stop_steering()

    # --- settings -------------------------------------------------------------------

    def _apply_options(self) -> None:
        get = self.settings.get
        if self.composer.secret:  # a password is typed exactly as clicked
            self.composer.options = TypingOptions(False, False, False, False, False)
        else:
            code = self.code_language is not None   # code: names stay as typed, no sentence capitals
            plain = code or self._terminal           # a terminal: a password prompt is not marked as one
            self.composer.options = TypingOptions(
                bool(get("prediction.autocorrect")) and not plain, bool(get("prediction.auto_space")),
                bool(get("prediction.auto_capitalize")) and not plain, bool(get("prediction.next_word")),
                bool(get("prediction.learn")) and not self._terminal,
                no_space_before=str(get("prediction.no_space_before")),
                double_space_period=bool(get("prediction.double_space_period")) and not plain)
        self.window.keys.hold_ms = int(get("typing.hold_ms"))
        self.logic.word_backspace = bool(get("typing.word_backspace"))
        # no swipe is decoded in a password field, an excluded program or the private mode: no trail either
        swipe = bool(get("typing.swipe")) and not self.composer.secret
        self.window.keys.swipe_enabled = swipe
        self.window.keys.show_trail = bool(get("typing.swipe_trail"))
        self.window.keys.preview_swipe = bool(get("typing.swipe_preview"))
        autoclick = bool(get("accessibility.autoclick"))
        for grid in (self.window.keys, self.window.suggestions, self.window.shortcuts, self.window.tools,
                     self.bubble.grid, self.menu.grid):
            grid.dwell_ms = int(get("accessibility.dwell_ms")) if autoclick else 0
            grid.dwell_paused = self._autoclick_paused
            grid.dwell_repeat = bool(get("accessibility.dwell_repeat"))
            grid.dwell_back_words = get("accessibility.dwell_backspace") == "word"
            grid.dwell_swipe = grid is self.window.keys and autoclick and bool(get("accessibility.dwell_swipe")) and swipe
        self.window.handle.dwell_ms = int(get("accessibility.dwell_ms")) if autoclick else 0
        self.window.handle.dwell_paused = self._autoclick_paused
        # multi-tap steps through a key's letters on presses within a second; rests take longer
        self.logic.multitap_s = max(MULTITAP_S, 2 * int(get("accessibility.dwell_ms")) / 1000) if autoclick else MULTITAP_S
        # the pause of learning pauses the recording too; in a password field no swipe is decoded at all
        self.gestures.enabled = (bool(get("privacy.record_gestures")) and bool(get("prediction.learn"))
                                 and not self._terminal)

    def on_setting_changed(self, key: str) -> None:
        if key == "window.auto_show":   # a hidden keyboard watches for text fields only with auto show
            if self.settings.get(key):
                self._poll.start(POLL_MS)
            elif not self.window.isVisible():
                self._poll.stop()
        elif key == "typing.t9_available":
            if not self.settings.get(key) and self.settings.get("typing.mode") == "t9":
                self.settings.set("typing.mode", "qwerty")   # switched off while in use: back to QWERTY
            self._rebuild_static_rows()
        elif key == "typing.code_available":
            if not self.settings.get(key) and self.settings.get("typing.profile") == "code":
                self.settings.set("typing.profile", "text")   # switched off while in use: back to text
            self._rebuild_static_rows()
        elif key == "window.minimize":   # the tooltip of the _ button
            self._rebuild_static_rows()
        elif key == "typing.code_styles":   # only the label of the style key changes
            self._rebuild_static_rows()
            self.refresh()
        elif key in ("typing.profile", "typing.code_language"):
            self._code_qwerty()
            self._ensure_languages()   # comments in code take English too
            self._apply_profile()
            self._apply_options()
            self._rebuild_static_rows()
            self._panel_shown = ()
            self.refresh()
        elif key in ("appearance.panel", "shortcuts", "shortcut_groups", "shortcut_group"):
            self._rebuild_static_rows()   # another group or its width: the window follows (nothing if unchanged)
            self._panel_shown = ()        # build the side panel again from the new list
            self.refresh()
        elif key == "appearance.text_preview":
            self.refresh()
        elif key.startswith("appearance."):
            self.window.apply_appearance()
            self._diver_look()   # the icon takes the theme's colours
        elif key.startswith("prediction."):
            self._apply_options()
            self._apply_toggles()
            self.refresh()
        elif key in ("typing.hold_ms", "typing.swipe", "typing.swipe_trail", "typing.swipe_preview"):
            self._apply_options()
        elif key in ("typing.number_row", "typing.hold_digits", "typing.ster"):
            self._ster_stop()
            self._rebuild_static_rows()
            self.refresh()
        elif key == "typing.ster_text_speed":
            self.ster.text_speed = float(self.settings.get(key))
        elif key == "typing.ster_scroll_speed":
            self.ster.scroll_speed = float(self.settings.get(key))
        elif key == "typing.word_backspace":
            self._apply_options()
            self._rebuild_static_rows()
        elif key == "typing.t9_multitap":
            self.refresh()
        elif key == "typing.smileys":
            self._smileys = self.settings.get("typing.smileys")   # the next press of the smiley key opens it
        elif key == "window.locked":
            self._apply_toggles()
        elif key == "diver.enabled":
            self._apply_toggles()
            if not self.settings.get(key):
                self._surface()   # switched off while under water: the keyboard comes back
            self._diver.reset()
        elif key in ("diver.icon_place", "diver.icon_x", "diver.icon_y"):
            if self.diver_icon.isVisible():
                self.diver_icon.place(self._diver_icon_centre())   # chosen in the settings
            if key == "diver.icon_place":
                self._preview_diver_icon()
        elif key.startswith("diver."):
            self._diver_look()
            if key in ("diver.icon_size", "diver.icon_opacity"):
                self._preview_diver_icon()
        elif key in ("macros", "code_macros"):
            self.refresh()
        elif key.startswith("selection."):
            self._clear_selection()
            if not self.settings.get("selection.clipboard_preview"):
                self._clip, self._clip_offered = None, False
                self._paste_timer.stop()
            self.refresh()
        elif key.startswith("accessibility."):
            if not self.settings.get("accessibility.autoclick"):
                self._autoclick_paused = False   # switched off: the next time it starts working at once
            self._apply_options()
            self._rebuild_static_rows()   # the pause key comes or goes
        elif key.startswith("privacy."):
            self._apply_options()
            self._apply_toggles()
            self._check_foreground()
        elif key == "typing.mode":
            self.composer.reset()
            self.layer = "letters"
            self._rebuild_static_rows()
            self.refresh()
            if self._lexicons and not self.decoder.ready():  # first use of this mode: index in the background
                self.window.set_busy(LOADING_TEXT)
                threading.Thread(target=self._prepare_indexes, args=(self._lexicons,), daemon=True).start()
        elif key == "typing.language":
            self.predictor.set_mode(self.settings.get(key))
            self._rebuild_static_rows()
            self.refresh()
            self._ensure_languages()   # English is read on first use

    def _apply_toggles(self) -> None:
        # the private mode key lights up while it is on, the lock key while the size is locked
        locked = bool(self.settings.get("window.locked"))
        self.window.resize_locked = locked
        states = {layouts.PRIVATE_KEY: "on"} if self.settings.get("privacy.private") else {}
        if locked:
            states["lock"] = "on"
        if self.settings.get("accessibility.autoclick") and not self._autoclick_paused:
            states["autoclick"] = "on"   # lit while it works, dark while paused
        if self.settings.get("diver.enabled"):
            states[layouts.DIVER_KEY] = "on"
        if self.menu.isVisible():   # the ⋯ button is lit while its menu is open, and the menu follows
            states[layouts.MENU_KEY] = "on"
            self.menu.set_states(self._menu_states())
        self.window.tools.set_states(states)
        self.window.capture_hidden = bool(self.settings.get("privacy.hide_from_capture"))
        self.window.apply_capture()
        self._diver_look()   # the private mode's sign and the capture setting reach the icon too

    def open_settings(self) -> None:
        if self.dialog is None:
            self.dialog = SettingsDialog(self.settings, self.window, self.personal, self.gestures, self.code_names)
            self.dialog.icon_preview.connect(self._preview_diver_icon)
            self.dialog.secret_typing.connect(self._on_own_password)
        self.dialog.sync_size()   # the dialog is kept: the keyboard may have been resized since
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    # --- window visibility and context tracking ---------------------------------------

    def toggle_visible(self) -> None:
        if self._dived:   # the hotkey or the tray icon on a keyboard under water: it comes back
            self._surface()
            return
        if self.window.isVisible():
            self._hide_window()
        else:
            self.show()
        self.refresh()

    def _hide_window(self) -> None:
        self._leave_dive()   # hidden for good: the icon goes too
        self.window.hide()
        self.menu.hide()
        if not self.settings.get("window.auto_show"):
            self._poll.stop()   # with auto show the poll keeps watching for a text field, at 100 ms
        self.logic.release_all()  # a hidden keyboard must not keep Ctrl pressed
        self.composer.reset()
        self._clear_selection()

    def _on_focus_seen(self, editable: bool, numeric: bool, changed: bool = True) -> None:
        """A look at the focused control. A field for numbers brings up the &123 layer (also after Tab,
        which moves between fields) and leaving it brings the letters back. After a click elsewhere or
        a change of program, auto show also brings the keyboard out for a text field (never hides it);
        its own keys never do that."""
        outside, self._focus_from_outside = self._focus_from_outside, False
        moved, self._focus_moved = self._focus_moved, False
        self._focus_editable = editable
        self._update_terminal()
        if (outside or moved) and changed:
            self._letters_by_hand = False   # another field: its own look decides
        self._digits_for_field(numeric, editable, may_leave=(outside or moved) and changed)
        auto_show = bool(self.settings.get("window.auto_show"))
        if self._dived:   # under water: with auto show a click into a text field brings it up, nothing else does
            if outside and editable and auto_show:
                self._surface()
            return
        if not outside or not auto_show:
            return
        if editable and not self.window.isVisible():
            # also after X or _ (show() takes the taskbar button away); a click on something else
            # leaves it where it is
            self.show()
            self.refresh()

    def _digits_for_field(self, numeric: bool, editable: bool = True, may_leave: bool = True) -> None:
        """Numbers-only field: the &123 layer, whose top row is the digits. The letters come back when
        the focus leaves it, unless the user changed the layer in between; and in any case in a new text
        field, even when the symbols were chosen by hand for the field before.
        may_leave: the focus is in another control now (after a click, another program, Tab). After
        a typed digit it is still in the same field, even if the field now looks different: a browser
        drops the label that made it a number field ("Numer telefonu" as a placeholder) once it holds text."""
        if (numeric and self.layer == "letters" and self.settings.get("typing.auto_digits") and not self.number_row
                and not self._letters_by_hand):
            self.layer, self._auto_digits = "sym1", True
        elif not numeric and may_leave and (
                (self._auto_digits and self.layer == "sym1") or (editable and self.layer in SYMBOL_LAYERS)):
            self.layer, self._auto_digits = "letters", False
        else:
            return
        self._rebuild_static_rows(layer_switch=True)
        self.refresh()

    def show_on_request(self) -> None:
        """Started again from the Start menu or a shortcut while running (in the tray, minimised, or
        already out): the keyboard is shown."""
        self.show()
        self.refresh()

    def reset_position(self) -> None:
        """From the tray: the keyboard back at the bottom of the main screen, shown (it may have been lost
        on a monitor that is gone or behind the screen's edge)."""
        self.window.reset_position()
        if not self.window.isVisible():
            self.show()
        self.refresh()

    def _restore_from_taskbar(self) -> None:
        self.show()
        self.refresh()

    def _close_from_taskbar(self) -> None:
        self._taskbar.hide()   # "Close window" on the taskbar button: the keyboard stays in the tray

    def _on_tray(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.toggle_visible()

    def on_poll(self) -> None:
        # hidden, its area is the app's; the bubble over a selection counts as the keyboard
        inside = ((self.window.isVisible() and self.window.contains_cursor()) or self.bubble.contains_cursor()
                  or self.menu.contains_cursor() or self.diver_icon.contains_cursor())
        clicked_outside = self._clicks.clicked() and not inside
        if clicked_outside:
            self._close_menu()
            self._outside_press = self._clicks.press_at   # Ster scrolls there
        selected = self._clicks.selected and not inside   # a drag or a double click elsewhere: text may be selected
        foreground = winapi.foreground_window()
        switched = foreground != self._foreground
        if switched:
            self._foreground = foreground
            self._check_foreground()   # the new program may be on the exclusion list
            # another window took the focus without a click here (a popup, Alt+Tab on the physical
            # keyboard): what we typed is not before its caret, and a correction or a picked suggestion
            # would send Backspaces into it
            self.composer.reset()
            self.refresh()
        if (clicked_outside or switched) and self._selection[0]:
            self._clear_selection()   # a click elsewhere drops the selection, or starts a new one
            self.refresh()
        want_selection = selected and self.settings.get("selection.place") != "off" and not self.composer.secret
        if want_selection:
            self._selection_asked = time.monotonic()
            self._gesture = self._clicks.gesture
        # a quick double click must not fall between two looks; the poll is quick only for a moment
        interval = POLL_BUSY_MS if self._clicks.busy and not inside else POLL_MS
        if self._poll.isActive() and self._poll.interval() != interval:
            self._poll.setInterval(interval)
        if clicked_outside or switched or want_selection:
            self._focus_from_outside = True
            self.watcher.check(selection=want_selection)  # the focus may now be in a password field, or have left one
        # A click anywhere else may move the caret, so what we typed is no longer the context.
        if clicked_outside and self.composer.text:
            self.composer.reset()
            self.refresh()
        if self._dive_fade.state() == QAbstractAnimation.State.Running:
            if self._dived and self.window.near_cursor(NEAR_DIPS):
                self._surface()   # back on the keyboard while it fades out: it comes back at once
            return
        if self._dived:
            return
        idle = float(self.settings.get("appearance.idle_opacity"))
        target = 1.0 if inside or idle >= 0.999 else idle
        if abs(self.window.windowOpacity() - target) > 0.01:
            self.window.setWindowOpacity(target)
        self._watch_dive()

    def quit(self) -> None:
        self.logic.release_all()
        self.window.store_geometry()
        self.save()
        self.tray.hide()
        self.diver_icon.hide()
        self._taskbar.hide()
        self.app.quit()


QUIT_EVENT = f"{APP_NAME}.Quit"   # set by `wodzik --quit`: the running instance closes as from the tray
QUIT_WAIT_S = 5


def _request_quit() -> int:
    """`wodzik --quit`: ask the running instance to close and wait until it has. 0: closed or none ran."""
    kernel32 = ctypes.windll.kernel32
    event = kernel32.OpenEventW(0x0002, False, QUIT_EVENT)   # EVENT_MODIFY_STATE
    if not event:
        return 0
    kernel32.SetEvent(event)
    kernel32.CloseHandle(event)
    deadline = time.monotonic() + QUIT_WAIT_S
    while time.monotonic() < deadline:
        mutex = kernel32.OpenMutexW(0x00100000, False, f"{APP_NAME}.SingleInstance")   # SYNCHRONIZE
        if not mutex:
            return 0
        kernel32.CloseHandle(mutex)
        time.sleep(0.1)
    return 1


def _wait_for_quit(event: int, controller: "Controller") -> None:
    ctypes.windll.kernel32.WaitForSingleObject(event, 0xFFFFFFFF)
    controller.quit_requested.emit()


SHOW_EVENT = f"{APP_NAME}.Show"   # set by a second start (Start menu, shortcut): the running keyboard comes out


def _request_show() -> None:
    kernel32 = ctypes.windll.kernel32
    event = kernel32.OpenEventW(0x0002, False, SHOW_EVENT)   # EVENT_MODIFY_STATE
    if event:
        kernel32.SetEvent(event)
        kernel32.CloseHandle(event)


def _wait_for_show(event: int, controller: "Controller") -> None:
    while ctypes.windll.kernel32.WaitForSingleObject(event, 0xFFFFFFFF) == 0:   # WAIT_OBJECT_0, auto reset
        controller.show_requested.emit()


def main() -> int:
    if "--quit" in sys.argv[1:]:
        return _request_quit()
    # One instance only: a second keyboard on top of the first is never wanted.
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, f"{APP_NAME}.SingleInstance")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        if autostart.MINIMIZED not in sys.argv[1:]:
            _request_show()   # started by hand: the user wants to see the keyboard that already runs
        return 0
    diag = Diagnostics(APP_DIR, __version__)
    diag.on_crash = winapi.release_stuck_modifiers
    if diag.unclean:   # killed or crashed last time: a Ctrl or Win it held may still count as pressed
        released = winapi.release_stuck_modifiers()
        if released:
            diag.write("note released " + " ".join(released) + " left pressed by the previous session")
    qInstallMessageHandler(lambda kind, _context, message: diag.write(f"qt {qt_message(message)}") if kind in (
        QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) else None)
    winapi.set_app_id(f"{APP_NAME}.Keyboard")   # before any window, so the taskbar shows our icon
    app = QApplication(sys.argv)
    # Qt's own dialogs (Yes/No in questions, the file dialog) in Polish, like the rest of the program
    translator = QTranslator(app)
    if translator.load(QLocale(QLocale.Language.Polish), "qtbase", "_",
                       QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(APP_NAME)
    settings = Settings()
    if settings.first_start:   # the dictionary of a new install follows Windows' display language
        settings.set("typing.language", language_for(ctypes.windll.kernel32.GetUserDefaultUILanguage()))
        settings.set("appearance.theme", theme_for(system_is_dark()))   # ... and its theme its light or dark mode
    controller = Controller(app, settings)
    if autostart.MINIMIZED in sys.argv[1:]:   # started with Windows
        controller.start_in_tray()
    else:
        controller.show()
    autostart.update_old_entry()
    controller.report_unreadable(diag.write)
    atexit.register(controller.logic.release_all)  # also on an unhandled error
    heartbeat = QTimer()
    heartbeat.timeout.connect(diag.heartbeat)
    heartbeat.start(HEARTBEAT_S * 1000)
    controller.quit_requested.connect(controller.quit)
    quit_event = ctypes.windll.kernel32.CreateEventW(None, False, False, QUIT_EVENT)
    if quit_event:
        threading.Thread(target=_wait_for_quit, args=(quit_event, controller), daemon=True).start()
    controller.show_requested.connect(controller.show_on_request)
    show_event = ctypes.windll.kernel32.CreateEventW(None, False, False, SHOW_EVENT)
    if show_event:
        threading.Thread(target=_wait_for_show, args=(show_event, controller), daemon=True).start()
    code = app.exec()
    diag.exit(code)
    del mutex
    return code
