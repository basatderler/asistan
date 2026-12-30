import asyncio
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta

import araclar
import bilgisayar
import hatirlatici
import pytest
from hatirlatici import Hatirlaticilar, sonraki, soyle, tekrar_soyle, zaman_bul
from onay import bitince

LISTE = [(a, f"id-{a}") for a in ("Hesap Makinesi", "Not Defteri", "Google Chrome", "Git Bash", "Git CMD", "Git GUI", "Ayarlar", "Saat", "Python 3.13 (64-bit)", "Python 3.13 Module Docs (64-bit)", "Görev Yöneticisi")]


@pytest.mark.parametrize(
    "soylenen, beklenen",
    [("hesap makinesi", ["Hesap Makinesi"]), ("HESAP MAKİNASI", ["Hesap Makinesi"]), ("chrome", ["Google Chrome"]), ("gorev yoneticisi", ["Görev Yöneticisi"]), ("saat", ["Saat"]),
     ("python", ["Python 3.13 (64-bit)"]), ("git", ["Git Bash", "Git CMD", "Git GUI"]), ("Telegram", []), ("", [])],
)  # fmt: skip
def test_uygulama_bulma(soylenen, beklenen):
    assert [u[0] for u in bilgisayar.uygulama_bul(soylenen, LISTE)] == beklenen


async def test_uygulama_acildi_demeden_once_penceresini_gorur(monkeypatch, ortam):
    acilan, pencereler = [], {1: "Eski"}
    monkeypatch.setattr(bilgisayar, "uygulamalar", lambda yenile=False: LISTE)
    monkeypatch.setattr(bilgisayar, "_pencereler", lambda: dict(pencereler))
    monkeypatch.setattr(bilgisayar, "one_getir", lambda h: True)
    monkeypatch.setattr(bilgisayar.os, "startfile", lambda k: (acilan.append(k), pencereler.update({2: "Hesap Makinesi"})))
    assert await araclar.calistir("uygulama_ac", {"ad": "hesap makinesi"}, ortam) == {"acildi": True, "uygulama": "Hesap Makinesi"}
    assert acilan == ["shell:AppsFolder\\id-Hesap Makinesi"]
    monkeypatch.setattr(bilgisayar.os, "startfile", lambda k: None)
    monkeypatch.setattr(bilgisayar.time, "monotonic", iter(range(0, 99, 2)).__next__)
    monkeypatch.setattr(bilgisayar.ctypes.windll.user32, "GetForegroundWindow", lambda: 1)
    assert bilgisayar.uygulama_ac("ayarlar")["acildi"] == "belirsiz"
    assert "yüklü değil" in bilgisayar.uygulama_ac("Telegram")["hata"] and "secenekler" in bilgisayar.uygulama_ac("git")


def test_arkada_acilan_pencere_one_getirilir(monkeypatch):
    pencereler, one = {1: "Terminal"}, []
    monkeypatch.setattr(bilgisayar, "_pencereler", lambda: dict(pencereler))
    monkeypatch.setattr(bilgisayar.os, "startfile", lambda k: pencereler.update({2: "Paint"}))
    monkeypatch.setattr(bilgisayar.ctypes.windll.user32, "GetForegroundWindow", lambda: 1)
    monkeypatch.setattr(bilgisayar, "one_getir", one.append)
    assert bilgisayar.ac_ve_gor("paint") and one == [2]
    monkeypatch.setattr(bilgisayar.os, "startfile", lambda k: pencereler.update({3: "Paint"}))
    monkeypatch.setattr(bilgisayar.ctypes.windll.user32, "GetForegroundWindow", lambda: max(pencereler))
    assert bilgisayar.ac_ve_gor("paint") and one == [2]  # kendiliğinden öne geldi


GERCEK_KAPAT = bilgisayar._kapat


