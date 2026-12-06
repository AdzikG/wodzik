"""Programming languages for the code mode: dictionaries, naming styles, symbol rows, comments.

No Qt here. The language is chosen by hand.
"""
import re
from dataclasses import dataclass, field
from math import log10

import numpy as np

from . import code_words
from .lexicon import Lexicon
from .textutil import START

STYLES = ("snake", "camel", "pascal", "upper", "kebab")
STYLE_LABELS = {"snake": "a_b", "camel": "aB", "pascal": "Ab", "upper": "A_B", "kebab": "a-b"}
SEPARATORS = {"snake": "_", "upper": "_", "kebab": "-"}   # camel and pascal join without one
ALL = "*"   # in `spaced`: every word of the language is followed by a space, minus `unspaced`


@dataclass(frozen=True)
class CodeLanguage:
    id: str
    name: str
    words: str                         # white-space separated, most frequent first
    style: str                         # default naming style
    symbols: str                       # 14 characters of the symbol row, most used first-ish
    comments: tuple[str, ...]          # line comment markers
    quotes: str                        # string delimiters
    spaced: frozenset[str]             # words after which a picked suggestion gets its space
    unspaced: frozenset[str] = frozenset()
    pairs: dict[str, tuple[str, ...]] = field(default_factory=dict)   # word (or START) -> likely next words
    dash: bool = False                 # "-" is part of a word (kebab-case, PowerShell, git flags)


def _set(text: str) -> frozenset[str]:
    return frozenset(text.split())


