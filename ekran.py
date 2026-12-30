"""Ekranı görüp fare ve klavyeyi kullanma.

Model yalnızca ister. Basılacak yerde ne olduğu Windows'a (UI Automation) burada sorulur: Gönder, Sil, Öde gibi
düğmelere onaysız basılmaz, şifre kutusuna, uçbirime ve Asistan'ın kendi penceresine hiç dokunulmaz.
Fareyi veya klavyeyi kullanan kişi her zaman önceliklidir; iki kez Esc her şeyi durdurur.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes as w
from dataclasses import dataclass
from functools import reduce

import bilgisayar
import dosyalar
from bilgisayar import program, sade
from hafiza import numara_gizli_mi
from hazirlik import Guc, Hazirlik

log = logging.getLogger("asistan")

GENISLIK = 1280  # gönderilen görüntünün eni: ölçümde 1920'den kötü değildi, yarı boyutta
EN_COK_ADIM = 40  # bir işte
BOSTA_SN = 120  # bu kadar işlem olmazsa ekran kapanır
EL_SN = 1.2  # kullanıcı fareyi veya klavyeyi bırakalı bu kadar olmadan işlem yapma
ONAY_SN = 8  # onaylanan iş bu sürede bitmezse yapılmaz

_KRITIK = re.compile(
    r"\b(gonder|send|sil|delete|kaldir|remove|bosalt|empty|uninstall|sifirla|reset|ode|odeme yap|pay|satin al|buy|purchase|siparis ver|siparisi (ver|onayla)|order|checkout|havale|transfer|submit|(hemen|simdi) al|yorum yap"
    r"|(odeme|siparis|satin alma|alisveris|islem|basvuru|rezervasyon|kayd|kayit)\w* tamamla|^tamamla$"
    r"|paylas|share|yayinla|publish|post|tweetle|onayla|onayliyorum|confirm|kabul|accept|agree|imzala|abone ol|subscribe|kaydol|uye ol|sign up)\b"
)
_YANIT = re.compile(r"\b(yanitla|cevapla|reply)\b")  # yazılmış yanıtı gönderebilir, yalnızca yanıt kutusunu da açabilir
_ODEME = re.compile(r"\b(ode|odeme yap|(odemeyi|siparisi) (yap|tamamla|onayla)|satin al|pay|buy|checkout|havale|transfer)\b")
_ARAMA = re.compile(r"\b(ara|arama\w*|arayin|aradig\w*|ariyor\w*|search|bul|find)\b")
_OUTLOOK = re.compile(r"\b(outlook|olk)\b")
_ESIT = re.compile(r"\b(kare\w*|daire\w*|cember\w*|square|circle)\b")
_COP = re.compile(r"\b(geri donusum|recycle bin|cop kutusu|trash)\b")
_MESAJ = re.compile(r"\b(whatsapp|telegram|messenger|instagram|discord|slack|teams|signal)\b")
_MESAJ_KUTUSU = re.compile(r"\b(mesaj\w*|message|ileti\w*|yanit\w*|reply|yorum\w*|comment|sohbet|chat)\b")
_KOMUT = re.compile(r"\b(cmd|powershell|pwsh|wscript|cscript|mshta|rundll32|regsvr32|msiexec|wsl)\b|\.(exe|bat|cmd|ps1|vbs|msi|lnk)\b", re.I)
UCBIRIM = {"windowsterminal.exe", "openconsole.exe", "conhost.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "powershell_ise.exe", "mintty.exe", "wsl.exe", "regedit.exe", "mmc.exe"}
KABUK = {"explorer.exe", "searchhost.exe", "startmenuexperiencehost.exe", "searchapp.exe"}
BASLAT = KABUK - {"explorer.exe"}  # başka yere tıklanınca kapananlar
PROGRAM = set("exe msi bat cmd ps1 vbs js scr lnk reg hta jar iso".split())  # açılınca çalışan dosyaların uzantıları
# Delete burada yalnızca seçili şekli, hücreyi veya yazıyı siler, Ctrl+Z geri getirir: onay gerekmez
GERI_ALINIR = {"mspaint.exe", "paintdotnet.exe", "winword.exe", "excel.exe", "powerpnt.exe", "notepad.exe"}
KUTU, BELGE, OGE = 50004, 50030, 50007  # UI Automation türleri: Edit, Document, ListItem
YAZI = (KUTU, BELGE)
DUGME = (50000, 50005, 50011, 50031)  # Button, Hyperlink, MenuItem, SplitButton
ADLI = (*DUGME, 50002, OGE, 50013, 50019, 50024)  # CheckBox, ListItem, RadioButton, TabItem, TreeItem
_SEKIL = re.compile(r"\b(kare|daire|cember|dikdortgen|oval|elips|ucgen|cizgi|yildiz|ok|sekil|ciz\w*)")
TUVAL = {"mspaint.exe": "image"}  # çizim alanının UI Automation kimliği
YAKIN = 0.08  # ada göre düzeltme en çok ekran eninin bu kadarı uzağa gider
_DOLGU = {"dugme", "dugmesi", "buton", "butonu", "arac", "araci", "simge", "simgesi", "ikon", "ikonu", "sekil", "sekli", "secenegi", "sekmesi", "menusu", "ve"}
_ES = {"kare": "dikdortgen", "daire": "oval", "cember": "oval", "elips": "oval", "yuvarlak": "oval"}  # Paint'teki adları

TUSLAR = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "return": 0x0D, "del": 0x2E, "control": 0x11, "bosluk": 0x20, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "sol": 0x25, "left": 0x25, "yukari": 0x26, "up": 0x26, "sag": 0x27, "right": 0x27, "asagi": 0x28, "down": 0x28,
    **{f"f{i}": 0x6F + i for i in range(1, 12)}, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"},
}  # fmt: skip
UZATILMIS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E}

SECILI = "Yeni çizilen şekil seçili kalır ve renk değişince o da boyanır: rengi değiştirmeden önce çizim alanında boş bir yere bir kez tıkla. Esc kullanma, şekli siler."
KAPALI = "Ekran kapalı, bu işlem yapılmadı. Önce ekran_ac aracını çağır, gelen görüntüye bakıp yeniden yap. Olmadan “yaptım” deme."
SATIR_SONU = "Burada satır sonu Enter yerine geçebilir, yazılmadı. Tek satır olarak yaz; Enter gerekiyorsa tus aracını kullan."
BASLAT_OZET = "Pencereye tıklamak Başlat'ı kapatır: sözle veya telefondan “evet” deyin."
BASLAT_NOT = "“Evet”i sözle ya da telefondan iste, penceredeki düğmeyi önerme. Uygulama açmak içinse Enter'a gerek yok: onay_iptal ile vazgeçip uygulama_ac aracını kullan."
SIFRE = "Burası şifre kutusu. Şifreyi yalnızca kullanıcı yazar; ona söyle ve bekle."
YAPILAMADI = {"hata": "Ekran zamanında yanıt vermedi, hiçbir şeye basılmadı. Yeniden bakıp gerekirse yeniden onay iste."}
ARAYA_GIRDI = {"yapilmadi": "Kullanıcı bu sırada fareyi veya klavyeyi kendisi kullandı. Yeni görüntüye bak ve kaldığın yerden sürdür."}


@dataclass(frozen=True)
class Nesne:
    """Ekranın bir noktasında veya odakta duran şey, Windows'un söylediği haliyle."""

    ad: str = ""
    tur: int = 0
    sifre: bool = False
    surec: str = ""  # program dosyası, küçük harf
    pencere: int = 0
    baslik: str = ""
    deger: str = ""  # Gezgin'in veya Başlat aramasının yazı kutusunda yazan
    oge: str = ""  # Gezgin'deki dosya veya klasörün adı


