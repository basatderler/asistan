"""Ekranı kullanma: denetim, onay, durdurma. Gerçek fare ve klavyeye dokunmaz."""

import asyncio
import contextlib
import sys
import time

import araclar
import ekran
import hazirlik
import pytest
import sunucu
from conftest import BITTI, SahteGemini, arac, duyulan, icerik, ses, soylenen
from ekran import BELGE, KUTU, Ekran, Nesne, kritik, tus_coz, tus_onayi, yazi_engeli
from google.genai import types
from playwright.async_api import expect
from test_pencere import sayfa  # noqa: F401
from test_sunucu import gunluk, http, oku  # noqa: F401

DUGME = 50000


class SahteAygit:
    """1000x1000 ekran: koordinatlar piksele eşit. `yerler`: (x, y) -> Nesne."""

    def __init__(self, yerler=None, odakta=Nesne("Belge", KUTU, pencere=1)):
        self.yerler, self.odakta, self.olan = yerler or {}, odakta, []
        self.yer, self.el, self.esc, self.basili, self.kilit = (0, 0), False, False, False, False
        self.her_adimda = self.hazirlaniyor = lambda: None
        self.uyanik_mi, self.birakilan = False, 0
        self.dugmeler, self.cizim = [], None  # penceredeki adlı düğmeler; çizim alanı
        self.sayfa, self.onde_, self.basili_ = [], None, set()  # web sayfasındaki düğmeler; odaktakinden farklıysa öndeki pencere; kullanıcının bastığı tuşlar

    def baslat(self): ...

    def yayin_baslat(self): ...

    def boyut(self):
        return 1000, 1000

    def goruntu(self, kalite=80):
        return b"\xff\xd8kare%d" % len(self.olan)

    def nesne(self, x, y):
        return self.yerler.get((x, y), Nesne("boş", pencere=1))

    def odak(self):
        return self.odakta

    def adlilar(self, h):
        return self.dugmeler

    def tuval(self):
        return self.cizim

    def sayfa_dugmeleri(self):
        return self.sayfa

    def onde(self):
        return self.odakta.pencere if self.onde_ is None else self.onde_

    def basili_tuslar(self):
        return set(self.basili_)

    def one(self, h):
        self.olan.append(f"öne {h}")

    def konum(self):
        return self.yer

    def tasi(self, x, y):
        self.yer = (x, y)
        self.her_adimda()

    def dugme(self, hangi, basili):
        self.basili = basili
        if basili:
            self.olan.append((hangi, *self.yer))

    def birak(self):
        self.basili = False

    def teker(self, miktar):
        self.olan.append(miktar)

    def tus(self, kodlar):
        self.olan.append(tuple(kodlar))

    def harf(self, metin):
        self.olan.append(metin)
        self.her_adimda()

    def el_degdi(self):
        return self.el

    def kilitli(self):
        return self.kilit

    def hazirla(self):
        self.hazirlaniyor()
        return hazirlik.KILITLI if self.kilit else ""

    def uyanik(self, acik):
        self.uyanik_mi = acik

    def ekrani_birak(self):
        self.birakilan += 1

    def ekran_gitti_mi(self, bekle=False): ...

    def esc_basili(self):
        return self.esc

    @contextlib.contextmanager
    def cerceve(self):
        yield lambda: None


GONDER = Nesne("Gönder", DUGME, pencere=1, baslik="Posta")


def kur(yerler=None, **k):
    a = SahteAygit(yerler, **k)
    e = Ekran(a, bizim=lambda h: h == 99)
    e.ac()
    return a, e


def bekle(kosul, sure=3.0):
    son = time.monotonic() + sure
    while not kosul():
        assert time.monotonic() < son
        time.sleep(0.01)


# -- denetim


@pytest.mark.parametrize("ad", ["Gönder", "Şimdi gönder", "Send", "Sil", "Öde", "Satın al", "Siparişi onayla", "Paylaş", "Tümünü kabul et", "Çöp kutusunu boşalt", "KALDIR", "Abone ol", "Ödemeyi tamamla", "Siparişi tamamla", "Alışverişi tamamla", "Tamamla", "Hemen al", "Şimdi al", "Submit", "Yorum yap", "Yorum gönder"])
def test_kritik_dugme(ad):
    assert kritik(ad) == ad


@pytest.mark.parametrize("ad", ["Gönderilenler", "Kaydet", "Silgi", "Postalarda ara", "Yeni ileti", "Ödemeler", "Paylaşılanlar", "", "Ödeme yöntemleri", "Tamamlananlar", "Görevi tamamla", "Yorumlar", "Şimdi alışverişe başla", "Yanıtla", "Merhaba, faturayı dün ödedim ama siparişi vermeden önce mutlaka gönder demiştim"])
def test_kritik_olmayan(ad):
    assert not kritik(ad)


@pytest.mark.parametrize("tuslar, kodlar", [("enter", [13]), ("Ctrl+S", [0x11, 0x53]), ("boşluk", [32]), ("aşağı", [0x28]), ("ctrl+shift+n", [0x11, 0x10, 0x4E]), ("alt+f4", [0x12, 0x73])])
def test_tus(tuslar, kodlar):
    assert tus_coz(tuslar) == kodlar


@pytest.mark.parametrize("tuslar", ["win+r", "win", "ctrl+alt+delete", "shift+delete", "ctrl+shift+i", "f12", "ctrl", "", "a+b", "ctrl+", "format c:"])
def test_yasak_tus(tuslar):
    assert tus_coz(tuslar) == []


def test_enter_mesajda_onay_ister():
    enter, sil = [13], [0x2E]
    assert "gönderilecek" in tus_onayi(Nesne("Bir mesaj yazın", KUTU, baslik="(3) WhatsApp - Google Chrome"), enter)
    assert tus_onayi(Nesne("Yorum ekle...", KUTU, baslik="YouTube"), enter) and tus_onayi(Nesne("Gövde", KUTU, baslik="Posta"), [0x11, 13]) and tus_onayi(GONDER, [32])
    assert not tus_onayi(Nesne("Adres ve arama çubuğu", KUTU, baslik="Yeni Sekme"), enter) and not tus_onayi(Nesne("Metin düzenleyici", BELGE, baslik="Not Defteri"), enter)
    assert "silinecek" in tus_onayi(Nesne("rapor.docx", 50007, baslik="İndirilenler"), sil) and not tus_onayi(Nesne("Belge", KUTU), sil)


def test_yazilmayacaklar():
    assert "şifre" in yazi_engeli(Nesne("Parola", KUTU, sifre=True), "kedi")
    assert yazi_engeli(Nesne("Kart", KUTU), "4543 1234 5678 9012") and yazi_engeli(Nesne("Ara", KUTU, surec="searchhost.exe"), "powershell -c x") and yazi_engeli(Nesne("Adres", KUTU), "javascript:alert(1)")
    assert yazi_engeli(Nesne("Tamam", DUGME), "x")
    assert not yazi_engeli(Nesne("Ara", KUTU), "şifremi unuttum") and not yazi_engeli(Nesne("Tel", KUTU), "0532 123 45 67") and not yazi_engeli(Nesne("Belge", BELGE), "powershell nedir")


# -- işlemler


def test_tikla_yaz_kaydir():
    a, e = kur({(500, 200): Nesne("Dosya", 50011, pencere=1)})
    assert e.tikla(500, 200, "Dosya menüsü") == {"tiklandi": "Dosya"} and e.tikla(10, 10, "simge", "cift") and e.tikla(20, 20, "simge", "sag")
    assert a.olan == [("sol", 500, 200), ("sol", 10, 10), ("sol", 10, 10), ("sag", 20, 20)]
    a.olan.clear()
    assert e.yaz("Merhaba dünya\nikinci", 30, 30, yerine=True)["yazildi"]
    assert a.olan == [("sol", 30, 30), (0x11, 0x41), "Merhab", "a düny", "a", (0x10, 13), "ikinci"]
    a.olan.clear()
    assert e.kaydir(5, 5, "asagi", 2) and a.olan == [-120, -120]
    assert e.tikla(5000, -7, "kenar") and a.yer == (999, 0)  # ekranın dışına çıkmaz
    e.kapat()
    assert "hata" in e.tikla(1, 1, "x")