class Masa:
    """Sahte pencereler: `inatci` olanlar kapanmaz (kaydetmeyi soruyor)."""

    def __init__(self, monkeypatch, *pencereler, inatci=(), onde=0):
        self.acik, self.kapanan, self.inatci = [bilgisayar.Acik(i + 1, *p) for i, p in enumerate(pencereler)], [], inatci
        monkeypatch.setattr(bilgisayar, "acik_pencereler", lambda: list(self.acik))
        monkeypatch.setattr(bilgisayar, "_kapat", self.kapat)
        monkeypatch.setattr(bilgisayar, "_gorunur", lambda h: any(p.h == h for p in self.acik))
        monkeypatch.setattr(bilgisayar.ctypes.windll.user32, "GetForegroundWindow", lambda: onde)

    def kapat(self, secilen, sure=0):
        self.kapanan += [p.h for p in secilen]
        self.acik = [p for p in self.acik if p not in secilen]
        return {"kapandi": [p.baslik for p in secilen]}


PENCERELER = [("Windows PowerShell", "windowsterminal"), ("Barış Manço - YouTube - Google Chrome", "chrome"), ("fatura.txt - Not Defteri", "notepad"), ("Kayıt Defteri Düzenleyicisi", "regedit"), ("Gülpembe", "spotify"), ("Belgeler", "explorer")]


@pytest.mark.parametrize("ad, h", [("PowerShell", 1), ("chrome", 2), ("Not Defteri", 3), ("kayıt defteri", 4), ("Spotify", 5), ("dosya gezgini", 6), ("", 1)])
async def test_her_pencere_kapatilir(monkeypatch, ortam, ad, h):
    ortam.onceki_soz = "Kapat."
    m = Masa(monkeypatch, *PENCERELER)
    assert (await araclar.calistir("pencere_kapat", {"ad": ad}, ortam))["kapandi"] == [PENCERELER[h - 1][0]] and m.kapanan == [h]


async def test_belirsiz_pencere_sorulmadan_kapanmaz(monkeypatch, ortam):
    ortam.onceki_soz = "Kapat."
    kapat = lambda **g: araclar.calistir("pencere_kapat", g, ortam)  # noqa: E731
    m = Masa(monkeypatch, *PENCERELER, ("derleme sürüyor", "windowsterminal", True))
    s = await kapat(ad="powershell")  # ikincisinin başlığında yazmıyor ama o da uçbirim
    assert [p["no"] for p in s["secenekler"]] == [1, 7] and m.kapanan == []
    assert (await kapat(no=7))["kapandi"] == ["derleme sürüyor"] and "artık açık değil" in (await kapat(no=7))["hata"]
    s = await kapat(ad="youtube")
    assert "sekme" in s["hata"] and [p["no"] for p in s["secenekler"]] == [2] and m.kapanan == [7]
    assert "açık pencere yok" in (await kapat(ad="Telegram"))["hata"] and "geçersiz" in (await kapat(no="1"))["hata"]
    m = Masa(monkeypatch, ("derleme sürüyor", "windowsterminal"))
    assert "başlığı farklı" in (await kapat(ad="powershell"))["hata"] and m.kapanan == []
    assert (await kapat(ad="powershell", hepsi=True))["kapandi"] == ["derleme sürüyor"]


async def test_butun_pencereler_onayla_kapanir_asistaninki_kalir(monkeypatch, ortam):
    ortam.onceki_soz = "Kapat."
    m = Masa(monkeypatch, ("Asistan", "chrome"), *PENCERELER, onde=1)
    monkeypatch.setattr(ortam.pencere, "bizim", lambda h: h == 1, raising=False)
    for g in ({}, {"ad": "Asistan"}):  # öndeki kendi penceresiyken arkadakini kapatmaz
        assert "asistan_penceresi" in (await araclar.calistir("pencere_kapat", g, ortam))["hata"]
    s = await araclar.calistir("pencere_kapat", {"hepsi": True}, ortam)
    assert "6 pencerenin hepsi" in s["onay_gerekiyor"] and m.kapanan == []
    assert await bitince(ortam.onay.dugmeyle(ortam.onay.goster()["no"], True)) and m.kapanan == [2, 3, 4, 5, 6, 7]


