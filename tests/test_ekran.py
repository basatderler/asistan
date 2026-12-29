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


@pytest.mark.parametrize("ad", ["Gönder", "Şimdi gönder", "Send", "Sil", "Öde", "Satın al", "Siparişi onayla", "Paylaş", "Tümünü kabul et", "Çöp kutusunu boşalt", "KALDIR", "Abone ol"])
def test_kritik_dugme(ad):
    assert kritik(ad) == ad


@pytest.mark.parametrize("ad", ["Gönderilenler", "Kaydet", "Silgi", "Postalarda ara", "Yeni ileti", "Ödemeler", "Paylaşılanlar", "", "Merhaba, faturayı dün ödedim ama siparişi vermeden önce mutlaka gönder demiştim"])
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