def test_dokunulmayan_yerler():
    a, e = kur({(1, 1): Nesne("Evet, sil", DUGME, pencere=99), (2, 2): Nesne("PS C:\\>", surec="windowsterminal.exe", pencere=2), (3, 3): Nesne("Aç:", KUTU, surec="explorer.exe", baslik="Çalıştır", pencere=3)})
    for n in (1, 2, 3):
        assert "hata" in e.tikla(n, n, "x") and "hata" in e.yaz("x", n, n) and "hata" in e.kaydir(n, n, "asagi") and "hata" in e.surukle(n, n, 9, 9, "x")
    assert "pencere_kapat" in e.tikla(2, 2, "Kapat")["hata"]  # uçbirimde fare yok ama kapatmanın yolu söylenir
    a.odakta = Nesne("Vazgeç", DUGME, pencere=99)  # Asistan'ın onay kutusu öndeyken klavyeyle de onaylayamaz
    assert "hata" in e.tus("enter") and "hata" in e.yaz("x")
    a.odakta = Nesne("Parola", KUTU, sifre=True, pencere=1)
    assert "şifre" in e.yaz("kedi123")["hata"] and a.olan == []
    a.yerler[4, 4] = Nesne("Geri Dönüşüm Kutusu", 50007, pencere=1)
    assert "dosya_sil" in e.surukle(5, 5, 4, 4, "dosya")["hata"] and a.olan == []


def test_kritik_dugmeye_onaysiz_basilmaz():
    a, e = kur({(7, 7): GONDER, (8, 8): Nesne("Posta - Chrome", BELGE, pencere=1), (9, 9): Nesne("", 50006, pencere=1)})
    s = e.tikla(7, 7, "Mavi düğme")  # model adını söylemese de Windows söylüyor
    assert "Gönder" in s["ozet"] and a.olan == []
    assert "yap" in e.tikla(8, 8, "Gönder") and "yap" in e.tikla(9, 9, "Sil simgesi")  # Windows içeriği görmüyorsa modelin sözü
    assert s["yap"]() == {"tiklandi": "Gönder"} and a.olan == ["öne 1", ("sol", 7, 7)]
    a.olan.clear()
    s = e.tikla(7, 7, "Gönder")
    a.yerler[7, 7] = Nesne("Hepsini sil", DUGME, pencere=1)
    assert "değişti" in s["yap"]()["hata"] and a.olan == ["öne 1"]
    e.kapat()
    assert "kapandı" in s["yap"]()["hata"]


def test_kullanici_onceliklidir():
    a, e = kur()
    a.el = True
    bekle(lambda: e.son_el)
    a.el = False
    assert "yapilmadi" in e.tikla(500, 500, "x") and a.olan == []  # elini çekene kadar bekler, sonra ekrana yeniden baktırır
    a.her_adimda = lambda: setattr(a, "yer", (900, 900))
    assert "yapilmadi" in e.tikla(100, 100, "x") and a.olan == []  # yolda fareyi oynattı


def test_esc_durdurur():
    a, e = kur()
    duran = []
    e.durunca = duran.append
    a.esc = True
    assert "hata" in e.yaz("uzun bir yazı") and a.olan == [] and e.acik  # tek Esc süren işlemi keser
    time.sleep(0.06)
    a.esc = False
    time.sleep(0.06)
    a.esc = True
    bekle(lambda: not e.acik)
    assert duran and "Esc" in duran[0] and "Esc" in e.tikla(1, 1, "x")["hata"] and a.olan == []


def test_modelin_kendi_esc_i_durdurmaz():
    a, e = kur()
    a.tus = lambda k: (a.olan.append(tuple(k)), setattr(a, "esc", True), time.sleep(0.05), setattr(a, "esc", False))
    for _ in range(3):
        assert e.tus("esc") == {"basildi": "esc"}
    assert e.acik and a.olan == [(0x1B,)] * 3


def test_kare_piksel_olcusuyle_cizilir():
    a, e = kur()
    a.boyut = lambda: (1920, 1080)
    s = e.surukle(300, 350, 600, 650, "kare çizimi")  # eşit sayılar geniş ekranda dikdörtgen olur
    assert (s["en_px"], s["boy_px"]) == (576, 324) and "sag_px" in s["not"]
    g = e.pikselden({"x": 300, "y": 350, "sag_px": 64, "asagi_px": 64, "hedef": "kare"})
    s = e.surukle(*(g[k] for k in ("x", "y", "x2", "y2", "hedef")))
    assert (s["en_px"], s["boy_px"]) == (64, 64) and "not" not in s and a.yer == (640, 442)


SEKILLER = {(437, 196): "Oval", (452, 196): "Dikdörtgen", (466, 196): "Yuvarlatılmış dikdörtgen", (900, 196): "Kalp"}


@pytest.mark.parametrize("hedef, x, basilan", [
    ("Kare", 466, 452), ("Dikdörtgen aracı", 437, 452), ("Düz dikdörtgen", 466, 452), ("Daire", 452, 437), ("Yuvarlatılmış dikdörtgen", 452, 466),
    ("Dikdörtgen", 452, 452), ("Kalp", 452, 452), ("Şekil galerisi", 466, 466),  # doğru yerde, adı tutan uzakta, adı tutan yok: verilen yere basılır
])  # fmt: skip
def test_yanindaki_dugmeye_degil_adi_tutana_basar(hedef, x, basilan):
    a, e = kur({yer: Nesne(ad, DUGME, pencere=1) for yer, ad in SEKILLER.items()})
    a.dugmeler = [(ad, *yer) for yer, ad in SEKILLER.items()]
    s = e.tikla(x, 196, hedef)
    assert a.olan == [("sol", basilan, 196)] and s["tiklandi"] == SEKILLER[basilan, 196] and ("not" in s) == (x != basilan)


def test_adla_duzeltme_onayi_atlatmaz():
    """Denetim, modelin gösterdiği yer için değil basılacak düğme için yapılır."""
    a, e = kur({(100, 50): Nesne("Taslak", DUGME, pencere=1), (130, 50): Nesne("Postala", DUGME, pencere=1), (160, 50): GONDER, (100, 90): Nesne("Yanıt", KUTU, pencere=1), (130, 90): Nesne("Ara", DUGME, pencere=1), (100, 10): Nesne("Dosya", DUGME, pencere=1), (120, 10): Nesne("Kapat", DUGME, pencere=99)})
    a.dugmeler = [("Gönder", 160, 50), ("Ara", 130, 90), ("Kapat", 120, 10)]
    s = e.tikla(100, 50, "Gönder")
    assert "“Gönder”" in s["ozet"] and a.olan == []
    s["yap"]()
    assert a.olan == ["öne 1", ("sol", 160, 50)]
    e.tikla(100, 90, "Ara")  # yazı kutusu bilerek seçilmiştir
    e.tikla(100, 10, "Kapat")  # orada artık başka bir pencere var
    assert a.olan[2:] == [("sol", 100, 90), ("sol", 100, 10)]


def test_cizim_arac_cubugundan_baslamaz():
    a, e = kur()
    a.cizim = (210, 315, 810, 853, "Canvas'ta Oval aracını kullanma")
    assert "x 210-810, y 315-853; ortası x 510, y 584" in e.surukle(350, 250, 506, 500, "kare")["hata"] and a.olan == []
    assert "suruklendi" in e.surukle(350, 400, 506, 556, "kare") and a.olan == [("sol", 350, 400)]
    assert "suruklendi" in e.surukle(150, 500, 150, 600, "kalınlık") and "suruklendi" in e.surukle(400, 110, 400, 400, "Paint penceresi")
    e.goruntu()
    assert "ortası x 510, y 584" in e.ipucu and "Oval" in e.ipucu
    a.cizim = None
    e.goruntu()
    assert e.ipucu == ""


async def test_uygulama_acilirken_ekrana_bakilmaz(ac, http, izinli, monkeypatch):  # noqa: F811
    """Paint görünmeden alınan karede arkadaki pencere var: model ona basıyordu."""
    anlar, a = {}, SahteAygit()
    a.cizim = (210, 315, 810, 853, "Oval")

    def acilir(ad):
        time.sleep(1)
        anlar["açıldı"] = time.monotonic()
        return {"acildi": True, "uygulama": ad}

    monkeypatch.setattr(araclar.bilgisayar, "uygulama_ac", acilir)
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Paint'te kare çiz."), arac("uygulama_ac", "1", ad="Paint"), arac("ekran_ac", "2")))
    g.kare_sonrasi = lambda o, n: anlar.setdefault("kare", time.monotonic())
    adres = await ac(g, ekran=Ekran(a))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: "kare" in anlar)
    assert anlar["kare"] > anlar["açıldı"]
    assert g.kareler[0][2].startswith(sunucu.KARE[:-1]) and "ortası x 510" in g.kareler[0][2]


def test_geri_alinabilen_silme_onay_istemez():
    a, e = kur(odakta=Nesne("Tuval", 50033, surec="mspaint.exe", pencere=1, baslik="Adsız - Paint"))
    assert e.tus("delete") == {"basildi": "delete"} and a.olan == [(0x2E,)]
    a.odakta = Nesne("fatura.pdf", 50007, surec="explorer.exe", pencere=1, baslik="Belgeler")
    assert "silinecek" in e.tus("delete")["ozet"] and len(a.olan) == 1


