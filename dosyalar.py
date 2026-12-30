"""Kullanıcının kendi klasörlerinde dosya bulma, açma ve Geri Dönüşüm Kutusu'na taşıma. İçerik okunmaz."""

from __future__ import annotations

import ctypes
import difflib
import os
import stat
import time
import uuid
import winreg
from datetime import datetime
from pathlib import Path

import bilgisayar
from bilgisayar import sade
from send2trash import send2trash

_KLASORLER = {
    "Masaüstü": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641", "Belgeler": "FDD39AD0-238F-46AF-ADB4-6C85480369C7", "İndirilenler": "374DE290-123F-4565-9164-39C4925E467B",
    "Resimler": "33E28130-4E1E-4676-835A-98395C3BC3BB", "Videolar": "18989B1D-99B5-455B-841C-AB7C74E4DDFC", "Müzik": "4BD8D571-6D19-48D3-BE97-422220080E43",
}  # fmt: skip
# Programlar, betikler ve makrolu belgeler bilerek yok: onlar yalnızca klasöründe gösterilir
ACILIR = set("pdf doc docx xls xlsx ppt pptx odt ods odp rtf txt md csv epub jpg jpeg png gif webp bmp heic tif tiff mp3 wav m4a flac ogg aac mp4 mkv avi mov webm m4v zip".split())
MAKROLU = {"doc", "xls", "ppt", "rtf"}  # eski biçimler makro veya gömülü program taşıyabilir: onayla açılır
TARAMA_SN = 3
YARIDA = "Klasörler büyük olduğu için arama yarıda kaldı, uyan başka dosyalar da olabilir."
_ATLA = {"node_modules", "__pycache__", "venv", "env"}


def klasorler() -> dict[str, Path]:
    bulunan = {}
    for ad, kimlik in _KLASORLER.items():
        yol = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.c_char_p(uuid.UUID(kimlik).bytes_le), 0, None, ctypes.byref(yol)) == 0:
            bulunan[ad] = Path(yol.value)
            ctypes.windll.ole32.CoTaskMemFree(yol)
    return bulunan


def _gizli(d: os.DirEntry | Path) -> bool:
    ozellik = d.stat(follow_symlinks=False).st_file_attributes
    return d.name.startswith(".") or bool(ozellik & (stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_REPARSE_POINT))


def _gez(kok: Path, son: float, derinlik: int = 6):
    try:
        girdiler = list(os.scandir(kok))
    except OSError:
        return
    for d in girdiler:
        if time.monotonic() > son:
            return
        try:
            if _gizli(d):
                continue
            if d.is_file(follow_symlinks=False):
                yield Path(d.path)
            elif derinlik and d.name.lower() not in _ATLA:
                yield from _gez(Path(d.path), son, derinlik - 1)
        except OSError:
            continue


def _boyut(b: int) -> str:
    return f"{b / 1024**2:.1f} MB".replace(".", ",") if b >= 1024**2 else f"{max(1, round(b / 1024))} KB"


def _kutuya_sigar(yol: Path, boyut: int) -> bool:
    """Geri Dönüşüm Kutusu kapalıysa veya dosya sığmıyorsa Windows uyarmadan kalıcı siler: buna izin verme."""
    ad = ctypes.create_unicode_buffer(64)
    if ctypes.windll.kernel32.GetDriveTypeW(yol.anchor) != 3 or not ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(yol.anchor, ad, 64):
        return False
    try:
        kimlik = ad.value[ad.value.index("{") : ad.value.index("}") + 1]
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{kimlik}") as k:
            return not winreg.QueryValueEx(k, "NukeOnDelete")[0] and boyut < winreg.QueryValueEx(k, "MaxCapacity")[0] * 1024**2
    except (OSError, ValueError):
        return False


