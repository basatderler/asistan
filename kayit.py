"""Kalıcı JSON dosyaları. Elektrik kesilse de yarım kalmaz; bozulan saklanır, okunamayanın üstüne yazılmaz."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path

BEKLE = (0.02, 0.05, 0.1)  # antivirüs veya yedekleme dosyayı bir an tutabiliyor (sn)
EN_COK_YEDEK = 5  # bozulan bir dosyanın saklanan kopyaları
log = logging.getLogger("asistan")


def dene[T](is_: Callable[[], T], bekle: tuple[float, ...] = BEKLE) -> T:
    for sn in bekle:
        try:
            return is_()
        except PermissionError:
            time.sleep(sn)
    return is_()


def _yedek_adlari(yol: Path) -> list[Path]:
    return [yol.with_name(f"{yol.name}.bozuk{n}") for n in ("", *range(2, EN_COK_YEDEK + 1))]


def yedekler(yol: Path) -> list[Path]:
    """Dosyanın saklanan bozuk kopyaları."""
    return [y for y in _yedek_adlari(yol) if y.exists()]


def _yedek_yeri(yol: Path, ham: bytes) -> Path:
    """Aynısı zaten saklanmışsa o, yoksa ilk boş ad. Yer kalmadıysa sonuncusu değişir: asıl kayıtlar ilk yedeklerdedir."""
    return next((y for y in _yedek_adlari(yol) if not y.exists() or y.read_bytes() == ham), _yedek_adlari(yol)[-1])


def gecici(yol: Path) -> Path:
    return yol.with_suffix(".yeni")


def yaz(yol: Path, veri: object, bekle: tuple[float, ...] = BEKLE) -> None:
    """Yazılamazsa OSError çıkar, eski dosya olduğu gibi kalır."""
    metin_yaz(yol, json.dumps(veri, ensure_ascii=False, indent=2), bekle)


def metin_yaz(yol: Path, metin: str, bekle: tuple[float, ...] = BEKLE) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    yeni = gecici(yol)

    def degistir() -> None:
        with yeni.open("w", encoding="utf-8") as f:
            f.write(metin)
            f.flush()
            os.fsync(f.fileno())
        yeni.replace(yol)

    try:
        dene(degistir, bekle)
    except OSError:
        with contextlib.suppress(OSError):
            yeni.unlink()  # yarım kalan geride durmasın
        raise


def oku(yol: Path, tur: type, bekle: tuple[float, ...] = BEKLE):
    """Dosya yoksa veya bozuksa None; bozuk olan `<ad>.bozuk` adıyla saklanır. Dosya var ama okunamıyorsa OSError."""
    try:
        ham = dene(yol.read_bytes, bekle)
    except FileNotFoundError:
        return None
    try:
        if isinstance(veri := json.loads(ham.decode("utf-8")), tur):
            return veri
    except ValueError:
        pass
    yedek = _yedek_yeri(yol, ham)
    dene(lambda: yol.replace(yedek), bekle)
    log.warning("%s bozulmuş, %s olarak saklandı", yol.name, yedek.name)
    return None


class Liste:
    """Diskteki bir kayıt listesi."""

    def __init__(self, yol: Path, degisti: Callable[[], None] = lambda: None) -> None:
        self.yol, self.degisti = yol, degisti
        self.liste: list[dict] = []
        self.diskteki: list[dict] = []
        self.eksik = True  # diskteki henüz okunamadı
        if not self.yukle(BEKLE):
            log.warning("%s okunamıyor, yeniden denenecek", yol.name)

    def duzelt(self, k: dict) -> dict:
        """Diskten gelen tek kayıt. Kurtarılamıyorsa ValueError, KeyError veya TypeError."""
        raise NotImplementedError

    def yukle(self, bekle: tuple[float, ...] = ()) -> bool:
        """Henüz okunamadıysa okur. True: şimdi okundu."""
        if not self.eksik:
            return False
        try:
            ham = oku(self.yol, list, bekle) or []
        except OSError:
            return False
        for k in ham:
            try:
                self.liste.append(self.duzelt(k))
            except (ValueError, KeyError, TypeError, OverflowError):
                continue
        self.diskteki, self.eksik = [dict(k) for k in self.liste], False
        if atilan := len(ham) - len(self.liste):
            log.warning("%s: %d kayıt bozuk, atlandı", self.yol.name, atilan)
            try:
                yedek = _yedek_yeri(self.yol, self.yol.read_bytes())
                shutil.copyfile(self.yol, yedek)
                log.warning("%s dosyasının aslı %s olarak saklandı", self.yol.name, yedek.name)
            except OSError as hata:
                log.warning("%s saklanamadı: %s", self.yol.name, type(hata).__name__)
        return True

    def _yaz(self, bekle: tuple[float, ...] = BEKLE) -> None:
        if self.eksik:
            raise PermissionError(f"{self.yol.name} okunamadı, üstüne yazılmadı")
        yaz(self.yol, self.liste, bekle)
        self.diskteki = [dict(k) for k in self.liste]

    def _kaydet(self, yeni: list[dict] | None = None) -> None:
        """Listenin yerine `yeni`yi koyar. Yazılamazsa bellekte de olmamış sayılır: "sildim" denen, program yeniden açılınca geri gelmesin."""
        onceki, self.liste = self.liste, self.liste if yeni is None else yeni
        try:
            self._yaz()
        except OSError:
            self.liste = onceki
            raise
        self.degisti()
