"""Build wodzik/data/<lang>.bigrams.npz and <lang>.trigrams.npz: which words follow which.

Counts word pairs and triples between words of data/<lang>.tsv in corpora with a licence that allows
redistributing the counts (SOURCES; the shipped one per language is SHIPPED). Must be rerun whenever
the dictionary changes, because n-grams are stored as dictionary indices.

The raw counts go to build/<lang>.<source>.ngram-counts.npz (git-ignored), so the pruning can be tuned
without downloading again (--prune). The data files of the SHIPPED source go to wodzik/data, those of
any other source to build/ngrams-<source>/; compare with tools/nextword.py and tools/ksr.py
(--ngrams build/ngrams-<source>). Every 10th Tatoeba sentence is held out to build/<lang>.tatoeba.heldout.txt.

`--source opensubtitles` (OpenSubtitles 2018, no formal licence, not shipped since 2026-11-29) also
writes the subtitle lines after the training part to build/<lang>.heldout.txt, the test text of
tools/nextword.py.

Usage: python tools/build_ngrams.py [--source NAME] [pl] [en]            download, count, write the data files
       python tools/build_ngrams.py [--source NAME] --prune [pl] [en]    only write the data files from build/ counts
"""
import gzip
import io
import re
import sys
import urllib.request
from array import array
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from wodzik.engine.lexicon import DATA_DIR, Lexicon  # noqa: E402

URL = "https://object.pouta.csc.fi/OPUS-{corpus}/{version}/mono/{lang}.txt.gz"
# name -> corpora read in order until MAX_TOKENS: (OPUS corpus, version, times each sentence is counted).
# "clean": licences that allow redistribution of derived counts. Tatoeba (CC BY 2.0 FR) is the only
# conversational one and small, so it counts several times; GlobalVoices (CC BY 3.0); Europarl (European
# Parliament, reuse with attribution); WikiMatrix (Wikipedia sentences, CC BY-SA) fills the rest.
# English Tatoeba x5 alone reaches MAX_TOKENS, so the shipped English counts are Tatoeba only;
# a new corpus in a shipped mix needs its attribution in licenses/THIRD-PARTY-NOTICES.txt.
SOURCES = {
    "opensubtitles": [("OpenSubtitles", "v2018", 1)],
    "clean": [("Tatoeba", "v2023-04-12", 5), ("GlobalVoices", "v2018q4", 1), ("Europarl", "v8", 1),
              ("WikiMatrix", "v1", 1)],
    # Polish only: ParlaMint-PL 4.1, Sejm and Senate transcripts 2015-2022 (CC BY 4.0), not on OPUS:
    # download https://www.clarin.si/repository/xmlui/bitstream/handle/11356/1912/ParlaMint-PL.tgz
    # and extract its ParlaMint-PL.txt folder into build/parlamint/
    "sejm": [("ParlaMint", "4.1", 1)],
    "sejm-tatoeba": [("Tatoeba", "v2023-04-12", 5), ("ParlaMint", "4.1", 1)],
    # Polish only: dialogue of the prose and drama of wolnelektury.pl (public domain or CC BY-SA),
    # fetched into build/wolnelektury/ on the first run
    "lektury": [("WolneLektury", "", 1)],
    "dialogi": [("Tatoeba", "v2023-04-12", 5), ("WolneLektury", "", 1), ("ParlaMint", "4.1", 1)],
    "dialogi3": [("Tatoeba", "v2023-04-12", 5), ("WolneLektury", "", 3), ("ParlaMint", "4.1", 1)],
}
# what wodzik/data holds (2026-11-29): the best measured mixes with a clear licence
SHIPPED = {"pl": "dialogi3", "en": "clean"}
LEKTURY = ROOT / "build" / "wolnelektury"   # prose and drama of wolnelektury.pl, fetched by _fetch_lektury
LEKTURY_API = "https://wolnelektury.pl/api/books/"
PARLAMINT = ROOT / "build" / "parlamint" / "ParlaMint-PL.txt"
ANNOTATION = re.compile(r"\[\[[^\]]*\]\]")    # [[Oklaski]], [[Głos z sali]]
HELD_OUT_EVERY = 10          # of Tatoeba sentences, for evaluation
HELD_OUT_SPEECH = 50         # of ParlaMint speeches
BUILD = ROOT / "build"
MAX_TOKENS = 60_000_000
HELDOUT_LINES = 20_000      # subtitle lines after the training part, kept for evaluation only
MIN_COUNT = 3
TOP_SUCCESSORS = 64
# Triples: the model keeps only what is frequent enough to be reliable and small enough for memory.
MIN_TRI_COUNT = 3
MIN_TRI_CONTEXT = 10        # a word pair seen fewer times says too little about what follows it
TOP_TRI_SUCCESSORS = 16
WORD = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
SENTENCE_BREAK = re.compile(r"[.?!…]+")
FLUSH = 4_000_000
MERGE_AT = 30_000_000       # partial trigram counts are merged when they grow past this many entries


