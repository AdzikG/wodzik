"""Build the Windows program: dist/Wodzik-<version>-setup.exe (installer) and dist/Wodzik-<version>.zip.

PyInstaller in folder mode (not one file): it starts faster, and the Qt libraries stay separate
DLLs that can be replaced, as the LGPL asks. The folder gets LICENSE, licenses/ and a short
instruction in Polish. No user data is included: it lives in %APPDATA%\\Wodzik on each computer.
The installer is compiled from installer/wodzik.iss with Inno Setup 6 (ISCC.exe), when installed:
winget install JRSoftware.InnoSetup --scope user
Usage: python tools/build_exe.py
"""
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import wodzik  # noqa: E402  (before numpy, see wodzik/__init__.py)

BUILD = ROOT / "build"
DIST = ROOT / "dist"
NAME = "Wodzik"
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
# Wodzik never goes online, so the build carries no code that could: Python's sockets and TLS, asyncio
# (its _overlapped needs sockets), Qt's network module and the Qt plugins built on it ("generic" holds
# the TUIO touch plugin, which listens on UDP). The running program loads none of them. multiprocessing
# goes too: it imports socket, and PyInstaller's runtime hook would load it at every start.
NETWORK_MODULES = ("socket", "_socket", "ssl", "_ssl", "asyncio", "multiprocessing", "PySide6.QtNetwork")
NETWORK_PLUGINS = ("networkinformation", "tls", "generic")
NETWORK_FILES = ("_socket.pyd", "_ssl.pyd", "_overlapped.pyd", "libssl", "Qt6Network.dll", "QtNetwork.pyd")
# libcrypto stays: _hashlib uses it for hashing, it opens no connections


def network_files(folder: Path) -> list[str]:
    """Files of a built folder that could open a connection; the build fails when there is any."""
    return sorted(str(f.relative_to(folder)) for f in folder.rglob("*")
                  if any(f.name.startswith(name) for name in NETWORK_FILES)
                  or (f.is_dir() and f.parent.name == "plugins" and f.name in NETWORK_PLUGINS))

INSTRUCTION = """Wodzik - klawiatura ekranowa obsługiwana myszką
================================================

Instalacja
- Uruchom plik Wodzik-...-setup.exe. Uprawnienia administratora nie są potrzebne.
  Instalator pyta o uruchamianie razem z Windows i skrót na pulpicie; skrót w menu Start
  powstaje zawsze.
- Program nie ma podpisu cyfrowego, więc Windows może pokazać okno „System Windows
  ochronił ten komputer". Kliknij „Więcej informacji", a potem „Uruchom mimo to".
- Wersja bez instalacji (plik ZIP): rozpakuj cały folder i uruchom Wodzik.exe; folder
  _internal musi zostać obok niego.
- Pierwszy start trwa kilka sekund dłużej: program buduje indeksy słowników.
- Uruchamianie razem z Windows można też włączyć lub wyłączyć w Ustawienia → Ogólne.
  Po zalogowaniu klawiatura czeka jako ikona w zasobniku obok zegara.

Podstawy
- Ctrl+Alt+K albo ikona w zasobniku obok zegara: pokaż / ukryj klawiaturę.
- Kliknięcie wpisuje literę, przeciągnięcie po literach z wciśniętym przyciskiem wpisuje
  całe słowo (swipe). Przytrzymanie klawisza albo prawy klik: polski znak lub cyfra.
- Pasek nad klawiszami podpowiada słowa.
- Menu ⋯ na górnym pasku: tryb klawiatury (T9 po włączeniu w ustawieniach), język,
  przełączniki i „Wszystkie ustawienia”.
- Nie wpisuje tekstu do okien uruchomionych jako administrator (Windows na to nie pozwala);
  po próbie pisania mówi o tym pasek podpowiedzi.
- Uruchomienie z menu Start, gdy klawiatura już działa, wysuwa ją.

Prywatność
- Program nie łączy się z internetem.
- Ustawienia i słownik osobisty leżą w %APPDATA%\\Wodzik, zaszyfrowane dla Twojego konta
  Windows. Indeksy słowników: %LOCALAPPDATA%\\Wodzik.
- W polach haseł nic nie jest podpowiadane ani zapisywane.

Usunięcie
- Po instalacji: Ustawienia Windows → Aplikacje → Zainstalowane aplikacje → Wodzik →
  Odinstaluj. Deinstalator zapyta, czy usunąć też słownik osobisty i ustawienia.
- Wersja ZIP: zakończ program (prawy klik na ikonie w zasobniku, „Zakończ"), wyłącz
  uruchamianie z Windows w ustawieniach, usuń folder programu oraz foldery
  %APPDATA%\\Wodzik i %LOCALAPPDATA%\\Wodzik.

Licencje: LICENSE i folder licenses.
"""


