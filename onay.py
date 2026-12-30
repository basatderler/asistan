"""Geri dönüşü zor işlerden önce onay. Kararı model vermez: ya kullanıcının kendi sözü ya da düğme."""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable

from bilgisayar import sade

SURE = 120  # saniye
EN_COK_TUR = 3  # sonra gelen 'evet' başka bir soruya olabilir
OLMADI = {"hata", "yapilmadi", "iptal"}  # sonuçta bunlardan biri varsa iş yapılmamıştır
_EVET = re.compile(r"(evet ?){1,2}( ?(sil|silebilirsin|kapat|kapatabilirsin|unut|gonder|gonderebilirsin|bas|yap|ac|acabilirsin|kaydet|kaydedebilirsin|degistir|degistirebilirsin|eminim|lutfen|onayliyorum|efendim))*|onayliyorum( evet)?")


def evet_mi(soz: str) -> bool:
    """Bütün cümle net bir onay mı? 'Evet ama önce...' veya 'tamam' onay değildir."""
    return bool(_EVET.fullmatch(sade(soz)))


_KAPATMA = r"(il)?m(a|am|ayin\w*|adan|asin\w*|ayalim|iyor\w*|ayaca\w*|amali\w*)\b"  # kapatma, kapatmasın, kapatılmasın, kapatmıyorum...
_KAPAT = re.compile(rf"\b(kapat(?!{_KAPATMA})\w*|kapa|kapan(sin|abilir)|(?<!ekrana )(?<!ekrandan )cik|cikis|cikar misin|sonlandir\w*)\b")  # "tam ekrana çık" kapatmak değildir


def kapat_dendi_mi(soz: str, onceki: str = "", hepsi: bool = False) -> bool:
    """Model "Chrome'u küçült" gibi sözleri kapatma sanabiliyor. Süren işte söz boştur, "hangisi?" sorusuna "hepsi" denir: o zaman önceki söze bakılır."""
    return bool(_KAPAT.search(sade(soz)) or (hepsi or not soz.strip()) and _KAPAT.search(sade(onceki)))


_SORU = re.compile(r"\b(misiniz|musunuz|miyim|mi|mu|hangi\w*)\b")
_BASKA = re.compile(r"\b(hayir|hicbiri\w*|vazgec\w*|bosver|bos ver|gerek yok|istemiyorum|kalsin|dur|durdur|iptal|kapatma\w*|kucult\w*|buyut\w*|gizle\w*|goster\w*|ac|acar|yok|olmaz|sakin|istemem)\b")


def kapatma_yaniti_mi(soz: str, soru: str) -> bool:
    """Asistan "kapatayım mı?" veya "hangisini kapatayım?" diye sorduysa kullanıcı "kapat" demeden de yanıtlar: "Evet", "en öndeki"."""
    s, q = sade(soz), sade(soru)
    if not s or not re.search(r"\bkapa[tn]\w*", q) or not _SORU.search(q):
        return False
    return evet_mi(soz) or bool(re.search(r"\bhangi", q)) and len(s.split()) <= 6 and not _BASKA.search(s)


async def bitince(sonuc: dict | Awaitable[dict]) -> dict:
    """Onaylanan iş uzun sürüyorsa başka iş parçacığında yapılır: olay döngüsünü tutmadan beklenir."""
    return sonuc if isinstance(sonuc, dict) else await sonuc