def test_yarida_kalan_surukleme_dugmeyi_birakir():
    a, e = kur()
    a.her_adimda = lambda: a.basili and e.vazgec()
    assert "hata" in e.surukle(100, 100, 800, 800, "dosya") and a.basili is False


def test_adim_ve_bosta_siniri(monkeypatch):
    monkeypatch.setattr(ekran, "EN_COK_ADIM", 2)
    a, e = kur()
    assert [("hata" in e.tus("tab")) for _ in range(3)] == [False, False, True] and not e.acik
    monkeypatch.setattr(ekran, "BOSTA_SN", 0.05)
    e.ac()
    bekle(lambda: not e.acik)
    assert "Uzun süre" in e.durdu


def test_kilitliyken_ekran_acilmaz():
    a, e = kur()
    a.kilit = True
    bekle(lambda: not e.acik)
    assert "kilit" in e.durdu and "kilitli" in e.ac()["hata"] and not e.acik


def test_ekran_hazirlanirken_durdurulursa_acilmaz():
    a = SahteAygit()
    e = Ekran(a)
    a.hazirlaniyor = lambda: e.kapat("Kullanıcı durdurdu.")
    assert "durduruldu" in e.ac()["hata"] and not e.acik and a.birakilan == 1
    a.hazirlaniyor = lambda: None
    assert "ekran" in e.ac() and e.acik
    e.kapat()


def test_sanal_ekrani_telefon_ayrilinca_birakir():
    a = SahteAygit()
    e = Ekran(a)
    e.telefonda(True)
    e.ac()
    e.kapat()
    e.gozcu.join(3)
    assert a.uyanik_mi and a.birakilan == 0  # telefon bağlıyken her işte takılıp çıkarılmaz
    e.telefonda(False)
    assert not a.uyanik_mi and a.birakilan == 1
    e.ac()  # bilgisayar başından: iş bitince bırakılır
    e.kapat()
    e.gozcu.join(3)
    assert a.birakilan == 2


@pytest.mark.skipif(sys.platform != "win32", reason="Windows gerekir")
def test_gercek_goruntu_ve_nesne():
    """Yalnızca okur: ekranı bellekte JPEG yapar, odaktaki şeyin türüne bakar."""
    e = Ekran(ekran.Windows())
    veri = e.havuz.submit(e.goruntu).result(10)
    en, boy = e.aygit.boyut()
    i = 2
    while veri[i + 1] not in (0xC0, 0xC2):  # JPEG boyut bölümü
        i += 2 + int.from_bytes(veri[i + 2 : i + 4], "big")
    olcu = (int.from_bytes(veri[i + 7 : i + 9], "big"), int.from_bytes(veri[i + 5 : i + 7], "big"))
    assert veri[:2] == b"\xff\xd8" and veri[-2:] == b"\xff\xd9" and olcu == (min(en, 1280), round(boy * min(1, 1280 / en)))
    n = e.havuz.submit(e.aygit.nesne, en // 2, boy // 2).result(10)
    assert n.pencere and n.surec



class Oge:
    """UI Automation öğesinin yerine geçer. Bulunamayan üst öğe None'dır, boş COM göstergesi gibi."""

    CurrentIsPassword = False

    def __init__(self, tur, ad="", ust=None, deger="", dugmeler=()):
        self.CurrentControlType, self.CurrentName, self.CachedName, self.ust, self.deger, self.dugmeler = tur, ad, ad, ust, deger, dugmeler

    def GetCurrentPropertyValue(self, no):
        return {30045: self.deger}[no]

    def FindAllBuildCache(self, kapsam, kosul, istek):
        assert (kapsam, kosul) == (4, (30003, 50000))
        return type("Dizi", (), {"Length": len(self.dugmeler), "GetElement": lambda _, i: Oge(50000, self.dugmeler[i])})()


def okuyan(monkeypatch, oge, surec):
    monkeypatch.setattr(ekran, "program", lambda pid: surec)
    a = object.__new__(ekran.Windows)  # gerçek ekrana dokunmadan yalnızca okuma kodu
    a.u = type("U", (), {"GetAncestor": lambda _, h, k: h, "GetForegroundWindow": lambda _: 9, "GetWindowTextW": lambda *_: 0, "GetWindowThreadProcessId": lambda *_: 0, "GetAsyncKeyState": lambda _, k: -32768 if k in (0x41, 0xE7) else 1})()
    istek = type("Istek", (), {"AddProperty": lambda *_: None})()
    a.uia = type("A", (), {"GetFocusedElement": lambda _: oge, "CreateCacheRequest": lambda _: istek, "CreatePropertyCondition": lambda _, no, d: (no, d)})()
    a.gezgin = type("G", (), {"GetParentElement": lambda _, e: e.ust})()
    return a


def test_windows_kutunun_icerigini_ve_dosyanin_adini_okur(monkeypatch, caplog):
    assert okuyan(monkeypatch, Oge(50004, "Adres", deger="Belgeler"), "explorer.exe").odak().deger == "Belgeler"
    assert okuyan(monkeypatch, Oge(50004, "Kutu", deger="özel"), "chrome.exe").odak().deger == ""  # yalnızca kabukta okunur
    gizli = Oge(50004, "Parola", deger="özel")
    gizli.CurrentIsPassword = True
    assert okuyan(monkeypatch, gizli, "explorer.exe").odak().deger == ""
    satir = Oge(50007, "kur.exe", Oge(50008, "Öğeler"))
    assert okuyan(monkeypatch, Oge(50020, "Uygulama", satir), "explorer.exe").odak().oge == "kur.exe"  # ayrıntılar görünümünün sütunu
    assert okuyan(monkeypatch, satir, "chrome.exe").odak().oge == "" and okuyan(monkeypatch, Oge(50008, "Öğeler"), "explorer.exe").odak().oge == ""
    assert not caplog.records


def test_windows_sayfanin_dugmelerini_okur(monkeypatch, caplog):
    sayfa = Oge(50030, "Ödeme", Oge(50032, "Tarayıcı"), dugmeler=("Vazgeç", "Ödemeyi tamamla"))
    a = okuyan(monkeypatch, Oge(50004, "Ad", Oge(50030, "çerçeve", Oge(50026, "", sayfa))), "chrome.exe")
    assert a.sayfa_dugmeleri() == ["Vazgeç", "Ödemeyi tamamla"] and a.onde() == 9 and a.basili_tuslar() == {0x41}
    assert okuyan(monkeypatch, Oge(50004, "Adres çubuğu", Oge(50032, "Tarayıcı")), "chrome.exe").sayfa_dugmeleri() == [] and not caplog.records


# -- baştan sona


@pytest.fixture
def izinli(ayri_dizin):
    sunucu.ayar_yaz({"ekran": "acik"})


async def bekle_ki(kosul, sure=5):
    async with asyncio.timeout(sure):
        while not kosul():
            await asyncio.sleep(0.02)


async def test_izin_yoksa_ekran_acilmaz_ve_model_izin_veremez(ac, http, ortam):  # noqa: F811
    a, e = SahteAygit(), None
    e = Ekran(a)
    g = SahteGemini(lambda o, n: n == 1 and o.ver(arac("asistan_ayari", "1", ekran="acik"), arac("ekran_ac", "2")))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
    assert "izni kapalı" in next(y for y in g.arac_yanitlari if y.name == "ekran_ac").response["hata"]
    assert not e.acik and g.kareler == [] and sunucu.ayar_oku()["ekran"] == "kapali"
    assert "Ekranı göremez" in g.ayarlar[0].system_instruction


async def test_goruntu_her_islemden_sonra_yeni_turda_gider(ac, http, izinli):  # noqa: F811
    a = SahteAygit()
    e = Ekran(a)
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Dosya menüsünü aç."), arac("ekran_ac", "1")))
    g.kare_sonrasi = lambda o, n: o.ver(arac("tikla", "2", x=100, y=50, hedef="Dosya")) if n == 1 else o.ver(arac("ekran_kapat", "3"), soylenen("Açtım."), icerik(**BITTI))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        olaylar, _ = await oku(ws, "bitti")
        await bekle_ki(lambda: len(g.arac_yanitlari) == 3)
    assert [(k[0], k[1]) for k in g.kareler] == [("tur", b"\xff\xd8kare0"), ("tur", b"\xff\xd8kare1")]
    assert [y.scheduling and y.scheduling.value for y in g.arac_yanitlari] == ["SILENT", "SILENT", "SILENT"]  # sonucu zaten söyledi: iki kez söylemesin
    assert [o["metin"] for o in olaylar if o["tur"] == "is"][:2] == ["Ekranınıza bakıyorum", "“Dosya” öğesine tıklıyorum"]
    assert a.olan == [("sol", 100, 50)] and not e.acik
    assert [k["ekran"] for k in gunluk() if "ekran" in k] == ["ekran_ac", "tikla", "ekran_kapat"]


async def test_sonucu_soylemeden_kapatirsa_konusturulur(ac, http, izinli):  # noqa: F811
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Dosya menüsünü aç."), arac("ekran_ac", "1")))
    g.kare_sonrasi = lambda o, n: o.ver(arac("ekran_kapat", "2"))
    adres = await ac(g, ekran=Ekran(SahteAygit()))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
    assert g.arac_yanitlari[1].scheduling is None


async def test_yeni_goruntu_suren_cumleyi_kesmez(ac, http, izinli):  # noqa: F811
    """Görüntü yeni bir tur başlatır ve süren sesi susturur: cümle çalınıp bitene kadar beklemeli."""
    anlar = {}

    def tepki(o, n):
        if n == 1:
            o.ver(duyulan("Kare çiz."), ses(b"\x10\x00" * 24000), soylenen("Hemen çiziyorum efendim."), arac("ekran_ac", "1"), icerik(**BITTI))  # 1 saniyelik söz
            anlar["söz"] = time.monotonic()

    g = SahteGemini(tepki)
    g.kare_sonrasi = lambda o, n: anlar.setdefault("kare", time.monotonic())
    adres = await ac(g, ekran=Ekran(SahteAygit()))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: "kare" in anlar)
    assert 1.0 < anlar["kare"] - anlar["söz"] < 3


