"""Kullanıcı hakkında kalıcı bilgiler. Yalnızca bu bilgisayarda durur, pencereden görülüp silinebilir."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from bilgisayar import sade

EN_COK = 100


def gizli_mi(bilgi: str) -> bool:
    """Şifre, kart veya kimlik numarasına benziyor mu? Telefon numarası serbest."""
    return bool(re.search(r"\b(sifre\w*|parola\w*|pin|cvv|cvc)\b", sade(bilgi))) or numara_gizli_mi(bilgi)


def numara_gizli_mi(bilgi: str) -> bool:
    sayilar = [re.sub(r"\D", "", s) for s in re.findall(r"\d[\d .-]{8,}\d", bilgi)]
    return any(len(s) >= 13 or (len(s) == 11 and s[0] != "0") for s in sayilar)


class Hafiza:
    def __init__(self, yol: Path, degisti: Callable[[], None] = lambda: None) -> None:
        self.yol, self.degisti = yol, degisti
        try:
            self.liste: list[dict] = [{"no": int(h["no"]), "bilgi": str(h["bilgi"]), "tarih": str(h["tarih"])} for h in json.loads(yol.read_text(encoding="utf-8"))]
        except (OSError, ValueError, KeyError, TypeError):
            self.liste = []

    def _kaydet(self) -> None:
        self.yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = self.yol.with_suffix(".yeni")
        gecici.write_text(json.dumps(self.liste, ensure_ascii=False, indent=2), encoding="utf-8")
        gecici.replace(self.yol)
        self.degisti()

    def ekle(self, bilgi: str, yerine: int | None = None) -> dict:
        bilgi = " ".join(bilgi.split())[:300]
        if not bilgi:
            return {"hata": "Neyi aklında tutacağın belli değil."}
        if gizli_mi(bilgi):
            return {"hata": "Şifre, kart ve kimlik numarası kaydedilmez. Kullanıcıya bunu söyle."}
        if any(sade(h["bilgi"]) == sade(bilgi) for h in self.liste):
            return {"not": "Bunu zaten biliyordun."}
        if eski := next((h for h in self.liste if h["no"] == yerine), None):
            eski.update(bilgi=bilgi, tarih=f"{datetime.now():%d.%m.%Y}")
        elif len(self.liste) >= EN_COK:
            return {"hata": "Hafıza dolu. Pencereden eskileri silmesini söyle."}
        else:
            self.liste.append({"no": max((h["no"] for h in self.liste), default=0) + 1, "bilgi": bilgi, "tarih": f"{datetime.now():%d.%m.%Y}"})
        self._kaydet()
        return {"kaydedildi": bilgi}

    def sil(self, no: int | None) -> dict:
        silinen = [h["bilgi"] for h in self.liste if h["no"] == no]
        if not silinen:
            return {"hata": "Böyle bir bilgi kayıtlı değil."}
        self.liste = [h for h in self.liste if h["no"] != no]
        self._kaydet()
        return {"unutuldu": silinen[0]}

    def hepsini_sil(self) -> dict:
        adet, self.liste = len(self.liste), []
        self._kaydet()
        return {"unutuldu": f"{adet} bilginin hepsi"}
