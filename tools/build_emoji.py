"""Build wodzik/data/emoji_pl.tsv: emoji with their Polish keywords, from Unicode CLDR annotations.

Each line: emoji, its Polish name, then its keywords, tab separated. The order is CLDR's
(smileys first), which the search keeps as a tie-break. Unicode License V3: licenses/Unicode-CLDR-LICENSE.txt.
Usage: python tools/build_emoji.py
"""
import sys
import urllib.request
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
URL = "https://raw.githubusercontent.com/unicode-org/cldr/release-46/common/annotations/pl.xml"
OUT = ROOT / "wodzik" / "data" / "emoji_pl.tsv"


# The fully-qualified emoji, in the form keyboards send them (❤️ with its variation selector).
# CLDR also annotates plain symbols ({, ≠, ↚) and lone skin tones, which are left out.
TEST_URL = "https://unicode.org/Public/emoji/15.1/emoji-test.txt"


def fully_qualified() -> dict[str, str]:
    """Emoji without variation selectors -> the fully-qualified emoji, from Unicode's emoji-test.txt."""
    with urllib.request.urlopen(TEST_URL) as response:
        text = response.read().decode("utf-8")
    out = {}
    for line in text.splitlines():
        if "; fully-qualified" not in line:
            continue
        codes = line.split(";")[0].split()
        emoji = "".join(chr(int(c, 16)) for c in codes)
        out[emoji.replace("️", "")] = emoji
    return out


def main() -> None:
    with urllib.request.urlopen(URL) as response:
        tree = ElementTree.fromstring(response.read())
    names: dict[str, str] = {}
    keywords: dict[str, list[str]] = {}
    for node in tree.iter("annotation"):
        emoji, text = node.get("cp"), (node.text or "").strip()
        if not emoji or not text:
            continue
        if node.get("type") == "tts":
            names[emoji] = text
        else:
            keywords[emoji] = [k.strip() for k in text.split("|") if k.strip()]
    known = fully_qualified()
    lines = []
    for emoji, words in keywords.items():
        full = known.get(emoji.replace("️", ""))
        if full is None or (len(full) == 1 and 0x1F3FB <= ord(full) <= 0x1F3FF):
            continue   # a plain symbol, or a lone skin tone (a modifier, nothing to send by itself)
        if any(0x1F1E6 <= ord(ch) <= 0x1F1FF for ch in full):
            continue   # flags: their names are countries rather than search words
        name = names.get(emoji, "")
        lines.append("\t".join([full, name, *[w for w in words if w != name]]))
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} emoji -> {OUT}")


if __name__ == "__main__":
    sys.exit(main())
