"""Kullanıcı hakkında kalıcı bilgiler ve işleri nasıl istediği. Yalnızca bu bilgisayarda durur, pencereden görülüp silinebilir."""

from __future__ import annotations

import contextlib
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import kayit
from bilgisayar import sade

EN_COK = 100
TURLER = ("bilgi", "kural", "oneri")  # hakkında bildikleri, işleri nasıl istediği, fark edilip henüz onaylanmamış alışkanlık
GIZLI = "***"  # günlükte gizli bilginin yerine yazılan
SUNUM = 3  # bir öneri en çok bu kadar konuşmada sorulur, sonra yalnızca pencerede durur


def gizli_mi(bilgi: str) -> bool:
    """Şifre, kart veya kimlik numarasına benziyor mu? Telefon numarası serbest."""
    return bool(re.search(r"\b(sifre\w*|parola\w*|pin|cvv|cvc)\b", sade(bilgi))) or numara_gizli_mi(bilgi)


def numara_gizli_mi(bilgi: str) -> bool:
    sayilar = [re.sub(r"\D", "", s) for s in re.findall(r"\d[\d .-]{8,}\d", bilgi)]
    return any(len(s) >= 13 or (len(s) == 11 and s[0] != "0") for s in sayilar)


class Hafiza(kayit.Liste):
    def __init__(self, yol: Path, degisti: Callable[[], None] = lambda: None) -> None:
        super().__init__(yol, degisti)
        self.oneri_istenmedi: Callable[[], None] = lambda: None  # aynı konuşmalardan yeniden önerilmesin
        self.gunluk: Path | None = None  # konuşma günlüğü: her şey unutulunca o da silinir

    def duzelt(self, k: dict) -> dict:
        return {"no": int(k["no"]), "bilgi": str(k["bilgi"]), "tarih": str(k.get("tarih", "")), "tur": k["tur"] if k.get("tur") in TURLER else "bilgi", **({"sunum": int(k["sunum"])} if "sunum" in k else {})}

    def olan(self, tur: str) -> list[dict]:
        return [h for h in self.liste if h["tur"] == tur]

    def ekle(self, bilgi: str, yerine: int | None = None, tur: str = "bilgi") -> dict:
        bilgi = " ".join(bilgi.split())[:300]
        if not bilgi:
            return {"hata": "Neyi aklında tutacağın belli değil."}
        if gizli_mi(bilgi):
            return {"hata": "Şifre, kart ve kimlik numarası kaydedilmez. Kullanıcıya bunu söyle."}
        if ayni := next((h for h in self.liste if sade(h["bilgi"]) == sade(bilgi)), None):
            if tur in (ayni["tur"], "oneri"):
                return {"not": "Bunu zaten biliyordun."}
            yerine = ayni["no"]
        # Onaylanan öneri kural olur. Bir bilginin üstüne kural, kuralın üstüne bilgi yazılmaz
        if eski := next((h for h in self.liste if h["no"] == yerine and (h["tur"] in (tur, "oneri") or h is ayni)), None):
            no = eski["no"]
        elif len(self.liste) >= EN_COK:
            return {"hata": "Hafıza dolu. Pencereden eskileri silmesini söyle."}
        else:
            no = max((h["no"] for h in self.liste), default=0) + 1
        k = {"no": no, "bilgi": bilgi, "tarih": f"{datetime.now():%d.%m.%Y}", "tur": tur}
        self._kaydet([k if h is eski else h for h in self.liste] if eski else [*self.liste, k])
        return {"kaydedildi": bilgi}

    def kabul(self, no: int | None) -> dict:
        """Önerilen alışkanlık artık kuraldır."""
        if not (h := next((h for h in self.olan("oneri") if h["no"] == no), None)):
            return {"hata": "Böyle bir öneri yok."}
        return self.ekle(h["bilgi"], no, "kural")

    def sorulacak(self) -> dict | None:
        return next((h for h in self.olan("oneri") if h.get("sunum", 0) < SUNUM), None)

    def soruldu(self) -> None:
        """Bir konuşma bitti: sorulacak öneri o konuşmada modelin önündeydi."""
        if h := self.sorulacak():
            with contextlib.suppress(OSError):  # sayılamadıysa bir kez daha sorulur
                self._kaydet([{**x, "sunum": x.get("sunum", 0) + 1} if x is h else x for x in self.liste])

    def sil(self, no: int | None) -> dict:
        silinen = next((h for h in self.liste if h["no"] == no), None)
        if not silinen:
            return {"hata": "Böyle bir bilgi kayıtlı değil."}
        self._kaydet([h for h in self.liste if h["no"] != no])
        if silinen["tur"] == "oneri":
            self.oneri_istenmedi()
        return {"unutuldu": silinen["bilgi"]}

    def hepsini_sil(self) -> dict:
        adet = len(self.liste)
        self._kaydet([])
        self.oneri_istenmedi()
        try:
            for y in (*kayit.yedekler(self.yol), *((kayit.gecici(self.gunluk), self.gunluk) if self.gunluk else ())):
                kayit.dene(lambda y=y: y.unlink(missing_ok=True))
        except OSError:
            return {"hepsi": True, "unutuldu": f"{adet} bilginin hepsi, ama eski konuşmaların günlüğü şu an silinemedi", "not": "Kullanıcıya bunu söyle, biraz sonra yeniden istesin."}
        return {"hepsi": True, "unutuldu": f"{adet} bilginin hepsi ve eski konuşmalar"}
