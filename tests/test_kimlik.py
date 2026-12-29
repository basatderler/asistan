"""Pencerenin sayfasını ve uçlarını yalnızca Asistan'ın kendi penceresi kullanabilir."""

import asyncio
import json
import logging
import os
import socket
import threading
from datetime import datetime
from types import SimpleNamespace

import aiohttp
import pencere
import pytest
import sunucu
import webpencere
from ada import AdaYok
from aiohttp import web
from aiohttp.test_utils import TestServer, unused_port
from conftest import ANAHTAR, BITTI, IYI, SahteGemini, arac, duyulan, icerik, soylenen
from ekran import Ekran, EkranYok
from pencere import PencereYok
from playwright.async_api import expect
from test_ekran import SahteAygit
from test_pencere import ASIL_AC, sayfa  # noqa: F401
from test_sunucu import http, oku  # noqa: F401

IZINSIZ = "yalnızca Asistan’ın kendi penceresinde çalışır"


@pytest.fixture
async def yabanci():
    """Anahtarı bilmeyen istemci."""
    async with aiohttp.ClientSession(cookie_jar=aiohttp.CookieJar(unsafe=True)) as s:
        yield s


# -- anahtar ------------------------------------------------------------------------------


@pytest.mark.parametrize("cerez", [None, "", "yanlis", "ışık", "A" * 43])
async def test_anahtarsiz_hicbir_uc_acilmaz(ac, yabanci, cerez):
    """Uçlar uygulamanın kendisinden okunur: sonradan eklenen de denetlensin."""
    adres, acilan, denenen = await ac(SahteGemini()), set(), set()
    if cerez is not None:
        yabanci.cookie_jar.update_cookies({sunucu.CEREZ: cerez})
    for uc in ac.son.router.routes():
        yol = uc.resource.canonical + ("/uygulama.js" if isinstance(uc.resource, web.StaticResource) else "")
        denenen.add(yol)
        async with yabanci.request(uc.method, adres + yol, headers={"Origin": adres}) as r:
            if r.status != 403:
                acilan.add(yol)
            elif uc.method != "HEAD":
                assert IZINSIZ in await r.text() and r.headers["Cache-Control"] == "no-store"
    assert {"/", "/durum", "/olaylar", "/ses", "/onay", "/anahtar", "/web/uygulama.js"} < denenen
    assert acilan == {"/goster", "/kapat"}  # sürümler arasında çalışmalı; bilgi vermez, onay veremez
    with pytest.raises(aiohttp.WSServerHandshakeError) as e:
        await yabanci.ws_connect(adres + "/ses", origin=adres)
    assert e.value.status == 403


async def test_cozulemeyen_cerez_de_reddedilir(ac, caplog):
    adres = await ac(SahteGemini())
    oku, yaz = await asyncio.open_connection("127.0.0.1", ac.son["kapi"])
    yaz.write(f"GET /durum HTTP/1.1\r\nHost: {adres[7:]}\r\nConnection: close\r\nCookie: {sunucu.CEREZ}=".encode() + b"\xff\xfe\r\n\r\n")
    assert (await oku.readline()).split()[1] == b"403" and "Error" not in caplog.text
    yaz.close()


async def test_dogru_anahtar_cerez_verir_ve_adresten_silinir(ac, yabanci):
    adres = await ac(SahteGemini())
    giris = ac.son["durum"]["giris"]
    assert len(giris) == 43
    for yol in ("/?anahtar=yanlis", "/?anahtar=", f"/?anahtar={ANAHTAR}", f"/durum?anahtar={giris}", f"/?baska={giris}"):
        async with yabanci.get(adres + yol, allow_redirects=False) as r:
            assert r.status == 403 and not r.cookies and giris not in await r.text()
    async with yabanci.get(f"{adres}/?anahtar={giris}", headers={"Origin": "http://kotu.example"}, allow_redirects=False) as r:
        assert r.status == 403 and not r.cookies  # doğru anahtar öteki denetimleri atlatmaz
    async with yabanci.get(f"{adres}/?anahtar={giris}", allow_redirects=False) as r:
        assert (r.status, r.headers["Location"], r.headers["Cache-Control"]) == (303, "/", "no-store")
        c = r.cookies[sunucu.CEREZ]
    assert c.value == ANAHTAR and c["httponly"] and c["samesite"] == "Strict" and c["path"] == "/"
    assert not c["max-age"] and not c["expires"]  # tarayıcı onu diske yazmasın
    async with yabanci.get(adres + "/") as r:
        assert r.status == 200 and "uygulama.js" in await r.text()
    yabanci.cookie_jar.clear()
    async with yabanci.get(f"{adres}/?anahtar={giris}", allow_redirects=False) as r:  # tek kullanımlık
        assert r.status == 403 and not r.cookies and ac.son["durum"]["giris"] != giris