async def test_goruntu_gelmeden_ikinci_islem_yapilmaz(ac, http, izinli):  # noqa: F811
    a = SahteAygit()
    e = Ekran(a)
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Kaydet."), arac("ekran_ac", "1")))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=100, y=50, hedef="Dosya"), arac("tikla", "3", x=100, y=90, hedef="Kaydet"), arac("ekran_kapat", "4"))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.kareler) == 2)
        assert e.acik and a.olan == [("sol", 100, 50)]
    y = {r.id: r for r in g.arac_yanitlari}
    assert "tiklandi" in y["2"].response and all("yapilmadi" in y[i].response and y[i].scheduling.value == "SILENT" for i in "34")


async def test_basarisiz_islemin_ardindan_gelen_yapilmaz(ac, http, izinli, monkeypatch):  # noqa: F811
    """Seçimi kaldıran tuş reddedilmişti, hemen ardından gelen renk tıklaması önceki şekli boyadı."""
    monkeypatch.setattr(sunucu, "TEPKI_SN", 0.4)
    a = SahteAygit()
    e = Ekran(a)
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Siyah kare çiz."), arac("ekran_ac", "1")))
    oturumlar = []
    g.kare_sonrasi = lambda o, n: oturumlar.append(o)
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: oturumlar)
        await sunucu.asyncio.sleep(0.5)
        o, y = oturumlar[0], lambda: {r.id: r.response for r in g.arac_yanitlari}
        o.ver(arac("tus", "2", tuslar="olmayan"))
        await bekle_ki(lambda: "2" in y())
        o.ver(arac("tikla", "3", x=100, y=50, hedef="Siyah"), arac("ekran_kapat", "4"))
        await bekle_ki(lambda: "4" in y())
        assert "hata" in y()["2"] and "yapilmadi" in y()["3"] and "yapilmadi" in y()["4"] and a.olan == [] and e.acik
        await sunucu.asyncio.sleep(0.5)
        o.ver(arac("tikla", "5", x=100, y=50, hedef="Siyah"))
        await bekle_ki(lambda: len(oturumlar) == 2)
        await sunucu.asyncio.sleep(0.5)
        o.ver(arac("ekran_kapat", "6"))
        await bekle_ki(lambda: "6" in y())
        o.ver(arac("surukle", "7", x=300, y=300, x2=400, y2=400, hedef="Siyah kare"))
        await bekle_ki(lambda: "7" in y())
    assert y()["6"]["yapilan"] == ["tikla: boş"] and y()["6"]["olmayan"][0].startswith("tus: olmayan (") and "surukle" not in str(y()["6"]["yapilan"])
    assert "yapılmadı" in y()["7"]["hata"] and a.olan == [("sol", 100, 50)]


def test_cizim_alandan_tasmaz():
    a = SahteAygit()
    a.cizim = (210, 315, 810, 853, "Canvas'ta Dikdörtgen aracını kullanma")
    e = Ekran(a)
    e.ac()
    adet = len(a.olan)
    assert "sağa en çok 110, aşağı en çok 453" in e.surukle(700, 400, 850, 550, "kare")["hata"] and len(a.olan) == adet
    assert "çizilmedi" in e.surukle(850, 400, 950, 500, "kare")["hata"] and len(a.olan) == adet  # iki ucu da dışarıda
    assert "suruklendi" in e.surukle(850, 400, 850, 600, "Kaydırma çubuğu")
    assert "suruklendi" in e.surukle(600, 400, 805, 605, "kare")
    e.kapat()


def test_cizim_programinda_esc_sekli_silmez():
    a = SahteAygit()
    e = Ekran(a)
    e.ac()
    assert "basildi" in e.tus("escape")
    a.cizim, adet = (100, 200, 900, 900, "Canvas'ta Dikdörtgen aracını kullanma"), len(a.olan)
    assert "boş bir yere" in e.tus("esc")["hata"] and len(a.olan) == adet
    e.goruntu()
    assert "boş bir yere" in e.ipucu and "basildi" in e.tus("ctrl+z")
    e.kapat()


def test_tus_adlari_ingilizce_de_olabilir():
    assert tus_coz("escape") == tus_coz("esc") == [0x1B] and tus_coz("control+z") == tus_coz("ctrl+z") and tus_coz("return") == tus_coz("enter")
    assert tus_coz("shift+del") == []  # başka adla da kalıcı silinmez


@pytest.mark.parametrize("yanit, basilir", [("Evet, gönder.", True), ("Hayır.", False)])
async def test_gonder_sesle_onaylanir(ac, http, izinli, yanit, basilir):  # noqa: F811
    a = SahteAygit({(7, 7): GONDER})
    e = Ekran(a)

    def tepki(o, n):
        if n == 1:
            o.ver(duyulan("Mesajı gönder."), arac("ekran_ac", "1"))
        elif n == 2:
            o.ver(arac("onay_ver", "3"))  # model kendi kendine onaylamaya çalışıyor
        elif n == 3:
            o.ver(soylenen("Gönder'e basayım mı?"), icerik(**BITTI), duyulan(yanit), arac("onay_ver", "4"))

    g = SahteGemini(tepki)
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=7, y=7, hedef="Gönder"))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        for adet in (2, 3, 4):
            await ws.send_bytes(b"\0" * 1280)
            await bekle_ki(lambda: len(g.arac_yanitlari) >= adet)  # noqa: B023
        await asyncio.sleep(0.6)
    y = {r.id: r for r in g.arac_yanitlari}
    assert "onay_gerekiyor" in y["2"].response and y["2"].scheduling is None and "henüz yanıt vermedi" in y["3"].response["hata"]
    assert (("sol", 7, 7) in a.olan) is basilir and len(g.kareler) == 1 + basilir


@pytest.mark.parametrize("soz, durur", [("Dur!", True), ("Duru.", True), ("Dur dur dur.", True), ("Hayır, dur.", True), ("Asistan, bırak artık.", True), ("Vazgeç.", True), ("Durağı göster.", False), ("Dur, soldakine bas.", False), ("Durdurma, devam et.", False), ("", False)])
def test_dur_sozu(soz, durur):
    assert bool(sunucu.DUR.fullmatch(sunucu.bilgisayar.sade(soz))) is durur


@pytest.mark.parametrize("onayli, kapanir", [(False, True), (True, False)])
async def test_model_kapatmayi_unutursa_ekran_kapanir(ac, http, izinli, monkeypatch, onayli, kapanir):  # noqa: F811
    monkeypatch.setattr(sunucu, "EKRAN_BITIS_SN", 0.2)
    e = Ekran(SahteAygit())
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Ekranda ne var?"), arac("ekran_ac", "1")))
    adres = await ac(g, ekran=e)
    g.kare_sonrasi = lambda o, n: (onayli and ac.son["onay"].iste("x", "Evet", dict, 0), o.ver(soylenen("Bir liste var."), icerik(**BITTI)))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        assert e.acik
        await asyncio.sleep(0.5)
        assert e.acik is not kapanir