def _merge(codes: list[np.ndarray], counts: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    unique, inverse = np.unique(np.concatenate(codes), return_inverse=True)
    return unique, np.bincount(inverse, weights=np.concatenate(counts)).astype(np.int64)


def _counts_file(lang: str, source: str) -> Path:
    return BUILD / (f"{lang}.ngram-counts.npz" if source == "opensubtitles" else f"{lang}.{source}.ngram-counts.npz")


def _data_dir(lang: str, source: str) -> Path:
    return DATA_DIR if SHIPPED.get(lang) == source else BUILD / f"ngrams-{source}"


def _lines(lang: str, source: str):
    """(line, times) of the training text, then (line, 0) for held-out lines of OpenSubtitles; Tatoeba
    sentences held out are written to build/ right away."""
    tatoeba_out: list[str] = []
    try:
        for corpus, version, times in SOURCES[source]:
            if corpus in ("ParlaMint", "WolneLektury"):
                if lang == "pl":
                    yield from (_parlamint if corpus == "ParlaMint" else _lektury)(times)
                continue
            with urllib.request.urlopen(URL.format(corpus=corpus, version=version, lang=lang)) as response:
                for n, line in enumerate(io.TextIOWrapper(gzip.GzipFile(fileobj=response), encoding="utf-8",
                                                          errors="ignore")):
                    if corpus == "Tatoeba" and n % HELD_OUT_EVERY == 0:
                        tatoeba_out.append(line.strip())
                        continue
                    yield line, times
    finally:   # also when the token limit stops the reading in the middle of Tatoeba
        if tatoeba_out:
            (BUILD / f"{lang}.tatoeba.heldout.txt").write_text("\n".join(tatoeba_out) + "\n", encoding="utf-8")


def _fetch_lektury() -> None:
    """Download the plain text of every prose and drama book of Wolne Lektury into LEKTURY (once)."""
    import json
    from concurrent.futures import ThreadPoolExecutor

    LEKTURY.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(LEKTURY_API, headers={"User-Agent": "ngram-builder"})
    with urllib.request.urlopen(request, timeout=120) as response:
        books = json.load(response)
    wanted = [(b["slug"], "dramat" if "Dramat" in b["kind"] else "epika") for b in books
              if "Epika" in b["kind"] or "Dramat" in b["kind"]]

    def fetch(item) -> None:
        slug, kind = item
        target = LEKTURY / f"{kind}-{slug}.txt"
        if target.exists():
            return
        url = f"https://wolnelektury.pl/media/book/txt/{slug}.txt"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "ngram-builder"}),
                                        timeout=120) as response:
                target.write_bytes(response.read())
        except OSError as error:
            print(f"  {slug}: {error}", flush=True)

    with ThreadPoolExecutor(4) as pool:
        for n, _ in enumerate(pool.map(fetch, wanted), 1):
            if n % 250 == 0:
                print(f"  {n}/{len(wanted)} books", flush=True)


DIRECTION = re.compile(r"/[^/]*/")     # stage directions in the drama texts