class Karisti(Exception):
    """Kullanıcı fareyi aldı."""


class Durdu(Exception):
    """Durdurma istendi."""


# -- denetim ------------------------------------------------------------------------------


def kritik(*adlar: str, desen: re.Pattern = _KRITIK) -> str:
    """Geri dönüşü zor bir işin adı: ilk uyan. Uzun yazı düğme adı değil, içeriktir."""
    return next((a for a in adlar if len(a) <= 60 and desen.search(sade(a))), "")


def _icinde(t: tuple[int, int, int, int, str], x: int, y: int, pay: int = 0) -> bool:
    return t[0] - pay <= x <= t[2] + pay and t[1] - pay <= y <= t[3] + pay


def _sozler(ad: str) -> set[str]:
    return {k for k in sade(ad).split() if k not in _DOLGU}


def ad_puani(ad: str, hedef: str) -> int:
    """Düğmenin adı hedefte bütünüyle geçiyorsa kaç sözcük olduğu, geçmiyorsa 0."""
    k = _sozler(ad)
    return len(k) if k <= _sozler(hedef) else 0


def adla_bul(hedef: str, burada: str, x: int, y: int, adlilar: list[tuple[str, int, int]], sinir: float) -> tuple[int, int] | None:
    """Model küçük ve bitişik düğmelerde yanına basabiliyor. Basılacak yerdekinin adı tutmuyorsa yakındaki, adı tutan düğmenin ortası."""
    es = " ".join(_ES.get(k, k) for k in sade(hedef).split())
    for aranan in dict.fromkeys((hedef, es)):
        yakin = [(-ad_puani(ad, aranan), abs(ax - x) + abs(ay - y), ax, ay) for ad, ax, ay in adlilar if abs(ax - x) + abs(ay - y) <= sinir]
        en_iyi = min(yakin, default=(0, 0, 0, 0))
        if (var := ad_puani(burada, aranan)) or en_iyi[0]:
            return en_iyi[2:] if -en_iyi[0] > var else None
    return None


def _ayni_yer(a: tuple[Nesne, tuple[int, int], str], b: tuple[Nesne, tuple[int, int], str]) -> bool:
    """Sayaç gibi değişen sayılara ve birkaç piksellik kaymaya takılmaz."""
    ad = lambda n: re.sub(r"\d+", "", n.ad)  # noqa: E731
    return (ad(a[0]), a[0].pencere, a[0].oge) == (ad(b[0]), b[0].pencere, b[0].oge) and abs(a[1][0] - b[1][0]) + abs(a[1][1] - b[1][1]) <= 12


def engel(n: Nesne) -> str:
    if n.surec in UCBIRIM or n.surec == "explorer.exe" and sade(n.baslik) in ("calistir", "run") or "terminal" in sade(n.ad).split():
        return "Komut satırında, Çalıştır penceresinde ve sistem araçlarında tıklanamaz ve yazılamaz. İşin başka bir penceredeyse önce onun görünen bir yerine veya görev çubuğundaki simgesine tıkla. İstenen pencereyi kapatmaksa pencere_kapat aracını çağır; başka bir şeyse kullanıcıya bunu kendisinin yapması gerektiğini söyle."
    return ""


def yazi_engeli(n: Nesne, metin: str) -> str:
    if n.tur in DUGME:
        return "Burası yazı kutusu değil. Önce kutuya tıkla veya x ve y ver."
    if n.sifre:
        return SIFRE
    if numara_gizli_mi(metin):
        return "Kart ve kimlik numarası yazılmaz. Kullanıcıya kendisinin yazmasını söyle."
    if n.surec in KABUK and _KOMUT.search(metin) or re.match(r"\s*(javascript|data|file|vbscript):", metin, re.I):
        return "Bu yazı bir komut çalıştırabilir, yazılmadı. Uygulama açmak için uygulama_ac aracını kullan."
    return ""


def tus_coz(tuslar: str) -> list[int]:
    """'ctrl+s' -> tuş kodları. Bilinmeyen veya izin verilmeyen birleşim için boş."""
    kodlar = [TUSLAR.get(sade(t) or t.strip(), 0) for t in tuslar.lower().split("+")]
    degistiren = kodlar[:-1]
    if not all(kodlar) or kodlar[-1] in (0x10, 0x11, 0x12) or any(k not in (0x10, 0x11, 0x12) for k in degistiren):
        return []
    if 0x11 in degistiren and (0x12 in degistiren or 0x10 in degistiren and kodlar[-1] in map(ord, "IJCK")):
        return []  # ctrl+alt: sistem kısayolları; ctrl+shift+i/j/c/k: tarayıcının geliştirici konsolu
    return [] if 0x10 in degistiren and kodlar[-1] == 0x2E else kodlar  # shift+delete kalıcı siler


def _uzanti(ad: str) -> str:
    return os.path.splitext(ad.strip())[1][1:].lower()


def _indirilen_bilinir_mi(ad: str) -> bool:
    """İndirilenler'deki klasör veya belge mi? Windows uzantıyı gizliyor olabilir: önce diskteki adına bakılır."""
    try:
        olan = [y for y in dosyalar.klasorler()["İndirilenler"].iterdir() if ad in (y.name, y.stem)]
        return all(y.is_dir() or _uzanti(y.name) in dosyalar.ACILIR for y in olan) if olan else _uzanti(ad) in dosyalar.ACILIR
    except (OSError, KeyError):
        return _uzanti(ad) in dosyalar.ACILIR


def acma_onayi(n: Nesne, hedef: str = "") -> str:
    """Gezgin'de açılacak şey bir program olabilir mi? Ad okunamadıysa modelin söylediğine bakılır."""
    if n.surec != "explorer.exe":
        return ""
    indirilen = n.oge and {"indirilenler", "downloads"} & set(sade(n.baslik).split())
    if any(_uzanti(a) in PROGRAM for a in ([n.oge] if n.oge else hedef.split())) or indirilen and not _indirilen_bilinir_mi(n.oge):
        return f"“{(n.oge or hedef)[:80]}” açılacak ({n.baslik[:60]}). Program olabilir."
    return ""


def odeme_dugmesi(n: Nesne, dugmeler: Callable[[], list[str]]) -> str:
    """Tarayıcıda arama dışındaki bir kutuda Enter, sayfadaki ödeme düğmesi yerine geçebilir: o düğmenin adı."""
    if n.tur != KUTU or n.surec.removesuffix(".exe") not in bilgisayar.TARAYICI or _ARAMA.search(sade(n.ad)):
        return ""
    return kritik(*dugmeler(), desen=_ODEME)