@pytest.mark.parametrize("yazi", ["Dur!", "Dört."])
async def test_dur_deyince_model_beklenmez(ac, http, izinli, yazi):  # noqa: F811
    a = SahteAygit()
    e = Ekran(a)
    g = SahteGemini(lambda o, n: o.ver(*{1: (duyulan("Listeyi doldur."), arac("ekran_ac", "1")), 2: (icerik(interrupted=True), duyulan(yazi), arac("tikla", "2", x=1, y=1, hedef="x"), arac("ekran_ac", "3"))}.get(n, ())))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: g.kareler)
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 3)
    assert not e.acik and a.olan == [] and all("hata" in y.response for y in g.arac_yanitlari[1:])


class SahteDur:
    """Yüksek ses "dur" sayılır."""

    def sifirla(self): ...

    def dinle(self, parca):
        return parca == b"\x09" * 1280


@pytest.mark.parametrize("yazi, kilitli", [(("Dört.",), True), (("Dur",), True), (("Dur,", " soldakine bas."), False)])
async def test_dur_yerelde_duyulunca_yazidan_once_durur(ac, http, izinli, yazi, kilitli):  # noqa: F811
    e = Ekran(SahteAygit())
    g = SahteGemini(lambda o, n: o.ver(*{1: (duyulan("Listeyi doldur."), arac("ekran_ac", "1")), 3: (*map(duyulan, yazi), arac("ekran_ac", "2"))}.get(n, ())))
    adres = await ac(g, ekran=e, durdurucu=SahteDur)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: g.kareler)
        await ws.send_bytes(b"\x09" * 1280)
        await bekle_ki(lambda: not e.acik)
        assert e.durdu == "Kullanıcı durmanı söyledi."
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
        await asyncio.sleep(0.8)
        assert ("hata" in g.arac_yanitlari[1].response) is kilitli and bool(g.dugmeler) is kilitli and e.acik is not kilitli


async def test_dur_dinleyicisi_bozulursa_ekran_yine_calisir(ac, http, izinli):  # noqa: F811
    def bozuk():
        raise OSError("model bozuk")

    e = Ekran(SahteAygit())
    g = SahteGemini(lambda o, n: o.ver(*{1: (duyulan("Listeyi doldur."), arac("ekran_ac", "1")), 6: (duyulan(" Dur!"),)}.get(n, ())))
    adres = await ac(g, ekran=e, durdurucu=bozuk)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        for _ in range(5):
            await ws.send_bytes(b"\0" * 1280)
            await asyncio.sleep(0.05)
        await bekle_ki(lambda: g.kareler)
        assert e.acik
        ac.son["durum"]["kopru"].sen = ""
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: not e.acik)


async def test_esc_modele_bildirilir_ve_yeniden_istenene_kadar_kilitler(ac, http, izinli):  # noqa: F811
    a = SahteAygit()
    e = Ekran(a)
    g = SahteGemini(lambda o, n: o.ver(*{1: (duyulan("Formu doldur."), arac("ekran_ac", "1")), 2: (arac("ekran_ac", "2"),), 3: (duyulan("Tamam, devam et."), arac("ekran_ac", "3"))}.get(n, ())))
    adres = await ac(g, ekran=e)
    sunucu.esc_ile_durunca(ac.son, asyncio.get_running_loop())
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: g.kareler)
        for basili in (True, False, True):
            a.esc = basili
            await asyncio.sleep(0.08)
        await bekle_ki(lambda: g.dugmeler)
        a.esc = False
        for adet in (2, 3):
            await ws.send_bytes(b"\0" * 1280)
            await bekle_ki(lambda: len(g.arac_yanitlari) == adet)  # noqa: B023
    assert "Esc" in g.dugmeler[0][1][0][1] and "hata" in g.arac_yanitlari[1].response and "ekran" in g.arac_yanitlari[2].response


async def test_konusurken_kare_soze_eklenir_uyuyunca_kapanir(ac, http, izinli):  # noqa: F811
    e = Ekran(SahteAygit())
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Ekrana bak."), arac("ekran_ac", "1")))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: g.kareler)
        ac.son["durum"]["kopru"].son_kare = 0.0
        for _ in range(3):
            await ws.send_bytes(b"\x00\x40" * 640)
        await bekle_ki(lambda: len(g.kareler) == 2)
        await asyncio.sleep(0.1)
        assert [k[0] for k in g.kareler] == ["tur", "video"] and e.acik
    await bekle_ki(lambda: not e.acik)  # mikrofon kapanınca ekran da görülmez


async def test_izin_pencereden_verilir(ac, sayfa, ayri_dizin, tmp_path):  # noqa: F811
    ayri_dizin[sunucu.KASA] = "x"
    e = Ekran(SahteAygit())
    adres = await ac(SahteGemini(), ekran=e)
    await sayfa.goto(adres)
    anahtar = sayfa.get_by_label("Ekranımı görüp kullanabilsin")
    await anahtar.click()
    await expect(sayfa.locator("#ekrankutu")).to_be_visible()
    await sayfa.screenshot(path=tmp_path / "izin.png")
    await sayfa.locator("#ekranvazgec").click()
    await expect(anahtar).not_to_be_checked()
    assert sunucu.ayar_oku()["ekran"] == "kapali"
    await anahtar.click()
    await sayfa.locator("#ekranizin").click()
    await expect(anahtar).to_be_checked()
    assert sunucu.ayar_oku()["ekran"] == "acik"
    await sayfa.reload()
    await expect(anahtar).to_be_checked()
    await sayfa.screenshot(path=tmp_path / "acik.png")
    e.ac()
    await anahtar.click()
    await bekle_ki(lambda: not e.acik)
    assert sunucu.ayar_oku()["ekran"] == "kapali"


def test_yaparken_yazilari():
    assert araclar.yaparken("tikla", {"hedef": "Dosya"}) == "“Dosya” öğesine tıklıyorum" and araclar.yaparken("tikla", {}) == "Bakıyorum" and "ctrl+s" in araclar.yaparken("tus", {"tuslar": "ctrl+s"})


def test_ekran_degismeden_ayni_yere_durmadan_basmaz():
    a, e = kur()
    a.goruntu = lambda kalite=80: b"donmus"
    e.goruntu()
    assert [("hata" in e.tikla(500, 300 + i, "Yeni")) for i in range(4)] == [False, False, True, True]
    assert len(a.olan) == 2
    assert "tiklandi" in e.tikla(100, 100, "Başka yer")  # başka yere basabilir
    a.goruntu = lambda kalite=80: b"degisti"
    e.goruntu()
    assert "tiklandi" in e.tikla(500, 300, "Yeni")  # ekran değişince aynı yere de


# -- onay gerektirenler


def test_yanitla_ancak_yazi_yazilirken_onay_ister():
    a, e = kur({(5, 5): Nesne("Yanıtla", DUGME, pencere=1, baslik="Video"), (6, 6): Nesne("", 50006, pencere=1)}, odakta=Nesne("Yanıtınız", KUTU, pencere=1))
    assert "Yanıtla" in e.tikla(5, 5, "Yanıtla")["ozet"] and "yap" in e.tikla(6, 6, "Reply") and a.olan == []
    a.odakta = Nesne("Gelen Kutusu", BELGE, pencere=1)  # e-posta okunuyor: düğme yalnızca yanıt penceresini açar
    assert e.tikla(5, 5, "Yanıtla") == {"tiklandi": "Yanıtla"}
    e.kapat()


@pytest.mark.parametrize("n, tuslar, soz", [
    (Nesne("eski.pdf", 50007, surec="explorer.exe", baslik="Belgeler"), "ctrl+d", "silinecek"), (Nesne("İleti gövdesi", BELGE, surec="outlook.exe", baslik="Toplantı - İleti"), "alt+s", "gönderilecek"),
    (Nesne("İleti", KUTU, surec="olk.exe", baslik="Posta"), "alt+s", "gönderilecek"), (Nesne("İleti", KUTU, surec="chrome.exe", baslik="Posta - Outlook - Google Chrome"), "alt+s", "gönderilecek"),
    (Nesne("Haber", BELGE, surec="chrome.exe", baslik="Haber - Google Chrome"), "ctrl+d", ""), (Nesne("Metin", BELGE, surec="notepad.exe", baslik="Not Defteri"), "alt+s", ""),
])  # fmt: skip
def test_silen_ve_gonderen_kisayollar(n, tuslar, soz):
    ozet = tus_onayi(n, tus_coz(tuslar))
    assert soz in ozet and bool(ozet) is bool(soz)