class Dosyalar:
    """Model yalnızca buradaki numaraları kullanabilir, dosya yolu uyduramaz. Numaralar hiç yinelenmez."""

    def __init__(self) -> None:
        self.bulunan: dict[int, Path] = {}
        self.sayac = 0
        self.yarida = False  # son seçimde klasörlerin hepsine bakılamadı

    def bul(self, ad: str = "", klasor: str = "", uzanti: str = "") -> dict:
        kokler = {k: y for k, y in klasorler().items() if not klasor or sade(k) == sade(klasor)}
        if not kokler:
            return {"hata": f"Yalnızca şu klasörlere bakılabilir: {', '.join(_KLASORLER)}."}
        uzanti, aranan, son = uzanti.lower().strip(". "), sade(ad).split(), time.monotonic() + TARAMA_SN
        adaylar = [(k, y) for k, kok in kokler.items() for y in _gez(kok, son) if not uzanti or y.suffix.lower() == f".{uzanti}"]
        self.yarida = time.monotonic() > son
        uyan = [a for a in adaylar if all(p in sade(a[1].name) for p in aranan)]
        if not uyan and aranan:
            yakin = difflib.get_close_matches(" ".join(aranan), dict.fromkeys(sade(y.stem) for _, y in adaylar), n=5, cutoff=0.6)
            uyan = [a for a in adaylar if sade(a[1].stem) in yakin]  # aynı adlıların hepsi: hangisi olduğu sorulsun
        if not uyan:
            return {"hata": f"Böyle bir dosya bulunamadı.{f' {YARIDA} Hangi klasörde olduğunu sor.' if self.yarida else ''}", "bakilan": list(kokler)}
        uyan.sort(key=lambda a: a[1].stat().st_mtime, reverse=True)
        sonuc = []
        for k, y in uyan[:6]:
            self.sayac += 1
            self.bulunan[self.sayac] = y
            b = y.stat()
            alt = y.parent.relative_to(kokler[k]).as_posix()
            sonuc.append({"no": self.sayac, "ad": y.name, "klasor": k if alt == "." else f"{k}/{alt}", "degistirilme": f"{datetime.fromtimestamp(b.st_mtime):%d.%m.%Y %H:%M}", "boyut": _boyut(b.st_size)})
        return {"toplam": len(uyan), "dosyalar": sonuc, **({"not": YARIDA} if self.yarida else {})}

    def sec(self, no: int | None, ad: str, klasor: str, uzanti: str, en_yeni: bool = False) -> int | dict:
        """Numara verilmişse onu, yoksa aramada uyan tek dosyayı seçer. Birden çoksa sorulacak listeyi döndürür."""
        if no is not None:
            self.yarida = False
            return no
        s = self.bul(ad, klasor, uzanti)
        if "hata" in s or s["toplam"] == 1 or (en_yeni and not ad):
            return s if "hata" in s else s["dosyalar"][0]["no"]
        return {"hata": "Birden çok dosya uyuyor. Hangisi olduğunu sor, sonra numarasıyla yeniden çağır.", **s}

    def _al(self, no: int | None) -> Path | None:
        yol = self.bulunan.get(no)
        if yol is None or not yol.is_file() or _gizli(yol):
            return None
        gercek = yol.resolve()
        return yol if any(gercek.is_relative_to(k.resolve()) for k in klasorler().values()) else None

    def ac(self, no: int | None) -> dict:
        """Sonuç ya da önce onay gerekiyorsa {"ozet", "dugme", "yap"}."""
        if not (yol := self._al(no)):
            return {"hata": "Dosya bulunamadı. Önce dosya_bul ile ara."}
        if yol.suffix.lower().lstrip(".") not in ACILIR:
            bilgisayar.klasorde_goster(yol)
            return {"acildi": False, "not": "Bu tür dosyalar güvenlik için çalıştırılmaz. Klasöründe gösterildi, isterse kendisi açar."}
        if yol.suffix.lower().lstrip(".") in MAKROLU:
            return {"ozet": f"{yol.name} ({yol.parent.name} klasörü) açılacak. Eski Office biçimi makro içerebilir.", "dugme": "Evet, aç", "yap": lambda: self._ac(yol) if self._al(no) else {"hata": "Dosya bu arada taşındı, açılmadı."}}
        return self._ac(yol)

    def _ac(self, yol: Path) -> dict:
        return {"acildi": True if bilgisayar.ac_ve_gor(str(yol)) else "belirsiz", "ad": yol.name}

    def silmeye_hazirla(self, no: int | None) -> dict:
        """Hata ya da {"ozet", "dugme", "yap"}. Dosya onaydan önce değişirse `yap` silmez."""
        if not (yol := self._al(no)):
            return {"hata": "Dosya bulunamadı. Önce dosya_bul ile ara. Klasörler silinemez."}
        once = yol.stat()
        if not _kutuya_sigar(yol, once.st_size):
            return {"hata": "Bu dosya Geri Dönüşüm Kutusu'na taşınamıyor, kalıcı silineceği için dokunulmadı."}

        def yap() -> dict:
            if not (simdi := self._al(no)) or (simdi.stat().st_mtime_ns, simdi.stat().st_size) != (once.st_mtime_ns, once.st_size):
                return {"hata": "Dosya bu arada değişti veya taşındı, silinmedi."}
            try:
                send2trash(str(yol))
            except OSError:
                return {"hata": f"{yol.name} silinemedi. Başka bir programda açık olabilir."}
            return {"hata": f"{yol.name} silinemedi."} if yol.exists() else {"silindi": yol.name, "not": "Geri Dönüşüm Kutusu'nda, oradan geri alınabilir."}

        return {"ozet": f"{yol.name} ({yol.parent.name} klasörü, {_boyut(once.st_size)}) Geri Dönüşüm Kutusu'na taşınacak.", "dugme": "Evet, sil", "yap": yap}