def tus_onayi(n: Nesne, kodlar: list[int], dugmeler: Callable[[], list[str]] = list) -> str:
    """Bu tuş bir şey gönderebilir, silebilir veya çalıştırabilir mi? Kullanıcıya söylenecek özet. `dugmeler`: web sayfasındakilerin adları."""
    son = kodlar[-1]
    if son == 0x2E and n.tur not in YAZI and n.surec not in GERI_ALINIR or n.surec == "explorer.exe" and 0x11 in kodlar and son == ord("D"):
        return f"“{n.baslik}” penceresinde seçili olan silinecek."
    if 0x12 in kodlar and son == ord("S") and _OUTLOOK.search(sade(f"{n.baslik} {n.surec}")):
        return f"“{n.baslik}” penceresinde yazılan gönderilecek."
    if son in (0x0D, 0x20) and n.tur in DUGME and kritik(n.ad):
        return f"“{n.ad}” düğmesine basılacak."
    if son == 0x0D and n.surec in KABUK and n.tur in YAZI:
        icerik = n.deger if len(n.deger) <= 120 else n.deger[:119] + "…"
        return f"“{n.baslik[:60] or n.ad[:60]}” penceresindeki kutuda Enter'a basılacak. " + (f"Kutuda yazan: “{icerik}”" if icerik else "Kutuda yazan okunamadı.")
    if son == 0x0D and (ozet := acma_onayi(n)):
        return ozet
    if son == 0x0D and (0x11 in kodlar or _MESAJ.search(sade(f"{n.baslik} {n.surec.removesuffix('.exe')}")) or n.tur in YAZI and len(n.ad) <= 60 and _MESAJ_KUTUSU.search(sade(n.ad))):
        return f"“{n.baslik}” penceresinde yazılan gönderilecek."
    if son == 0x0D and (ad := odeme_dugmesi(n, dugmeler)):
        return f"“{n.baslik[:60]}” sayfasında Enter'a basılacak; “{ad}” düğmesinin yerine geçebilir."
    return ""


# -- işlemler -----------------------------------------------------------------------------


class EkranYok:
    """Ekran kullanılamıyor (test veya başka işletim sistemi)."""

    acik = False
    durdu = ipucu = ""
    havuz = None
    yapilan: list[str] = []  # ekran açıldığından beri gerçekten olanlar
    olmayan: list[str] = []

    def ac(self) -> dict:
        return {"hata": "Bu bilgisayarda ekran kullanılamıyor."}

    def kapat(self, neden: str = "") -> None: ...

    def vazgec(self) -> None: ...

    def yeni_istek(self) -> None: ...

    def telefonda(self, bagli: bool) -> None: ...

    def kilitli(self) -> bool:
        return False

    def esc_basili(self) -> bool:
        return False