async def test_hepsini_kapat_olay_dongusunu_tutmaz(monkeypatch, ortam):
    ortam.onceki_soz, atim = "Kapat.", 0
    m = Masa(monkeypatch, *PENCERELER)
    monkeypatch.setattr(bilgisayar, "_kapat", lambda secilen, sure=0: time.sleep(0.4) or m.kapat(secilen))
    await araclar.calistir("pencere_kapat", {"hepsi": True}, ortam)

    async def onayla():
        return await bitince(ortam.onay.dugmeyle(1, True))

    is_ = asyncio.create_task(onayla())
    while not is_.done():
        await asyncio.sleep(0.01)
        atim += 1
    assert len(is_.result()["kapandi"]) == 6 and atim > 10


@pytest.mark.parametrize("soz, onceki, g, kapanir", [
    ("PowerShell'i kapat.", "", {}, True), ("Chrome'dan çık.", "", {}, True), ("Şunu kapatır mısın?", "", {}, True), ("", "Kaydet ve kapat.", {}, True), ("Hepsini.", "PowerShell'i kapat.", {"hepsi": True}, True), ("İkincisi.", "", {"no": 1}, True),
    ("Chrome'u küçült.", "Sesi kapat.", {}, False), ("PowerShell'i değil yaz.", "", {}, False), ("Chrome'u kapatma.", "", {}, False), ("Kapalı mı?", "", {}, False), ("", "", {}, False), ("Hepsini oku.", "", {"hepsi": True}, False),
])  # fmt: skip
async def test_kapat_denmeden_pencere_kapanmaz(monkeypatch, ortam, soz, onceki, g, kapanir):
    async def son_soz():
        return soz

    ortam.son_soz, ortam.onceki_soz, m = son_soz, onceki, Masa(monkeypatch, PENCERELER[0])
    s = await araclar.calistir("pencere_kapat", {"ad": "PowerShell", **g}, ortam)
    assert (m.kapanan, "hata" in s) == (([1], False) if kapanir else ([], True))


HANGISI = "Birden fazla Chrome penceresi açık, hangisini kapatmamı istersiniz efendim?"


@pytest.mark.parametrize("soru, soz, g, kapanir", [
    ("Fazlalık olanı kapatmamı ister misiniz?", "Evet.", {}, True), ("Öteki sekmeler de kapanacak efendim. Onaylıyor musunuz?", "Evet, onaylıyorum.", {}, True), ("PowerShell'i kapatayım mı?", "Evet.", {}, True), (HANGISI, "İkincisi.", {}, True),
    (HANGISI, "En öndeki.", {"ad": ""}, False),  # hangisi olduğunu numarayla söylemeli
    ("Fazlalık olanı kapatmamı ister misiniz?", "Hayır.", {}, False), ("Fazlalık olanı kapatmamı ister misiniz?", "Chrome'u küçült.", {}, False), (HANGISI, "Hiçbirini.", {}, False), (HANGISI, "Küçült onu.", {}, False), (HANGISI, "Bugün hava nasıl olacak acaba, yağmur yağar mı?", {}, False),
    ("Chrome'u kapattım efendim.", "Evet.", {}, False), ("Hava durumunu söyleyeyim mi?", "Evet.", {}, False), ("", "Evet.", {}, False),
])  # fmt: skip
async def test_kapatayim_mi_sorusuna_yanit_yeter(monkeypatch, ortam, soru, soz, g, kapanir):
    async def son_soz():
        return soz

    ortam.son_soz, ortam.soru, m = son_soz, soru, Masa(monkeypatch, PENCERELER[0])
    s = await araclar.calistir("pencere_kapat", {"ad": "PowerShell", **g}, ortam)
    assert (m.kapanan, "hata" in s) == (([1], False) if kapanir else ([], True))