class Onay:
    def __init__(self, degisti: Callable[[], None] = lambda: None) -> None:
        self.degisti, self.bekleyen, self.sayac = degisti, None, 0
        self.dugme_an = self.dusme_an = -SURE  # en son ne zaman düğmeyle onaylandı; ne zaman düştü
        self.dusme = ""  # neden düştü
        self.suruyor = ""  # onaylanan iş şu an yapılıyorsa neyle onaylandığı, "soz" veya "dugme": bitmeden başkası başlamaz
        self.sonuc: dict = {}  # düğmeyle onaylanan son işin sonucu
        self.yapilan = 0  # başlatılan onaylı işlerin sayısı

    def iste(self, ozet: str, dugme: str, yap: Callable[[], dict | Awaitable[dict]], tur: int, ekran: bool = False) -> dict:
        """`ekran`: iş ekranda yapılacak, ekran kapanınca onay da düşer."""
        self.suresi_doldu_mu()
        onceki = self.bekleyen["ozet"] if self.bekleyen and self.bekleyen["ozet"] != ozet else ""
        self.sayac, self.dusme_an = self.sayac + 1, -SURE
        self.bekleyen = {"no": self.sayac, "ozet": ozet, "dugme": dugme, "yap": yap, "tur": tur, "ekran": ekran, "son": time.monotonic() + SURE}
        self.degisti()
        iptal = f" Aynı anda tek onay beklenir: önceki (“{onceki}”) iptal edildi ve yapılmadı; bunu kullanıcıya söyle, gerekiyorsa sonra yeniden iste." if onceki else ""
        return {"yapildi": False, "onay_gerekiyor": ozet, "not": f"Henüz yapılmadı. Tam olarak neyin olacağını söyle ve 'evet' demesini iste. Evet derse onay_ver, vazgeçerse onay_iptal aracını çağır.{iptal}"}

    def goster(self) -> dict | None:
        return {k: self.bekleyen[k] for k in ("no", "ozet", "dugme")} if self.bekleyen else None

    def _al(self) -> dict | None:
        b, self.bekleyen = self.bekleyen, None
        if b:
            self.degisti()
        return b

    def sozle(self, soz: str, tur: int) -> dict | Awaitable[dict]:
        if self.suruyor:
            return {"not": "Onaylanan iş şu an yapılıyor, sonucu birazdan gelecek. Bekle; yapıldı da olmadı da deme."}
        if not self.bekleyen and time.monotonic() - self.dusme_an < 30:
            return {"hata": f"{self.dusme}, onay düştü ve hiçbir şey yapılmadı."}
        if not self.bekleyen and time.monotonic() - self.dugme_an < 30:  # model, düğmeye basıldığını duyunca aracı da çağırabiliyor
            return {"not": "Kullanıcı zaten onayladı ve iş bitti. Yeniden sorma, yeniden yapma.", "sonuc": self.sonuc}
        if not self.bekleyen or time.monotonic() > self.bekleyen["son"] or tur > self.bekleyen["tur"] + EN_COK_TUR:
            self._al()
            return {"hata": "Bekleyen bir onay yok, hiçbir şey yapılmadı. Kullanıcıya yeniden sorma: dosya silinecekse dosya_sil, bilgi silinecekse unut, ekrandaki bir işse tus veya tikla aracını şimdi çağır."}
        if tur <= self.bekleyen["tur"]:
            return {"hata": "Kullanıcı henüz yanıt vermedi. Önce sor ve yanıtını bekle."}
        if not evet_mi(soz):
            return {"hata": "Net bir onay duyulmadı, hiçbir şey yapılmadı. Yalnızca 'evet' demesini veya onay düğmesine basmasını iste."}
        return self._yap(self._al()["yap"], "soz")

    def dugmeyle(self, no: int, kabul: bool) -> dict | Awaitable[dict]:
        if not self.bekleyen or self.bekleyen["no"] != no:
            return {"hata": "Bu onayın süresi dolmuş."}
        if kabul and self.suruyor:
            return {"hata": "Önceki onaylanan iş sürüyor. Bitince yeniden bas."}
        b = self._al()
        return self._yap(b["yap"], "dugme") if kabul else {"iptal": "Vazgeçildi, hiçbir şey yapılmadı."}

    def _yap(self, yap: Callable[[], dict | Awaitable[dict]], neyle: str) -> dict | Awaitable[dict]:
        self.suruyor, self.yapilan = neyle, self.yapilan + 1
        try:
            sonuc = yap()
        except Exception:
            self.suruyor = ""
            raise
        return self._bitti(sonuc, neyle) if isinstance(sonuc, dict) else self._bekle(sonuc, neyle)

    async def _bekle(self, is_: Awaitable[dict], neyle: str) -> dict:
        try:
            return self._bitti(await is_, neyle)
        finally:
            self.suruyor = ""

    def _bitti(self, sonuc: dict, neyle: str) -> dict:
        self.suruyor = ""
        if neyle == "dugme":
            self.yapildi(sonuc)
        return sonuc

    def yapildi(self, sonuc: dict) -> None:
        """Model bu işin sonucunu onay_ver'in yanıtıyla öğrenmedi: aracı yeniden çağırırsa öğrensin, işi yinelemesin."""
        if not OLMADI & sonuc.keys():
            self.dugme_an, self.sonuc = time.monotonic(), sonuc

    def iptal(self) -> dict:
        return {"iptal": "Vazgeçildi, hiçbir şey yapılmadı."} if self._al() or time.monotonic() - self.dusme_an < 30 else {"hata": "Bekleyen bir onay yok."}

    def dusur(self, yalniz_ekran: bool = False) -> None:
        """Kullanıcı durdurdu ya da ekran kapandı: bekleyen iş artık yapılmaz."""
        if self.bekleyen and (self.bekleyen["ekran"] or not yalniz_ekran):
            self._al()
            self.dusme_an, self.dusme = time.monotonic(), "Ekran kapandı" if yalniz_ekran else "Kullanıcı durdurdu, yeniden istemeden bu işi başlatma"

    def suresi_doldu_mu(self) -> None:
        if self.bekleyen and time.monotonic() > self.bekleyen["son"]:
            self._al()
