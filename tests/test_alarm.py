"""Alarm, pencere çökse, açılamasa veya diske yazılamasa da duyulur; yalnızca kullanıcı susturur."""

import asyncio
import json
import os
import threading
import time
from datetime import datetime, timedelta

import araclar
import bilgisayar
import hatirlatici
import pencere
import pytest
import sunucu
from conftest import IYI, SahteGemini
from hatirlatici import Hatirlaticilar
from test_ekran import bekle_ki
from test_kayit import OKUNUR, json_oku, tutulan
from test_pencere import ASIL_AC, SahtePencere
from test_sunucu import http  # noqa: F401


ASIL_UYKU, ASIL_ILETI, ASIL_KAPAT = bilgisayar.uyku_sn, pencere._ileti, getattr(pencere, "_iletiyi_kapat", None)  # conftest testlerde sabitliyor


class Kullanici32:
    """user32'nin pencereyle ilgili kısmı: {pencere: görünüyor mu}."""

    def __init__(self):
        self.acik, self.kapaniyor, self.odak = {}, 0, []
        self.donuk: threading.Event | None = None  # pencere yanıt vermiyor: yanıtını bekleyen çağrılar dönmez
        self.geciken: list | None = None  # pencerenin henüz işlemediği istekler

    def _bekle(self):
        if self.donuk:
            self.donuk.wait(5)

    def IsWindow(self, h):
        return h in self.acik

    def IsWindowVisible(self, h):
        return self.acik.get(h, False)

    def ShowWindow(self, h, nasil):
        self._bekle()
        self.ShowWindowAsync(h, nasil)

    def ShowWindowAsync(self, h, nasil):
        if self.geciken is not None:
            self.geciken.append((h, nasil))
        elif h in self.acik:
            self.acik[h] = nasil != 0

    def SetWindowPos(self, *a):
        if not a[-1] & 0x4000:  # ASYNCWINDOWPOS
            self._bekle()

    def SetForegroundWindow(self, h):
        self.odak.append(h)
        self._bekle()

    def GetSystemMetrics(self, n):
        return self.kapaniyor if n == 0x2000 else 0

    def __getattr__(self, ad):
        return lambda *a: 0


class Surec:
    kod = None

    def poll(self):
        return self.kod

    def wait(self, sure=None):
        return self.kod


class Deneme(pencere.Pencere):
    """Gerçek `Pencere`, sahte Windows."""

    def __init__(self, tmp_path):
        super().__init__("http://127.0.0.1:1/", tmp_path / "web")
        self.u, self.sayac, self.uyarilar = Kullanici32(), 0, []
        self.u.PostMessageW = lambda *_: self.yok_ol(0)

    def _bul(self):
        return None

    def _ac(self):
        self.sayac += 1
        self.surec = Surec()
        self.u.acik[self.sayac] = False
        return self.sayac

    def yok_ol(self, kod):
        self.surec.kod = kod
        self.u.acik.clear()

    def uyar(self, *a):  # metin, surer, bitti, tamam
        self.uyarilar.append(a)


@pytest.fixture
def hizli(monkeypatch):
    gercek = asyncio.wait_for
    monkeypatch.setattr(sunucu.asyncio, "wait_for", lambda is_, sure: gercek(is_, min(sure, 0.005)))


def calan_kur(h: Hatirlaticilar, metin="Uyan") -> None:
    h.kur(metin, alarm=True, dakika_sonra=1)
    h.liste[-1]["zaman"] = datetime.now().isoformat(timespec="seconds")


