"""Geri dönüşü zor işlerden önce onay. Kararı model vermez: ya kullanıcının kendi sözü ya da düğme."""

from __future__ import annotations

import re
import time
from collections.abc import Callable

from bilgisayar import sade

SURE = 120  # saniye
EN_COK_TUR = 3  # sonra gelen 'evet' başka bir soruya olabilir
_EVET = re.compile(r"(evet ?){1,2}( ?(sil|silebilirsin|kapat|kapatabilirsin|unut|gonder|gonderebilirsin|bas|yap|eminim|lutfen|onayliyorum|efendim))*|onayliyorum( evet)?")


def evet_mi(soz: str) -> bool:
    """Bütün cümle net bir onay mı? 'Evet ama önce...' veya 'tamam' onay değildir."""
    return bool(_EVET.fullmatch(sade(soz)))


_KAPAT = re.compile(r"\b(kapat(?!(ma|mayin|madan)\b)\w*|kapa|kapan(sin|abilir)|cik|cikis|cikar misin|sonlandir\w*)\b")


def kapat_dendi_mi(soz: str, onceki: str = "", hepsi: bool = False) -> bool:
    """Model "Chrome'u küçült" gibi sözleri kapatma sanabiliyor. Süren işte söz boştur, "hangisi?" sorusuna "hepsi" denir: o zaman önceki söze bakılır."""
    return bool(_KAPAT.search(sade(soz)) or (hepsi or not soz.strip()) and _KAPAT.search(sade(onceki)))


_SORU = re.compile(r"\b(misiniz|musunuz|miyim|mi|mu|hangi\w*)\b")
_BASKA = re.compile(r"\b(hayir|hicbiri\w*|vazgec\w*|bosver|bos ver|gerek yok|istemiyorum|kalsin|dur|durdur|iptal|kapatma\w*|kucult\w*|buyut\w*|gizle\w*|goster\w*|ac|acar)\b")


def kapatma_yaniti_mi(soz: str, soru: str) -> bool:
    """Asistan "kapatayım mı?" veya "hangisini kapatayım?" diye sorduysa kullanıcı "kapat" demeden de yanıtlar: "Evet", "en öndeki"."""
    s, q = sade(soz), sade(soru)
    if not s or not re.search(r"\bkapa[tn]\w*", q) or not _SORU.search(q):
        return False
    return evet_mi(soz) or bool(re.search(r"\bhangi", q)) and len(s.split()) <= 6 and not _BASKA.search(s)


class Onay:
    def __init__(self, degisti: Callable[[], None] = lambda: None) -> None:
        self.degisti, self.bekleyen, self.sayac = degisti, None, 0
        self.dugme_an = -SURE  # düğmeyle en son ne zaman onaylandı

    def iste(self, ozet: str, dugme: str, yap: Callable[[], dict], tur: int) -> dict:
        self.sayac += 1
        self.bekleyen = {"no": self.sayac, "ozet": ozet, "dugme": dugme, "yap": yap, "tur": tur, "son": time.monotonic() + SURE}
        self.degisti()
        return {"yapildi": False, "onay_gerekiyor": ozet, "not": "Henüz yapılmadı. Tam olarak neyin olacağını söyle ve 'evet' demesini iste. Evet derse onay_ver, vazgeçerse onay_iptal aracını çağır."}

    def goster(self) -> dict | None:
        return {k: self.bekleyen[k] for k in ("no", "ozet", "dugme")} if self.bekleyen else None

    def _al(self) -> dict | None:
        b, self.bekleyen = self.bekleyen, None
        if b:
            self.degisti()
        return b

    def sozle(self, soz: str, tur: int) -> dict:
        if not self.bekleyen and time.monotonic() - self.dugme_an < 30:  # model, düğmeye basıldığını duyunca aracı da çağırabiliyor
            return {"not": "Kullanıcı düğmeyle zaten onayladı ve iş yapıldı. Yeniden sorma, olmadı deme."}
        if not self.bekleyen or time.monotonic() > self.bekleyen["son"] or tur > self.bekleyen["tur"] + EN_COK_TUR:
            self._al()
            return {"hata": "Bekleyen bir onay yok, hiçbir şey yapılmadı. Kullanıcıya yeniden sorma: dosya silinecekse dosya_sil, bilgi silinecekse unut, ekrandaki bir işse tus veya tikla aracını şimdi çağır."}
        if tur <= self.bekleyen["tur"]:
            return {"hata": "Kullanıcı henüz yanıt vermedi. Önce sor ve yanıtını bekle."}
        if not evet_mi(soz):
            return {"hata": "Net bir onay duyulmadı, hiçbir şey yapılmadı. Yalnızca 'evet' demesini veya penceredeki düğmeye basmasını iste."}
        return self._al()["yap"]()

    def dugmeyle(self, no: int, kabul: bool) -> dict:
        if not self.bekleyen or self.bekleyen["no"] != no:
            return {"hata": "Bu onayın süresi dolmuş."}
        b = self._al()
        if not kabul:
            return {"iptal": "Vazgeçildi, hiçbir şey yapılmadı."}
        sonuc = b["yap"]()
        if "hata" not in sonuc:
            self.dugme_an = time.monotonic()
        return sonuc

    def iptal(self) -> dict:
        return {"iptal": "Vazgeçildi, hiçbir şey yapılmadı."} if self._al() else {"hata": "Bekleyen bir onay yok."}

    def suresi_doldu_mu(self) -> None:
        if self.bekleyen and time.monotonic() > self.bekleyen["son"]:
            self._al()
