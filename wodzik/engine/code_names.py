"""The names learned in code mode: one PersonalDictionary per programming language, in code-<id>.dat
next to the settings, each opened on its first use."""
from pathlib import Path
from typing import Callable

from .code import LANGUAGES, learnable_identifier
from .personal import PersonalDictionary

MAX_NAME_LEN = 40   # learnable_identifier's limit


class CodeNames:
    def __init__(self, folder: Path | None, on_change: Callable[[str], None] | None = None):
        """folder=None keeps everything in memory only. on_change(language id): its set of names changed."""
        self.folder = folder
        self.on_change = on_change
        self._names: dict[str, PersonalDictionary] = {}

    def _path(self, lang_id: str) -> Path | None:
        return self.folder / f"code-{lang_id}.dat" if self.folder is not None else None

    def get(self, lang_id: str) -> PersonalDictionary:
        names = self._names.get(lang_id)
        if names is None:
            names = self._names[lang_id] = PersonalDictionary(self._path(lang_id), accepts=learnable_identifier)
            if self.on_change is not None:
                names.on_change = lambda: self.on_change(lang_id)
        return names

    def save(self) -> None:
        for names in self._names.values():
            names.save()

    def clear(self) -> None:
        """Forget the names in every language, also those not opened in this session."""
        for names in self._names.values():
            names.clear()
            names.save()
        if self.folder is not None:
            for path in self.folder.glob("code-*.dat"):
                if path.stem.removeprefix("code-") not in self._names:
                    try:
                        path.unlink(missing_ok=True)
                    except OSError:
                        pass

    def export_data(self) -> dict[str, dict]:
        """language id -> its words, pairs and blocked names, for the languages that hold any."""
        out = {}
        for lang_id in LANGUAGES:
            path = self._path(lang_id)
            if lang_id not in self._names and (path is None or not path.exists()):
                continue
            data = self.get(lang_id).export_data()
            data = {key: data[key] for key in ("words", "pairs", "blocked")}
            if any(data.values()):
                out[lang_id] = data
        return out

    @staticmethod
    def clean_import(data) -> dict[str, dict]:
        """The usable part of the "code" section of a backup file (see PersonalDictionary.clean_import):
        only known languages, only names that could be learned."""
        out = {}
        for lang_id, names in (data.items() if isinstance(data, dict) else ()):
            if lang_id not in LANGUAGES or not isinstance(names, dict):
                continue
            clean = PersonalDictionary.clean_import(names, longest=MAX_NAME_LEN)
            clean["words"] = {w: n for w, n in clean["words"].items() if learnable_identifier(w)}
            if clean["words"] or clean["pairs"] or clean["blocked"]:
                out[lang_id] = {key: clean[key] for key in ("words", "pairs", "blocked")}
        return out

    def import_data(self, data: dict[str, dict]) -> None:
        """Merge cleaned data (clean_import) into each language's names; counts take the higher value."""
        for lang_id, names in data.items():
            mine = self.get(lang_id)
            mine.import_data({**names, "recent_smileys": [], "favourite_smileys": []})
            mine.save()