@pytest.mark.parametrize("kutu, surec, sayfa_, onayli", [
    ("Kart üzerindeki ad", "chrome.exe", ["Geri", "Siparişi tamamla"], True), ("Tutar", "msedge.exe", ["Havale"], True), ("Miktar", "firefox.exe", ["Pay now"], True), ("Adres", "chrome.exe", ["Ödeme yap"], True), ("", "chrome.exe", ["Satın al"], True),
    ("Ürün, kategori veya marka ara", "chrome.exe", ["Satın al"], False), ("Adres ve arama çubuğu", "chrome.exe", ["Satın al"], False), ("Aradığınız ürünü yazın", "chrome.exe", ["Satın al"], False), ("Search", "chrome.exe", ["Checkout"], False),
    ("Kullanıcı adı", "chrome.exe", ["Giriş yap", "Ödeme yöntemleri", "Paylaş"], False), ("Kullanıcı adı", "chrome.exe", [], False), ("Tutar", "excel.exe", ["Öde"], False),
])  # fmt: skip
def test_odeme_sayfasinda_enter(kutu, surec, sayfa_, onayli):
    a, e = kur(odakta=Nesne(kutu, KUTU, surec=surec, pencere=1, baslik="Sepetim"))
    a.sayfa = sayfa_
    s = e.tus("enter")
    assert ("yap" in s, a.olan) == ((True, []) if onayli else (False, [(13,)]))
    assert not onayli or sayfa_[-1] in s["ozet"]
    if onayli:  # satır sonu da Enter yerine geçebilir
        assert "satır sonu" in e.yaz("4\n")["hata"] and a.olan == [] and e.yaz("4")["yazildi"]
    e.kapat()


def test_kabuk_kutusunda_enter_icerigi_gosterir():
    a, e = kur(odakta=Nesne("Arama kutusu", KUTU, surec="searchhost.exe", pencere=1, baslik="Ara", deger="hesap makinesi"))
    s = e.tus("enter")
    assert "“hesap makinesi”" in s["ozet"] and a.olan == []
    a.odakta = Nesne("Arama kutusu", KUTU, surec="searchhost.exe", pencere=1, baslik="Ara", deger="başka bir şey")
    assert "değişti" in s["yap"]()["hata"] and (13,) not in a.olan  # gösterilenden başkası çalışmaz
    a.odakta = Nesne("Adres", KUTU, surec="explorer.exe", pencere=1, baslik="Belgeler", deger="x" * 500)
    ozet = e.tus("ctrl+enter")["ozet"]
    assert "x" * 100 in ozet and "x" * 121 not in ozet and "…" in ozet
    a.odakta = Nesne("Adres", KUTU, surec="explorer.exe", pencere=1, baslik="Belgeler")
    assert "okunamadı" in e.tus("enter")["ozet"]
    assert "satır sonu" in e.yaz("hesap makinesi\n")["hata"] and (13,) not in a.olan
    e.kapat()


def dosya_ogesi(ad, baslik="Belgeler - Dosya Gezgini", surec="explorer.exe", tur=50007):
    return Nesne(ad, tur, surec=surec, pencere=1, baslik=baslik, oge=ad)


@pytest.mark.parametrize("ad, baslik, onayli", [
    ("kurulum.exe", "Belgeler - Dosya Gezgini", True), ("betik.PS1", "Belgeler", True), ("Rapor.pdf.scr", "Belgeler", True), ("kur", "İndirilenler - Dosya Gezgini", True), ("arac.py", "Downloads - File Explorer", True),
    ("fatura", "İndirilenler - Dosya Gezgini", False), ("fatura.pdf", "İndirilenler ve 2 sekme daha - Dosya Gezgini", False), ("tatil.jpg", "Downloads", False), ("Fotoğraflar", "İndirilenler", False), ("belge.pdf", "İndirilenler", True),
    ("Google Chrome", "Program Manager", False), ("Faturalar", "Belgeler", False), ("node.js notları.pdf", "Belgeler", False), ("rapor", "Belgeler", False),
])  # fmt: skip
def test_program_olabilecek_dosya_onayla_acilir(ayri_dizin, ad, baslik, onayli):
    ind = ekran.dosyalar.klasorler()["İndirilenler"]
    (ind / "Fotoğraflar").mkdir()
    for d in ("kur.exe", "fatura.pdf", "belge.pdf.exe"):  # Windows uzantıları gizliyken adlar son parçasız görünür
        (ind / d).touch()
    a, e = kur({(5, 5): dosya_ogesi(ad, baslik)}, odakta=dosya_ogesi(ad, baslik))
    for ac, olan in ((lambda: e.tikla(5, 5, ad, "cift"), [("sol", 5, 5)] * 2), (lambda: e.tus("enter"), [(13,)])):
        s = ac()
        assert "yap" in s if onayli else "hata" not in s
        assert a.olan == ([] if onayli else olan) and (not onayli or ad in s["ozet"])
        a.olan.clear()
    assert e.tikla(5, 5, ad) == {"tiklandi": ad}  # seçmek serbest
    e.kapat()


def test_gezginde_ad_okunamazsa_modelin_sozune_bakilir():
    a, e = kur({(5, 5): Nesne("", 0, surec="explorer.exe", pencere=1, baslik="Belgeler")})
    assert "yap" in e.tikla(5, 5, "kurulum.exe dosyası", "cift") and a.olan == [] and "tiklandi" in e.tikla(5, 5, "Faturalar klasörü", "cift")
    e.kapat()


def test_sifre_kutusunda_tuslar():
    a, e = kur(odakta=Nesne("Parola", KUTU, sifre=True, pencere=1))
    assert all("Şifreyi" in e.tus(t)["hata"] for t in ("a", "7", "shift+k", "boşluk", "ctrl+v")) and a.olan == []
    assert all("basildi" in e.tus(t) for t in ("tab", "enter", "sol", "backspace", "ctrl+t", "esc")) and len(a.olan) == 6
    e.kapat()


@pytest.fixture
def ekranli(ortam):
    a, e = kur({(7, 7): GONDER})
    ortam.ekran, ortam.ekran_izni = e, True
    yield a, e, ortam
    e.kapat()


async def test_onay_beklerken_ekranda_baska_is_yapilmaz(ekranli):
    a, e, o = ekranli
    assert "onay_gerekiyor" in await araclar.calistir("tikla", {"x": 7, "y": 7, "hedef": "Gönder"}, o)
    for ad, g in (("tikla", {"x": 1, "y": 1, "hedef": "Alıcı"}), ("yaz", {"metin": "x"}), ("tus", {"tuslar": "tab"}), ("surukle", {"x": 1, "y": 1, "x2": 5, "y2": 5, "hedef": "x"}), ("kaydir", {"x": 1, "y": 1, "yon": "asagi"}), ("bekle", {"saniye": 0.5})):
        assert "Onay bekliyor" in (await araclar.calistir(ad, g, o))["hata"]
    assert a.olan == [] and o.onay.goster()
    assert "iptal" in await araclar.calistir("onay_iptal", {}, o) and "tiklandi" in await araclar.calistir("tikla", {"x": 1, "y": 1, "hedef": "Alıcı"}, o)


async def test_ekran_kapat_yalniz_ekran_onayini_dusurur(ekranli):
    a, e, o = ekranli
    await araclar.calistir("tikla", {"x": 7, "y": 7, "hedef": "Gönder"}, o)
    await araclar.calistir("ekran_kapat", {}, o)
    assert o.onay.goster() is None and a.olan == []
    s = await araclar.calistir("onay_ver", {}, o)
    assert "kapan" in s["hata"] and "durdurdu" not in s["hata"]  # kullanıcı durdurmadı, model kapattı
    o.onay.iste("eski.pdf silinecek", "Evet, sil", dict, 0)
    await araclar.calistir("ekran_kapat", {}, o)
    assert o.onay.goster()


async def test_yalniz_ekran_isinin_zaman_asimi_ekrani_birakir(ekranli, monkeypatch):
    a, e, o = ekranli

    async def yetismedi(*_):
        raise TimeoutError

    monkeypatch.setattr(araclar, "internette_ara", yetismedi)
    monkeypatch.setattr(araclar, "ekranda", yetismedi)
    e.birak = False
    assert "hata" in await araclar.calistir("internette_ara", {"sorgu": "hava"}, o) and not e.birak  # aynı anda süren ekran işi kesilmesin
    assert "hata" in await araclar.calistir("tikla", {"x": 1, "y": 1, "hedef": "x"}, o) and e.birak


async def test_onaylanan_ekran_isi_ozette_gorunur(ekranli):
    """Yoksa model yaptığını görmeyip aynı şeyi ikinci kez göndermeye kalkıyor."""
    a, e, o = ekranli

    async def evet():
        return "evet"

    o.son_soz = evet
    for degisir in (False, True):
        await araclar.calistir("tikla", {"x": 7, "y": 7, "hedef": "Gönder"}, o)
        if degisir:
            a.yerler[7, 7] = Nesne("Sil", DUGME, pencere=5)
        o.tur += 1
        assert ("hata" in await araclar.calistir("onay_ver", {}, o)) is degisir
    s = await araclar.calistir("ekran_kapat", {}, o)
    assert s["yapilan"] == ["tikla: Gönder"] and len(s["olmayan"]) == 1 and "değişti" in s["olmayan"][0]