class Ekran(EkranYok):
    """`aygit`: gerçek Windows ya da testlerdeki yerine geçen. Bütün işler tek iş parçacığında sırayla yapılır."""

    def __init__(self, aygit, bizim: Callable[[int], bool] = lambda h: False, gizle: Callable[[], None] = lambda: None) -> None:
        self.aygit, self.bizim, self.gizle = aygit, bizim, gizle
        self.durunca: Callable[[str], None] = lambda neden: None  # kullanıcı Esc ile durdurunca
        self.acik, self.durdu, self.birak = False, "", False
        self.kapanis = 0  # her kapat çağrısında artar: ekran hazırlanırken durdurulursa açılmasın
        self.telefon = False  # telefon bağlı: sanal ekranı ve uyanıklığı o bırakır
        self.adim, self.son_is, self.son_el = 0, 0.0, 0.0
        self.son_kare, self.son_tiklar = 0, []  # modelin gördüğü son görüntünün özeti; o görüntüdeyken basılan yerler
        self.esc_bizden = 0.0  # Esc'e en son biz bastık
        self.mesgul = False  # fareyi veya klavyeyi şu an biz kullanıyoruz
        self.iptal = threading.Event()  # süren onaylı işin süresi doldu: artık basmasın
        self.ipucu = ""  # son görüntüyle birlikte modele söylenecek
        self.havuz = ThreadPoolExecutor(1, "ekran", aygit.baslat)
        self.yayin = ThreadPoolExecutor(1, "ekran-yayin", aygit.yayin_baslat)  # telefona giden görüntü işlemleri bekletmesin
        self.gozcu: threading.Thread | None = None

    def kilitli(self) -> bool:
        return self.aygit.kilitli()

    def esc_basili(self) -> bool:
        return self.aygit.esc_basili()

    def canli(self) -> bytes:
        """Telefona giden görüntü: modele gidenden daha sıkışık. `yayin` iş parçacığında çalışır."""
        return self.aygit.goruntu(60)

    def telefonda(self, bagli: bool) -> None:
        """Telefon bağlı ve ekran izni açık oldukça birkaç saniyede bir çağrılır, ayrılınca bir kez False ile."""
        self.telefon = bagli
        self.aygit.uyanik(bagli)
        if not bagli and not self.acik:
            self.aygit.ekrani_birak()

    def ac(self) -> dict:
        """Ekranı uyandırmak birkaç saniye sürebilir: olay döngüsünden değil `havuz`dan çağrılır."""
        no = self.kapanis
        if neden := self.aygit.hazirla():
            return {"hata": neden}
        if no != self.kapanis:
            if not self.telefon and not self.acik:
                self.aygit.ekrani_birak()
            return {"hata": "Bu arada durduruldu, ekran açılmadı. Kullanıcı yeniden istemeden açma."}
        self.son_is = time.monotonic()
        if not self.acik:
            self.acik, self.durdu, self.adim, self.son_el = True, "", 0, 0.0
            self.son_tiklar, self.yapilan, self.olmayan = [], [], []
            self.gozcu = threading.Thread(target=self._gozle, daemon=True, name="ekran-gozcu")
            self.gozcu.start()
        return {"ekran": "açık", "not": "Görüntü hemen ardından geliyor. Onu görmeden işlem yapma."}

    def kapat(self, neden: str = "") -> None:
        self.kapanis += 1
        if self.acik:
            self.acik, self.durdu = False, neden

    def vazgec(self) -> None:
        """Süren işlemi yarıda bırakır (kullanıcı sözünü kesti)."""
        self.birak = True

    def yeni_istek(self) -> None:
        """Kullanıcı yeni bir şey istedi: önceki işin neden durduğu artık söylenmez, yoksa model yine durdurulduğunu sanıyor."""
        if not self.acik:
            self.durdu = ""

    def _gozle(self) -> None:
        """Kullanıcının elini ve Esc'i izler, ekranın çevresine çerçeve çizer. Hangi tuşa basıldığına bakmaz, Esc dışında."""
        a, esc_an, basili, kilit_bak = self.aygit, 0.0, False, 0.0
        try:
            with a.cerceve() as canlandir:
                while self.acik and self.gozcu is threading.current_thread():
                    canlandir()
                    simdi = time.monotonic()
                    if not self.mesgul and a.el_degdi():
                        self.son_el = simdi
                    if (esc := a.esc_basili()) and not basili and simdi - self.esc_bizden > 0.15:
                        if simdi - esc_an < 1:
                            self.kapat("Kullanıcı iki kez Esc'e basarak durdurdu.")
                            self.durunca(self.durdu)
                        esc_an = simdi
                    basili = esc
                    if simdi > kilit_bak:
                        kilit_bak = simdi + 0.5
                        if a.kilitli():
                            self.kapat("Bilgisayar kilitlendiği için ekran kapandı.")
                        else:
                            a.ekran_gitti_mi()
                    if simdi - self.son_is > BOSTA_SN:
                        self.kapat("Uzun süre işlem olmadığı için ekran kapandı.")
                    time.sleep(0.02)
        except Exception:  # gözcüsüz çalışma: durdurulamayan bir el olmasın
            log.exception("Ekran gözcüsü durdu")
            self.kapat("Bir sorun oldu, ekran kapatıldı.")
        if not self.telefon and not self.acik:
            a.ekrani_birak()

    # Aşağıdakilerin hepsi havuzun tek iş parçacığında çalışır

    def goruntu(self) -> bytes:
        self.aygit.ekran_gitti_mi(bekle=True)
        kare = self.aygit.goruntu()
        self.son_kare = hash(kare)
        self.ipucu = f"Çizim alanı {self._alan(t)}. Çizime bu alanın içinde başla. Programın bildirdiği seçili araç: “{t[4][:80]}”; istediğin bu değilse çizmeden önce onu seç. {SECILI}" if (t := self.aygit.tuval()) else ""
        return kare

    def _alan(self, t: tuple[int, int, int, int, str]) -> str:
        en, boy = self.aygit.boyut()
        x1, y1, x2, y2 = round(t[0] / en * 1000), round(t[1] / boy * 1000), round(t[2] / en * 1000), round(t[3] / boy * 1000)
        return f"x {x1}-{x2}, y {y1}-{y2}; ortası x {(x1 + x2) // 2}, y {(y1 + y2) // 2}"

    def _bosuna_mi(self, x: float, y: float, tur: str) -> bool:
        """Aynı yere iki kez basıldı ve ekran hiç değişmedi mi? Donmuş pencerede model aynı yere durmadan basabiliyor."""
        tik = (round(x / 10), round(y / 10), tur, self.son_kare)
        self.son_tiklar = [*(t for t in self.son_tiklar if t == tik), tik]
        return len(self.son_tiklar) > 2

    def _yap(self, is_: Callable[[], dict]) -> dict:
        if not self.acik:
            return {"hata": self.durdu or KAPALI}
        if self.adim >= EN_COK_ADIM:
            self.kapat("İş çok uzun sürdüğü için durduruldu.")
            return {"hata": f"{EN_COK_ADIM} adımda bitmedi, durduruldu. Nerede kaldığını söyle, sürdüreyim mi diye sor."}
        self.adim, self.birak, self.iptal, self.son_is = self.adim + 1, False, threading.Event(), time.monotonic()
        if time.monotonic() - self.son_el < EL_SN:
            son = time.monotonic() + 8
            while time.monotonic() - self.son_el < EL_SN and time.monotonic() < son and self.acik:
                time.sleep(0.05)
            return ARAYA_GIRDI if self.acik else {"hata": self.durdu}
        return self._elle(is_)

    def _elle(self, is_: Callable[[], dict]) -> dict:
        self.mesgul = True
        try:
            return is_()
        except Karisti:
            self.son_el = time.monotonic()
            return ARAYA_GIRDI
        except Durdu:
            return {"hata": self.durdu or "Kullanıcı araya girdi, işlem yarıda kaldı."}
        finally:
            self.aygit.birak()
            self.mesgul, self.son_is = False, time.monotonic()

    def _surer(self) -> None:
        if not self.acik or self.birak or self.iptal.is_set() or self.aygit.esc_basili():
            raise Durdu

    def _nokta(self, x: float, y: float) -> tuple[int, int]:
        en, boy = self.aygit.boyut()
        return min(en - 1, max(0, round(x / 1000 * en))), min(boy - 1, max(0, round(y / 1000 * boy)))

    def pikselden(self, g: dict) -> dict:
        """Sürüklemenin piksel olarak verilen boyunu bitiş noktasına çevirir."""
        en, boy = self.aygit.boyut()
        x, y = self._nokta(g["x"], g["y"])
        return {**g, "x2": (x + g["sag_px"]) / en * 1000, "y2": (y + g["asagi_px"]) / boy * 1000}

    def _engel(self, n: Nesne) -> str:
        return "Asistan'ın kendi penceresine dokunulamaz. Onayı yalnızca kullanıcı verir." if self.bizim(n.pencere) else engel(n)

    def _git(self, x: int, y: int) -> None:
        """Fareyi gözle izlenebilecek hızda götürür. Yolda kullanıcı fareyi oynatırsa bırakır."""
        (x0, y0), adim = self.aygit.konum(), 8
        for i in range(1, adim + 1):
            self._surer()
            t = i / adim
            t = t * t * (3 - 2 * t)
            hx, hy = round(x0 + (x - x0) * t), round(y0 + (y - y0) * t)
            self.aygit.tasi(hx, hy)
            time.sleep(0.012)
            sx, sy = self.aygit.konum()
            if abs(sx - hx) + abs(sy - hy) > 12:
                raise Karisti

    def _bas(self, x: int, y: int, tur: str) -> None:
        self._git(x, y)
        self._surer()
        for _ in range(2 if tur == "cift" else 1):
            for basili in (True, False):
                self.aygit.dugme("sag" if tur == "sag" else "sol", basili)
                time.sleep(0.03)

    def _onayli(self, n: Nesne, bak: Callable[[], Nesne], is_: Callable[[], dict]) -> Callable[[], dict]:
        """Onaydan sonra yapılacak iş: sonucunu bekler, olay döngüsünde çağrılmaz. Bu arada ekran değiştiyse veya süresi dolduysa basmaz."""

        def yap(iptal: threading.Event) -> dict:
            if not self.acik:
                return {"hata": "Ekran bu arada kapandı, hiçbir şey yapılmadı."}
            self.iptal = iptal
            self.gizle()
            self.aygit.one(n.pencere)
            time.sleep(0.2)
            simdi = bak()
            if (simdi.ad, simdi.pencere, simdi.deger, simdi.oge) != (n.ad, n.pencere, n.deger, n.oge):
                return {"hata": "Ekran bu arada değişti, basılmadı. Yeniden bakıp gerekirse yeniden onay iste."}
            return self._elle(is_)

        def onaylandi() -> dict:
            iptal, self.birak = threading.Event(), False
            g = self.havuz.submit(yap, iptal)
            try:
                return g.result(ONAY_SN)
            except TimeoutError:
                iptal.set()
            try:  # tam o anda basılmış olabilir: doğrusu söylensin
                return YAPILAMADI if g.cancel() else g.result(1.5)
            except TimeoutError:
                return YAPILAMADI

        return onaylandi

    def hedefle(self, x: float, y: float, hedef: str) -> tuple[Nesne, tuple[int, int], str]:
        """Gerçekte basılacak yerde duran, o yer ve modelin gösterdiğinden başkaysa orada ne olduğu. Denetim, onay ve telefondaki işaret buna göredir."""
        px, py = self._nokta(x, y)
        n = self.aygit.nesne(px, py)
        if not self._engel(n) and n.tur != KUTU and not ad_puani(n.ad, hedef) == len(_sozler(hedef)) and (yer := adla_bul(hedef, n.ad, px, py, self.aygit.adlilar(n.pencere), self.aygit.boyut()[0] * YAKIN)):
            dogru = self.aygit.nesne(*yer)
            if dogru.pencere == n.pencere and dogru.ad and dogru.ad != n.ad:
                return dogru, yer, n.ad[:40] or "başka bir şey"
        return n, (px, py), ""

    def tikla(self, x: float, y: float, hedef: str, tur: str = "sol", gosterilen: tuple[Nesne, tuple[int, int], str] | None = None) -> dict:
        """`gosterilen`: telefonda işaretlenen, `hedefle`nin döndürdüğü. Bu arada değiştiyse basılmaz."""

        def is_() -> dict:
            n, (px, py), baska = self.hedefle(x, y, hedef)
            if neden := self._engel(n):
                return {"hata": neden}
            if gosterilen and not _ayni_yer(gosterilen, (n, (px, py), baska)):
                return {"yapilmadi": "Telefonda gösterilen yer bu arada değişti, basılmadı. Yeni görüntüye bakıp yeniden iste."}
            ek = {"not": f"Verdiğin noktada “{baska}” vardı, yakındaki “{n.ad[:40]}” düğmesine basıldı."} if baska else {}

            def bas() -> dict:
                self._bas(px, py, tur)
                return {"tiklandi": n.ad[:80] or hedef, **ek}

            # Windows sayfanın içini söyleyemiyorsa (yalnız "belge" diyorsa) modelin söylediği ada bakılır
            adlar, yap = (*(() if n.tur == BELGE else (n.ad,)), hedef), self._onayli(n, lambda: self.aygit.nesne(px, py), bas)
            if tur != "sag" and n.tur != KUTU and ((ad := kritik(*adlar)) or (ad := kritik(*adlar, desen=_YANIT)) and self.aygit.odak().tur == KUTU):
                return {"ozet": f"“{ad}” düğmesine basılacak ({n.baslik[:60]}).", "dugme": "Evet, bas", "yap": yap}
            if tur == "cift" and (ozet := acma_onayi(n, hedef)):
                return {"ozet": ozet, "dugme": "Evet, aç", "yap": yap}
            if self._bosuna_mi(x, y, tur):
                return {"hata": "Buraya iki kez basıldı ama ekranda hiçbir şey değişmedi, bu kez basılmadı. Aynı yere yeniden basma. Başka bir yol dene; yoksa ekranı kapatıp kullanıcıya neyin olmadığını söyle."}
            return bas()

        return self._yap(is_)

    def yaz(self, metin: str, x: float | None = None, y: float | None = None, yerine: bool = False) -> dict:
        def is_() -> dict:
            if x is not None and y is not None:
                px, py = self._nokta(x, y)
                if neden := self._engel(self.aygit.nesne(px, py)):
                    return {"hata": neden}
                self._bas(px, py, "sol")
                time.sleep(0.15)
            n = self.aygit.odak()
            if neden := self._engel(n) or yazi_engeli(n, metin):
                return {"hata": neden}
            if "\n" in metin and (n.surec in KABUK or odeme_dugmesi(n, self.aygit.sayfa_dugmeleri)):
                return {"hata": SATIR_SONU}
            if yerine:
                self.aygit.tus([0x11, 0x41])
            return self._harfler(n, metin.replace("\r", ""))

        return self._yap(is_)

    def _harfler(self, n: Nesne, metin: str) -> dict:
        """Parça parça yazar. Öne başka pencere gelirse veya kullanıcı fareye ya da klavyeye dokunursa durur: gerisi yanlış yere yazılmasın."""
        a, pencere, yazilan = self.aygit, n.pencere, 0
        (x, y), basili = a.konum(), a.basili_tuslar()
        for parca in re.findall(r"\n|[^\n]{1,6}", metin):
            self._surer()
            neden, (sx, sy) = "", a.konum()
            if abs(sx - x) + abs(sy - y) > 12 or a.basili_tuslar() - basili:
                neden, self.son_el = "Kullanıcı bu sırada fareyi veya klavyeyi kullandı", time.monotonic()
            elif a.onde() != pencere:
                yeni = a.odak()
                if {n.surec, yeni.surec} <= BASLAT and not (self._engel(yeni) or yazi_engeli(yeni, metin)):
                    pencere = yeni.pencere  # Başlat'ta yazmaya başlayınca arama penceresi açılır
                else:
                    neden = "Öne başka bir pencere geldi"
            if neden:
                return {"yapilmadi": f"{neden}, yazma yarıda kaldı: {len(metin)} karakterin {yazilan} tanesi yazıldı" + (f", “{metin[:yazilan][-30:]}” ile bitiyor" if yazilan else "") + ". Yeni görüntüye bak, baştan değil kaldığın yerden sürdür."}
            if parca == "\n":
                a.tus([0x10, 0x0D])  # yalnız Enter, mesajlaşmada gönderir
            else:
                a.harf(parca)
            yazilan += len(parca)
            time.sleep(0.01)
        return {"yazildi": True, "kutu": n.ad[:80]}

    def tus(self, tuslar: str) -> dict:
        def is_() -> dict:
            if not (kodlar := tus_coz(tuslar)):
                return {"hata": "Bu tuş birleşimi kullanılamaz."}
            n = self.aygit.odak()
            if neden := self._engel(n):
                return {"hata": neden}
            yazar = kodlar[-1] == 0x20 or 0x30 <= kodlar[-1] <= 0x5A  # boşluk, rakam, harf
            if n.sifre and yazar and (kodlar[-1] == ord("V") or not {0x11, 0x12} & set(kodlar)):  # ctrl+v de yazar
                return {"hata": SIFRE}
            if kodlar == [0x1B] and self.aygit.tuval():  # Paint'te Esc, yeni çizilen şekli siliyor
                return {"hata": f"Esc'e basılmadı. {SECILI} Bir şekli gerçekten silmek için delete veya ctrl+z kullan."}

            def bas() -> dict:
                if 0x1B in kodlar:
                    self.esc_bizden = time.monotonic()
                self._surer()
                self.aygit.tus(kodlar)
                return {"basildi": tuslar}

            if ozet := tus_onayi(n, kodlar, self.aygit.sayfa_dugmeleri):
                h = {"ozet": ozet, "dugme": "Evet, yap", "yap": self._onayli(n, self.aygit.odak, bas)}
                return {**h, "ozet": f"{ozet} {BASLAT_OZET}", "not": BASLAT_NOT} if n.surec in BASLAT and n.tur in YAZI else h
            return bas()

        return self._yap(is_)

    def kaydir(self, x: float, y: float, yon: str, adet: int = 5) -> dict:
        def is_() -> dict:
            px, py = self._nokta(x, y)
            if neden := self._engel(self.aygit.nesne(px, py)):
                return {"hata": neden}
            self._git(px, py)
            for _ in range(min(20, max(1, adet))):
                self._surer()
                self.aygit.teker(120 if yon == "yukari" else -120)
                time.sleep(0.02)
            return {"kaydirildi": yon}

        return self._yap(is_)

    def surukle(self, x: float, y: float, x2: float, y2: float, hedef: str) -> dict:
        def is_() -> dict:
            (ax, ay), (bx, by) = self._nokta(x, y), self._nokta(x2, y2)
            n, varis = self.aygit.nesne(ax, ay), self.aygit.nesne(bx, by)
            if neden := self._engel(n) or self._engel(varis):
                return {"hata": neden}
            if _COP.search(sade(f"{varis.ad} {varis.baslik} {hedef}")):
                return {"hata": "Çöpe sürüklenmez. Dosya silmek için dosya_sil aracını kullan."}
            # Kalınlık sürgüsü ve kaydırma çubuğu tuvalin dışında sürüklenir: onlara karışma
            if (t := self.aygit.tuval()) and "pencere" not in sade(hedef) and (_icinde(t, ax, ay) or _icinde(t, bx, by) or _SEKIL.search(sade(hedef))):
                if not _icinde(t, ax, ay, 12):
                    return {"hata": f"Başlangıç noktası çizim alanının dışında: hiçbir şey çizilmedi, geri alma. Çizim alanı {self._alan(t)}; {t[2] - t[0]}x{t[3] - t[1]} piksel. Başlangıcı bu alanın içinden seçip yeniden çiz."}
                if not _icinde(t, bx, by, 12):
                    return {"hata": f"Bitiş çizim alanının dışında kalıyor: hiçbir şey çizilmedi, geri alma. Bu başlangıçtan sağa en çok {max(0, t[2] - ax)}, aşağı en çok {max(0, t[3] - ay)} piksel yer var. Boş ve yeterli bir yer seç; yoksa sığacak kadar küçük çiz ve küçülttüğünü söyle."}
            self._git(ax, ay)
            self.aygit.dugme("sol", True)  # yarıda kalırsa `birak` düğmeyi bırakır
            time.sleep(0.08)
            self._git(bx, by)
            time.sleep(0.08)
            self.aygit.dugme("sol", False)
            sonuc = {"suruklendi": n.ad[:80] or hedef, "en_px": abs(bx - ax), "boy_px": abs(by - ay)}
            if _ESIT.search(sade(hedef)) and abs(sonuc["en_px"] - sonuc["boy_px"]) > 2:
                sonuc["not"] = "Eni ve boyu eşit olmadı. Geri alıp x2, y2 yerine sag_px ve asagi_px'e aynı sayıyı vererek yeniden çiz."
            return sonuc

        return self._yap(is_)

    def bekle(self, saniye: float) -> dict:
        def is_() -> dict:
            son = time.monotonic() + min(5.0, max(0.5, saniye))
            while time.monotonic() < son:
                self._surer()
                time.sleep(0.05)
            return {"beklendi": True}

        return self._yap(is_)