LANGUAGES: dict[str, CodeLanguage] = {lang.id: lang for lang in (
    CodeLanguage(
        "python", "Python", code_words.PYTHON, "snake", "()[]{}:=.,'\"#_", ("#",), "'\"",
        _set("def class return import from if elif for while in not and or is with as yield raise except lambda "
             "assert del global nonlocal async await"),
        pairs={START: ("def", "import", "from", "class", "return", "if", "for", "self"),
               "import": ("os", "sys", "re", "json", "numpy", "pytest", "logging", "typing"),
               "from": ("typing", "pathlib", "dataclasses", "collections", "datetime"),
               "for": ("i", "item", "key", "line", "name"), "in": ("range", "enumerate", "zip", "self"),
               "is": ("None", "not"), "not": ("None", "in"), "return": ("None", "True", "False", "self", "result"),
               "def": ("__init__", "main"), "if": ("not", "self", "isinstance", "len"), "with": ("open",),
               "as": ("f", "np", "pd"), "except": ("Exception", "ValueError", "KeyError"), "raise": ("ValueError",)}),
    CodeLanguage(
        "javascript", "JavaScript / TypeScript", code_words.JAVASCRIPT, "camel", "(){}[];=.,'\"`!", ("//",), "'\"`",
        _set("const let var function return if else for of in new typeof instanceof import export from class extends "
             "async await throw case interface type implements"),
        pairs={START: ("const", "let", "function", "return", "if", "import", "export", "await"),
               "return": ("null", "true", "false", "this", "new"), "new": ("Error", "Promise", "Map", "Set", "Date"),
               "export": ("default", "const", "function", "class"), "await": ("fetch",), "for": ("const", "let")}),
    CodeLanguage(
        "java", "Java", code_words.JAVA, "camel", "(){}[];=.,\"<>!", ("//",), "\"'",
        _set("public private protected static final void return new class if else for while import package extends "
             "implements throws throw case abstract"),
        pairs={START: ("public", "private", "return", "if", "import", "for", "final"),
               "public": ("static", "void", "class", "String", "final"), "private": ("static", "final", "void", "String", "int"),
               "static": ("void", "final", "String"), "new": ("ArrayList", "HashMap", "StringBuilder"),
               "return": ("null", "true", "false", "new", "this")}),
    CodeLanguage(
        "csharp", "C#", code_words.CSHARP, "pascal", "(){}[];=.,\"<>!", ("//",), "\"'",
        _set("public private protected internal static readonly void var return new class if else foreach in for "
             "while using namespace async await throw case override virtual abstract sealed"),
        pairs={START: ("public", "private", "var", "return", "using", "if", "await"),
               "public": ("static", "async", "void", "string", "class", "override"),
               "private": ("readonly", "static", "async", "void", "string"), "using": ("System",),
               "new": ("List", "Dictionary", "StringBuilder", "HttpClient"), "return": ("null", "true", "false", "new", "await"),
               "await": ("Task",)}),
    CodeLanguage(
        "cpp", "C / C++", code_words.CPP, "snake", "(){}[];=*&<>#:", ("//",), "\"'",
        _set("int return const struct class if else for while unsigned static auto char bool double float long case "
             "include typedef template typename namespace using virtual define"),
        pairs={START: ("int", "return", "if", "for", "include", "std", "auto", "const"),
               "include": ("iostream", "vector", "string", "stdio", "stdlib"), "return": ("nullptr", "true", "false"),
               "const": ("auto", "int", "char", "std")}),
    CodeLanguage(
        "sql", "SQL", code_words.SQL, "snake", "()*,;='.<>%_-!", ("--",), "'",
        frozenset({ALL}), unspaced=_set("COUNT SUM AVG MIN MAX COALESCE CAST NOW id name created_at updated_at "
                                        "user_id users status"),
        pairs={START: ("SELECT", "INSERT", "UPDATE", "DELETE", "CREATE", "WITH"), "SELECT": ("DISTINCT", "COUNT", "TOP"),
               "INSERT": ("INTO",), "ORDER": ("BY",), "GROUP": ("BY",), "LEFT": ("JOIN", "OUTER"), "INNER": ("JOIN",),
               "IS": ("NULL", "NOT"), "NOT": ("NULL", "EXISTS", "IN"), "PRIMARY": ("KEY",),
               "CREATE": ("TABLE", "INDEX", "VIEW"), "DELETE": ("FROM",), "UNION": ("ALL",), "CASE": ("WHEN",)}),
    CodeLanguage(
        "html_css", "HTML / CSS", code_words.HTML_CSS, "kebab", "<>/=\"{}:;#.-()", ("<!--", "/*"), "\"'",
        frozenset(), dash=True,
        pairs={START: ("div", "display", "margin", "padding", "color", "background"),
               "display": ("flex", "grid", "none", "block", "inline-block"), "position": ("absolute", "relative", "fixed"),
               "align-items": ("center",), "justify-content": ("center", "space-between")}),
    CodeLanguage(
        "shell", "PowerShell / Bash", code_words.SHELL, "kebab", "$|-\"'{}()[];>=", ("#",), "\"'",
        frozenset({ALL}), unspaced=_set("true false null PSScriptRoot env"), dash=True,
        pairs={START: ("git", "cd", "Get-ChildItem", "ls", "echo", "if", "foreach"),
               "git": ("status", "add", "commit", "push", "pull", "checkout", "switch", "log", "diff"),
               "Get-ChildItem": ("-Path", "-Recurse", "-Filter"), "commit": ("-m", "--amend"),
               "push": ("origin", "-u", "--force-with-lease"), "pull": ("origin", "--rebase"), "checkout": ("-b", "main"),
               "switch": ("-c", "main"), "log": ("--oneline", "--graph"), "add": ("-A", "-p"),
               "reset": ("--hard", "--soft", "HEAD"), "stash": ("pop", "list", "apply"), "origin": ("main", "master")}),
)}
DEFAULT_LANGUAGE = "python"
SHORT_NAMES = {"python": "Python", "javascript": "JS/TS", "java": "Java", "csharp": "C#", "cpp": "C/C++",
               "sql": "SQL", "html_css": "HTML/CSS", "shell": "Shell"}   # on the tool strip and in the choice

