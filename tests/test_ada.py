"""WinRust'ın dinamik adasındaki renkler."""

import ctypes
import json
import os
import sys
import threading
from ctypes import wintypes as w

import ada
import pytest
import sunucu
from conftest import IYI, SahteGemini
from test_sunucu import http, oku  # noqa: F401


@pytest.mark.parametrize("dik, olcek, beklenen", [
    ((772, 6, 1147, 36), 1.25, (772, 6, 375, 30, False)),  # saat hapı
    ((937, 6, 982, 11), 1.25, (837, 6, 245, 30, True)),  # ince çizgi: yerine hap
    ((837, 6, 1082, 41), 1.25, None),  # ses düzeyi
    ((770, 6, 1150, 138), 1.25, None),  # fareyle açılmış
    ((810, 0, 1110, 28), 1.0, (810, 0, 300, 28, False)),  # çentik biçimi
    (None, 1.0, None),
])  # fmt: skip
def test_yer(dik, olcek, beklenen):
    assert ada.yer(dik, olcek) == beklenen


def test_renkler_hapin_disina_tasmaz():
    u, g, p = ada._kitapliklar()
    jeton = ctypes.c_void_p()
    p.GdiplusStartup(ctypes.byref(jeton), ctypes.byref(ada._Baslat(1)), None)
    t = ada._Tuval(u, g, p, 375, 30)
    goruntuler = []
    for evre in (0.0, 1.0):
        t.ciz(evre, 0.8)
        goruntuler.append((ctypes.c_uint32 * (375 * 30)).from_address(t.bit.value)[:])
    t.kapat()
    p.GdiplusShutdown(jeton)
    for px in goruntuler:
        assert all(px[k] == 0 for k in (0, 1, 374, 375 * 29, 375 * 30 - 1))  # köşeler
        assert sum(x >> 24 > 40 for x in px) > 375 * 30 * 0.3
        assert max(x >> 24 for x in px) < 235  # altındaki yazı büsbütün kapanmaz
    assert goruntuler[0] != goruntuler[1]


def test_kapanirken_yeniden_baslarsa_surer(monkeypatch):
    a, tur, bitti = ada.Ada(), [], threading.Event()

    def ciz():
        tur.append(1)
        if len(tur) == 1:
            a.ad = "dinliyor"  # iş parçacığı kapanırken yeni konuşma başladı
        else:
            a.ad = "kapali"
            bitti.set()

    monkeypatch.setattr(a, "_ciz", ciz)
    a.durum("dinliyor")
    assert bitti.wait(2) and len(tur) == 2
    monkeypatch.setattr(a, "_ciz", lambda: 1 / 0)  # çizim hatası programı durdurmaz, döngüye de girmez
    a.durum("konusuyor")
    for _ in range(100):
        if a.is_ is None:
            break
        threading.Event().wait(0.01)
    assert a.is_ is None


async def test_ada_konusmayi_izler(ac, http):  # noqa: F811
    olan = []

    class Sahte(ada.AdaYok):
        def durum(self, ad):
            olan.append(ad)

        def ses(self, pcm):
            olan.append(len(pcm))

    adres = await ac(SahteGemini(), ada=Sahte())
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await oku(ws, "hazir")
        await ws.send_str(json.dumps({"tur": "durum", "ad": "dinliyor"}))
        await ws.send_bytes(b"\0" * 1280)
        while 1280 not in olan:
            await sunucu.asyncio.sleep(0.01)
    while olan[-1] != "kapali":
        await sunucu.asyncio.sleep(0.01)
    assert olan == ["dinliyor", 1280, "kapali"]


def test_baloncuk_yazilari(monkeypatch):
    monkeypatch.setattr(ada.Ada, "_canlandir", lambda self: None)
    a = ada.Ada()
    gor = lambda: (a.sen, a.cevap, a.is_yazi)  # noqa: E731
    assert not a._balonlu()
    for o in ({"tur": "uyandi"}, {"tur": "sen", "metin": "Hava "}, {"tur": "sen", "metin": "nasıl?"}, {"tur": "asistan", "metin": "Bakıyorum."}, {"tur": "is", "metin": "Hava durumuna bakıyorum"}):
        a.olay(o)
    assert gor() == ("Hava nasıl?", "Bakıyorum. ", "Hava durumuna bakıyorum…") and a._balonlu()
    a.olay({"tur": "asistan", "metin": "Güneşli."})
    a.olay({"tur": "bitti"})
    assert gor() == ("Hava nasıl?", "Bakıyorum. Güneşli.", "")  # cevap, konuşma bitince de okunabilir
    a.olay({"tur": "bekliyor"})
    a.olay({"tur": "sen", "metin": "Teşekkürler"})
    assert gor() == ("Teşekkürler", "", "")
    a.olay({"tur": "hata", "kod": "ag", "metin": "İnternet yok."})
    a.olay({"tur": "asistan", "metin": "Buyurun."})
    assert gor() == ("", "Buyurun.", "")
    a.durum("konusuyor")
    a.bitis = 0
    a.durum("bekliyor")
    assert 5 < a.bitis - ada.time.monotonic() <= ada.OKUMA_SN
    a.bitis = 0
    assert not a._balonlu()