@pytest.mark.parametrize("nasil", ["kullanıcı kapattı", "çöktü", "görünmezken kapandı", "yanıt vermedi", "Windows kapanıyor"])
async def test_alarmi_yalniz_kullanici_susturur(ac, tmp_path, hizli, nasil):
    p = Deneme(tmp_path)
    await ac(SahteGemini(), pencere=p)
    app, h = ac.son, ac.son["hatirlaticilar"]
    if nasil != "yanıt vermedi":
        app["durum"]["pencereler"].add(asyncio.Queue())
    is_ = asyncio.create_task(sunucu.pencereyi_koru(app))
    calan_kur(h)
    await bekle_ki(lambda: h.goster()[0]["caliyor"] and p.u.acik == {1: True})
    if nasil == "görünmezken kapandı":
        p.gizle()
    p.u.kapaniyor = nasil == "Windows kapanıyor"
    if nasil != "yanıt vermedi":
        p.yok_ol(3 if nasil == "çöktü" else 0)
    await bekle_ki(lambda: 2 in p.u.acik, 8)  # yanıt vermeyeni program kendisi kapatır
    await asyncio.sleep(0.2)
    if nasil == "kullanıcı kapattı":
        assert h.liste == [] and p.u.acik == {2: False}
    else:
        assert h.goster()[0]["caliyor"] and p.u.acik == {2: True}
    app["cik"].set()
    await is_


async def test_diske_yazilamazken_de_pencereyi_kapatmak_susturur(ac, tmp_path, hizli):
    p = Deneme(tmp_path)
    await ac(SahteGemini(), pencere=p)
    app, h = ac.son, ac.son["hatirlaticilar"]
    app["durum"]["pencereler"].add(asyncio.Queue())
    is_ = asyncio.create_task(sunucu.pencereyi_koru(app))
    calan_kur(h)
    await bekle_ki(lambda: h.goster()[0]["caliyor"] and p.u.acik == {1: True})
    with tutulan(h.yol, OKUNUR):
        p.yok_ol(0)
        await bekle_ki(lambda: p.u.acik == {2: False})
        await asyncio.sleep(0.1)
        assert not is_.done() and h.liste == [] and p.u.acik == {2: False}
        assert len(json_oku(h.yol)) == 1
    await bekle_ki(lambda: json_oku(h.yol) == [])  # kayıt arkadan yetişir
    app["cik"].set()
    await is_


@pytest.mark.parametrize("islem", ["sustur", "ertele", "sil", "tamamen sil"])
def test_diske_yazilamasa_da_alarm_susar(tmp_path, islem):
    haber = []
    h = Hatirlaticilar(tmp_path / "h.json", lambda: haber.append(1))
    calan_kur(h)
    h.kur("İlaç", dakika_sonra=9)
    assert h.zamani_gelen()
    haber.clear()
    caliyor = lambda: any(x["caliyor"] for x in h.goster())  # noqa: E731
    with tutulan(h.yol, OKUNUR):
        {"sustur": lambda: h.sustur(1), "ertele": lambda: h.ertele(1), "sil": h.sil, "tamamen sil": lambda: h.sil(1, tamamen=True)}[islem]()
        assert not caliyor() and haber == [1]
        kalan = [dict(x) for x in h.liste]
        for basarisiz in (lambda: h.kur("Çay", dakika_sonra=5), lambda: h.sil(2)):
            with pytest.raises(OSError):
                basarisiz()  # susturmayı geri almaz
            assert h.liste == kalan and haber == [1]
        assert not h.zamani_gelen() and not caliyor()
        assert json_oku(h.yol)[0]["caliyor"]
    assert not h.zamani_gelen()  # kayıt yeniden denendi
    assert json_oku(h.yol) == kalan and [x["metin"] for x in kalan] == (["Uyan", "İlaç"] if islem == "ertele" else ["İlaç"])


async def test_diske_yazilamazken_tamam_dugmesi_calisir(ac, http):  # noqa: F811
    adres = await ac(SahteGemini())
    h, kuyruk = ac.son["hatirlaticilar"], asyncio.Queue()
    calan_kur(h)
    h.zamani_gelen()
    ac.son["durum"]["pencereler"].add(kuyruk)
    with tutulan(h.yol, OKUNUR):
        async with http.post(adres + "/hatirlatici", json={"no": 1, "islem": "tamam"}, headers={"Origin": adres}) as r:
            assert r.status == 200
        olaylar = [json.loads(kuyruk.get_nowait()) for _ in range(kuyruk.qsize())]
        assert [o["liste"] for o in olaylar if o["tur"] == "hatirlaticilar"][-1:] == [[]]


# -- donmuş pencere