def _dialogue(path: Path):
    """Spoken lines of one Wolne Lektury text. Prose: paragraphs that open with a dash, without the
    narrator's inserts between " — ". Drama: what follows a speaker's name in capitals, up to a blank line."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    text = text.split("\n-----", 1)[0]          # the licence note at the end
    if path.name.startswith("dramat-"):
        speech: list[str] = []
        speaking = False
        for line in text.splitlines() + [""]:
            line = DIRECTION.sub(" ", line).strip()
            if not line:
                if speech:                       # the blank right after the name does not end the speech
                    yield " ".join(speech)
                    speech, speaking = [], False
            elif line.isupper() and len(line) > 1 and not line.endswith(":"):
                if speech:
                    yield " ".join(speech)
                speech, speaking = [], True
            elif speaking and not line.startswith("*"):
                speech.append(line)
        return
    for line in text.splitlines():
        line = line.strip()
        if line[:1] in "—–":
            parts = re.split(r"\s+[—–]\s+", line.lstrip("—– "))
            spoken = " ".join(parts[0::2]).strip()
            if spoken:
                yield spoken


def _lektury(times: int):
    """Dialogue of Wolne Lektury, each line once (collections repeat their parts); every
    HELD_OUT_SPEECH-th goes to build/pl.lektury.heldout.txt instead."""
    if not any(LEKTURY.glob("*.txt")):
        _fetch_lektury()
    seen: set[int] = set()
    held: list[str] = []
    try:
        for path in sorted(LEKTURY.glob("*.txt")):
            for line in _dialogue(path):
                key = hash(line)
                if key in seen:
                    continue
                seen.add(key)
                if len(seen) % HELD_OUT_SPEECH == 0:
                    held.append(line)
                    continue
                yield line, times
    finally:
        (BUILD / "pl.lektury.heldout.txt").write_text("\n".join(held) + "\n", encoding="utf-8")


def _parlamint(times: int):
    """Speeches of ParlaMint-PL (one per line: id, tab, text) without the [[...]] notes; every
    HELD_OUT_SPEECH-th goes to build/pl.sejm.heldout.txt instead."""
    if not PARLAMINT.is_dir():
        sys.exit(f"no {PARLAMINT}: see SOURCES")
    held: list[str] = []
    n = 0
    try:
        for path in sorted(PARLAMINT.rglob("ParlaMint-PL_*.txt")):
            for line in path.read_text(encoding="utf-8").splitlines():
                text = ANNOTATION.sub(" ", line.partition("\t")[2]).strip()
                if not text:
                    continue
                n += 1
                if n % HELD_OUT_SPEECH == 0:
                    held.append(text)
                    continue
                yield text, times
    finally:
        (BUILD / "pl.sejm.heldout.txt").write_text("\n".join(held) + "\n", encoding="utf-8")


def count(lang: str, source: str = "opensubtitles") -> None:
    """Download, count bigrams and trigrams, save the raw counts and the held-out lines in build/."""
    lex = Lexicon.load(lang)
    size = len(lex)
    start = size                      # index of the sentence-start marker
    base = size + 1
    known = {w: i for i, w in enumerate(lex.words)}
    cache: dict[str, int] = {}

    def lookup(token: str) -> int:
        idx = cache.get(token)
        if idx is None:
            idx = known.get(token, -1)
            if idx < 0:
                lower = token.lower()
                idx = known.get(lower, known.get(lower.capitalize(), -1))
            cache[token] = idx
        return idx

    bigrams: list[np.ndarray] = []
    tri_codes: list[np.ndarray] = []
    tri_counts: list[np.ndarray] = []
    ids = array("i")

    def flush() -> None:
        a = np.frombuffer(ids, dtype=np.int32).astype(np.int64)
        first, second = a[:-1], a[1:]
        ok = (first >= 0) & (second >= 0) & (second != start)
        bigrams.append(first[ok] * base + second[ok])
        t1, t2, t3 = a[:-2], a[1:-1], a[2:]
        ok = (t1 >= 0) & (t2 >= 0) & (t3 >= 0) & (t2 != start) & (t3 != start)
        codes, counts = np.unique((t1[ok] * base + t2[ok]) * base + t3[ok], return_counts=True)
        tri_codes.append(codes)
        tri_counts.append(counts)
        if sum(len(c) for c in tri_codes) > MERGE_AT:
            merged = _merge(tri_codes, tri_counts)
            tri_codes[:], tri_counts[:] = [merged[0]], [merged[1]]
        del ids[:]

    BUILD.mkdir(exist_ok=True)
    tokens = 0
    heldout: list[str] = []
    reported = 0
    for line, times in _lines(lang, source):
        line = line.strip().lstrip("-– ")
        if not line:
            continue
        if tokens >= MAX_TOKENS:   # training part done: the next lines are only for evaluation
            if source != "opensubtitles":
                break
            heldout.append(line)
            if len(heldout) >= HELDOUT_LINES:
                break
            continue
        # a subtitle line that starts in lower case continues the previous sentence
        sentence_start = line[0].isupper()
        for part in SENTENCE_BREAK.split(line):
            words = WORD.findall(part)
            if not words:
                continue
            for repeat in range(times):
                if repeat:
                    ids.append(-1)
                ids.append(start if sentence_start else -1)
                ids.extend(lookup(w) for w in words)
            tokens += len(words) * times
            sentence_start = True
        ids.append(-1)
        if len(ids) >= FLUSH:
            flush()
            if tokens - reported >= 2_000_000:
                reported = tokens
                print(f"  {lang}: {tokens / 1e6:.0f}M tokens", flush=True)
    if len(ids) > 2:
        flush()

    pairs, pair_counts = np.unique(np.concatenate(bigrams), return_counts=True)
    triples, triple_counts = _merge(tri_codes, tri_counts)
    np.savez(_counts_file(lang, source), size=size, tokens=tokens, pairs=pairs, pair_counts=pair_counts,
             triples=triples, triple_counts=triple_counts)
    if source == "opensubtitles":
        (BUILD / f"{lang}.heldout.txt").write_text("\n".join(heldout) + "\n", encoding="utf-8")
    print(f"{lang}: {tokens / 1e6:.0f}M tokens, {len(pairs)} pairs, {len(triples)} triples counted", flush=True)


def _grouped(context: np.ndarray, successor: np.ndarray, counts: np.ndarray, top: int):
    """Sort by context, most frequent successor first, and keep the `top` first of each context."""
    order = np.lexsort((-counts, context))
    context, successor, counts = context[order], successor[order], counts[order]
    group_start = np.searchsorted(context, context, side="left")
    keep = (np.arange(len(context)) - group_start) < top
    return context[keep], successor[keep], counts[keep]


def prune(lang: str, source: str = "opensubtitles") -> None:
    """Write the data files from the raw counts in build/."""
    with np.load(_counts_file(lang, source)) as data:
        size, pairs, pair_counts = int(data["size"]), data["pairs"], data["pair_counts"]
        triples, triple_counts = data["triples"], data["triple_counts"]
    if size != len(Lexicon.load(lang)):
        sys.exit(f"{lang}: the dictionary changed since counting; run without --prune")
    base = size + 1
    out = _data_dir(lang, source)
    out.mkdir(parents=True, exist_ok=True)

    first, second = pairs // base, pairs % base
    totals = np.bincount(first, weights=pair_counts, minlength=base)
    keep = pair_counts >= MIN_COUNT
    first, second, counts = _grouped(first[keep], second[keep], pair_counts[keep], TOP_SUCCESSORS)
    offsets = np.searchsorted(first, np.arange(base + 1), side="left").astype(np.int32)
    logp = np.log10(counts / totals[first]).astype(np.float32)
    np.savez_compressed(out / f"{lang}.bigrams.npz", size=size, offsets=offsets,
                        successors=second.astype(np.int32), logp=logp)

    context, third = triples // base, triples % base   # context = first * base + second
    keys, inverse = np.unique(context, return_inverse=True)
    context_totals = np.bincount(inverse, weights=triple_counts)
    keep = (triple_counts >= MIN_TRI_COUNT) & (context_totals[inverse] >= MIN_TRI_CONTEXT)
    context, third, counts = _grouped(context[keep], third[keep], triple_counts[keep], TOP_TRI_SUCCESSORS)
    totals = context_totals[np.searchsorted(keys, context)]
    tri_keys, starts = np.unique(context, return_index=True)
    tri_offsets = np.append(starts, len(context)).astype(np.int32)
    tri_logp = np.log10(counts / totals).astype(np.float16)
    np.savez_compressed(out / f"{lang}.trigrams.npz", size=size, keys=tri_keys.astype(np.int64),
                        offsets=tri_offsets, successors=third.astype(np.int32), logp=tri_logp)
    in_memory = tri_keys.nbytes + tri_offsets.nbytes + third.astype(np.int32).nbytes + tri_logp.nbytes
    print(f"{lang}: {len(second)} pairs; {len(third)} triples after {len(tri_keys)} word pairs, "
          f"{in_memory / 1e6:.1f} MB in memory", flush=True)


if __name__ == "__main__":
    args = sys.argv[1:]
    only_prune = "--prune" in args
    chosen = None                      # None: the SHIPPED source of each language
    if "--source" in args:
        at = args.index("--source")
        chosen = args[at + 1]
        del args[at:at + 2]
        if chosen not in SOURCES:
            sys.exit(f"unknown source {chosen}; known: {', '.join(SOURCES)}")
    for language in [a for a in args if not a.startswith("--")] or ("pl", "en"):
        source = chosen or SHIPPED[language]
        if not only_prune:
            count(language, source)
        prune(language, source)