def test_baloncuk_boyu_ve_tasma():
    u, g, p = ada._kitapliklar()
    jeton = ctypes.c_void_p()
    p.GdiplusStartup(ctypes.byref(jeton), ctypes.byref(ada._Baslat(1)), None)
    b = ada._Balon(u, g, p, 1.25)
    kisa, uzun, cok = b.yerlestir("Selam", "Selam.", ""), b.yerlestir("Selam", "Şöyle böyle. " * 12, ""), b.yerlestir("Selam " * 40, "Şöyle böyle. " * 90, "Bakıyorum…")
    assert kisa[0] < 150 < uzun[0] <= b.en and kisa[1] < uzun[1] < cok[1] <= b.boy
    assert b.satirlar[1][-1] > 0  # uzun cevabın başı değil, sonu görünür
    b.ciz(*cok)
    px = (ctypes.c_uint32 * (b.en * b.boy)).from_address(b.bit.value)[:]
    assert px[0] == 0 and sum(x >> 24 > 200 for x in px) > b.en * cok[1] * 0.8
    b.kapat()
    p.GdiplusShutdown(jeton)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows gerekir")
def test_baloncuk_ekran_kullanilirken_tiklamayi_gecirir():
    """Örttüğü düğmelere modelin basabilmesi için. Baloncuk bir iki saniye gerçekten görünür."""
    u, _, _ = ada._kitapliklar()
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [w.POINT], ctypes.c_void_p
    u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.FindWindowExW.argtypes, u.FindWindowExW.restype = [ctypes.c_void_p, ctypes.c_void_p, w.LPCWSTR, w.LPCWSTR], ctypes.c_void_p
    u.GetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))

    def bizimki():
        h, pid = None, w.DWORD()
        while h := u.FindWindowExW(None, h, "Static", "Asistan baloncuk"):
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            if pid.value == os.getpid() and u.IsWindowVisible(h):
                return h

    def durum():
        r, gizli = w.RECT(), w.DWORD()
        u.GetWindowRect(h, ctypes.byref(r))
        u.GetWindowDisplayAffinity(h, ctypes.byref(gizli))
        # Yüzeyin altı boş (saydam) kalır: baloncuğun kendisi üstte
        return any(u.WindowFromPoint(w.POINT((r.left + r.right) // 2, y)) == h for y in range(r.top, r.bottom, 6)), gizli.value

    def olana_kadar(kosul):
        son = ada.time.monotonic() + 4
        while not (s := kosul()) and ada.time.monotonic() < son:
            ada.time.sleep(0.05)
        return s

    a, acik = ada.Ada(), False
    a.ekranda = lambda: acik
    a.olay({"tur": "asistan", "metin": "Baloncuk denemesi, birazdan kaybolur."})
    a.bitis = ada.time.monotonic() + 5
    a._canlandir()
    try:
        assert (h := olana_kadar(bizimki))
        assert olana_kadar(lambda: durum() == (True, 0))
        acik = True
        assert olana_kadar(lambda: durum() == (False, 0x11))  # tıklama alta geçer, ekran görüntüsünde de yok
        a.tut = True  # onay beklenirken kullanıcı baloncuğa basıp pencereyi açabilsin
        assert olana_kadar(lambda: durum() == (True, 0))
    finally:
        a.tut, a.bitis, a.cevap = False, 0.0, ""


async def test_onayin_ozeti_baloncukta_kalir(ac, monkeypatch):
    monkeypatch.setattr(ada.Ada, "_canlandir", lambda self: None)
    a = ada.Ada()
    await ac(SahteGemini(), ada=a)
    o = ac.son["onay"]
    o.iste("“Gönder” düğmesine basılacak (Posta).", "Evet, bas", dict, 1)
    assert a.tut and a._balonlu()  # henüz hiçbir şey söylenmemiş olsa da görünür
    for olay in ({"tur": "asistan", "metin": "Bir şey yapayım mı?"}, {"tur": "bitti"}, {"tur": "sen", "metin": "Ne?"}, {"tur": "asistan", "metin": "Önemli değil."}):
        a.olay(olay)
        assert a.onay == "“Gönder” düğmesine basılacak (Posta)."  # modelin sözü özetin yerini almaz
    a.onay = ""  # kullanıcı baloncuğu kapattı
    ac.son["yay"]()
    assert a.onay == ""  # başka bir haber yüzünden geri gelmez
    o.iste("eski.pdf silinecek", "Evet, sil", dict, 1)
    assert a.onay == "eski.pdf silinecek"
    o.iptal()
    assert a.onay == "" and not a.tut


def test_onay_ozeti_baloncuga_sigar():
    u, g, p = ada._kitapliklar()
    jeton = ctypes.c_void_p()
    p.GdiplusStartup(ctypes.byref(jeton), ctypes.byref(ada._Baslat(1)), None)
    try:
        for olcek in (1.0, 1.25, 2.0):
            b = ada._Balon(u, g, p, olcek)
            onaysiz, onayli = b.yerlestir("Sil", "Silinsin mi?", "Bakıyorum…"), b.yerlestir("Sil", "Silinsin mi?", "Bakıyorum…", "eski.pdf silinecek")
            assert onayli[1] > onaysiz[1] and "eski.pdf silinecek" in b.satirlar[-1][0]
            cok = b.yerlestir("Selam " * 40, "Şöyle böyle. " * 90, "Bakıyorum…", "Hafızama yazılacak: " + "uzun söz " * 60)
            assert cok[1] <= b.boy and b.satirlar[-1][-1] == 0  # özetin başı hep görünür
            b.ciz(*cok)
            b.kapat()
    finally:
        p.GdiplusShutdown(jeton)