# Git in every language: in the code mode, Fn shows these in the side panel (macros stay on Fn + key).
# (label, macro text). Only commands that just show something end in {enter} and run at once; one that
# changes the repository or sends it somewhere (add, amend, push, pull, stash, abort) is only typed, and
# the user's own Enter confirms it, as for one that needs more (a branch name, a commit message).
# Commands that throw work away are left out altogether.
GIT_COMMANDS = (
    ("status", "git status{enter}"), ("add -A", "git add -A"), ("diff", "git diff{enter}"),
    ("commit -m", 'git commit -m ""{left}'), ("amend", "git commit --amend --no-edit"),
    ("log", "git log --oneline -15{enter}"),
    ("push", "git push"), ("pull", "git pull"), ("fetch", "git fetch{enter}"),
    ("switch", "git switch "), ("switch -c", "git switch -c "), ("branch", "git branch{enter}"),
    ("stash", "git stash"), ("stash pop", "git stash pop"), ("merge", "git merge "),
    ("staged", "git diff --staged{enter}"), ("remote -v", "git remote -v{enter}"), ("restore", "git restore "),
    ("continue", "git rebase --continue"), ("abort", "git merge --abort"),
    ("push -u", "git push -u origin HEAD"),
)
GIT_SHOWS_ONLY = ("status", "diff", "log", "fetch", "branch", "staged", "remote -v")   # these run at once
_TOP_ZIPF, _LOW_ZIPF = 6.0, 3.0   # weight of the first and of the last word of a language's list
_COMMON_TOP, _COMMON_LOW = 4.0, 2.5   # ... of the common words: below most of the language's own


def word_chars(lang: CodeLanguage | None) -> str:
    """Characters besides letters that belong to a word: identifiers have digits and _, some lists -."""
    if lang is None:
        return ""
    return "_0123456789" + ("-" if lang.dash else "")


def _weighted(words: list[str], top: float, low: float) -> list[tuple[str, float]]:
    last = max(1, len(words) - 1)
    return [(w, top - (top - low) * i / last) for i, w in enumerate(words)]


def lexicon(lang: CodeLanguage) -> Lexicon:
    """The language's words weighted by their place in the list, then the common words names are made
    of (user, count...) below them, with the language's next-word pairs."""
    own = list(dict.fromkeys(lang.words.split()))
    common = [w for w in dict.fromkeys(code_words.COMMON.split()) if w not in set(own)]
    lex = Lexicon(_weighted(own, _TOP_ZIPF, _LOW_ZIPF) + _weighted(common, _COMMON_TOP, _COMMON_LOW))
    rows: list[list[tuple[int, float]]] = [[] for _ in range(len(lex) + 1)]   # the last row: sentence start
    for before, followers in lang.pairs.items():
        row = len(lex) if before == START else lex.index(before)
        known = [lex.index(w) for w in followers if lex.index(w) is not None]
        if row is None or not known:
            continue
        weights = [1.0 / (rank + 1) for rank in range(len(known))]   # the first named follows most often
        total = sum(weights)
        rows[row] = [(i, log10(w / total)) for i, w in zip(known, weights)]
    offsets = np.cumsum([0] + [len(r) for r in rows]).astype(np.int32)
    lex.set_bigrams(offsets, np.array([i for r in rows for i, _ in r], dtype=np.int32),
                    np.array([p for r in rows for _, p in r], dtype=np.float32))
    return lex


def spaced_after(lang: CodeLanguage, word: str) -> bool:
    """Whether a space normally follows `word` (return, import...) rather than ( or . (a name)."""
    if word in lang.unspaced:
        return False
    return ALL in lang.spaced or word in lang.spaced


def in_prose(line: str, lang: CodeLanguage) -> bool:
    """True inside a comment or an open string literal of the current line: natural language goes there."""
    quote = ""
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in lang.quotes:
            quote = ch
        elif any(line.startswith(marker, i) for marker in lang.comments):
            return True
        i += 1
    return bool(quote)


def join(parts: list[str], style: str) -> str:
    """One name from words: ["get", "user", "name"] -> get_user_name, getUserName, GetUserName..."""
    parts = [p for p in parts if p]
    if style == "upper":
        return "_".join(p.upper() for p in parts)
    if style == "kebab":
        return "-".join(p.lower() for p in parts)
    if style in ("camel", "pascal"):
        out = [p[:1].upper() + p[1:] for p in parts]
        if style == "camel" and out:
            out[0] = parts[0][:1].lower() + parts[0][1:]
        return "".join(out)
    return "_".join(p.lower() for p in parts)


_IDENTIFIER = re.compile(r"-{0,2}[A-Za-z_][A-Za-z0-9_\-]*")


def learnable_identifier(word: str) -> bool:
    """A name worth remembering in a code dictionary: 2-40 characters, starts like an identifier."""
    return 2 <= len(word) <= 40 and bool(_IDENTIFIER.fullmatch(word)) and any(ch.isalpha() for ch in word)