def test_yanit_vermeyen_pencere_programi_bekletmez(tmp_path):
    p = Deneme(tmp_path)
    p.bak()
    p.u.donuk, basla = threading.Event(), time.monotonic()
    p.goster(kendiliginden=True)
    p.bak()
    p.birak()
    p.gizle()
    kullanici = threading.Thread(target=p.goster)  # öne getirmek pencereyi bekleyebilir: alarm onu beklemez
    kullanici.start()
    time.sleep(0.05)
    p.goster(kendiliginden=True)
    p.birak()
    p.yok_ol(0)
    p.bak()
    assert time.monotonic() - basla < 1
    p.u.donuk.set()
    kullanici.join()


def test_klavye_yalniz_kullanici_isteyince_pencereye_gecer(tmp_path):
    p = Deneme(tmp_path)
    p.goster()  # program açılıyor: pencere daha yok
    p.bak()
    assert p.u.odak == [1]
    p.goster(kendiliginden=True)
    assert p.u.odak == [1]
    p.goster()
    assert p.u.odak == [1, 1]
    p.gizle()
    p.yok_ol(3)
    p.goster(kendiliginden=True)
    p.bak()
    assert p.u.odak == [1, 1]


def test_gec_gorunen_pencereyi_kapatmak_da_susturur(tmp_path):
    p = Deneme(tmp_path)
    p.bak()
    p.u.geciken = []
    p.goster(kendiliginden=True)
    assert not p.bak()
    p.u.acik[1] = True  # istek şimdi işlendi
    assert not p.bak()
    p.yok_ol(0)
    assert p.bak()
    p.goster(kendiliginden=True)
    p.bak()
    p.yok_ol(0)  # hiç görünmeden yok oldu
    assert not p.bak()


def test_alarm_kullanicinin_actigi_pencereyi_gizlemez(tmp_path):
    """Kullanıcının isteği henüz işlenmemişken alarm çalarsa da."""
    p = Deneme(tmp_path)
    p.bak()
    p.u.geciken = []
    p.goster()
    p.goster(kendiliginden=True)
    p.birak()
    assert p.u.geciken[-1][1] != 0
    p.gizle()
    p.goster(kendiliginden=True)
    p.goster(kendiliginden=True)
    p.birak()
    assert p.u.geciken[-1] == (1, 0)


async def test_pencere_donsa_da_yedek_ileti_cikar(ac, tmp_path, monkeypatch, hizli):
    monkeypatch.setattr(sunucu, "YEDEK_SN", 2)
    birak, donan = threading.Event(), []

    class Donuk(Deneme):
        def goster(self, kendiliginden=False):
            donan.append(threading.current_thread())
            birak.wait(8)

    p = Donuk(tmp_path)
    adres = await ac(SahteGemini(), pencere=p)
    calan_kur(ac.son["hatirlaticilar"])
    is_ = asyncio.create_task(sunucu.pencereyi_koru(ac.son))
    try:
        await bekle_ki(lambda: p.uyarilar, 5)
        assert not birak.is_set() and donan and threading.main_thread() not in donan and adres
    finally:
        birak.set()
        ac.son["cik"].set()
        await is_


async def test_yeni_pencere_acilirken_baslayan_alarm_susturulmaz(ac, tmp_path, hizli):
    """Kullanıcı pencereyi kapattı; yenisi birkaç saniyede açılıyor ve alarmın vakti tam o arada geldi."""
    aciliyor, acilsin = threading.Event(), threading.Event()

    class Yavas(Deneme):
        def _ac(self):
            if self.sayac:
                aciliyor.set()
                acilsin.wait(5)
            return super()._ac()

    p = Yavas(tmp_path)
    await ac(SahteGemini(), pencere=p)
    app, h = ac.son, ac.son["hatirlaticilar"]
    app["durum"]["pencereler"].add(asyncio.Queue())
    is_ = asyncio.create_task(sunucu.pencereyi_koru(app))
    await bekle_ki(lambda: p.h)
    calan_kur(h, "Eski")
    await bekle_ki(lambda: h.goster()[0]["caliyor"] and p.u.acik == {1: True})
    p.yok_ol(0)
    await bekle_ki(aciliyor.is_set)
    calan_kur(h)
    await bekle_ki(lambda: all(x["caliyor"] for x in h.goster()))
    acilsin.set()
    await bekle_ki(lambda: p.u.acik == {2: True})
    await asyncio.sleep(0.1)
    assert [(x["metin"], x["caliyor"]) for x in h.goster()] == [("Uyan", True)]
    app["cik"].set()
    await is_


