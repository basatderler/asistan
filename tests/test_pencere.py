"""Sayfayı gerçek Chrome'da, pencereyi gerçek WebView2'de, sahte mikrofonla dener."""

import asyncio
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import aiohttp
import pytest
import dosyalar
import pencere
import sunucu
from ada import AdaYok
from conftest import ANAHTAR, BITTI, IYI, SahteGemini, arac, duyulan, icerik, ses, soylenen
from pencere import PencereYok
from playwright.async_api import async_playwright, expect

ASIL_AC = pencere.Pencere._ac  # conftest testlerde kapatıyor
JS = (Path(sunucu.__file__).parent / "web" / "uygulama.js").read_text(encoding="utf-8")
CUMLELER = re.findall(r"'([^']+)'", JS.split("const CUMLELER = [")[1].split("];")[0])


@pytest.fixture
async def sayfa():
    async with async_playwright() as p:
        t = await p.chromium.launch(channel="chrome", args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        s = await t.new_page(viewport={"width": 460, "height": 760})
        await s.context.add_cookies([{"name": sunucu.CEREZ, "value": ANAHTAR, "domain": "127.0.0.1", "path": "/"}])
        s.set_default_timeout(8000)
        s.hatalar = []
        s.on("pageerror", lambda e: s.hatalar.append(str(e)))
        s.on("console", lambda m: s.hatalar.append(m.text) if m.type == "error" and "400" not in m.text else None)
        yield s
        await t.close()
        assert s.hatalar == []


class SahtePencere(PencereYok):
    def __init__(self):
        self.olan = []

    def goster(self, kendiliginden=False):
        self.olan.append("kendiliğinden" if kendiliginden else "göster")

    def birak(self):
        self.olan.append("bırak")


async def test_anahtar_konusma_ve_soz_kesme(ac, sayfa, tmp_path):
    def tepki(o, n):
        if n == 10:
            o.ver(duyulan("Bana masal anlat."), ses(b"\x10\x00" * 24000 * 6), soylenen("Bir varmış bir yokmuş."))
        elif n == 40:
            o.ver(icerik(interrupted=True), icerik(**BITTI))

    p = SahtePencere()
    adres = await ac(SahteGemini(tepki), pencere=p)
    await sayfa.goto(adres)
    await expect(sayfa.locator("#anahtarkutu")).to_be_visible()
    assert "göster" in p.olan  # anahtar elle girilir: görünmez pencere kendini gösterir
    await sayfa.screenshot(path=tmp_path / "anahtar.png")
    await sayfa.fill("#anahtar", "& Start.cmd")
    await sayfa.click("#kaydet")
    await expect(sayfa.locator("#anahtarhata")).to_contain_text("benzemiyor")
    await sayfa.fill("#anahtar", IYI)
    await sayfa.click("#kaydet")
    await expect(sayfa.locator("#anahtarkutu")).to_be_hidden()
    await sayfa.click("#dugme")
    await expect(sayfa.locator("#durum")).to_have_text("Konuşuyorum")
    await expect(sayfa.locator("#konusma .sen")).to_have_text("Bana masal anlat.")
    await expect(sayfa.locator("#konusma .asistan")).to_have_text("Bir varmış bir yokmuş.")
    await sayfa.screenshot(path=tmp_path / "konusma.png")
    await expect(sayfa.locator("#durum")).to_have_text("Dinliyorum", timeout=3000)  # 6 saniyelik ses yarıda sustu
    await sayfa.keyboard.press("Space")
    await expect(sayfa.locator("#durum")).to_have_text("Mikrofon kapalı")


async def test_yirmi_cumlelik_test(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    assert len(CUMLELER) == 20
    sirada = iter(CUMLELER)

    def tepki(o, n):
        if n % 12 == 0 and (c := next(sirada, None)):
            c = "Bambaşka bir şey" if c == CUMLELER[3] else c.lower()
            o.ver(duyulan(c), ses(b"\x10\x00" * 2400), soylenen("Tamam efendim."), icerik(**BITTI))

    adres = await ac(SahteGemini(tepki))
    await sayfa.goto(adres)
    await sayfa.click("#sinavac")
    await expect(sayfa.locator("#cumle")).to_have_text(CUMLELER[1], timeout=8000)
    await expect(sayfa.locator("#konusma")).to_contain_text("20 cümlenin 19 tanesi doğru", timeout=30000)
    sonuc = json.loads((sunucu.DIZIN / "sinav.json").read_text(encoding="utf-8"))
    assert (sonuc["dogru"], sonuc["toplam"], sonuc["yanki"]) == (19, 20, 0)
    assert sonuc["ortancaSure"] is not None and 0 < sonuc["ortancaSure"] < 2


async def test_hatirlatma_calar_ve_kapanir(ac, sayfa, ayri_dizin, tmp_path):
    ayri_dizin[sunucu.KASA] = IYI
    an = datetime.now().isoformat(timespec="seconds")
    (sunucu.DIZIN / "hatirlatici.json").write_text(json.dumps([{"no": 1, "metin": "Çayı kapat", "zaman": an, "alarm": True, "caliyor": False}, {"no": 2, "metin": "Uyan", "zaman": "2099-01-01T07:00:00", "alarm": True, "caliyor": False}]), encoding="utf-8")
    p = SahtePencere()
    adres = await ac(SahteGemini(), pencere=p)
    await asyncio.sleep(0.3)
    assert p.olan == ["kendiliğinden"]  # görünmezken zamanı geldi: gösterilir
    await sayfa.goto(adres)
    await expect(sayfa.locator("#hatirlatma")).to_be_visible()
    await expect(sayfa.locator("#calan")).to_have_text("Çayı kapat")
    await expect(sayfa.locator("#siradaki")).to_contain_text("01.01.2099 Perşembe 07:00, Uyan")
    await sayfa.screenshot(path=tmp_path / "alarm.png")
    await sayfa.click("#ertele")
    await expect(sayfa.locator("#hatirlatma")).to_be_hidden()
    await expect(sayfa.locator("#siradaki")).to_contain_text("Çayı kapat (1 tane daha)")
    await asyncio.sleep(1.2)
    assert p.olan[1] == "bırak"  # alarm bitti: yeniden gizlenebilir
    kayit = json.loads((sunucu.DIZIN / "hatirlatici.json").read_text(encoding="utf-8"))
    assert [(k["no"], k["caliyor"]) for k in kayit] == [(1, False), (2, False)]
    assert await sayfa.title() == "Asistan"


async def test_hatirlatici_listesi_gorunur_ve_silinir(ac, sayfa, ayri_dizin, tmp_path):
    ayri_dizin[sunucu.KASA] = IYI
    adres = await ac(SahteGemini())
    h = ac.son["hatirlaticilar"]
    await sayfa.goto(adres)
    await sayfa.click("#kuruluac")
    await expect(sayfa.locator("#kurulubos")).to_be_visible()
    h.kur("<img src=x onerror=alert(1)> <b>İlaç</b>", tekrar="her_ay", saat="09:00", gun="2099-01-15")
    h.kur("Uyan", alarm=True, tekrar="hafta_ici", saat="07:00", gun="2098-12-31")
    h.kur("Çay", saat="10:00", gun="2099-02-01")
    satir = sayfa.locator("#kurulular li")
    await expect(satir).to_have_count(3)
    await expect(sayfa.locator("#kurulubos")).to_be_hidden()
    await expect(sayfa.locator("#kuruluac")).to_have_text("Hatırlatıcılar (3)")
    await expect(sayfa.locator("#siradaki")).to_have_text("Sıradaki alarm: 31.12.2098 Çarşamba 07:00 (hafta içi her gün), Uyan (2 tane daha)")
    await expect(satir.nth(1)).to_contain_text("<img src=x onerror=alert(1)> <b>İlaç</b>")
    await expect(satir.nth(1).locator("small")).to_have_text("15.01.2099 Perşembe 09:00 (her ayın 15'i)")
    await expect(satir.nth(2).locator("small")).to_have_text("01.02.2099 Pazar 10:00")
    assert await sayfa.locator("#kurulular img, #kurulular b").count() == 0
    await sayfa.screenshot(path=tmp_path / "hatirlaticilar.png")
    await satir.nth(1).locator("button").click()
    await expect(satir).to_have_count(2)
    await satir.nth(0).locator("button").click()
    await expect(satir).to_have_count(1)
    assert [k["metin"] for k in json.loads((sunucu.DIZIN / "hatirlatici.json").read_text(encoding="utf-8"))] == ["Çay"]
    await sayfa.click("#kurulukapat")
    await expect(sayfa.locator("#kurulukutu")).to_be_hidden()


async def test_tekrarlayan_alarm_tamam_deyince_surer(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    simdi = datetime.now().replace(second=0, microsecond=0)
    an = (simdi - timedelta(minutes=1)).isoformat()
    (sunucu.DIZIN / "hatirlatici.json").write_text(json.dumps([{"no": 1, "metin": "Uyan", "zaman": an, "asil": an, "tekrar": "her_gun", "alarm": True, "caliyor": False}]), encoding="utf-8")
    adres = await ac(SahteGemini())
    h = ac.son["hatirlaticilar"]
    await sayfa.add_init_script("window.zil = 0; const B = AudioContext; window.AudioContext = class extends B { constructor(...a) { super(...a); window.zil++; } }; speechSynthesis.speak = () => {}")  # bilgisayar konuşmasın
    await sayfa.goto(adres)
    await expect(sayfa.locator("#hatirlatma")).to_be_visible()
    await expect(sayfa.locator("#kurulular li")).to_have_count(0)  # çalan, listede değil
    h.degisti()  # başka bir değişiklik zili baştan başlatmaz
    await sayfa.wait_for_timeout(300)
    assert await sayfa.evaluate("window.zil") == 1
    h.liste[0]["asil"] = simdi.isoformat()  # kapatılmadan sonraki zamanı geldi
    for _ in range(60):
        if await sayfa.evaluate("window.zil") == 2:
            break
        await sayfa.wait_for_timeout(50)
    assert await sayfa.evaluate("window.zil") == 2
    await sayfa.evaluate("() => { document.querySelector('#tamam').click(); document.querySelector('#tamam').click() }")  # çift tık diziyi silmez
    await expect(sayfa.locator("#hatirlatma")).to_be_hidden()
    await expect(sayfa.locator("#siradaki")).to_have_text(re.compile(r"^Sıradaki alarm: yarın \d\d:\d\d \(her gün\), Uyan$"))
    await sayfa.wait_for_timeout(300)
    assert [(k["no"], k["caliyor"]) for k in h.liste] == [(1, False)]


async def test_araya_giren_hatirlatma_alarmi_kisaltmaz_susturulan_alarm_kesilir(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    adres = await ac(SahteGemini())
    h = ac.son["hatirlaticilar"]
    await sayfa.clock.install()
    await sayfa.add_init_script("window.vurus = 0; const o = AudioContext.prototype.createOscillator; AudioContext.prototype.createOscillator = function () { window.vurus++; return o.call(this); }; speechSynthesis.speak = () => {}")
    await sayfa.goto(adres)
    await expect(sayfa.locator("#kuruluac")).to_have_text("Hatırlatıcılar")
    kayit = lambda no, metin, alarm: {"no": no, "metin": metin, "zaman": "2026-01-01T07:00:00", "alarm": alarm, "caliyor": True, "gecikti": False}  # noqa: E731

    async def vurus(sn: int) -> int:
        once = await sayfa.evaluate("window.vurus")
        await sayfa.clock.run_for(sn * 1000)
        return (await sayfa.evaluate("window.vurus") - once) // 2  # her vuruş iki ses

    h.liste.append(kayit(1, "Uyan", True))
    h.degisti()
    await expect(sayfa.locator("#calan")).to_have_text("Uyan")
    assert await vurus(6) == 4
    h.liste.append(kayit(2, "İlaç", False))
    h.degisti()
    await expect(sayfa.locator("#calan")).to_have_text("Uyan\nİlaç")
    assert await vurus(15) == 10  # ikinci vuruşta susmadı
    h.sustur(1)
    await expect(sayfa.locator("#calan")).to_have_text("İlaç")
    assert await vurus(15) == 0


async def test_hatirlatici_silmeyi_baska_site_isteyemez(ac):
    adres = await ac(SahteGemini())
    h = ac.son["hatirlaticilar"]
    h.kur("Uyan", tekrar="her_gun", saat="07:00")
    async with aiohttp.ClientSession(cookies={sunucu.CEREZ: ANAHTAR}) as http:
        for basliklar in ({"Origin": "http://kotu.site"}, {}):
            async with http.post(adres + "/hatirlatici", json={"no": 1, "islem": "sil"}, headers=basliklar) as r:
                assert r.status == 403 and len(h.liste) == 1
        async with http.post(adres + "/hatirlatici", json={"no": 1, "islem": "sil"}, headers={"Origin": adres}) as r:
            assert r.status == 200 and h.liste == []


async def test_onay_dugmesi_ve_hafiza(ac, sayfa, ayri_dizin, tmp_path):
    ayri_dizin[sunucu.KASA] = IYI
    (sunucu.DIZIN / "hafiza.json").write_text(json.dumps([{"no": 1, "bilgi": "Köpeğinin adı <b>Fındık</b>", "tarih": "x"}, {"no": 2, "bilgi": "Adı Deniz", "tarih": "x"}]), encoding="utf-8")
    y = dosyalar.klasorler()["İndirilenler"] / "eski fatura.pdf"
    y.write_text("x")

    def tepki(o, n):
        if n in (5, 60):
            o.ver(arac("dosya_bul", f"b{n}", ad="eski"))
        elif n in (15, 70):
            o.ver(arac("dosya_sil", f"s{n}", no=1 if n == 15 else 2), soylenen("Silinsin mi?"), icerik(**BITTI))

    g = SahteGemini(tepki)
    adres = await ac(g)
    await sayfa.goto(adres)
    await sayfa.click("#hafizaac")
    await expect(sayfa.locator("#bilinenler li")).to_have_count(2)
    await expect(sayfa.locator("#bilinenler li").first).to_contain_text("<b>Fındık</b>")
    await sayfa.screenshot(path=tmp_path / "hafiza.png")
    await sayfa.click("#bilinenler li:nth-child(2) button")
    await expect(sayfa.locator("#bilinenler li")).to_have_count(1)
    await expect(sayfa.locator("#tercihler")).to_be_hidden()
    h = ac.son["hafiza"]
    h.ekle("Paint'te renk değiştirmeden önce çizilen şeklin seçimini kaldır", tur="kural")
    h.ekle("Site açması istenince yalnızca siteyi aç, ayrıca tarayıcı açma", tur="oneri")
    await expect(sayfa.locator("#hafizaac")).to_have_text("Hakkımda bildiklerin (2, 1 öneri)")
    await sayfa.screenshot(path=tmp_path / "tercih.png")
    await sayfa.click("#oneriler button >> nth=0")
    await expect(sayfa.locator("#tercihler li")).to_have_count(2)
    await expect(sayfa.locator("#oneriler")).to_be_hidden()
    await sayfa.click("#ogrenme")
    await expect(sayfa.locator("#ogrenme")).not_to_be_checked()
    for _ in range(50):
        if sunucu.ayar_oku()["ogrenme"] == "kapali":
            break
        await sayfa.wait_for_timeout(50)
    assert sunucu.ayar_oku()["ogrenme"] == "kapali"
    await sayfa.click("#hafizakapat")
    await sayfa.click("#dugme")
    await expect(sayfa.locator("#onay")).to_be_visible()
    await expect(sayfa.locator("#onayozet")).to_contain_text("eski fatura.pdf")
    await sayfa.screenshot(path=tmp_path / "onay.png")
    await sayfa.keyboard.press("Enter")  # odak Vazgeç'te: yanlışlıkla basmak silmez
    await expect(sayfa.locator("#onay")).to_be_hidden()
    assert y.exists()
    await expect(sayfa.locator("#onay")).to_be_visible()
    await sayfa.click("#onayla")
    await expect(sayfa.locator("#konusma")).to_contain_text("Silindi: eski fatura.pdf")
    assert not y.exists() and (tmp_path / "cop" / y.name).exists()
    assert "iptal" in g.dugmeler[0][1][0][1] and "silindi" in g.dugmeler[1][1][0][1]


async def test_pencere_onayin_gercek_sonucunu_yazar(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    await sayfa.goto(await ac(SahteGemini()))
    for sonuc, yazi in (
        ({"yapilmadi": "Ekran bu arada değişti."}, "Ekran bu arada değişti."), ({"hata": "Dosya açık."}, "Dosya açık."), ({"kapandi": ["Hesap"], "kapanmadi": ["fatura.txt"], "yonetici_penceresi": ["Kayıt Defteri"]}, "Kapanmadı: fatura.txt, Kayıt Defteri."),
        ({"acildi": "belirsiz", "ad": "eski.doc"}, "Açılıp açılmadığı görülemedi."), ({"tiklandi": "Gönder"}, "Yapıldı."),
    ):  # fmt: skip
        ac.son["onay"].iste("Denenecek", "Evet", lambda sonuc=sonuc: sonuc, 0)
        await expect(sayfa.locator("#onay")).to_be_visible()
        assert "Yapıldı." not in await sayfa.locator("#konusma").inner_text()
        await sayfa.click("#onayla")
        await expect(sayfa.locator("#konusma")).to_contain_text(yazi)


async def test_soruya_yanit_gelmeden_uyumaz(ac, sayfa, ayri_dizin, monkeypatch):
    """Uyku süresi kullanıcı konuşurken dolabilir: sorduğu soru yanıtsız kalmamalı."""
    ayri_dizin[sunucu.KASA] = IYI
    monkeypatch.setattr(sunucu, "UYKU_SN", 1)
    sunucu.ayar_yaz({"uyandirma": "acik"})

    class Kulak:
        def dinle(self, parca):
            return b"\x00\x60" * 8000  # yüksek sesle seslendi: sahte mikrofonun bipleri uzaktan sayılır

    def tepki(o, n):
        if n == 10:
            o.ver(duyulan("Nasıl duyabiliyorsun?"))
        elif n == 80:  # yaklaşık 3 saniye sonra
            o.ver(soylenen("Mikrofondan efendim."), icerik(**BITTI))

    adres = await ac(SahteGemini(tepki), uyandirici=Kulak)
    await sayfa.goto(adres)
    await expect(sayfa.locator("#konusma .asistan").first).to_have_text("Mikrofondan efendim.")


async def test_uyanma_ve_uyku(ac, sayfa, ayri_dizin, tmp_path, monkeypatch):
    ayri_dizin[sunucu.KASA] = IYI
    monkeypatch.setattr(sunucu, "UYKU_SN", 1)
    izin = {"uyan": False}

    class Kulak:
        def dinle(self, parca):
            uyan, izin["uyan"] = izin["uyan"], False
            return parca if uyan else None

    g = SahteGemini(lambda o, n: n == 5 and o.ver(duyulan("Asistan."), ses(b"\x10\x00" * 12000), soylenen("Buyurun efendim."), icerik(**BITTI)))
    adres = await ac(g, uyandirici=Kulak)
    durum = sayfa.locator("#durum")
    await sayfa.goto(adres)
    await expect(durum).to_have_text("Mikrofon kapalı")  # kullanıcı açmadan sürekli dinlemez
    await sayfa.check("#uyandirma")
    await expect(durum).to_have_text("“Asistan” demenizi bekliyorum")
    await sayfa.screenshot(path=tmp_path / "bekliyor.png")
    await sayfa.reload()  # ayar hatırlanır
    await expect(durum).to_have_text("“Asistan” demenizi bekliyorum")
    assert g.ayarlar == []
    izin["uyan"] = True
    await expect(sayfa.locator("#konusma .asistan")).to_have_text("Buyurun efendim.")
    await expect(durum).to_have_text("“Asistan” demenizi bekliyorum", timeout=12000)  # sessizlikte yeniden uyudu
    await sayfa.click("#uyantest")
    for i in range(10):
        await expect(sayfa.locator("#ilerleme")).to_contain_text(f"Deneme {i + 1} / 10")
        if i == 4:
            await sayfa.screenshot(path=tmp_path / "uyantest.png")
        if i % 5 == 3:
            await sayfa.click("#atla")
        else:
            izin["uyan"] = True
    await expect(sayfa.locator("#konusma")).to_contain_text("10 denemenin 8 tanesinde duydum")
    await expect(sayfa.locator("#sinav")).to_be_hidden()
    assert json.loads((sunucu.DIZIN / "uyandirma.json").read_text(encoding="utf-8"))["duyulan"] == 8 and len(g.ayarlar) == 1
    await sayfa.click("#dugme")
    await expect(sayfa.locator("#konusma .asistan")).to_have_count(2)
    await expect(durum).to_have_text("“Asistan” demenizi bekliyorum", timeout=12000)
    await sayfa.uncheck("#uyandirma")
    await expect(durum).to_have_text("Mikrofon kapalı")


@pytest.mark.parametrize("uyandirma", ["acik", "kapali"])
async def test_uyandirma_acikken_uzaktaki_ses_yukseltilmez(ac, sayfa, ayri_dizin, uyandirma):
    ayri_dizin[sunucu.KASA] = IYI
    sunucu.ayar_yaz({"uyandirma": uyandirma})
    adres = await ac(SahteGemini(), uyandirici=lambda: type("K", (), {"dinle": lambda self, p: None})())
    await sayfa.add_init_script("const m = navigator.mediaDevices, asil = m.getUserMedia.bind(m); m.getUserMedia = (k) => ((window.istenen = k.audio), asil(k))")
    await sayfa.goto(adres)
    if uyandirma == "kapali":
        await sayfa.click("#dugme")
    await expect(sayfa.locator("#durum")).to_have_text("“Asistan” demenizi bekliyorum" if uyandirma == "acik" else "Dinliyorum")
    istenen = await sayfa.evaluate("window.istenen")
    assert istenen["autoGainControl"] is (uyandirma == "kapali") and istenen["echoCancellation"] is True


async def test_butun_secenekler_acikken_sohbete_yer_kalir(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    sunucu.ayar_yaz({"uyandirma": "acik", "ekran": "acik"})
    (sunucu.DIZIN / "hatirlatici.json").write_text(json.dumps([{"no": 1, "metin": "Uyan", "zaman": "2099-01-01T07:00:00", "alarm": True, "caliyor": False}]), encoding="utf-8")
    adres = await ac(SahteGemini(), uyandirici=lambda: type("K", (), {"dinle": lambda self, p: None})())
    boy = lambda: sayfa.locator("#konusma").evaluate("e => e.clientHeight")  # noqa: E731
    await sayfa.set_viewport_size({"width": 444, "height": 720})  # 460x760 pencerenin içi
    await sayfa.goto(adres)
    await expect(sayfa.locator("#durum")).to_have_text("“Asistan” demenizi bekliyorum")
    await expect(sayfa.locator("#siradaki")).to_be_visible()
    assert await boy() >= 270
    await sayfa.click("#uyantest")
    await expect(sayfa.locator("#sinav")).to_be_visible()
    assert await boy() >= 110
    assert await sayfa.evaluate("document.documentElement.scrollHeight <= innerHeight")  # gereksiz kaydırma çubuğu çıkmasın
    await sayfa.click("#bitir")
    await sayfa.set_viewport_size({"width": 344, "height": 440})  # izin verilen en küçük pencere
    assert await boy() >= 150


async def test_iki_pencere_mikrofon_icin_kavga_etmez(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    sunucu.ayar_yaz({"uyandirma": "acik"})
    adres = await ac(SahteGemini(), uyandirici=lambda: type("K", (), {"dinle": lambda self, p: None})())
    await sayfa.goto(adres)
    await expect(sayfa.locator("#durum")).to_have_text("“Asistan” demenizi bekliyorum")
    ikinci = await (await sayfa.context.browser.new_context()).new_page()
    await ikinci.goto(f"{adres}/?anahtar={ac.son['durum']['giris']}")
    await expect(ikinci.locator("#durum")).to_have_text("“Asistan” demenizi bekliyorum")
    await expect(sayfa.locator("#durum")).to_have_text("Mikrofon kapalı")
    await asyncio.sleep(5)
    await expect(sayfa.locator("#durum")).to_have_text("Mikrofon kapalı")
    await expect(ikinci.locator("#durum")).to_have_text("“Asistan” demenizi bekliyorum")


async def test_pencere_durumu_adaya_gider(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    olan = []

    class Sahte(AdaYok):
        def durum(self, ad):
            olan.append(ad)

    g = SahteGemini(lambda o, n: n == 5 and o.ver(duyulan("Selam."), ses(b"\x10\x00" * 36000), soylenen("Selam."), icerik(**BITTI)))
    await sayfa.goto(await ac(g, ada=Sahte()))
    await sayfa.click("#dugme")
    await expect(sayfa.locator("#durum")).to_have_text("Konuşuyorum")
    await expect(sayfa.locator("#durum")).to_have_text("Dinliyorum")
    await sayfa.click("#dugme")
    await expect(sayfa.locator("#durum")).to_have_text("Mikrofon kapalı")
    await asyncio.sleep(0.3)
    assert olan == ["dinliyor", "konusuyor", "dinliyor", "kapali"]


def test_webview2_yoksa_tarayicida_acilir(monkeypatch, tmp_path):
    acilan = []
    monkeypatch.setattr(pencere.Pencere, "_ac", ASIL_AC)
    monkeypatch.setattr(pencere, "webview2_var", lambda: False)
    monkeypatch.setattr(pencere.webbrowser, "open", acilan.append)
    p, adres = pencere.Pencere("http://127.0.0.1:1/", tmp_path / "web", giris=lambda: "gizli"), "http://127.0.0.1:1/?anahtar=gizli"
    p.goster()  # program açılırken
    assert acilan == [] and not p.bak() and not p.bak() and p.tarayicida and acilan == [adres]
    p.goster()  # sekmesini kapatan kullanıcı kısayolla geri döner
    p.goster(kendiliginden=True)  # alarm: açık sayfa yok
    assert acilan == [adres] * 3
    p.bagli = lambda: True
    p.goster(kendiliginden=True)  # alarmı açık olan sayfa çalar
    p.birak()
    p.gizle()
    assert acilan == [adres] * 3


@pytest.mark.skipif(not pencere.webview2_var(), reason="WebView2 kurulu değil")
async def test_gercek_pencere_gizli_calisir_ve_geri_gelir(ac, monkeypatch, tmp_path, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    monkeypatch.setattr(pencere.Pencere, "_ac", ASIL_AC)
    sunucu.ayar_yaz({"uyandirma": "acik"})  # sayfa açılır açılmaz mikrofonu ister
    duyulan_ses = []
    adres = await ac(SahteGemini(), uyandirici=lambda: type("K", (), {"dinle": lambda self, p: duyulan_ses.append(p)})())
    bagli = ac.son["durum"]["pencereler"]
    p = pencere.Pencere(adres + "/", tmp_path / "web", ("--use-fake-device-for-media-stream", "--mute-audio"), lambda: ac.son["durum"]["giris"])
    u = p.u

    async def bekle(kosul):
        async with asyncio.timeout(10):
            while not kosul():
                await asyncio.sleep(0.05)

    try:
        assert not await asyncio.to_thread(p.bak)
        ilk = p.h
        await bekle(lambda: bagli)  # görünmezken sayfa çalışıyor
        await bekle(lambda: len(duyulan_ses) > 25)  # mikrofon izni sorulmadan verildi, görünmezken de dinliyor
        assert ilk and not u.IsWindowVisible(ilk)
        p.goster()
        await bekle(lambda: u.IsWindowVisible(ilk))  # gösterme isteği pencerenin yanıtını beklemez
        r = pencere.w.RECT()
        assert u.IsWindowVisible(ilk) and u.GetWindowRect(ilk, pencere.ctypes.byref(r)) and r.left >= 0 and r.top >= 0
        p.goster(kendiliginden=True)
        p.birak()
        await asyncio.sleep(0.3)
        assert u.IsWindowVisible(ilk)  # kullanıcının açtığı pencereyi alarm gizlemez
        p.kapat()
        await bekle(lambda: not u.IsWindow(ilk))
        assert await asyncio.to_thread(p.bak)  # kapandığını gördü, yenisini açtı
        assert p.h and p.h != ilk and not u.IsWindowVisible(p.h)
        await bekle(lambda: bagli)
        p.goster(kendiliginden=True)
        await bekle(lambda: u.IsWindowVisible(p.h))
        p.birak()
        await bekle(lambda: not u.IsWindowVisible(p.h))
        assert pencere.Pencere(adres, tmp_path / "baska")._bul() is None  # başka profilin penceresine dokunmaz
    finally:
        p.kapat()
        await bekle(lambda: not u.IsWindow(p.h))


async def test_yeni_sekme_konusmayi_kesmez_bitince_dinler(ac, sayfa, ayri_dizin):
    ayri_dizin[sunucu.KASA] = IYI
    sunucu.ayar_yaz({"uyandirma": "acik"})
    adres = await ac(SahteGemini(), uyandirici=lambda: type("K", (), {"dinle": lambda self, p: None})())
    await sayfa.goto(adres)
    await expect(sayfa.locator("#durum")).to_have_text("“Asistan” demenizi bekliyorum")
    await sayfa.click("#dugme")
    await expect(sayfa.locator("#durum")).to_have_text("Dinliyorum")
    ikinci = await (await sayfa.context.browser.new_context()).new_page()
    await ikinci.goto(f"{adres}/?anahtar={ac.son['durum']['giris']}")
    await expect(ikinci.locator("#durum")).to_have_text("Mikrofon kapalı")
    await asyncio.sleep(1)
    await expect(sayfa.locator("#durum")).to_have_text("Dinliyorum")
    await sayfa.click("#dugme")  # konuşma bitti
    await expect(ikinci.locator("#durum")).to_have_text("“Asistan” demenizi bekliyorum", timeout=9000)
    await expect(sayfa.locator("#durum")).to_have_text("Mikrofon kapalı")