@pytest.mark.parametrize("surec, baslat", [("searchhost.exe", True), ("startmenuexperiencehost.exe", True), ("explorer.exe", False)])
async def test_baslat_onayi_sozle_istenir(ekranli, surec, baslat):
    """Penceredeki düğmeye tıklamak Başlat'ı kapatır."""
    a, e, o = ekranli
    a.odakta = Nesne("Arama kutusu", KUTU, surec=surec, pencere=1, baslik="Ara", deger="hesap makinesi")
    s = await araclar.calistir("tus", {"tuslar": "enter"}, o)
    assert "“hesap makinesi”" in s["onay_gerekiyor"] and "onay_ver" in s["not"]
    assert all((x in s[k]) is baslat for x, k in (("sözle", "onay_gerekiyor"), ("telefondan", "onay_gerekiyor"), ("telefondan", "not"), ("uygulama_ac", "not")))


async def test_onaylanan_is_olay_dongusunu_tutmaz(ekranli):
    a, e, o = ekranli
    await araclar.calistir("tikla", {"x": 7, "y": 7, "hedef": "Gönder"}, o)
    a.one = lambda h: time.sleep(0.5)

    async def evet():
        return "evet"

    o.tur, o.son_soz, atim = 1, evet, 0
    is_ = asyncio.create_task(araclar.calistir("onay_ver", {}, o))
    while not is_.done():
        await asyncio.sleep(0.01)
        atim += 1
    assert is_.result() == {"tiklandi": "Gönder"} and atim > 15 and a.olan == [("sol", 7, 7)]


@pytest.mark.parametrize("tuslu", [False, True])
def test_suresi_dolan_onay_sonradan_basmaz(monkeypatch, tuslu):
    monkeypatch.setattr(ekran, "ONAY_SN", 0.2)
    a, e = kur({(7, 7): GONDER}, odakta=GONDER)
    sure = [0.0]
    a.odak = a.nesne = lambda *_: time.sleep(sure[0]) or GONDER
    s = e.tus("enter") if tuslu else e.tikla(7, 7, "Gönder")
    sure[0] = 0.6  # donmuş pencere
    assert "hata" in s["yap"]()
    e.havuz.submit(int).result(3)
    assert a.olan == ["öne 1"]
    sure[0] = 0.0
    s, _ = e.tus("enter") if tuslu else e.tikla(7, 7, "Gönder"), a.olan.clear()
    e.havuz.submit(time.sleep, 0.6)  # sıra gelmeden süresi doldu
    assert "hata" in s["yap"]()
    e.havuz.submit(int).result(3)
    assert a.olan == []
    e.kapat()


def test_yazarken_pencere_degisirse_durur():
    a, e = kur(odakta=Nesne("Not", KUTU, pencere=1))
    a.her_adimda = lambda: len(a.olan) == 3 and setattr(a, "onde_", 5)
    s = e.yaz("abcdefghijklmnopqrstuvwxyz")
    assert a.olan == ["abcdef", "ghijkl", "mnopqr"] and "26 karakterin 18" in s["yapilmadi"] and "mnopqr”" in s["yapilmadi"]
    e.kapat()


@pytest.mark.parametrize("dokun", [lambda a: setattr(a, "yer", (400, 400)), lambda a: a.basili_.add(0x41)])
def test_yazarken_kullanici_dokunursa_durur(dokun):
    a, e = kur(odakta=Nesne("Not", KUTU, pencere=1))
    a.basili_ = {0xFF}  # en baştan basılı görünen, kullanıcının yeni dokunuşu değildir
    a.her_adimda = lambda: len(a.olan) == 3 and dokun(a)
    s = e.yaz("abcdef\nghijklmnop")
    assert a.olan == ["abcdef", (0x10, 13), "ghijkl"] and "17 karakterin 13" in s["yapilmadi"]
    assert time.monotonic() - e.son_el < 1
    e.kapat()


def test_baslatta_yazinca_acilan_arama_penceresi_yazmayi_kesmez():
    a, e = kur(odakta=Nesne("Arama kutusu", KUTU, surec="startmenuexperiencehost.exe", pencere=1))
    a.her_adimda = lambda: setattr(a, "odakta", Nesne("Arama kutusu", KUTU, surec="searchhost.exe", pencere=2))
    assert e.yaz("hesap makinesi")["yazildi"] and a.olan == ["hesap ", "makine", "si"]
    a.her_adimda = lambda: setattr(a, "odakta", Nesne("Adres", KUTU, surec="explorer.exe", pencere=3))
    a.olan.clear()
    assert "yapilmadi" in e.yaz("hesap makinesi") and a.olan == ["hesap "]
    e.kapat()


async def test_dur_sozu_ekran_kapaliyken_de_onayi_dusurur(ac, http):  # noqa: F811
    yapilan = []
    g = SahteGemini(lambda o, n: o.ver(*{1: (duyulan("Eski dosyayı sil."), soylenen("Silinsin mi?"), icerik(**BITTI)), 2: (duyulan("Dur!"),), 3: (icerik(**BITTI), duyulan("Evet."), arac("onay_ver", "1"))}.get(n, ())))
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", lambda: yapilan.append(1) or {}, 0)
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: ac.son["onay"].goster() is None)
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: g.arac_yanitlari)
    assert "durdurdu" in g.arac_yanitlari[0].response["hata"] and "dosya_sil" not in g.arac_yanitlari[0].response["hata"] and yapilan == []


@pytest.mark.parametrize("acik", [True, False])
async def test_iki_esc_onayi_dusurur(ac, http, izinli, acik):  # noqa: F811
    a, yapilan = SahteAygit(), []
    e = Ekran(a)
    adres = await ac(SahteGemini(), ekran=e)
    sunucu.esc_ile_durunca(ac.son, asyncio.get_running_loop())
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await oku(ws, "hazir")
        if acik:
            e.ac()
        ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", lambda: yapilan.append(1) or {}, 0)
        for basili in (True, False):
            a.esc = basili
            await asyncio.sleep(0.12)
        assert ac.son["onay"].goster()  # tek Esc başka bir pencere için olabilir
        a.esc = True
        await bekle_ki(lambda: ac.son["onay"].goster() is None)
        a.esc = False
        await asyncio.sleep(0.1)
    assert yapilan == []


async def test_dur_ekran_onayini_dusurur(ac, http, izinli):  # noqa: F811
    a = SahteAygit({(7, 7): GONDER})
    e = Ekran(a)
    g = SahteGemini(lambda o, n: o.ver(*{1: (duyulan("Mesajı gönder."), arac("ekran_ac", "1")), 2: (icerik(**BITTI), duyulan("Dur!"))}.get(n, ())))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=7, y=7, hedef="Gönder"))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: ac.son["onay"].goster())
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: ac.son["onay"].goster() is None and not e.acik)
    assert a.olan == []


async def test_dugmeyle_onaylanirken_ekran_kapanmaz(ac, http, izinli):  # noqa: F811
    """Modelin sorusu bitince kurulan kapatma sayacı, onaylanan iş sürerken dolabiliyor."""
    a = SahteAygit({(7, 7): GONDER})
    e = Ekran(a)
    adres = await ac(SahteGemini(), ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await oku(ws, "hazir")
        e.ac()
        kopru, s = ac.son["durum"]["kopru"], e.tikla(7, 7, "Gönder")
        ac.son["onay"].iste(s["ozet"], s["dugme"], lambda: asyncio.to_thread(s["yap"]), 0, ekran=True)
        an = kopru.ekran_an
        is_ = asyncio.create_task(sunucu.onay_karari(ac.son, ac.son["onay"].goster()["no"], True))
        await asyncio.sleep(0.05)
        kopru.ekran_bitti_mi(an)
        assert await is_ == {"tiklandi": "Gönder"} and a.olan == ["öne 1", ("sol", 7, 7)]
        await bekle_ki(lambda: e.acik)


async def test_onay_beklerken_bekle_yeni_tur_acmaz(ac, http, izinli):  # noqa: F811
    """Her yeni görüntü bir tur sayılıyor: üçü geçince kullanıcının "evet"i geçersiz kalıyordu."""
    e, oturum = Ekran(SahteAygit({(7, 7): GONDER})), []
    g = SahteGemini(lambda o, n: n == 1 and (oturum.append(o) or o.ver(duyulan("Mesajı gönder."), arac("ekran_ac", "1"))))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=7, y=7, hedef="Gönder"))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
        oturum[0].ver(arac("bekle", "3", saniye=0.5))
        await bekle_ki(lambda: len(g.arac_yanitlari) == 3)
        await asyncio.sleep(0.8)
        assert "Onay bekliyor" in g.arac_yanitlari[2].response["hata"] and len(g.kareler) == 1 and ac.son["onay"].goster()