# -- pencere ------------------------------------------------------------------------------


def test_anahtar_komut_satirinda_gorunmez(monkeypatch, tmp_path):
    acilan = []
    monkeypatch.setattr(pencere.Pencere, "_ac", ASIL_AC)
    monkeypatch.setattr(pencere, "webview2_var", lambda: True)
    monkeypatch.setattr(pencere.Pencere, "_bul", lambda self: 1 if acilan else None)
    monkeypatch.setattr(pencere.subprocess, "Popen", lambda komut, env: acilan.append((komut, env)))
    p = pencere.Pencere("http://127.0.0.1:1/", tmp_path / "web", giris=lambda: "gizli")
    assert p._ac() == 1
    (komut, ortam_), = acilan
    assert komut[-2:] == ["http://127.0.0.1:1/", str(tmp_path / "web")] and "gizli" not in " ".join(komut)  # `bizim` ve `_bul` profili komut satırında arar
    assert ortam_["ASISTAN_PENCERE_ANAHTARI"] == "gizli" and "ASISTAN_PENCERE_ANAHTARI" not in os.environ


def test_pencere_anahtari_ortamdan_alip_siler(monkeypatch, tmp_path):
    class Olay(list):
        def __iadd__(self, is_):
            self.append(is_)
            return self

    olan, p = {}, SimpleNamespace(events=SimpleNamespace(before_show=Olay()))
    monkeypatch.setenv("ASISTAN_PENCERE_ANAHTARI", "gizli")
    monkeypatch.setattr(webpencere.sys, "argv", ["webpencere.py", "http://127.0.0.1:1/", str(tmp_path)])
    monkeypatch.setattr(webpencere, "ctypes", SimpleNamespace(windll=SimpleNamespace(shell32=SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=lambda k: None))))
    monkeypatch.setattr(webpencere.webview, "create_window", lambda baslik, adres, **k: olan.update(adres=adres) or p)
    monkeypatch.setattr(webpencere.webview, "start", lambda **k: olan.update(ortamda="ASISTAN_PENCERE_ANAHTARI" in os.environ))  # tarayıcı süreçleri burada açılır
    monkeypatch.setattr(webpencere, "hazirla", lambda p, adres: olan.update(izinli=adres))
    webpencere.main()
    p.events.before_show[0]()
    # Mikrofon izni sayfanın anahtarsız adresine bakar
    assert olan == {"adres": "http://127.0.0.1:1/?anahtar=gizli", "ortamda": False, "izinli": "http://127.0.0.1:1/"}


async def test_sayfa_anahtarli_adresten_acilir_ve_calisir(ac, sayfa, ayri_dizin, tmp_path):  # noqa: F811
    ayri_dizin[sunucu.KASA] = IYI
    adres = await ac(SahteGemini())
    s = await (await sayfa.context.browser.new_context()).new_page()
    assert (await s.goto(adres)).status == 403
    await expect(s.locator("body")).to_contain_text(IZINSIZ)
    await s.set_viewport_size({"width": 460, "height": 760})
    await s.screenshot(path=tmp_path / "izinsiz.png")
    await s.goto(f"{adres}/?anahtar={ac.son['durum']['giris']}")
    await expect(s.locator("#durum")).to_have_text("Mikrofon kapalı")
    assert s.url == adres + "/" and await s.evaluate("document.cookie + document.referrer + location.href") == adres + "/"
    (cerez,) = await s.context.cookies()
    assert cerez["expires"] == -1 and cerez["httpOnly"] and cerez["sameSite"] == "Strict"
    await s.click("#dugme")  # WebSocket
    await expect(s.locator("#durum")).to_have_text("Dinliyorum")
    ac.son["hafiza"].ekle("Adı Deniz")  # olay akışı
    await expect(s.locator("#hafizaac")).to_have_text("Hakkımda bildiklerin (1)")
    await s.click("#hafizaac")
    await s.click("#bilinenler button")  # POST
    await expect(s.locator("#bilinenler li")).to_have_count(0)