def test_gercek_pencere_kapanir_kaydetmeyi_soran_zorlanmaz(monkeypatch):
    monkeypatch.setattr(bilgisayar, "_kapat", GERCEK_KAPAT)  # yalnızca burada açılanlar
    kod = "import sys, tkinter as t; k = t.Tk(); k.title(sys.argv[1]); k.geometry('200x80+40+40'); 'inat' in sys.argv[1] and k.protocol('WM_DELETE_WINDOW', lambda: None); k.after(20000, k.destroy); k.mainloop()"
    surecler = [subprocess.Popen([sys.executable, "-c", kod, ad]) for ad in ("Deneme uysal pencere", "Deneme inatçı pencere")]
    try:
        son = time.monotonic() + 10
        while sum(p.baslik.startswith("Deneme ") for p in bilgisayar.acik_pencereler()) < 2 and time.monotonic() < son:
            time.sleep(0.1)
        assert bilgisayar.pencere_kapat("deneme uysal") == {"kapandi": ["Deneme uysal pencere"]}
        s = bilgisayar.pencere_kapat("deneme inatçı")
        assert s["kapandi"] == [] and s["kapanmadi"] == ["Deneme inatçı pencere"] and "kaydet" in s["not"]
    finally:
        for s in surecler:
            s.kill()


@pytest.mark.parametrize("adres, sonuc", [("youtube.com", "https://youtube.com"), ("https://www.youtube.com/results?search_query=bar%C4%B1%C5%9F", None), ("http://a.b.com/x", None)])
def test_site_acilir(monkeypatch, adres, sonuc):
    acilan = []
    monkeypatch.setattr(bilgisayar.webbrowser, "open", lambda a: acilan.append(a) or True)
    assert bilgisayar.site_ac(adres)["tarayiciya_gonderildi"] and acilan == [sonuc or adres]


@pytest.mark.parametrize("adres", ["file:///C:/Windows/win.ini", "javascript:alert(1)", "localhost:8765", "http://127.0.0.1/x", "http://[::1]/", "ms-settings:display", "http://a:b@banka.com", "http://yazici.local", "calc.exe /x", "http://[bozuk", ""])
def test_tehlikeli_adres_acilmaz(adres):
    assert "hata" in bilgisayar.site_ac(adres)  # webbrowser.open çağrılsa test patlardı


class Hoparlor:
    duzey, sessiz = 0.36, 0

    def GetMasterVolumeLevelScalar(self):
        return self.duzey

    def SetMasterVolumeLevelScalar(self, d, _):
        self.duzey = d

    def GetMute(self):
        return self.sessiz

    def SetMute(self, s, _):
        self.sessiz = int(s)


async def test_ses_duzeyi(monkeypatch, ortam):
    h = Hoparlor()
    monkeypatch.setattr(bilgisayar, "_hoparlor", lambda: h)

    async def yap(**g):
        s = await araclar.calistir("bilgisayar_sesi", g, ortam)
        return s.get("simdiki_yuzde"), s.get("sessizde")

    assert await yap(islem="azalt") == (26, False)
    assert await yap(islem="ayarla", yuzde=30) == (30, False)
    assert await yap(islem="sustur") == (30, True)
    assert await yap(islem="artir", yuzde=90) == (100, False)
    assert await yap(islem="oku") == (100, False)
    assert await yap(islem="ayarla") == (None, None) and await yap(islem="patlat") == (None, None) and h.duzey == 1


PAZARTESI = datetime(2026, 12, 28, 5, 50)