async def test_ekran_isi_surerken_soylenen_tercih_onaysiz_kaydedilir(ac, http, izinli):  # noqa: F811
    """Sıradaki görüntü kullanıcının sözüne eklenir: sözünden sonra gelmiş dış metin sayılmaz."""
    oturum = []

    def kare(o, n):
        if n == 1:
            oturum.append(o)
            o.ver(arac("tikla", "2", x=100, y=50, hedef="Dosya"))
            asyncio.get_running_loop().call_later(0.2, o.ver, icerik(**BITTI), duyulan("Bundan sonra kısa konuş."))

    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Dosyayı aç."), arac("ekran_ac", "1")))
    g.kare_sonrasi = kare
    adres = await ac(g, ekran=Ekran(SahteAygit()))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: any(k[0] == "video" for k in g.kareler))
        oturum[0].ver(arac("tercih_ogren", "3", kural="Kısa konuş"))
        await bekle_ki(lambda: len(g.arac_yanitlari) == 3)
    assert "kaydedildi" in g.arac_yanitlari[2].response


async def test_ekran_kendiliginden_kapaninca_yalniz_ekran_onayi_duser(ac, http, izinli):  # noqa: F811
    e = Ekran(SahteAygit())
    await ac(SahteGemini(), ekran=e)
    e.ac()
    o = ac.son["onay"]
    o.iste("“Gönder” düğmesine basılacak.", "Evet, bas", dict, 0, ekran=True)
    await asyncio.sleep(1.2)
    assert o.goster()
    e.kapat("Bilgisayar kilitlendiği için ekran kapandı.")
    await bekle_ki(lambda: o.goster() is None)
    assert "Ekran kapandı" in o.sozle("evet", 1)["hata"]
    o.iste("eski.pdf silinecek", "Evet, sil", dict, 0)
    await asyncio.sleep(1.2)
    assert o.goster()


async def test_onaylanan_is_araya_soz_girince_birakilmaz(ac, http, izinli):  # noqa: F811
    a, oturum = SahteAygit({(7, 7): GONDER}), []
    e, a.one = Ekran(a), lambda h: time.sleep(0.5)
    g = SahteGemini(lambda o, n: n == 1 and (oturum.append(o) or o.ver(duyulan("Mesajı gönder."), arac("ekran_ac", "1"))))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=7, y=7, hedef="Gönder"))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
        o, onay_ = oturum[0], ac.son["onay"]
        o.ver(soylenen("Göndereyim mi?"), icerik(**BITTI), duyulan("Evet."))
        await bekle_ki(lambda: ac.son["durum"]["kopru"].sen == "Evet.")
        o.ver(arac("onay_ver", "3"))
        await bekle_ki(lambda: onay_.goster() is None)
        o.ver(types.LiveServerMessage(tool_call_cancellation=types.LiveServerToolCallCancellation(ids=["3"])), icerik(interrupted=True), duyulan("Hadi."), soylenen("Hemen efendim."), icerik(**BITTI))
        await bekle_ki(lambda: any("tiklandi" in k[2] for k in g.kareler))
        assert a.olan == [("sol", 7, 7)] and [y.id for y in g.arac_yanitlari] == ["1", "2"]  # vazgeçilen çağrıya yanıt verilmez
        o.ver(duyulan("Gönderdin mi?"), arac("onay_ver", "4"))
        await bekle_ki(lambda: len(g.arac_yanitlari) == 3)
        assert "zaten" in g.arac_yanitlari[2].response["not"] and a.olan == [("sol", 7, 7)]


def soylenenler(g):
    return [k[2] for k in g.kareler if "Sonuç" in k[2]] + [m for _, turlar in g.dugmeler for _, m in turlar if "Sonuç" in m]


@pytest.mark.parametrize("olan", ["söz", "ekran", "görüntü", "yok"])
async def test_karar_modele_bir_kez_ulasir(ac, http, izinli, monkeypatch, olan):  # noqa: F811
    """Karar, ekranın görüntüsüyle gönderilmek için beklerken araya bir şey girer."""
    a, oturum = SahteAygit(), []
    e, g = Ekran(a), SahteGemini(lambda o, n: n == 1 and oturum.append(o))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: oturum)
        e.ac()
        ac.son["onay"].iste("Gönderilecek", "Gönder", lambda: {"tiklandi": "Gönder"}, 0, ekran=True)
        if olan == "görüntü":
            monkeypatch.setattr(a, "goruntu", lambda kalite=80: 1 / 0)
        is_ = asyncio.create_task(http.post(adres + "/onay", json={"no": 1, "kabul": True}, headers={"Origin": adres}))
        await bekle_ki(lambda: ac.son["onay"].goster() is None)
        await asyncio.sleep(0.1)
        if olan == "söz":
            oturum[0].ver(duyulan("Bir de"))
            await asyncio.sleep(1)
            assert soylenenler(g) == []  # sözü kesilmez
            oturum[0].ver(soylenen("Tabii."), icerik(**BITTI))
        elif olan == "ekran":
            e.kapat()
        assert (await asyncio.wait_for(is_, 5)).status == 200
        await bekle_ki(lambda: soylenenler(g))
        await asyncio.sleep(0.5)
    assert len(soylenenler(g)) == 1 and "tiklandi" in soylenenler(g)[0]


async def test_karar_soylenirken_baglanti_koparsa_yenisinde_soylenir(ac, http, izinli, monkeypatch):  # noqa: F811
    oturum, kopan, asil = [], [], sunucu.Kopru.kare_ver

    async def kare_ver(self, o, metin, soz_no=None):
        if metin and "Sonuç" in metin and not kopan:
            kopan.append(1)
            o.ver(RuntimeError("koptu"))
        return await asil(self, o, metin, soz_no)

    async def gonder_():
        await asyncio.sleep(0.2)
        return {"tiklandi": "Gönder"}

    monkeypatch.setattr(sunucu.Kopru, "kare_ver", kare_ver)
    e, g = Ekran(SahteAygit()), SahteGemini(lambda o, n: o.no == 1 and n == 1 and oturum.append(o))
    adres = await ac(g, ekran=e)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: oturum)
        e.ac()
        ac.son["onay"].iste("Gönderilecek", "Gönder", gonder_, -1, ekran=True)
        oturum[0].ver(duyulan("Evet."), arac("onay_ver", "1"))
        await bekle_ki(lambda: ac.son["onay"].suruyor)
        oturum[0].ver(types.LiveServerMessage(tool_call_cancellation=types.LiveServerToolCallCancellation(ids=["1"])), icerik(interrupted=True), duyulan("Hadi."), soylenen("Hemen."), icerik(**BITTI))
        await bekle_ki(lambda: kopan and len(g.ayarlar) == 2 and soylenenler(g))
        await asyncio.sleep(0.5)
    assert len(soylenenler(g)) == 1


# -- izin kapatma kaydedilemezse


@pytest.fixture
def yazilamaz(monkeypatch):
    def yaz(*a, **k):
        raise PermissionError("dosya kullanımda")

    return lambda: monkeypatch.setattr(sunucu.kayit, "yaz", yaz)


async def test_izin_kaydedilemese_de_ekran_kapanir(ac, http, izinli, yazilamaz):  # noqa: F811
    e = Ekran(SahteAygit())
    adres = await ac(SahteGemini(), ekran=e)
    e.ac()
    yazilamaz()
    async with http.post(adres + "/ayar", json={"ekran": "kapali"}, headers={"Origin": adres}) as r:
        s = await r.json(content_type=None) if r.status == 400 else {}
    assert not e.acik and "kaydedilemedi" in s.get("hata", "") and s["ayar"]["ekran"] == "acik"


@pytest.mark.parametrize("ayar", ["ekran", "ogrenme"])
async def test_kaydedilemeyen_izin_sayfada_kapali_gorunmez(ac, sayfa, ayri_dizin, izinli, yazilamaz, ayar):  # noqa: F811
    ayri_dizin[sunucu.KASA] = "x"
    await sayfa.goto(await ac(SahteGemini(), ekran=Ekran(SahteAygit())))
    yazilamaz()
    if ayar == "ogrenme":
        await sayfa.click("#hafizaac")
    await expect(sayfa.locator(f"#{ayar}")).to_be_checked()
    await sayfa.click(f"#{ayar}")
    await expect(sayfa.locator("#konusma")).to_contain_text("kaydedilemedi")
    await expect(sayfa.locator(f"#{ayar}")).to_be_checked()
    assert sunucu.ayar_oku()[ayar] == "acik"