@pytest.mark.parametrize("yol", ["istek", "olaylar"])
async def test_taninmayan_sayfa_sessiz_kalmaz(ac, sayfa, ayri_dizin, yol):  # noqa: F811
    ayri_dizin[sunucu.KASA] = IYI

    class Kopar:
        def __format__(self, _):
            raise ConnectionResetError

    s = await (await sayfa.context.browser.new_context()).new_page()
    adres = await ac(SahteGemini())
    await s.goto(f"{adres}/?anahtar={ac.son['durum']['giris']}")
    await expect(s.locator("#telefonac")).to_have_text("Telefon bağla")
    async with asyncio.timeout(5):
        while not (bagli := ac.son["durum"]["pencereler"]):
            await asyncio.sleep(0.02)
    await s.context.clear_cookies()
    if yol == "istek":
        await s.select_option("#tempo", "yavas")
    else:
        next(iter(bagli)).put_nowait(Kopar())  # akış kopar, sayfa kendiliğinden yeniden bağlanır
    await expect(s.locator("body")).to_contain_text(IZINSIZ, timeout=8000)
    assert sunucu.ayar_oku()["tempo"] == "canli"


class SahteWindows:
    """`pencereler`: kapatılabilir mi. Yalnızca pencere bulma ve kapatmanın kullandığı çağrılar."""

    def __init__(self, **pencereler):
        self.pencereler, self.kapatilan, self.gorunen = {int(h[1:]): k for h, k in pencereler.items()}, [], []

    def EnumWindows(self, gor, _):
        for h in list(self.pencereler):
            gor(h, 0)

    def GetWindowTextW(self, h, ad, boy):
        ad.value = pencere.BASLIK

    def IsWindow(self, h):
        return h in self.pencereler

    def PostMessageW(self, h, *_):
        self.kapatilan.append(h)
        if self.pencereler[h]:
            del self.pencereler[h]

    def ShowWindowAsync(self, h, nasil):
        self.gorunen.append((h, nasil))

    def IsWindowVisible(self, h):
        return (h, "öne") in self.gorunen

    def SetForegroundWindow(self, h): ...

    def GetSystemMetrics(self, ne):
        return 0


@pytest.mark.parametrize("kapanir", [True, False])
async def test_onceki_calismadan_kalan_pencere_yenilenir(ac, monkeypatch, tmp_path, kapanir):
    """Donmuş olup kapanmasa da yenisi açılır. Kullanıcı kapatmış sayılmaz: çalan alarm sürer, gösterilecek pencere gösterilir."""
    monkeypatch.setattr(pencere, "KAPANMA_SN", 0.1)
    monkeypatch.setattr(pencere, "_komut_satiri", lambda pid: str(tmp_path / "web"))
    monkeypatch.setattr(pencere.Pencere, "_surec", lambda self, h: h)
    monkeypatch.setattr(pencere.Pencere, "_one", lambda self: self.u.gorunen.append((self.h, "öne")))

    def _ac(self):
        self.surec, self.u.pencereler[9] = SimpleNamespace(wait=lambda sure: 0), True
        return self._bul()

    monkeypatch.setattr(pencere.Pencere, "_ac", _ac)
    p = pencere.Pencere("http://127.0.0.1:1/", tmp_path / "web", giris=lambda: "gizli")
    p.u = u = SahteWindows(h1=kapanir, h2=True)
    (tmp_path / "hatirlatici.json").write_text(json.dumps([{"no": 1, "metin": "Uyan", "zaman": datetime.now().isoformat(timespec="seconds"), "alarm": True, "caliyor": True}]), encoding="utf-8")
    await ac(SahteGemini(), pencere=p)
    p.goster()
    is_ = asyncio.create_task(sunucu.pencereyi_koru(ac.son))
    async with asyncio.timeout(5):
        while (9, "öne") not in u.gorunen:
            await asyncio.sleep(0.02)
    await asyncio.sleep(0.6)  # bir sonraki bakış
    assert p.h == 9 and u.kapatilan == [1, 2] and p.gorunsun and len(ac.son["hatirlaticilar"].liste) == 1
    del u.pencereler[9]  # bunu kullanıcı kapattı
    async with asyncio.timeout(5):
        while ac.son["hatirlaticilar"].liste:
            await asyncio.sleep(0.02)
    ac.son["cik"].set()
    await asyncio.wait_for(is_, 5)