# -- Windows ------------------------------------------------------------------------------


class _Fare(ctypes.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("veri", w.DWORD), ("bayrak", w.DWORD), ("zaman", w.DWORD), ("ek", ctypes.c_void_p)]


class _Tus(ctypes.Structure):
    _fields_ = [("kod", w.WORD), ("harf", w.WORD), ("bayrak", w.DWORD), ("zaman", w.DWORD), ("ek", ctypes.c_void_p)]


class _Girdi(ctypes.Structure):
    class _Biri(ctypes.Union):
        _fields_ = [("fare", _Fare), ("tus", _Tus)]

    _anonymous_ = ("biri",)
    _fields_ = [("tur", w.DWORD), ("biri", _Biri)]


class _SonGirdi(ctypes.Structure):
    _fields_ = [("boyut", w.UINT), ("an", w.DWORD)]


class _Nitelik(ctypes.Structure):  # GDI+ EncoderParameter
    _fields_ = [("kimlik", ctypes.c_byte * 16), ("sayi", w.ULONG), ("tur", w.ULONG), ("deger", ctypes.c_void_p)]


class _Ayar(ctypes.Structure):  # GDI+ EncoderParameters
    _fields_ = [("adet", w.UINT), ("biri", _Nitelik)]


class Windows:
    """Birincil ekran, fare, klavye. `cerceve`, `el_degdi` ve `esc_basili` gözcüden, gerisi ekran iş parçacığından çağrılır."""

    def __init__(self) -> None:
        from ada import _kitapliklar

        self.u, self.g, self.p = _kitapliklar()
        u, g = self.u, self.g
        u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], ctypes.c_void_p
        u.GetAncestor.argtypes, u.GetAncestor.restype = [ctypes.c_void_p, w.UINT], ctypes.c_void_p
        u.GetForegroundWindow.restype = ctypes.c_void_p
        u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        u.GetWindowTextW.argtypes = [ctypes.c_void_p, w.LPWSTR, ctypes.c_int]
        u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u.SendInput.argtypes = [w.UINT, ctypes.c_void_p, ctypes.c_int]
        g.BitBlt.argtypes = [ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, w.DWORD]
        g.CreateCompatibleBitmap.argtypes, g.CreateCompatibleBitmap.restype = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int], ctypes.c_void_p
        g.SetStretchBltMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
        g.StretchBlt.argtypes = [ctypes.c_void_p, *[ctypes.c_int] * 4, ctypes.c_void_p, *[ctypes.c_int] * 4, w.DWORD]
        g.GetPixel.argtypes, g.GetPixel.restype = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int], w.DWORD
        self.uia = self.gezgin = self.nokta = None
        self.basili = False
        self.bizden, self.gorulen = 0, None  # bizim ürettiğimiz ve gözcünün gördüğü son girdinin anı
        self.hazirlik = Hazirlik(Guc(self))
        self.hazirla, self.uyanik, self.ekrani_birak, self.ekran_gitti_mi = self.hazirlik.hazirla, self.hazirlik.tut, self.hazirlik.cikar, self.hazirlik.yenile

    def baslat(self) -> None:
        import comtypes.client

        self.u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        comtypes.CoInitialize()
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as c

        self.uia = comtypes.client.CreateObject("{e22ad333-b25f-460c-83d0-0581107395c9}", interface=c.IUIAutomation2)  # CUIAutomation8
        self.uia.ConnectionTimeout = self.uia.TransactionTimeout = 1500  # donmuş bir uygulama bizi bekletmesin
        self.gezgin, self.nokta = self.uia.ControlViewWalker, c.tagPOINT

    def yayin_baslat(self) -> None:
        self.u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))

    def boyut(self) -> tuple[int, int]:
        return self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)

    def kilitli(self) -> bool:
        t, p, n = ctypes.WinDLL("wtsapi32"), ctypes.POINTER(w.DWORD)(), w.DWORD()
        t.WTSQuerySessionInformationW.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        t.WTSFreeMemory.argtypes = [ctypes.c_void_p]
        if not t.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(p), ctypes.byref(n)):  # WTSSessionInfoEx
            return False
        try:
            return n.value >= 20 and p[4] == 0  # SessionFlags: 0 kilitli, 1 açık
        finally:
            t.WTSFreeMemory(p)

    def tek_renk(self) -> bool:
        """Görüntü boş mu? Ekran yoksa veya kilit perdesi inmişse Windows hata vermez, simsiyah kare verir."""
        en, boy, u, g = *self.boyut(), self.u, self.g
        ekran = u.GetDC(None)
        dc, bmp = g.CreateCompatibleDC(ekran), g.CreateCompatibleBitmap(ekran, 64, 36)
        eski = g.SelectObject(dc, bmp)
        try:
            g.SetStretchBltMode(dc, 4)  # HALFTONE: her nokta altındaki alanın ortalaması
            g.StretchBlt(dc, 0, 0, 64, 36, ekran, 0, 0, en, boy, 0x00CC0020)
            return len({g.GetPixel(dc, x, y) for y in range(36) for x in range(64)}) < 2
        finally:
            g.SelectObject(dc, eski)
            g.DeleteObject(bmp)
            g.DeleteDC(dc)
            u.ReleaseDC(None, ekran)

    def goruntu(self, kalite: int = 80) -> bytes:
        """Birincil ekranın JPEG'i. Diske yazılmaz."""
        from ada import _Baslat, _Yuzey

        u, g, p = self.u, self.g, self.p
        en, boy = self.boyut()
        yen, yboy = min(en, GENISLIK), round(boy * min(1, GENISLIK / en))
        jeton, ekran = ctypes.c_void_p(), u.GetDC(None)
        p.GdiplusStartup(ctypes.byref(jeton), ctypes.byref(_Baslat(1)), None)
        buyuk = _Yuzey(u, g, p, en, boy)
        kucuk, cizer, akis = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        s = ctypes.WinDLL("shlwapi")
        s.SHCreateMemStream.restype = ctypes.c_void_p
        for f in (s.IStream_Reset, s.IStream_Size, s.IStream_Read):
            f.argtypes = [ctypes.c_void_p] + ([] if f is s.IStream_Reset else [ctypes.c_void_p] if f is s.IStream_Size else [ctypes.c_void_p, w.ULONG])
        try:
            if not g.BitBlt(buyuk.dc, 0, 0, en, boy, ekran, 0, 0, 0x00CC0020):
                raise OSError("Ekran görüntüsü alınamadı")
            kaynak = ctypes.c_void_p()  # saydamlık bilgisini yok say: ekrandan gelen değer 0 olabilir
            p.GdipCreateBitmapFromScan0(en, boy, en * 4, 0x22009, buyuk.bit, ctypes.byref(kaynak))
            p.GdipCreateBitmapFromScan0(yen, yboy, 0, 0x21808, None, ctypes.byref(kucuk))
            p.GdipGetImageGraphicsContext(kucuk, ctypes.byref(cizer))
            p.GdipSetInterpolationMode(cizer, 7)
            p.GdipDrawImageRectI(cizer, kaynak, 0, 0, yen, yboy)
            p.GdipDisposeImage(kaynak)
            nitelik = w.ULONG(kalite)
            jpeg = (ctypes.c_byte * 16).from_buffer_copy(bytes.fromhex("01f47c55041ad3119a730000f81ef32e"))
            ayar = _Ayar(1, _Nitelik((ctypes.c_byte * 16).from_buffer_copy(bytes.fromhex("b5e45b1d4afa2d459cdd5db35105e7eb")), 1, 4, ctypes.cast(ctypes.byref(nitelik), ctypes.c_void_p)))
            akis = ctypes.c_void_p(s.SHCreateMemStream(None, 0))
            if p.GdipSaveImageToStream(kucuk, akis, ctypes.byref(jpeg), ctypes.byref(ayar)):
                raise OSError("Ekran görüntüsü sıkıştırılamadı")
            boyut = ctypes.c_uint64()
            s.IStream_Reset(akis)
            s.IStream_Size(akis, ctypes.byref(boyut))
            veri = ctypes.create_string_buffer(boyut.value)
            s.IStream_Read(akis, veri, boyut.value)
            return veri.raw
        finally:
            if akis.value:  # IUnknown::Release
                ctypes.WINFUNCTYPE(w.ULONG)(2, "Release")(akis)
            p.GdipDeleteGraphics(cizer)
            p.GdipDisposeImage(kucuk)
            buyuk.kapat()
            u.ReleaseDC(None, ekran)
            p.GdiplusShutdown(jeton)

    def _nesne(self, h: int | None, bul: Callable) -> Nesne:
        u, pid = self.u, w.DWORD()
        h = u.GetAncestor(h, 2) or h or 0
        baslik = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(h, baslik, 256)
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        ad, tur, sifre, deger, oge, surec = "", 0, False, "", "", program(pid.value)
        try:
            e = ilk = bul()
            tur, sifre = e.CurrentControlType, bool(e.CurrentIsPassword)
            for _ in range(4):  # düğmenin içindeki yazı veya simge gelmiş olabilir: düğmenin kendisine çık
                if not e:
                    break
                t, a = e.CurrentControlType, (e.CurrentName or "").strip()
                if t in DUGME and a:
                    ad, tur = a, t
                    break
                ad = ad or a
                if tur in YAZI:
                    break
                e = self.gezgin.GetParentElement(e)
            if surec in KABUK and tur in YAZI and not sifre:
                deger = str(ilk.GetCurrentPropertyValue(30045) or "")[:500]  # ValueValue
            for _ in range(4 if surec == "explorer.exe" else 0):  # ayrıntılar görünümünde sütundaki yazı gelir: dosyanın kendisine çık
                if not ilk or ilk.CurrentControlType == OGE:
                    oge = (ilk.CurrentName or "").strip() if ilk else ""
                    break
                ilk = self.gezgin.GetParentElement(ilk)
        except Exception as hata:  # COMError: uygulama yanıt vermiyor veya nesne kayboldu
            log.info("Ekrandaki nesne okunamadı: %s", type(hata).__name__)
        return Nesne(ad, tur, sifre, surec, h, baslik.value, deger, oge)

    def nesne(self, x: int, y: int) -> Nesne:
        return self._nesne(self.u.WindowFromPoint(w.POINT(x, y)), lambda: self.uia.ElementFromPoint(self.nokta(x, y)))

    def odak(self) -> Nesne:
        return self._nesne(self.u.GetForegroundWindow(), self.uia.GetFocusedElement)

    def adlilar(self, h: int) -> list[tuple[str, int, int]]:
        """Penceredeki görünen düğme ve seçeneklerin adı ile ortası."""
        a = self.uia
        try:
            istek = a.CreateCacheRequest()
            istek.AddProperty(30001)  # BoundingRectangle
            istek.AddProperty(30005)  # Name
            tur = reduce(a.CreateOrCondition, (a.CreatePropertyCondition(30003, t) for t in ADLI))
            gorunen = a.CreateAndCondition(tur, a.CreatePropertyCondition(30022, False))  # IsOffscreen
            hepsi = a.ElementFromHandle(h).FindAllBuildCache(4, gorunen, istek)  # Descendants
            liste = [(e.CachedName or "", e.CachedBoundingRectangle) for e in map(hepsi.GetElement, range(hepsi.Length))]
        except Exception as hata:  # COMError: pencere kapandı veya yanıt vermiyor
            log.info("Penceredeki düğmeler okunamadı: %s", type(hata).__name__)
            return []
        return [(ad, (r.left + r.right) // 2, (r.top + r.bottom) // 2) for ad, r in liste if ad and r.right > r.left]

    def sayfa_dugmeleri(self) -> list[str]:
        """Odaktaki kutunun web sayfasındaki düğmelerin adları, görünmeyenler dahil. Tarayıcının kendi düğmeleri ve sekmeleri girmez."""
        a, sayfa = self.uia, None
        try:
            e = a.GetFocusedElement()
            while e := self.gezgin.GetParentElement(e):
                sayfa = e if e.CurrentControlType == BELGE else sayfa  # en dıştaki: ödeme formu çerçeve içinde olabilir
            if not sayfa:
                return []
            istek = a.CreateCacheRequest()
            istek.AddProperty(30005)  # Name
            hepsi = sayfa.FindAllBuildCache(4, a.CreatePropertyCondition(30003, DUGME[0]), istek)  # Descendants, ControlType
            return [e.CachedName or "" for e in map(hepsi.GetElement, range(hepsi.Length))]
        except Exception as hata:  # COMError: sayfa değişti veya yanıt vermiyor
            log.info("Sayfadaki düğmeler okunamadı: %s", type(hata).__name__)
            return []

    def onde(self) -> int:
        h = self.u.GetForegroundWindow()
        return self.u.GetAncestor(h, 2) or h or 0

    def basili_tuslar(self) -> set[int]:
        """Şu an basılı duran tuşlar ve fare düğmeleri. `harf`in ürettiği tuş (VK_PACKET) sayılmaz."""
        return {k for k in range(1, 255) if k != 0xE7 and self.u.GetAsyncKeyState(k) & 0x8000}

    def tuval(self) -> tuple[int, int, int, int, str] | None:
        """Öndeki pencere bir çizim programıysa çizim alanının görünen yeri ve adı. Paint adında seçili aracı söyler."""
        h, pid = self.u.GetForegroundWindow(), w.DWORD()
        self.u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if not (kimlik := TUVAL.get(program(pid.value))):
            return None
        try:
            e = self.uia.ElementFromHandle(h).FindFirst(4, self.uia.CreatePropertyCondition(30011, kimlik))  # AutomationId
            r, ad = e.CurrentBoundingRectangle, e.CurrentName or ""
        except Exception as hata:  # COMError veya bulunamadı: çizim alanı bilinmeden de çalışılır
            log.info("Çizim alanı okunamadı: %s", type(hata).__name__)
            return None
        return (r.left, r.top, r.right, r.bottom, ad) if r.right > r.left else None

    def one(self, h: int) -> None:
        self.u.SetForegroundWindow(h)

    def _yolla(self, *girdiler: _Girdi) -> None:
        dizi = (_Girdi * len(girdiler))(*girdiler)
        gitti = self.u.SendInput(len(girdiler), dizi, ctypes.sizeof(_Girdi))
        self.bizden = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        if gitti != len(girdiler):
            raise OSError("Windows fare veya klavye işlemini kabul etmedi")

    def konum(self) -> tuple[int, int]:
        n = w.POINT()
        self.u.GetCursorPos(ctypes.byref(n))
        return n.x, n.y

    def tasi(self, x: int, y: int) -> None:
        en, boy = self.boyut()
        self._yolla(_Girdi(0, fare=_Fare(round(x * 65535 / (en - 1)), round(y * 65535 / (boy - 1)), 0, 0x8001)))

    def dugme(self, hangi: str, basili: bool) -> None:
        self._yolla(_Girdi(0, fare=_Fare(0, 0, 0, {("sol", True): 2, ("sol", False): 4, ("sag", True): 8, ("sag", False): 16}[hangi, basili])))
        self.basili = basili and hangi == "sol"

    def birak(self) -> None:
        if self.basili:
            self.dugme("sol", False)

    def teker(self, miktar: int) -> None:
        self._yolla(_Girdi(0, fare=_Fare(0, 0, miktar & 0xFFFFFFFF, 0x0800)))

    def tus(self, kodlar: list[int]) -> None:
        bas = [_Girdi(1, tus=_Tus(k, 0, 1 if k in UZATILMIS else 0)) for k in kodlar]
        self._yolla(*bas, *[_Girdi(1, tus=_Tus(k, 0, 3 if k in UZATILMIS else 2)) for k in reversed(kodlar)])

    def harf(self, metin: str) -> None:
        birimler = memoryview(metin.encode("utf-16-le")).cast("H")
        self._yolla(*[_Girdi(1, tus=_Tus(0, b, 4 | birak)) for b in birimler for birak in (0, 2)])

    def el_degdi(self) -> bool:
        """Bizim ürettiklerimizden sonra başka bir fare veya klavye hareketi oldu mu?"""
        s = _SonGirdi(ctypes.sizeof(_SonGirdi))
        self.u.GetLastInputInfo(ctypes.byref(s))
        yeni, self.gorulen = self.gorulen not in (None, s.an), s.an
        one_alma = abs(((s.an - bilgisayar.girdi_ani + 0x80000000) & 0xFFFFFFFF) - 0x80000000) <= 40  # pencereyi öne alırken yollanan boş hareket
        return yeni and not one_alma and 40 < ((s.an - self.bizden) & 0xFFFFFFFF) < 0x80000000

    def esc_basili(self) -> bool:
        return bool(self.u.GetAsyncKeyState(0x1B) & 0x8000)

    def cerceve(self):
        return _Cerceve(self.u, self.g, self.p)


class _Cerceve:
    """Asistan ekranı görürken ekranın çevresindeki turkuaz çizgi. Tıklamalar içinden geçer."""

    def __init__(self, u, g, p) -> None:
        self.u, self.g, self.p = u, g, p
        self.jeton, self.pencereler, self.ileti = ctypes.c_void_p(), [], w.MSG()

    def __enter__(self) -> Callable[[], None]:
        from ada import _Baslat, _Yuzey

        u, p = self.u, self.p
        u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        p.GdiplusStartup(ctypes.byref(self.jeton), ctypes.byref(_Baslat(1)), None)
        en, boy, k = u.GetSystemMetrics(0), u.GetSystemMetrics(1), max(3, round(3 * u.GetDpiForSystem() / 96))
        for x, y, ge, yu in ((0, 0, en, k), (0, boy - k, en, k), (0, k, k, boy - 2 * k), (en - k, k, k, boy - 2 * k)):
            h = u.CreateWindowExW(0x080800A8, "Static", "Asistan ekran çerçevesi", 0x80000000, x, y, ge, yu, None, None, None, None)
            yuzey = _Yuzey(u, self.g, p, ge, yu)
            p.GdipGraphicsClear(yuzey.cs, w.DWORD(0xFF2DD4BF))
            p.GdipFlush(yuzey.cs, 1)
            yuzey.bas(h, x, y)
            yuzey.kapat()
            u.ShowWindow(h, 4)  # SHOWNOACTIVATE
            self.pencereler.append(h)
        return self._canlandir

    def _canlandir(self) -> None:
        while self.u.PeekMessageW(ctypes.byref(self.ileti), None, 0, 0, 1):
            self.u.DispatchMessageW(ctypes.byref(self.ileti))

    def __exit__(self, *_) -> None:
        for h in self.pencereler:
            self.u.DestroyWindow(h)
        self.p.GdiplusShutdown(self.jeton)
