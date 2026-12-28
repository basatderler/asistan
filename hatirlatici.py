"""Hatırlatıcılar ve alarmlar. Diskte durur; çalan, kullanıcı kapatana kadar silinmez."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

GUNLER = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def _sade(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").strip().lower()


def zaman_bul(simdi: datetime, saat: str = "", gun: str = "", dakika_sonra: float | None = None) -> datetime:
    """Anlaşılmayan veya geçmiş zamanda, kullanıcıya söylenecek nedenle ValueError."""
    if dakika_sonra:
        if not 0 < dakika_sonra <= 366 * 24 * 60:
            raise ValueError("Süre anlaşılamadı.")
        return simdi + timedelta(minutes=dakika_sonra)
    if not (m := re.fullmatch(r"(\d{1,2})[:.](\d{2})", saat.strip())) or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError("Saat belli değil, kullanıcıya sor.")
    an = simdi.replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
    g = _sade(gun)
    if not g:
        return an if an > simdi else an + timedelta(days=1)
    if g == "yarın":
        an += timedelta(days=1)
    elif g in (adlar := [_sade(x) for x in GUNLER]):
        an += timedelta(days=(adlar.index(g) - simdi.weekday()) % 7)
        an += timedelta(days=0 if an > simdi else 7)
    elif g != "bugün":
        try:
            tarih = datetime.strptime(g, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Gün anlaşılamadı, kullanıcıya sor.") from None
        an = an.replace(year=tarih.year, month=tarih.month, day=tarih.day)
    if an <= simdi:
        raise ValueError("Bu zaman geçmişte kalıyor, kullanıcıya sor.")
    return an


def soyle(an: datetime, simdi: datetime) -> str:
    fark = (an.date() - simdi.date()).days
    gun = {0: "bugün", 1: "yarın"}.get(fark, f"{an:%d.%m.%Y} {GUNLER[an.weekday()]}")
    return f"{gun} {an:%H:%M}"


class Hatirlaticilar:
    def __init__(self, yol: Path, degisti: Callable[[], None] = lambda: None) -> None:
        self.yol, self.degisti = yol, degisti
        try:
            self.liste: list[dict] = [h for h in json.loads(yol.read_text(encoding="utf-8")) if datetime.fromisoformat(h["zaman"]) and h["no"]]
        except (OSError, ValueError, KeyError, TypeError):
            self.liste = []

    def _kaydet(self) -> None:
        self.liste.sort(key=lambda h: h["zaman"])
        self.yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = self.yol.with_suffix(".yeni")  # yarıda kesilirse eski liste kalsın
        gecici.write_text(json.dumps(self.liste, ensure_ascii=False, indent=2), encoding="utf-8")
        gecici.replace(self.yol)
        self.degisti()

    def kur(self, metin: str, alarm: bool = False, **ne_zaman: object) -> dict:
        simdi = datetime.now()
        try:
            an = zaman_bul(simdi, **ne_zaman)
        except ValueError as e:
            return {"hata": str(e)}
        no = max((h["no"] for h in self.liste), default=0) + 1
        self.liste.append({"no": no, "metin": metin.strip()[:200] or ("Alarm" if alarm else "Hatırlatma"), "zaman": an.isoformat(timespec="seconds"), "alarm": alarm, "caliyor": False})
        self._kaydet()
        return {"kuruldu": True, "no": no, "zaman": soyle(an, simdi)}

    def goster(self) -> list[dict]:
        simdi = datetime.now()
        return [{"no": h["no"], "metin": h["metin"], "zaman": soyle(datetime.fromisoformat(h["zaman"]), simdi), "alarm": h["alarm"], "caliyor": h["caliyor"], "gecikti": h.get("gecikti", False)} for h in self.liste]

    def sil(self, no: int | None = None) -> dict:
        """no yoksa: çalan varsa onu susturur, yoksa ve tek kayıt varsa onu siler."""
        if no is None:
            hedef = [h for h in self.liste if h["caliyor"]] or (self.liste if len(self.liste) == 1 else [])
        else:
            hedef = [h for h in self.liste if h["no"] == no]
        if not hedef:
            return {"hata": "Hangisi olduğu belli değil." if self.liste else "Kurulu hatırlatıcı yok.", "kurulu": self.goster()}
        self.liste = [h for h in self.liste if h not in hedef]
        self._kaydet()
        return {"silindi": [h["metin"] for h in hedef]}

    def ertele(self, no: int, dakika: int = 5) -> None:
        for h in self.liste:
            if h["no"] == no:
                h.update(zaman=(datetime.now() + timedelta(minutes=dakika)).isoformat(timespec="seconds"), caliyor=False, gecikti=False)
        self._kaydet()

    def zamani_gelen(self) -> bool:
        """Zamanı gelenleri çalmaya başlatır; yeni çalan varsa True."""
        simdi = datetime.now()
        yeni = [h for h in self.liste if not h["caliyor"] and datetime.fromisoformat(h["zaman"]) <= simdi]
        for h in yeni:
            h.update(caliyor=True, gecikti=simdi - datetime.fromisoformat(h["zaman"]) > timedelta(minutes=2))
        if yeni:
            self._kaydet()
        return bool(yeni)