@pytest.mark.parametrize(
    "g, beklenen",
    [(dict(saat="07:00"), "bugün 07:00"), (dict(saat="05:00"), "yarın 05:00"), (dict(saat="7.00", gun="Yarın"), "yarın 07:00"), (dict(saat="09:30", gun="cuma"), "01.01.2027 Cuma 09:30"),
     (dict(saat="05:00", gun="Pazartesi"), "04.01.2027 Pazartesi 05:00"), (dict(saat="10:00", gun="2027-02-03"), "03.02.2027 Çarşamba 10:00"), (dict(dakika_sonra=10), "bugün 06:00"),
     (dict(saat="05:00", gun="bugün"), None), (dict(saat="25:00"), None), (dict(saat=""), None), (dict(saat="10:00", gun="bayramda"), None), (dict(dakika_sonra=-5), None)],
)  # fmt: skip
def test_zaman(g, beklenen):
    if beklenen is None:
        with pytest.raises(ValueError):
            zaman_bul(PAZARTESI, **g)
    else:
        assert soyle(zaman_bul(PAZARTESI, **g), PAZARTESI) == beklenen


def test_hatirlatici_calar_ertelenir_ve_yeniden_acilinca_kaybolmaz(tmp_path):
    yol = tmp_path / "h.json"
    h = Hatirlaticilar(yol)
    assert h.kur("Çay", dakika_sonra=10)["kuruldu"] and h.kur("Uyan", alarm=True, saat="07:00", gun="yarın")["no"] == 2
    assert not h.zamani_gelen()
    h.liste[0]["zaman"] = (datetime.now() - timedelta(hours=3)).isoformat()  # bilgisayar kapalıyken zamanı geçti
    h._kaydet()
    h = Hatirlaticilar(yol)
    assert h.zamani_gelen() and not h.zamani_gelen()  # bir kez çalmaya başlar
    assert [(x["metin"], x["caliyor"], x["gecikti"]) for x in h.goster()] == [("Çay", True, True), ("Uyan", False, False)]
    h.ertele(1)
    assert not h.liste[0]["caliyor"] and h.liste[0]["zaman"] > datetime.now().isoformat()
    assert "hata" in h.sil() and len(h.liste) == 2  # hangisi belli değil
    assert h.sil(1) == {"silindi": ["Çay"]} and h.sil() == {"silindi": ["Uyan"]} and json.loads(yol.read_text(encoding="utf-8")) == []
    yol.write_text("bozuk", encoding="utf-8")
    assert Hatirlaticilar(yol).liste == []


@pytest.fixture
def saat(monkeypatch):
    """Programın saatini istenen ana alır."""

    class Saat(datetime):
        simdi = PAZARTESI

        @classmethod
        def now(cls, tz=None):
            return cls.simdi

    monkeypatch.setattr(hatirlatici, "datetime", Saat)
    return lambda an: setattr(Saat, "simdi", datetime.fromisoformat(an))


@pytest.mark.parametrize(
    "tekrar, asil, sonra, beklenen",
    [("her_gun", "2026-12-28T07:00", "2026-12-28T07:00:30", "2026-12-29T07:00"), ("her_gun", "2026-12-28T07:00", "2026-12-31T07:00", "2027-01-01T07:00"), ("her_gun", "2026-12-28T07:00", "2027-01-09T06:59", "2027-01-09T07:00"),
     ("hafta_ici", "2026-12-28T18:00", "2027-01-01T18:01", "2027-01-04T18:00"), ("hafta_ici", "2026-12-28T18:00", "2026-12-28T18:01", "2026-12-29T18:00"), ("hafta_sonu", "2027-01-02T10:00", "2027-01-03T10:00", "2027-01-09T10:00"),
     ("her_hafta", "2026-12-29T09:00", "2026-12-29T09:00", "2027-01-05T09:00"), ("her_hafta", "2026-12-29T09:00", "2027-01-20T12:00", "2027-01-26T09:00"),
     ("her_ay", "2027-01-31T09:00", "2027-01-31T09:01", "2027-02-28T09:00"), ("her_ay", "2027-01-31T09:00", "2027-02-28T09:01", "2027-03-31T09:00"), ("her_ay", "2027-01-31T09:00", "2028-01-31T09:01", "2028-02-29T09:00"),
     ("her_ay", "2027-01-31T09:00", "2027-03-31T09:01", "2027-04-30T09:00"), ("her_ay", "2026-12-15T09:00", "2026-12-15T09:00", "2027-01-15T09:00"), ("her_ay", "2027-01-30T00:00", "2027-02-27T23:59", "2027-02-28T00:00")],
)  # fmt: skip
def test_tekrarlayanin_sonraki_zamani(tekrar, asil, sonra, beklenen):
    assert sonraki({"tekrar": tekrar, "asil": asil}, datetime.fromisoformat(sonra)) == datetime.fromisoformat(beklenen)


