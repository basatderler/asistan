"""Alarm, pencere çökse, açılamasa veya diske yazılamasa da duyulur; yalnızca kullanıcı susturur."""

import asyncio
import json
import os
import threading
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
from test_kayit import OKUNUR, tutulan
from test_pencere import ASIL_AC, SahtePencere


ASIL_UYKU = bilgisayar.uyku_sn  # conftest testlerde sabitliyor


class Kullanici32:
    """user32'nin pencereyle ilgili kısmı: {pencere: görünüyor mu}."""

    def __init__(self):
        self.acik = {}

    def IsWindow(self, h):
        return h in self.acik

    def IsWindowVisible(self, h):
        return self.acik.get(h, False)

    def ShowWindow(self, h, nasil):
        if h in self.acik:
            self.acik[h] = nasil != 0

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

    def uyar(self, metin, surer, tamam):
        self.uyarilar.append((metin, surer, tamam))


@pytest.fixture
def hizli(monkeypatch):
    gercek = asyncio.wait_for
    monkeypatch.setattr(sunucu.asyncio, "wait_for", lambda is_, sure: gercek(is_, min(sure, 0.005)))


def calan_kur(h: Hatirlaticilar, metin="Uyan") -> None:
    h.kur(metin, alarm=True, dakika_sonra=1)
    h.liste[-1]["zaman"] = datetime.now().isoformat(timespec="seconds")


@pytest.mark.parametrize("nasil", ["kullanıcı kapattı", "çöktü", "görünmezken kapandı", "yanıt vermedi"])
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


async def test_kapatilan_pencerenin_alarmi_susturulamazsa_yeniden_calar(ac, tmp_path, hizli):
    p = Deneme(tmp_path)
    await ac(SahteGemini(), pencere=p)
    app, h = ac.son, ac.son["hatirlaticilar"]
    app["durum"]["pencereler"].add(asyncio.Queue())
    is_ = asyncio.create_task(sunucu.pencereyi_koru(app))
    calan_kur(h)
    await bekle_ki(lambda: h.goster()[0]["caliyor"] and p.u.acik == {1: True})
    with tutulan(h.yol, OKUNUR):
        p.yok_ol(0)
        await bekle_ki(lambda: p.u.acik == {2: True})
        assert not is_.done() and h.goster()[0]["caliyor"]
    app["cik"].set()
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
    assert len(p.uyarilar) == 1 and "Uyan" in p.uyarilar[0][0] and p.uyarilar[0][1]()  # aynı alarm için bir kez
    calan_kur(h, "İlaç")
    await bekle_ki(lambda: len(p.uyarilar) == 2, 5)  # ileti açık dururken gelen de duyulur
    assert "İlaç" in p.uyarilar[1][0] and "Uyan" not in p.uyarilar[1][0]
    await asyncio.to_thread(p.uyarilar[0][2])  # "Tamam": yalnızca o iletideki susar
    await bekle_ki(lambda: [x["metin"] for x in h.liste] == ["İlaç"])
    assert not p.uyarilar[0][1]() and p.uyarilar[1][1]()
    app["durum"]["pencereler"].add(asyncio.Queue())
    assert not p.uyarilar[1][1]()  # pencere geldi: sesi o çalar


def test_yedek_ileti_kapatilinca_ses_susar(tmp_path, monkeypatch):
    olan, birak = [], threading.Event()
    monkeypatch.setattr(pencere, "_bip", lambda: olan.append("bip"))
    monkeypatch.setattr(pencere, "_ileti", lambda metin: (olan.append(metin), birak.wait(5)))
    monkeypatch.setattr(pencere, "BIP_ARA_SN", 0.01)
    tamam = threading.Event()
    pencere.Pencere("http://127.0.0.1:1/", tmp_path / "web").uyar("Uyan", lambda: True, tamam.set)
    assert not tamam.wait(0.2) and olan.count("bip") > 2 and "Uyan" in olan  # beklemeden döner
    birak.set()
    assert tamam.wait(2)
    adet = olan.count("bip")
    threading.Event().wait(0.1)
    assert olan.count("bip") <= adet + 1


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

    async def yok_olsun(h):
        await bekle_ki(lambda: not p.u.IsWindow(h), 10)
        return await asyncio.to_thread(p.bak)

    try:
        assert not await asyncio.to_thread(p.bak)
        await bekle_ki(lambda: ac.son["durum"]["pencereler"], 10)  # sayfa açıldı
        p.goster()
        p.u.PostMessageW(p.h, 0x10, 0, 0)  # kullanıcı X'e bastı
        assert await yok_olsun(p.h) and p.surec
        p.u.PostMessageW(p.h, 0x10, 0, 0)  # görünmezken kapandı
        assert not await yok_olsun(p.h)
        p.goster()
        surec = k.OpenProcess(1, False, p._surec(p.h))  # yalnızca bu testin açtığı pencere süreci
        assert k.TerminateProcess(surec, 5)
        k.CloseHandle(surec)
        assert not await yok_olsun(p.h) and p.h
    finally:
        h = p.h
        p.kapat()
        await bekle_ki(lambda: not p.u.IsWindow(h), 10)