async def test_pencere_gosterilirken_cikan_hata_programi_kapatmaz(ac, tmp_path, hizli, caplog):
    class Bozuk(Deneme):
        def goster(self, kendiliginden=False):
            raise OSError("gösterilemedi")

    p = Bozuk(tmp_path)
    await ac(SahteGemini(), pencere=p)
    calan_kur(ac.son["hatirlaticilar"])
    ac.son["hatirlaticilar"].zamani_gelen()
    is_ = asyncio.create_task(sunucu.pencereyi_koru(ac.son))
    await bekle_ki(lambda: "gösterilemedi" in caplog.text or is_.done())
    await asyncio.sleep(0.1)
    assert not is_.done()
    ac.son["cik"].set()
    await is_


def test_yazilamayan_alarm_yine_calar(tmp_path):
    haber = []
    h = Hatirlaticilar(tmp_path / "h.json", lambda: haber.append(1))
    h.kur("Uyan", alarm=True, dakika_sonra=1)
    h.liste[0]["zaman"] = (datetime.now() - timedelta(seconds=5)).isoformat(timespec="seconds")
    h._kaydet()
    haber.clear()
    with tutulan(h.yol, OKUNUR):
        assert h.zamani_gelen() and haber == [1] and h.goster()[0]["caliyor"]
        assert not h.zamani_gelen() and h.goster()[0]["caliyor"]
        assert json.loads(h.yol.read_text(encoding="utf-8"))[0]["caliyor"] is False
    assert not h.zamani_gelen()  # kayıt yeniden denendi
    assert json.loads(h.yol.read_text(encoding="utf-8"))[0]["caliyor"] is True


async def test_yazilamayan_alarm_pencereyi_gosterir(ac):
    p = SahtePencere()
    await ac(SahteGemini(), pencere=p)
    h = ac.son["hatirlaticilar"]
    kuyruk = asyncio.Queue()
    ac.son["durum"]["pencereler"].add(kuyruk)
    calan_kur(h)
    h._kaydet()
    h.liste[0]["caliyor"] = False
    while not kuyruk.empty():
        kuyruk.get_nowait()
    with tutulan(h.yol, OKUNUR):
        await bekle_ki(lambda: "kendiliğinden" in p.olan)
        assert any('"caliyor": true' in kuyruk.get_nowait() for _ in range(kuyruk.qsize()))


async def test_pencere_baslatilamazsa_program_yasar(ac, tmp_path, monkeypatch, caplog):
    """Araya giren bekleme her seferinde uzar, pencere açılınca sıfırlanır."""
    beklenen, denenen = [], []
    gercek = asyncio.wait_for

    def bekle(is_, sure):
        beklenen.append(sure)
        return gercek(is_, 0.005)

    class Bozuk(Deneme):
        def _ac(self):
            denenen.append(1)
            if len(denenen) == 9:
                return super()._ac()
            if len(denenen) % 2:
                return ASIL_AC(self)
            return None  # açıldı ama penceresi görünmedi

    def baslatilamaz(*a, **k):
        raise PermissionError("engellendi")

    monkeypatch.setattr(pencere, "webview2_var", lambda: True)
    monkeypatch.setattr(pencere.subprocess, "Popen", baslatilamaz)
    p = Bozuk(tmp_path)
    await ac(SahteGemini(), pencere=p)
    monkeypatch.setattr(sunucu.asyncio, "wait_for", bekle)
    is_ = asyncio.create_task(sunucu.pencereyi_koru(ac.son))
    await bekle_ki(lambda: is_.done() or len(beklenen) > 10)
    assert not is_.done() and beklenen[:10] == [1, 2, 4, 8, 16, 32, 60, 60, 0.5, 0.5] and p.u.acik == {1: False}
    assert "engellendi" in caplog.text
    ac.son["cik"].set()
    await is_


