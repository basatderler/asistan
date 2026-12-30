"""Hatırlatıcılar ve alarmlar. Diskte durur; çalan, kullanıcı kapatana kadar silinmez. Tekrarlayan, kapatılınca sıradaki zamanına geçer."""

from __future__ import annotations

import contextlib
import logging
import re
from calendar import monthrange
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import kayit

GUNLER = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
TEKRARLAR = {  # o gün çalar mı? `asil`: dizinin kurulduğu zaman
    "her_gun": lambda an, asil: True,
    "hafta_ici": lambda an, asil: an.weekday() < 5,
    "hafta_sonu": lambda an, asil: an.weekday() > 4,
    "her_hafta": lambda an, asil: an.weekday() == asil.weekday(),
    "her_ay": lambda an, asil: an.day == min(asil.day, monthrange(an.year, an.month)[1]),  # 31'i olmayan ayda son gün
}
log = logging.getLogger("asistan")


def _sade(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").strip().lower()


def zaman_bul(simdi: datetime, saat: str = "", gun: str = "", dakika_sonra: float | None = None, tekrar: str = "") -> datetime:
    """Anlaşılmayan veya geçmiş zamanda, kullanıcıya söylenecek nedenle ValueError. Tekrarlayanda geçmiş olabilir: gün oradan alınır, sıradaki zamanı `sonraki` bulur."""
    if tekrar and dakika_sonra:
        raise ValueError("Tekrarlayan, dakika_sonra ile kurulamaz; saat gerekir. Saat belli değilse kullanıcıya sor.")
    if tekrar in ("her_hafta", "her_ay") and not gun:
        raise ValueError("Hangi gün olduğu belli değil, kullanıcıya sor.")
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
    if an <= simdi and not tekrar:
        raise ValueError("Bu zaman geçmişte kalıyor, kullanıcıya sor.")
    return an


def soyle(an: datetime, simdi: datetime) -> str:
    fark = (an.date() - simdi.date()).days
    gun = {0: "bugün", 1: "yarın"}.get(fark, f"{an:%d.%m.%Y} {GUNLER[an.weekday()]}")
    return f"{gun} {an:%H:%M}"


def sonraki(h: dict, sonra: datetime) -> datetime:
    """Tekrarlayan kaydın `sonra`dan sonraki ilk zamanı. Erteleme yalnızca `zaman`ı değiştirdiği için hep `asil`dan hesaplanır."""
    asil = datetime.fromisoformat(h["asil"])
    an = sonra.replace(hour=asil.hour, minute=asil.minute, second=0, microsecond=0)
    while an <= sonra or not TEKRARLAR[h["tekrar"]](an, asil):
        an += timedelta(days=1)
    return an


def tekrar_soyle(h: dict) -> str:
    """Ertelenmişse asıl saati de söyler: "bugün 07:05" yanında "her gün 07:00"."""
    asil = datetime.fromisoformat(h["asil"])
    saat = f" {asil:%H:%M}" if datetime.fromisoformat(h.get("zaman", h["asil"])).time() != asil.time() else ""
    ek = {10: "u", 20: "si", 30: "u"}.get(asil.day) or ("", "i", "si", "ü", "ü", "i", "sı", "si", "i", "u")[asil.day % 10]
    return {"her_gun": "her gün", "hafta_ici": "hafta içi her gün", "hafta_sonu": "hafta sonu her gün", "her_hafta": f"her {GUNLER[asil.weekday()]}", "her_ay": f"her ayın {asil.day}'{ek}"}[h["tekrar"]] + saat


class Hatirlaticilar(kayit.Liste):
    def duzelt(self, k: dict) -> dict:
        if datetime.fromisoformat(k["zaman"]).tzinfo:  # yerel saatle karşılaştırılamaz: bütün alarmları durdururdu
            raise ValueError("saat dilimi")
        h = {**k, "no": int(k["no"]), "metin": str(k.get("metin") or "Hatırlatma"), "alarm": k.get("alarm") is True, "caliyor": False}  # çalarken kapandıysa yeniden çalmaya başlar
        if h.get("tekrar") not in [*TEKRARLAR]:
            h.pop("tekrar", None)
        else:
            try:
                datetime.fromisoformat(h["asil"])
            except (ValueError, KeyError, TypeError):
                h["asil"] = h["zaman"]
        return h

    def _sirala(self, liste: list[dict]) -> list[dict]:
        return sorted(liste, key=lambda h: h["zaman"])  # yerinde sıralanırken başka iş parçacığı listeyi boş görür

    def _kaydet(self, yeni: list[dict] | None = None) -> None:
        super()._kaydet(self._sirala(self.liste if yeni is None else yeni))

    def _sustu(self) -> None:
        """Susan alarm diske yazılamasa da susar: `zamani_gelen` her turda yeniden yazmayı dener."""
        self.liste = self._sirala(self.liste)
        with contextlib.suppress(OSError):
            self._yaz()
        self.degisti()

    def kur(self, metin: str, alarm: bool = False, tekrar: str = "", **ne_zaman: object) -> dict:
        simdi = datetime.now()
        if tekrar and tekrar not in TEKRARLAR:
            return {"hata": "Böyle bir tekrar kurulamaz. Yalnızca her gün, hafta içi, hafta sonu, haftada bir veya ayda bir olabilir. Kullanıcıya söyle."}
        try:
            an = zaman_bul(simdi, tekrar=tekrar, **ne_zaman)
        except ValueError as e:
            return {"hata": str(e)}
        no = max((h["no"] for h in self.liste), default=0) + 1
        h = {"no": no, "metin": metin.strip()[:200] or ("Alarm" if alarm else "Hatırlatma"), "zaman": an.isoformat(timespec="seconds"), "alarm": alarm, "caliyor": False}
        if tekrar:
            h.update(tekrar=tekrar, asil=h["zaman"])
            an = sonraki(h, max(simdi, an - timedelta(seconds=1)))
            h["zaman"] = an.isoformat(timespec="seconds")
        self._kaydet([*self.liste, h])
        return {"kuruldu": True, "no": no, "zaman": soyle(an, simdi), **({"tekrar": tekrar_soyle(h)} if tekrar else {})}

    def goster(self) -> list[dict]:
        simdi = datetime.now()
        return [
            {"no": h["no"], "metin": h["metin"], "zaman": soyle(datetime.fromisoformat(h["zaman"]), simdi), "an": h["zaman"], **({"tekrar": tekrar_soyle(h)} if h.get("tekrar") else {}), "alarm": h["alarm"], "caliyor": h["caliyor"], "gecikti": h.get("gecikti", False)}
            for h in self.liste
        ]

    def sustur(self, no: int | None = None) -> dict:
        """Yalnızca çalanlara dokunur: tek seferlik silinir, tekrarlayan sıradaki zamanına geçer."""
        calan = [h for h in self.liste if h["caliyor"] and no in (None, h["no"])]
        if not calan:
            return {"hata": "Şu an çalan yok."}
        simdi = datetime.now()
        silinen, suren = [h for h in calan if not h.get("tekrar")], [h for h in calan if h.get("tekrar")]
        self.liste = [h for h in self.liste if h not in silinen]
        for h in suren:
            h.update(zaman=sonraki(h, simdi).isoformat(timespec="seconds"), caliyor=False, gecikti=False)
        self._sustu()
        sonuc: dict = {"silindi": [h["metin"] for h in silinen]} if silinen else {}
        if suren:
            sonuc["susturuldu"] = [{"no": h["no"], "metin": h["metin"], "tekrar": tekrar_soyle(h), "siradaki": soyle(datetime.fromisoformat(h["zaman"]), simdi)} for h in suren]
            sonuc["not"] = "Susturulanlar silinmedi, sıradaki zamanında yine çalacak. Kullanıcı bir daha hiç çalmasın dediyse no ve tamamen=true ile yeniden çağır."
        return sonuc

    def sil(self, no: int | None = None, tamamen: bool = False) -> dict:
        """Çalanı, `tamamen` denmedikçe yalnızca susturur. no yoksa: çalan, yoksa tek kayıt."""
        calan = [h for h in self.liste if h["caliyor"] and no in (None, h["no"])]
        if calan and not tamamen:
            return self.sustur(no)
        hedef = [h for h in self.liste if h["no"] == no] if no is not None else calan or self.liste
        if len(hedef) != 1:
            return {"hata": ("" if calan else "Şu an çalan yok. ") + "Hangisi olduğu belli değil, hiçbir şey silinmedi." if self.liste else "Kurulu hatırlatıcı yok.", "kurulu": self.goster()}
        h = hedef[0]
        if h["caliyor"] and not h.get("tekrar"):
            return self.sustur(h["no"])
        if h.get("tekrar") and not tamamen:  # az önce susan alarm için "kapat" denmiş olabilir: yarınki sessizce yok olmasın
            return {"hata": "Şu an çalmıyor ve tekrarlıyor, silinmedi. Kullanıcı bir daha hiç çalmasın dediyse no ve tamamen=true ile yeniden çağır, demediyse önce sor.", "kurulu": self.goster()}
        self._kaydet([x for x in self.liste if x is not h])
        return {"silindi": [h["metin"]], **({"not": f"Tekrarlayan ({tekrar_soyle(h)}) tamamen silindi, bir daha çalmayacak."} if h.get("tekrar") else {})}

    def ertele(self, no: int, dakika: int = 5) -> None:
        simdi = datetime.now()
        for h in self.liste:
            if h["no"] == no:
                an = simdi + timedelta(minutes=dakika)
                if h.get("tekrar"):
                    an = min(an, sonraki(h, simdi))  # ertelenen, sıradaki asıl saatin üstünden atlamasın
                h.update(zaman=an.isoformat(timespec="seconds"), caliyor=False, gecikti=False)
        self._sustu()

    def zamani_gelen(self) -> bool:
        """Zamanı gelenleri çalmaya başlatır; yeni çalan varsa True. Tekrarlayanın kaçan zamanlarından yalnızca sonuncusu çalar."""
        simdi, yeni, duzeldi = datetime.now(), False, False
        for h in self.liste:
            an = eski = datetime.fromisoformat(h["zaman"])
            if h.get("tekrar") and not h["caliyor"]:
                s = sonraki(h, max(simdi, datetime.fromisoformat(h["asil"]) - timedelta(seconds=1)))
                if an > sonraki(h, s):  # bilgisayarın saati ileri gidip düzelmiş. Tek seferlik fark sayılmaz: az önce susan yeniden çalmasın
                    an = eski = s
                    h["zaman"], duzeldi = s.isoformat(timespec="seconds"), True
            while h.get("tekrar") and an <= simdi and (s := sonraki(h, an)) <= simdi:
                an = s
            if an <= simdi and (not h["caliyor"] or an != eski):  # dünkü kapatılmadıysa bugünkü yeniden çalar
                h.update(zaman=an.isoformat(timespec="seconds"), caliyor=True, gecikti=simdi - an > timedelta(minutes=2))
                yeni = True
        if yeni or duzeldi:
            self.liste = self._sirala(self.liste)
        if self.liste != self.diskteki:  # alarm kaydı beklemez: yazılamazsa sonraki turda yeniden denenir
            try:
                self._yaz(())
            except OSError as hata:
                if yeni:
                    log.warning("Çalan alarm kaydedilemedi, yeniden denenecek: %s", type(hata).__name__)
        if yeni or duzeldi:
            self.degisti()
        return yeni