@pytest.mark.skipif(not os.environ.get("ASISTAN_GERCEK_PENCERE"), reason="gerçek pencere açar: ASISTAN_GERCEK_PENCERE=1 ile çalışır")
async def test_gercek_eski_pencere_yenilenir_anahtar_profile_yazilmaz(ac, monkeypatch, tmp_path, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    monkeypatch.setattr(pencere.Pencere, "_ac", ASIL_AC)
    adres, ek = await ac(SahteGemini()), ("--use-fake-device-for-media-stream", "--mute-audio")
    bagli = ac.son["durum"]["pencereler"]
    eski = pencere.Pencere(adres + "/", tmp_path / "web", ek, lambda: "onceki-calismanin-anahtari")
    yeni = pencere.Pencere(adres + "/", tmp_path / "web", ek, lambda: ac.son["durum"]["giris"])
    giris = yeni.giris()

    async def bekle(kosul):
        async with asyncio.timeout(10):
            while not kosul():
                await asyncio.sleep(0.05)

    try:
        assert not await asyncio.to_thread(eski.bak) and eski.h
        await asyncio.sleep(1)
        assert not bagli  # eski anahtarla sayfa açılmaz
        assert not await asyncio.to_thread(yeni.bak) and yeni.h and yeni.h != eski.h and not yeni.u.IsWindow(eski.h)
        await bekle(lambda: bagli)
    finally:
        for p in (eski, yeni):
            await asyncio.to_thread(p.kapat, True)
    await bekle(lambda: not yeni.u.IsWindow(yeni.h))
    await asyncio.sleep(2)  # tarayıcı profilini yazıp kapansın
    assert ac.son["durum"]["giris"] != giris  # geçmişe yazılan adres artık açmaz
    bulunan = []
    for y in (tmp_path / "web").rglob("*"):
        try:
            veri = y.read_bytes() if y.is_file() else b""
        except OSError:
            bulunan.append(f"okunamadı: {y.name}")
            continue
        if any(a.encode(k) in veri for a in (ANAHTAR, sunucu.CEREZ, yeni.giris()) for k in ("utf-8", "utf-16-le")):
            bulunan.append(str(y.relative_to(tmp_path)))
    assert bulunan == []


async def test_tarayici_kipinde_ekran_kullanilmaz(ac, http):  # noqa: F811
    class Sekmede(PencereYok):
        tarayicida = True

    sunucu.ayar_yaz({"ekran": "acik"})
    e = Ekran(SahteAygit())
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Kaydet'e bas."), arac("ekran_ac", "1")), arac_sonrasi=[soylenen("WebView2 gerekiyor."), icerik(**BITTI)])
    adres = await ac(g, ekran=e, pencere=Sekmede())
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
    assert "WebView2" in g.arac_yanitlari[0].response["hata"] and not e.acik and not g.kareler


# -- açılış -------------------------------------------------------------------------------


@pytest.fixture
async def baslat(monkeypatch):
    """Asıl `calistir`ı pencere yerine geçen bir tarayıcıyla açar; (kök adres, açılan anahtarlı adres, süren iş)."""
    acilan, dongu, asil = asyncio.Queue(), asyncio.get_running_loop(), sunucu.uygulama
    monkeypatch.setattr(sunucu, "Ada", lambda goster: AdaYok())
    monkeypatch.setattr(sunucu, "Windows", lambda: None)
    monkeypatch.setattr(sunucu, "Ekran", lambda *a: EkranYok())
    monkeypatch.setattr(sunucu, "kisayolu_dinle", lambda *a: None)
    monkeypatch.setattr(sunucu.bilgisayar, "uygulamalar", lambda: [])
    monkeypatch.setattr(pencere.Pencere, "_ac", ASIL_AC)
    monkeypatch.setattr(pencere, "webview2_var", lambda: False)
    monkeypatch.setattr(pencere.webbrowser, "open", lambda adres: dongu.call_soon_threadsafe(acilan.put_nowait, adres))

    async def _baslat(kapi):
        monkeypatch.setattr(sunucu, "KAPI", kapi)
        monkeypatch.setattr(sunucu, "uygulama", lambda **k: asil(kapi=kapi, **k))
        is_ = asyncio.create_task(sunucu.calistir(kucuk=True))
        return f"http://127.0.0.1:{kapi}", await asyncio.wait_for(acilan.get(), 5), is_

    async def kapat(is_):
        await asyncio.to_thread(sunucu.acik_olana, "/kapat")
        await asyncio.wait_for(is_, 5)

    _baslat.kapat, _baslat.acilan = kapat, acilan
    return _baslat


async def test_her_acilista_yeni_anahtar_hicbir_yere_yazilmaz(baslat, yabanci, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    kapi, anahtarlar = unused_port(), []
    for _ in range(2):
        kok, adres, is_ = await baslat(kapi)
        anahtarlar.append(adres.removeprefix(f"{kok}/?anahtar="))
        anahtarlar += [c.value for c in yabanci.cookie_jar]
        assert (await yabanci.get(kok + "/durum")).status == 403  # ikinci açılışta: eski sunucunun çerezi artık geçmez
        r = await yabanci.get(adres)
        assert r.status == 200 and str(r.url) == kok + "/" and (await yabanci.get(kok + "/durum")).status == 200
        assert (await yabanci.post(kok + "/hatirlatici", data="bozuk", headers={"Origin": kok})).status == 500  # ayrıntısı günlüğe yazılır
        assert (await yabanci.post(kok + "/ayar", json={"tempo": "yavas"}, headers={"Origin": kok})).status == 200
        await baslat.kapat(is_)
    anahtarlar += [c.value for c in yabanci.cookie_jar]
    assert len(anahtarlar) == len(set(anahtarlar)) == 4 and all(len(a) == 43 for a in anahtarlar)
    assert all(s in caplog.text for s in ("Asistan hazır", "WebView2 yok", "Error handling request", "Tamamen kapatıldı"))
    dosyalar_ = [y for y in tmp_path.rglob("*") if y.is_file()]
    assert dosyalar_ and not any(a in metin for a in anahtarlar for metin in (caplog.text, *(y.read_text(encoding="utf-8") for y in dosyalar_)))


async def test_tarayici_kipinde_kisayol_sekmeyi_geri_getirir(baslat, yabanci):
    """Sayfanın kendi isteği yeni sekme açmaz, yoksa her sekme bir yenisini açardı."""
    kok, adres, is_ = await baslat(unused_port())
    await yabanci.get(adres)
    assert (await yabanci.post(kok + "/goster", headers={"Origin": kok})).status == 200 and baslat.acilan.empty()
    await asyncio.to_thread(sunucu.pencere_iste)
    yeni = await asyncio.wait_for(baslat.acilan.get(), 5)
    yabanci.cookie_jar.clear()  # tarayıcı çerezi silmiş olsa da
    assert yeni != adres and (await yabanci.get(yeni)).status == 200 and (await yabanci.get(kok + "/durum")).status == 200
    await baslat.kapat(is_)


@pytest.mark.parametrize("kucuk", [True, False])
@pytest.mark.parametrize("yanit, uyari", [(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok", "başka bir program"), (b"SSH-2.0-baska\r\n", "başka bir program"), (b"", "başka bir program"), (None, "yanıt vermiyor")])
async def test_kapi_doluysa_nedeni_soylenir(monkeypatch, caplog, kucuk, yanit, uyari):
    async def baskasi(oku_, yaz):
        await oku_.readline()
        if yanit is None:  # donmuş
            await oku_.read()
        yaz.write(yanit or b"")
        yaz.close()

    uyarilar = []
    monkeypatch.setattr(sunucu, "uyar", uyarilar.append)
    monkeypatch.setattr(sunucu, "KAPI_YANIT_SN", 0.3)
    async with await asyncio.start_server(baskasi, "127.0.0.1", 0) as s:
        monkeypatch.setattr(sunucu, "KAPI", s.sockets[0].getsockname()[1])
        await asyncio.wait_for(sunucu.calistir(kucuk), 8)
    assert len(uyarilar) == 1 and uyari in uyarilar[0]
    assert [k.levelname for k in caplog.records if "Asistan açılamadı" in k.message] == ["ERROR"] and "zaten açık" not in caplog.text


async def test_kapanan_asistanin_kapisi_beklenir(monkeypatch, caplog):
    """"Tamamen kapat"ın hemen ardından açılış: kapı doludur ama artık yanıt veren yoktur. `uyar` çağrılsa test dururdu."""
    with socket.socket() as eski:
        eski.bind(("127.0.0.1", 0))
        monkeypatch.setattr(sunucu, "KAPI", eski.getsockname()[1])
        asyncio.get_running_loop().call_later(0.5, eski.close)
        yeni = await asyncio.wait_for(sunucu.kapiyi_al(True), 15)
    with yeni:
        assert yeni.getsockname() == ("127.0.0.1", sunucu.KAPI) and not caplog.records


@pytest.mark.parametrize("kucuk, beklenen", [(True, []), (False, ["göster"])])
async def test_onceki_surum_aciksa_taninir_ve_kapatilir(monkeypatch, kucuk, beklenen):
    """Önceki sürüm anahtar istemez, sayfasını herkese verir."""
    olan = []

    async def goster(istek):
        olan.append("göster")
        return web.json_response({"tamam": True})

    async def kapat(istek):
        olan.append("kapat")
        return web.json_response({"tamam": True, "pid": 7})

    app = web.Application()
    app.add_routes([web.get("/", sunucu.sayfa), web.post("/goster", goster), web.post("/kapat", kapat)])
    monkeypatch.setattr(sunucu, "bitmesini_bekle", olan.append)
    async with TestServer(app, host="127.0.0.1") as s:
        monkeypatch.setattr(sunucu, "KAPI", s.port)
        await asyncio.wait_for(sunucu.calistir(kucuk), 5)
        assert olan == beklenen
        await asyncio.to_thread(sunucu.kapat_iste)
    assert olan == [*beklenen, "kapat", 7]


async def test_onceki_surumun_kapat_istegi_calisir(ac, yabanci):
    """Eski kurulumun --kapat'ı yalnızca Origin gönderir."""

    class Sahte(PencereYok):
        def goster(self, kendiliginden=False):
            olan.append("göster")
            assert threading.current_thread() is not threading.main_thread()  # olay döngüsünü bekletmez

    olan = []
    adres = await ac(SahteGemini(), pencere=Sahte())
    async with yabanci.post(adres + "/goster", data=b"", headers={"Origin": adres}) as r:
        assert await r.json() == {"tamam": True} and olan == ["göster"]
    async with yabanci.post(adres + "/kapat", data=b"") as r:  # Origin yine şart
        assert r.status == 403 and not ac.son["cik"].is_set()
    async with yabanci.post(adres + "/kapat", data=b"", headers={"Origin": adres}) as r:
        assert (await r.json())["pid"] == os.getpid() and ac.son["cik"].is_set()