@pytest.mark.parametrize(
    "g, zaman, tekrar",
    [(dict(tekrar="her_gun", saat="07:00"), "bugün 07:00", "her gün"), (dict(tekrar="her_gun", saat="05:00", gun="bugün"), "yarın 05:00", "her gün"), (dict(tekrar="her_gun", saat="07:00", gun="Cuma"), "01.01.2027 Cuma 07:00", "her gün"),
     (dict(tekrar="hafta_ici", saat="07:00", gun="2027-01-02"), "04.01.2027 Pazartesi 07:00", "hafta içi her gün"), (dict(tekrar="hafta_sonu", saat="00:00"), "02.01.2027 Cumartesi 00:00", "hafta sonu her gün"),
     (dict(tekrar="her_hafta", saat="09:00", gun="salı"), "yarın 09:00", "her Salı"), (dict(tekrar="her_hafta", saat="05:00", gun="Pazartesi"), "04.01.2027 Pazartesi 05:00", "her Pazartesi"),
     (dict(tekrar="her_ay", saat="09:00", gun="2027-01-15"), "15.01.2027 Cuma 09:00", "her ayın 15'i"), (dict(tekrar="her_ay", saat="09:00", gun="2026-12-15"), "15.01.2027 Cuma 09:00", "her ayın 15'i"), (dict(tekrar="her_ay", saat="09:00", gun="yarın"), "yarın 09:00", "her ayın 29'u")],
)  # fmt: skip
def test_tekrarlayan_kurulur(tmp_path, saat, g, zaman, tekrar):
    h = Hatirlaticilar(tmp_path / "h.json")
    assert h.kur("Uyan", **g) == {"kuruldu": True, "no": 1, "zaman": zaman, "tekrar": tekrar}
    assert [(x["zaman"], x["tekrar"]) for x in h.goster()] == [(zaman, tekrar)]


@pytest.mark.parametrize("g", [dict(tekrar="her_gun", dakika_sonra=10), dict(tekrar="her_gun", saat="07:00", dakika_sonra=10), dict(tekrar="her_gun"), dict(tekrar="iki_saatte_bir", saat="07:00"), dict(tekrar="her_ay", saat="07:00", gun="ayın 15'i"), dict(tekrar="her_ay", saat="07:00"), dict(tekrar="her_hafta", saat="07:00")])
def test_tekrarlayan_anlasilmazsa_kurulmaz(tmp_path, g):
    h = Hatirlaticilar(tmp_path / "h.json")
    assert "hata" in h.kur("Uyan", **g) and h.liste == []


def test_ayin_gunu_dogru_ekle_soylenir():
    ekler = "i si ü ü i sı si i u u i si ü ü i sı si i u si i si ü ü i sı si i u u i".split()
    assert [tekrar_soyle({"tekrar": "her_ay", "asil": f"2027-01-{g:02}T09:00"}) for g in range(1, 32)] == [f"her ayın {g}'{ek}" for g, ek in enumerate(ekler, 1)]