@pytest.mark.parametrize("bagli", [False, True])
async def test_pencere_yokken_alarm_windows_iletisiyle_duyulur(ac, tmp_path, monkeypatch, bagli):
    monkeypatch.setattr(sunucu, "YEDEK_SN", 2)
    p = Deneme(tmp_path)
    await ac(SahteGemini(), pencere=p)
    app, h = ac.son, ac.son["hatirlaticilar"]
    if bagli:
        app["durum"]["pencereler"].add(asyncio.Queue())
    calan_kur(h)
    await asyncio.sleep(1.2)
    assert p.uyarilar == []  # pencerenin açılması için pay
    await asyncio.sleep(2.5)
    if bagli:
        return
    assert len(p.uyarilar) == 1 and "Uyan" in p.uyarilar[0][0] and p.uyarilar[0][1]() and not p.uyarilar[0][2]()  # aynı alarm için bir kez
    calan_kur(h, "İlaç")
    await bekle_ki(lambda: len(p.uyarilar) == 2, 5)  # ileti açık dururken gelen de duyulur
    assert "İlaç" in p.uyarilar[1][0] and "Uyan" not in p.uyarilar[1][0]
    await asyncio.to_thread(p.uyarilar[0][3])  # "Tamam": yalnızca o iletideki susar
    await bekle_ki(lambda: [x["metin"] for x in h.liste] == ["İlaç"])
    assert not p.uyarilar[0][1]() and p.uyarilar[0][2]() and p.uyarilar[1][1]()
    app["durum"]["pencereler"].add(asyncio.Queue())
    assert not p.uyarilar[1][1]() and not p.uyarilar[1][2]()  # pencere geldi: sesi o çalar


async def test_tarayici_sekmesi_yedek_iletiyi_engellemez(ac, tmp_path, monkeypatch):
    """Hiç tıklanmamış sekmeye tarayıcı ses çıkarttırmaz."""
    monkeypatch.setattr(sunucu, "YEDEK_SN", 2)
    p = Deneme(tmp_path)
    p.tarayicida = True
    await ac(SahteGemini(), pencere=p)
    h = ac.son["hatirlaticilar"]
    ac.son["durum"]["pencereler"].add(asyncio.Queue())
    calan_kur(h)
    await bekle_ki(lambda: p.uyarilar, 5)
    _, surer, bitti, _ = p.uyarilar[0]
    assert surer() and not bitti()
    h.sustur()  # sekmede "Tamam" dendi
    assert not surer() and bitti()


@pytest.fixture
def yedek(tmp_path, monkeypatch):
    """Gerçek `uyar`, sahte ses ve ileti kutusu: `yanit(kaçıncı)` kutunun döndürdüğü."""

    def kur(yanit, bitti=lambda: False, kapaniyor=0):
        olan, tamam = [], threading.Event()
        monkeypatch.setattr(pencere, "_bip", lambda: olan.append("bip"))
        monkeypatch.setattr(pencere, "_ileti", lambda metin: (olan.append(metin), yanit(olan.count(metin)))[1])
        monkeypatch.setattr(pencere, "BIP_ARA_SN", 0.01)
        monkeypatch.setattr(pencere, "ILETI_ARA_SN", 0.1, raising=False)
        p = pencere.Pencere("http://127.0.0.1:1/", tmp_path / "web")
        p.u = Kullanici32()
        p.u.kapaniyor = kapaniyor
        once = set(threading.enumerate())
        p.uyar("Uyan", lambda: not bitti(), bitti, tamam.set)
        return olan, tamam, [t for t in threading.enumerate() if t not in once]

    return kur


def test_acilamayan_ileti_tamam_sayilmaz(yedek):
    olan, tamam, _ = yedek(lambda kacinci: kacinci > 3)
    assert not tamam.wait(0.15)
    adet = olan.count("bip")
    assert adet and 0 < olan.count("Uyan") < 4  # aralıkla yeniden denenir
    assert tamam.wait(2) and olan.count("Uyan") == 4 and olan.count("bip") > adet


def test_ileti_acilamadigini_bildirir(monkeypatch):
    monkeypatch.setattr(pencere.ctypes, "WinDLL", lambda ad, **_: type("U", (), {"MessageBoxW": lambda self, *a: 0})())
    assert ASIL_ILETI("Uyan") == 0


