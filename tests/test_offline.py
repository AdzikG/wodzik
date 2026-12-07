"""Nothing in Wodzik may reach the network: no module of it loads networking code, and the build carries none."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_exe  # noqa: E402

NETWORK = {"socket", "_socket", "ssl", "_ssl", "asyncio", "multiprocessing", "http", "ftplib", "smtplib", "xmlrpc",
           "PySide6.QtNetwork", "PySide6.QtWebEngineCore", "urllib.request"}

PROBE = """
import importlib, pkgutil, sys, wodzik
for m in pkgutil.walk_packages(wodzik.__path__, "wodzik."):
    if m.name != "wodzik.__main__":
        importlib.import_module(m.name)
print("\\n".join(sys.modules))
"""


def test_no_module_of_wodzik_loads_networking_code():
    # a fresh interpreter: pytest itself has loaded sockets in this one
    out = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, capture_output=True, text=True, check=True)
    loaded = set(out.stdout.split())
    assert "wodzik.app" in loaded
    assert not {name for name in loaded if name in NETWORK or name.split(".")[0] in NETWORK}


def test_every_package_of_the_build_is_pinned_with_a_hash():
    text = build_exe.LOCKED.read_text(encoding="utf-8")
    packages = build_exe.locked_packages()
    assert {"numpy", "pyside6-essentials", "pyyaml", "pyinstaller"} <= {name for name, _ in packages}
    for name, version in packages:
        block = text.split(f"{name}=={version}", 1)[1].split("==", 1)[0]
        assert "--hash=sha256:" in block, name


def test_the_sbom_names_python_qt_and_the_packages(tmp_path):
    import json
    path = tmp_path / "sbom.json"
    build_exe.write_sbom(path)
    sbom = json.loads(path.read_text(encoding="utf-8"))
    names = {c["name"] for c in sbom["components"]}
    assert sbom["bomFormat"] == "CycloneDX" and {"CPython", "Qt", "numpy", "pyyaml"} <= names
    assert "pytest" not in names and "setuptools" not in names   # not in the program


def test_the_build_check_finds_network_files(tmp_path):
    internal = tmp_path / "_internal"
    (internal / "PySide6" / "plugins" / "tls").mkdir(parents=True)
    (internal / "PySide6" / "plugins" / "platforms").mkdir()
    (internal / "_ssl.pyd").write_bytes(b"")
    (internal / "libssl-1_1.dll").write_bytes(b"")
    (internal / "libcrypto-1_1.dll").write_bytes(b"")   # hashing only
    (internal / "select.pyd").write_bytes(b"")
    found = build_exe.network_files(tmp_path)
    assert found == sorted(str(Path(p)) for p in ("_internal/PySide6/plugins/tls", "_internal/_ssl.pyd",
                                                  "_internal/libssl-1_1.dll"))


def test_the_exe_carries_version_details():
    from PyInstaller.utils.win32.versioninfo import VSVersionInfo  # noqa: F401  (names the text refers to)
    import PyInstaller.utils.win32.versioninfo as vi
    info = eval(build_exe.version_info("1.2.3"), vars(vi))   # how PyInstaller reads --version-file
    assert info.ffi.fileVersionMS == (1 << 16) | 2 and info.ffi.fileVersionLS == 3 << 16
    text = str(info)
    assert "'CompanyName', 'Paweł Giziński'" in text and "'ProductVersion', '1.2.3'" in text


def test_msix_manifest_matches_the_startup_code():
    import string
    import xml.etree.ElementTree as ET
    from wodzik import autostart
    assert build_exe.msix_version("0.12.1") == "0.12.1.0" and build_exe.msix_version("1.2") == "1.2.0.0"
    template = (Path(build_exe.ROOT) / "installer" / "msix" / "AppxManifest.xml").read_text(encoding="utf-8")
    root = ET.fromstring(string.Template(template).substitute(build_exe.MSIX_IDENTITY, VERSION="1.2.3.0"))
    task = next(e for e in root.iter() if e.tag.endswith("}StartupTask"))
    assert task.get("TaskId") == autostart.TASK_ID
    startup = next(a for a in root.iter() if a.tag.endswith("}Application") and a.get("Id") == "WodzikStartup")
    assert startup.get("{http://schemas.microsoft.com/appx/manifest/uap/windows10/10}Parameters") == autostart.MINIMIZED
