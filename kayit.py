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
log = logging.getLogger("asistan")


def dene[T](is_: Callable[[], T], bekle: tuple[float, ...] = BEKLE) -> T:
    for sn in bekle:
        try:
            return is_()
        except PermissionError:
            time.sleep(sn)
    return is_()


def bozuk(yol: Path) -> Path:
    return yol.with_name(yol.name + ".bozuk")


def yaz(yol: Path, veri: object, bekle: tuple[float, ...] = BEKLE) -> None:
    """Yazılamazsa OSError çıkar, eski dosya olduğu gibi kalır."""
    metin_yaz(yol, json.dumps(veri, ensure_ascii=False, indent=2), bekle)


def metin_yaz(yol: Path, metin: str, bekle: tuple[float, ...] = BEKLE) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(".yeni")

    def degistir() -> None:
        with gecici.open("w", encoding="utf-8") as f:
            f.write(metin)
            f.flush()
            os.fsync(f.fileno())
        gecici.replace(yol)

    try:
        dene(degistir, bekle)
    except OSError:
        with contextlib.suppress(OSError):
            gecici.unlink()  # yarım kalan geride durmasın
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
    dene(lambda: yol.replace(bozuk(yol)), bekle)
    log.warning("%s bozulmuş, %s olarak saklandı", yol.name, bozuk(yol).name)
    return None


class Liste:
    """Diskteki bir kayıt listesi. Yazılamayan değişiklik bellekte de kalmaz: "sildim" denen, program yeniden açılınca geri gelmesin."""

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
            log.warning("%s: %d kayıt bozuk, atlandı. Dosyanın aslı %s", self.yol.name, atilan, bozuk(self.yol).name)
            try:
                shutil.copyfile(self.yol, bozuk(self.yol))
            except OSError as hata:
                log.warning("%s saklanamadı: %s", self.yol.name, type(hata).__name__)
        return True

    def _yaz(self, bekle: tuple[float, ...] = BEKLE) -> None:
        if self.eksik:
            raise PermissionError(f"{self.yol.name} okunamadı, üstüne yazılmadı")
        yaz(self.yol, self.liste, bekle)
        self.diskteki = [dict(k) for k in self.liste]

    def _kaydet(self) -> None:
        try:
            self._yaz()
        except OSError:
            self.liste = [dict(k) for k in self.diskteki]
            raise
        self.degisti()
