# PyInstaller tarifi: dist/Asistan klasörünü üretir. Doğrudan değil, paketle.ps1 ile çalıştırın.
import os
import sys
import tomllib
from importlib.metadata import distributions
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules
from PyInstaller.utils.win32 import versioninfo as v

KOK = Path(SPECPATH).parent
SURUM = tomllib.loads((KOK / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
DORTLU = tuple(int(p) for p in f"{SURUM}.0".split("."))


def lisanslar():
    """Paketle birlikte dağıtılan kütüphanelerin lisans metinleri."""
    yield str(KOK / "LICENSE"), "lisanslar/Asistan"
    yield str(KOK / "UCUNCU_TARAF.md"), "lisanslar"
    yield str(KOK / "paket" / "WebView2-LICENSE.txt"), "lisanslar/WebView2"
    yield str(Path(sys.base_prefix) / "LICENSE.txt"), "lisanslar/Python"
    for d in distributions():
        for f in d.files or ():
            if f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE", "AUTHORS")) and ".dist-info" in str(f):
                yield str(d.locate_file(f)), f"lisanslar/{d.metadata['Name']}"


a = Analysis(
    [str(KOK / "sunucu.py")],
    pathex=[str(KOK)],
    binaries=collect_dynamic_libs("vosk"),
    datas=[(str(KOK / "web"), "web"), (os.environ["ASISTAN_PAKET_MODEL"], "model"), *lisanslar()],
    # Arama motorlarını ddgs, anahtar kasasını keyring çalışırken adıyla yükler: PyInstaller kendisi göremez
    hiddenimports=[*collect_submodules("ddgs.engines"), "keyring.backends.Windows", "comtypes.stream"],
    excludes=["tkinter", "playwright", "pytest", "webview"],
)
# Pencere ayrı bir programdır, kütüphaneleri ortak kullanır
p = Analysis([str(KOK / "webpencere.py")], pathex=[str(KOK)], excludes=["tkinter", "playwright", "pytest"])
p.datas = [d for d in p.datas if not d[0].endswith("pywebview-android.jar")]
surum = v.VSVersionInfo(
    ffi=v.FixedFileInfo(filevers=DORTLU, prodvers=DORTLU),
    kids=[
        v.StringFileInfo([v.StringTable("041f04b0", [
            v.StringStruct("FileDescription", "Asistan"), v.StringStruct("ProductName", "Asistan"), v.StringStruct("CompanyName", "basatderler"),
            v.StringStruct("FileVersion", SURUM), v.StringStruct("ProductVersion", SURUM),
            v.StringStruct("LegalCopyright", "MIT lisansı"),
        ])]),
        v.VarFileInfo([v.VarStruct("Translation", [0x041F, 1200])]),
    ],
)  # fmt: skip
ortak = dict(exclude_binaries=True, console=False, upx=False, icon=str(KOK / "web" / "simge.ico"), version=surum)
asistan = EXE(PYZ(a.pure), a.scripts, [], name="Asistan", **ortak)
pencere = EXE(PYZ(p.pure), p.scripts, [], name="AsistanPencere", **ortak)
COLLECT(asistan, pencere, a.binaries, a.datas, p.binaries, p.datas, name="Asistan", upx=False)