def test_tekrarlayan_susturulunca_surer_erteleme_saatini_kaydirmaz(tmp_path, saat):
    yol = tmp_path / "h.json"
    h = Hatirlaticilar(yol)
    h.kur("Uyan", alarm=True, tekrar="her_gun", saat="07:00")
    h.kur("Çay", saat="07:00")
    saat("2026-12-28T07:00:01")
    assert h.zamani_gelen() and not h.zamani_gelen()
    s = h.sil()  # "sustur"
    assert s["silindi"] == ["Çay"] and s["susturuldu"] == [{"no": 1, "metin": "Uyan", "tekrar": "her gün", "siradaki": "yarın 07:00"}] and "silinmedi" in s["not"]
    assert [(x["no"], x["zaman"], x["caliyor"]) for x in h.goster()] == [(1, "yarın 07:00", False)] and not h.zamani_gelen()
    saat("2026-12-29T07:00:01")
    assert h.zamani_gelen()
    h.ertele(1)
    assert (h.goster()[0]["zaman"], h.goster()[0]["tekrar"]) == ("bugün 07:05", "her gün 07:00") and not h.zamani_gelen()
    h = Hatirlaticilar(yol)  # erteleme sürerken program yeniden açıldı
    saat("2026-12-29T07:05:02")
    assert h.zamani_gelen()
    h.sustur(1)
    assert h.goster()[0]["zaman"] == "yarın 07:00"
    assert "hata" in h.sustur(1) and h.goster()[0]["zaman"] == "yarın 07:00"  # "Tamam"a iki kez basıldı


def test_gunlerce_kapali_kalinca_bir_kez_calar(tmp_path, saat):
    yol = tmp_path / "h.json"
    Hatirlaticilar(yol).kur("İlaç", tekrar="her_gun", saat="07:00")
    saat("2027-01-05T09:00")
    h = Hatirlaticilar(yol)
    assert h.zamani_gelen() and not h.zamani_gelen()
    assert [(x["zaman"], x["caliyor"], x["gecikti"]) for x in h.goster()] == [("bugün 07:00", True, True)]
    h.sustur()
    assert h.goster()[0]["zaman"] == "yarın 07:00" and not h.zamani_gelen()


def test_kapatilmayan_alarm_ertesi_gun_yeniden_calar(tmp_path, saat):
    h = Hatirlaticilar(tmp_path / "h.json")
    h.kur("Uyan", alarm=True, tekrar="her_gun", saat="07:00")
    saat("2026-12-28T07:00:01")
    assert h.zamani_gelen()
    saat("2026-12-29T06:59:59")
    assert not h.zamani_gelen()
    saat("2026-12-29T07:00:00")
    assert h.zamani_gelen() and not h.zamani_gelen()
    assert (h.goster()[0]["an"], h.goster()[0]["gecikti"]) == ("2026-12-29T07:00:00", False)
    saat("2026-12-30T06:58:00")  # dünkü ancak şimdi ertelendi
    h.ertele(1)
    assert h.goster()[0]["zaman"] == "bugün 07:00"  # bugünkünün üstünden atlamaz