def write_icon(path: Path) -> None:
    """A multi-size .ico from ui/app-icon.svg; each size is a PNG, which Windows Vista and later read."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    app = QGuiApplication.instance() or QGuiApplication([])  # noqa: F841  (Qt needs it for painting)
    renderer = QSvgRenderer(str(ROOT / "wodzik" / "ui" / "app-icon.svg"))
    images = []
    for side in ICON_SIZES:
        image = QImage(side, side, QImage.Format.Format_ARGB32)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter)
        painter.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        images.append((side, bytes(data)))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    entries, blobs = b"", b""
    for side, png in images:
        dim = 0 if side >= 256 else side   # 0 means 256 in the ICO directory
        entries += struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(png), offset + len(blobs))
        blobs += png
    path.write_bytes(header + entries + blobs)


PUBLISHER = "Paweł Giziński"   # the same as AppPublisher in installer/wodzik.iss


def version_info(version: str) -> str:
    """The VERSIONINFO resource of Wodzik.exe in PyInstaller's format (--version-file). Windows shows it in
    the file's Properties → Details; a program without one looks like malware to antivirus heuristics."""
    numbers = [int(part) for part in version.split(".")[:4] if part.isdigit()]
    numbers = tuple((numbers + [0, 0, 0, 0])[:4])
    strings = {"CompanyName": PUBLISHER, "FileDescription": "Wodzik - klawiatura ekranowa",
               "FileVersion": version, "InternalName": NAME, "LegalCopyright": f"(c) 2026 {PUBLISHER}",
               "OriginalFilename": f"{NAME}.exe", "ProductName": NAME, "ProductVersion": version}
    entries = ",\n          ".join(f"StringStruct({key!r}, {value!r})" for key, value in strings.items())
    # 0x0415 Polish, 1200 Unicode
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041504B0', [
          {entries}])]),
    VarFileInfo([VarStruct('Translation', [0x0415, 1200])])
  ]
)
"""


def main() -> None:
    import PyInstaller.__main__

    BUILD.mkdir(exist_ok=True)
    icon = BUILD / "wodzik.ico"
    write_icon(icon)
    versions = BUILD / "wodzik_version.txt"
    versions.write_text(version_info(wodzik.__version__), encoding="utf-8")
    launcher = BUILD / "wodzik_launcher.py"
    launcher.write_text("import sys\n\nimport wodzik  # noqa: F401  (before numpy)\nfrom wodzik.app import main\n\n"
                        "sys.exit(main())\n", encoding="utf-8")
    package = ROOT / "wodzik"
    data = [(package / "data" / f"{lang}.{kind}", "wodzik/data")
            for lang in ("pl", "en") for kind in ("tsv", "bigrams.npz", "trigrams.npz", "letters.npz")]
    data += [(package / "data" / "emoji_pl.tsv", "wodzik/data"), (package / "data" / "swipe_net.npz", "wodzik/data"),
             (package / "data" / "swipe_net_t9.npz", "wodzik/data"),
             (package / "ui" / "icons", "wodzik/ui/icons"),
             (package / "ui" / "fonts", "wodzik/ui/fonts"), (package / "ui" / "app-icon.svg", "wodzik/ui"),
             (package / "ui" / "chevron-down.svg", "wodzik/ui")]
    args = [str(launcher), "--name", NAME, "--windowed", "--noconfirm", "--clean", "--icon", str(icon),
            "--distpath", str(DIST), "--workpath", str(BUILD / "pyinstaller"), "--specpath", str(BUILD),
            "--paths", str(ROOT), "--version-file", str(versions),
            "--noupx"]   # UPX-packed files trip antivirus heuristics
    for module in ("tkinter", "pytest") + NETWORK_MODULES:
        args += ["--exclude-module", module]
    for source, target in data:
        args += ["--add-data", f"{source};{target}"]
    PyInstaller.__main__.run(args)

    folder = DIST / NAME
    qt = folder / "_internal" / "PySide6"
    (qt / "opengl32sw.dll").unlink(missing_ok=True)   # software OpenGL fallback, 20 MB; Wodzik draws without OpenGL
    (qt / "Qt6Network.dll").unlink(missing_ok=True)   # only the plugins below and QtNetwork use it
    for plugin in NETWORK_PLUGINS:
        shutil.rmtree(qt / "plugins" / plugin, ignore_errors=True)
    if found := network_files(folder):
        sys.exit(f"network code in the build: {found}")
    for translation in (qt / "translations").glob("*.qm"):
        if translation.name != "qtbase_pl.qm":   # only the Polish texts of Qt's own dialogs are loaded
            translation.unlink()
    shutil.copy(ROOT / "LICENSE", folder / "LICENSE.txt")
    shutil.copytree(ROOT / "licenses", folder / "licenses", dirs_exist_ok=True)
    (folder / "INSTRUKCJA.txt").write_text(INSTRUCTION, encoding="utf-8-sig")   # BOM: Notepad shows Polish letters
    sbom = DIST / f"{NAME}-{wodzik.__version__}.cdx.json"
    write_sbom(sbom)
    print(f"{sbom}")
    archive = shutil.make_archive(str(DIST / f"{NAME}-{wodzik.__version__}"), "zip", DIST, NAME)
    size = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    print(f"{folder} ({size / 1e6:.0f} MB), {archive} ({Path(archive).stat().st_size / 1e6:.0f} MB)")

    compiler = find_iscc()
    if compiler is None:
        print("Inno Setup not found, no installer: winget install JRSoftware.InnoSetup --scope user")
        return
    subprocess.run([str(compiler), "/Q", f"/DAppVersion={wodzik.__version__}", f"/DSourceDir={folder}",
                    f"/DOutputDir={DIST}", f"/DIconFile={icon}", str(ROOT / "installer" / "wodzik.iss")], check=True)
    setup = DIST / f"{NAME}-{wodzik.__version__}-setup.exe"
    print(f"{setup} ({setup.stat().st_size / 1e6:.0f} MB)")


LOCKED = ROOT / "requirements-build.txt"
# What the program carries besides Python packages: (name, version, licence, where it comes from)
BUNDLED_DATA = [
    ("lucide-static", "1.73.0", "ISC", "https://lucide.dev"),
    ("@phosphor-icons/core", "2.1.1", "MIT", "https://phosphoricons.com"),
    ("Inter (font)", "4.1", "OFL-1.1", "https://rsms.me/inter/"),
    ("wordfreq data (pl.tsv, en.tsv)", "3.1", "CC-BY-SA-4.0", "https://github.com/rspeer/wordfreq"),
    ("Tatoeba word pairs and triples (en, pl)", "2023-04-12", "CC-BY-2.0-FR", "https://tatoeba.org"),
    ("Wolne Lektury word pairs and triples (pl)", "", "CC-BY-SA-3.0", "https://wolnelektury.pl"),
    ("ParlaMint-PL word pairs and triples (pl)", "4.1", "CC-BY-4.0", "http://hdl.handle.net/11356/1912"),
    ("Unicode CLDR annotations (emoji_pl.tsv)", "", "Unicode-3.0", "https://cldr.unicode.org"),
]


def locked_packages() -> list[tuple[str, str]]:
    """(name, version) of every package in requirements-build.txt, the list the build installs with hashes."""
    import re
    found = re.findall(r"^([A-Za-z0-9._-]+)==([^\s\\]+)", LOCKED.read_text(encoding="utf-8"), re.MULTILINE)
    return sorted(set(found))


def write_sbom(path: Path) -> None:
    """A CycloneDX 1.6 list of what the build contains (the CRA asks for one): Python and its OpenSSL,
    Qt, every locked package with its licence, and the bundled data. Written from this environment,
    so it names the versions that went into the build."""
    import datetime
    import json
    import ssl
    from importlib import metadata
    from PySide6.QtCore import qVersion

    def component(name, version, licence="", purl="", kind="library", url=""):
        item = {"type": kind, "name": name}
        if version:
            item["version"] = version
        if licence:
            item["licenses"] = [{"expression": licence}] if " " in licence or "-" in licence or licence.isupper() \
                else [{"license": {"name": licence}}]
        if purl:
            item["purl"] = purl
        if url:
            item["externalReferences"] = [{"type": "website", "url": url}]
        return item

    def licence_of(name: str) -> str:
        try:
            meta = metadata.metadata(name)
        except metadata.PackageNotFoundError:
            return ""
        return (meta.get("License-Expression") or "").strip() or (meta.get("License") or "").strip()[:80]

    components = [
        component("CPython", sys.version.split()[0], "PSF-2.0", "pkg:generic/cpython@" + sys.version.split()[0],
                  "framework", "https://www.python.org"),
        component("OpenSSL (libcrypto, hashing only)", ssl.OPENSSL_VERSION.split()[1], "Apache-2.0", "", "library",
                  "https://www.openssl.org"),
        component("Qt", qVersion(), "LGPL-3.0-only", f"pkg:generic/qt@{qVersion()}", "framework", "https://www.qt.io"),
    ]
    for name, version in locked_packages():
        if name.lower() in ("pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile", "setuptools",
                            "packaging", "pywin32-ctypes"):
            continue   # build tools: they make the program but are not in it (the bootloader is listed below)
        components.append(component(name, version, licence_of(name), f"pkg:pypi/{name.lower()}@{version}"))
    for name, version, licence, url in BUNDLED_DATA:
        components.append(component(name, version, licence, "", "data", url))
    pyinstaller = dict(locked_packages()).get("pyinstaller", "")
    components.append(component("PyInstaller bootloader", pyinstaller, "GPL-2.0-or-later WITH Bootloader-exception",
                                f"pkg:pypi/pyinstaller@{pyinstaller}", "library", "https://pyinstaller.org"))
    sbom = {
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "metadata": {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "component": {"type": "application", "name": NAME, "version": wodzik.__version__},
        },
        "components": components,
    }
    path.write_text(json.dumps(sbom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def find_iscc() -> Path | None:
    found = shutil.which("ISCC")
    if found:
        return Path(found)
    places = [(os.environ.get("LOCALAPPDATA"), "Programs"), (os.environ.get("ProgramFiles(x86)"), ""),
              (os.environ.get("ProgramFiles"), "")]   # per-user install first, then the system-wide ones
    for base, sub in places:
        if base and (candidate := Path(base) / sub / "Inno Setup 6" / "ISCC.exe").exists():
            return candidate
    return None


if __name__ == "__main__":
    main()