@pytest.mark.parametrize("acilir", [True, False])
def test_baska_yerde_susturulunca_ileti_kapanir(yedek, monkeypatch, acilir):
    sustu, kapandi, kapatilan = threading.Event(), threading.Event(), []

    def kapat(no):
        kapatilan.append(no)
        kapandi.set()

    monkeypatch.setattr(pencere, "_iletiyi_kapat", kapat, raising=False)
    olan, tamam, isler = yedek(lambda _: acilir and kapandi.wait(5), sustu.is_set)
    assert not kapandi.wait(0.1) and olan.count("bip") > 1
    sustu.set()
    for t in isler:
        t.join(2)
        assert not t.is_alive()
    assert not tamam.is_set() and (not acilir or kapatilan)


def test_yalniz_o_iletinin_penceresi_kapatilir(monkeypatch):
    giden = []

    class U:
        def EnumThreadWindows(self, no, gor, _):
            assert no == 77
            for h in (5, 6):
                gor(h, 0)

        def IsWindowVisible(self, h):
            return h.value == 5

        def PostMessageW(self, h, *a):
            giden.append((h.value, *a))

    monkeypatch.setattr(pencere.ctypes, "WinDLL", lambda ad, **_: U())
    ASIL_KAPAT(77)
    assert giden == [(5, 0x10, 0, 0)]  # WM_CLOSE


def test_windows_kapanirken_kapanan_ileti_tamam_sayilmaz(yedek):
    _, tamam, isler = yedek(lambda _: 1, kapaniyor=1)
    for t in isler:
        t.join(2)
    assert not tamam.is_set()


def test_yedek_ileti_kapatilinca_ses_susar(tmp_path, monkeypatch):
    olan, birak = [], threading.Event()
    monkeypatch.setattr(pencere, "_bip", lambda: olan.append("bip"))
    monkeypatch.setattr(pencere, "_ileti", lambda metin: (olan.append(metin), birak.wait(5)))
    monkeypatch.setattr(pencere, "BIP_ARA_SN", 0.01)
    tamam = threading.Event()
    pencere.Pencere("http://127.0.0.1:1/", tmp_path / "web").uyar("Uyan", lambda: True, lambda: False, tamam.set)
    assert not tamam.wait(0.2) and olan.count("bip") > 2 and "Uyan" in olan  # beklemeden döner
    birak.set()
    assert tamam.wait(2)
    adet = olan.count("bip")
    threading.Event().wait(0.1)
    assert olan.count("bip") <= adet + 1


def test_saat_duzelince_liste_siralanir_ve_pencere_yenilenir(tmp_path):
    haber = []
    h = Hatirlaticilar(tmp_path / "h.json", lambda: haber.append(1))
    h.kur("Uyan", tekrar="her_gun", saat="07:00")
    h.kur("Çay", dakika_sonra=10 * 24 * 60)
    h.liste[0]["zaman"] = (datetime.now() + timedelta(days=40)).replace(hour=7, minute=0).isoformat(timespec="seconds")  # saat ileri gidip düzeldi
    h._kaydet()
    assert [x["metin"] for x in h.goster()] == ["Çay", "Uyan"]
    haber.clear()
    assert not h.zamani_gelen()
    assert [x["metin"] for x in h.goster()] == ["Uyan", "Çay"] == [x["metin"] for x in json_oku(h.yol)] and haber == [1]
    assert not h.zamani_gelen() and haber == [1]


async def test_gece_yarisi_yarin_bugun_olur(ac, monkeypatch):
    class Saat(datetime):
        simdi = datetime(2026, 12, 28, 23, 59, 50)

        @classmethod
        def now(cls, tz=None):
            return cls.simdi

    monkeypatch.setattr(hatirlatici, "datetime", Saat)
    monkeypatch.setattr(sunucu, "datetime", Saat)
    await ac(SahteGemini())
    ac.son["hatirlaticilar"].kur("Uyan", saat="07:00")
    kuyruk = asyncio.Queue()
    ac.son["durum"]["pencereler"].add(kuyruk)
    await asyncio.sleep(1.2)
    assert kuyruk.empty()  # gün değişmedikçe boşuna gönderilmez
    Saat.simdi = datetime(2026, 12, 29, 0, 0, 1)
    await bekle_ki(lambda: not kuyruk.empty())
    olaylar = [json.loads(kuyruk.get_nowait()) for _ in range(kuyruk.qsize())]
    assert next(o for o in olaylar if o["tur"] == "hatirlaticilar")["liste"][0]["zaman"] == "bugün 07:00"