async def test_tekrarlayani_susturmak_ile_silmek_ayridir(ortam, saat):
    h = ortam.hatirlaticilar
    sil = lambda **g: araclar.calistir("hatirlatici_sil", g, ortam)  # noqa: E731
    kur = lambda **g: araclar.calistir("hatirlatici_kur", {"metin": "Uyan", "saat": "07:00", "tekrar": "hafta_ici", **g}, ortam)  # noqa: E731
    assert (await kur(alarm=True))["tekrar"] == "hafta içi her gün"
    s = await sil()  # çalmıyorken "alarmı kapat": yarınki alarm sorulmadan silinmez
    assert "sor" in s["hata"] and s["kurulu"][0]["no"] == 1 and len(h.liste) == 1
    saat("2026-12-28T07:00:01")
    h.zamani_gelen()
    assert (await sil(no=1))["susturuldu"][0]["siradaki"] == "yarın 07:00" and len(h.liste) == 1
    assert "silinmedi" in (await sil(no=1))["hata"] and len(h.liste) == 1  # "sustur", kullanıcı Tamam'a bastıktan sonra ulaştı
    h.kur("Çay", saat="15:00")
    s = await sil()  # yanında başka kayıt varken de
    assert "çalan yok" in s["hata"] and "silinmedi" in s["hata"] and len(h.liste) == 2
    assert (await sil(no=2))["silindi"] == ["Çay"]
    s = await sil(no=1, tamamen=True)
    assert s["silindi"] == ["Uyan"] and "tamamen silindi" in s["not"] and h.liste == []
    await kur()
    await kur(metin="İlaç")
    saat("2026-12-29T07:00:01")
    h.zamani_gelen()
    assert "hata" in await sil(tamamen=True) and "hata" in await sil(no="1", tamamen=True) and len(h.liste) == 2  # hangisi belli değil
    assert (await sil(no=1, tamamen=True))["silindi"] == ["Uyan"]
    assert (await sil(tamamen=True))["silindi"] == ["İlaç"] and h.liste == []


def test_calarken_kapanan_program_acilinca_gecikmeyi_soyler(tmp_path, saat):
    yol = tmp_path / "h.json"
    h = Hatirlaticilar(yol)
    h.kur("Uyan", alarm=True, tekrar="her_hafta", saat="09:00", gun="Pazartesi")
    h.kur("Çay", saat="09:00")
    saat("2026-12-28T09:00:01")
    assert h.zamani_gelen()
    saat("2026-12-30T10:00")
    h = Hatirlaticilar(yol)
    assert h.zamani_gelen()  # pencere yeniden gösterilir
    assert [(x["caliyor"], x["gecikti"]) for x in h.goster()] == [(True, True)] * 2


def test_saat_ileri_gidip_duzelince_alarm_susmaz(tmp_path, saat):
    h = Hatirlaticilar(tmp_path / "h.json")
    h.kur("Uyan", alarm=True, tekrar="her_gun", saat="07:00")
    h.kur("Sınav", tekrar="her_gun", saat="08:00", gun="2027-01-20")  # ileri bir günde başlayan kaymaz
    saat("2027-01-15T12:00")  # yanlış
    assert h.zamani_gelen()
    h.sustur()
    saat("2026-12-28T12:00")
    assert not h.zamani_gelen()
    assert [x["zaman"] for x in h.goster()] == ["yarın 07:00", "20.01.2027 Çarşamba 08:00"]
    saat("2026-12-29T07:00:01")
    assert h.zamani_gelen()
    h.sustur()
    saat("2026-12-29T06:59:59")  # saat eşitlenirken iki saniye geri geldi
    assert not h.zamani_gelen() and h.liste[0]["zaman"] == "2026-12-30T07:00:00"


def test_eski_ve_taninmayan_kayitlar_tek_seferlik_sayilir(tmp_path, saat):
    yol = tmp_path / "h.json"
    eski = {"metin": "Çay", "zaman": "2026-12-28T06:00:00", "alarm": False, "caliyor": False}
    yol.write_text(json.dumps([{"no": 1, **eski}, {"no": 2, **eski, "tekrar": "yilda_bir"}, {"no": 3, **eski, "tekrar": ["her_gun"]}, {"no": 4, **eski, "tekrar": "her_gun"}]), encoding="utf-8")
    h = Hatirlaticilar(yol)
    assert [(x["no"], x.get("tekrar")) for x in h.goster()] == [(1, None), (2, None), (3, None), (4, "her gün")]
    saat("2026-12-28T06:00:00")
    assert h.zamani_gelen() and h.sil()["silindi"] == ["Çay"] * 3
    assert [(x["no"], x["zaman"]) for x in Hatirlaticilar(yol).goster()] == [(4, "yarın 06:00")]