@pytest.mark.parametrize("uyku, dakika, uyarir", [(900, 60, True), (900, 10, False), (0, 60, False)])
async def test_uyuyabilecek_bilgisayar_soylenir(ortam, monkeypatch, uyku, dakika, uyarir):
    monkeypatch.setattr(bilgisayar, "uyku_sn", lambda: uyku)
    s = await araclar.calistir("hatirlatici_kur", {"metin": "Uyan", "dakika_sonra": dakika}, ortam)
    assert s["kuruldu"] and ("uyku" in s.get("uyari", "")) is uyarir


def test_uyku_suresi_windowstan_okunur(monkeypatch):
    assert isinstance(ASIL_UYKU(), int) and 0 <= ASIL_UYKU() < 2**31  # yalnızca okur
    monkeypatch.setattr(bilgisayar.ctypes, "WinDLL", lambda ad, **_: (_ for _ in ()).throw(OSError(ad)))
    assert ASIL_UYKU() == 0  # okunamazsa uyarı yok, hatırlatıcı yine kurulur


@pytest.mark.skipif("ASISTAN_GERCEK_PENCERE" not in os.environ, reason="gerçek pencere açar: ASISTAN_GERCEK_PENCERE=1 ile çalıştırın")
async def test_gercek_pencerede_kapatma_ile_cokme_ayrilir(ac, monkeypatch, tmp_path, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    monkeypatch.setattr(pencere.Pencere, "_ac", ASIL_AC)
    adres = await ac(SahteGemini())
    p = pencere.Pencere(adres + "/", tmp_path / "web", ("--use-fake-device-for-media-stream", "--mute-audio"))
    k = pencere.ctypes.WinDLL("kernel32")
    k.OpenProcess.restype, k.TerminateProcess.argtypes, k.CloseHandle.argtypes = pencere.ctypes.c_void_p, [pencere.ctypes.c_void_p, pencere.ctypes.c_uint], [pencere.ctypes.c_void_p]

    async def gorunsun():
        p.goster()
        await bekle_ki(lambda: p.u.IsWindowVisible(p.h), 10)
        await asyncio.to_thread(p.bak)

    async def yok_olsun(h):
        await bekle_ki(lambda: not p.u.IsWindow(h), 10)
        return await asyncio.to_thread(p.bak)

    try:
        assert not await asyncio.to_thread(p.bak)
        await bekle_ki(lambda: ac.son["durum"]["pencereler"], 10)  # sayfa açıldı
        await gorunsun()
        p.u.PostMessageW(p.h, 0x10, 0, 0)  # kullanıcı X'e bastı
        assert await yok_olsun(p.h) and p.surec
        p.u.PostMessageW(p.h, 0x10, 0, 0)  # görünmezken kapandı
        assert not await yok_olsun(p.h)
        await gorunsun()
        surec = k.OpenProcess(1, False, p._surec(p.h))  # yalnızca bu testin açtığı pencere süreci
        assert k.TerminateProcess(surec, 5)
        k.CloseHandle(surec)
        assert not await yok_olsun(p.h) and p.h
    finally:
        h = p.h
        p.kapat()
        await bekle_ki(lambda: not p.u.IsWindow(h), 10)


def test_kapanan_pencere_beklenirken_gelen_istek_kaybolmaz(tmp_path):
    p = Deneme(tmp_path)
    p.bak()
    p.goster()
    p.bak()
    p.yok_ol(0)
    p.surec.wait = lambda sure=None: p.goster() or 0  # süreç kapanırken kısayola basıldı
    assert p.bak() and p.u.acik == {2: True} and p.u.odak[-1] == 2
    p.yok_ol(0)
    assert p.bak() and p.u.acik == {3: False}  # istek yoksa yenisi görünmez açılır
