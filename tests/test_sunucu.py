import asyncio
import json
import os
import time
from datetime import timedelta

import aiohttp
import araclar
import bilgisayar
import pencere
import pytest
import sunucu
from aiohttp import web
from aiohttp.test_utils import TestServer, unused_port
from conftest import ANAHTAR, BITTI, IYI, SahteGemini, arac, duyulan, icerik, ses, soylenen
from google.genai import errors, types
from pencere import PencereYok


async def oku(ws, *turler, sure=5):
    """Son istenen tür gelene kadar okur; (olaylar, ses baytları)."""
    olaylar, baytlar = [], []
    async with asyncio.timeout(sure):
        async for m in ws:
            if m.type is aiohttp.WSMsgType.BINARY:
                baytlar.append(m.data)
                continue
            olaylar.append(json.loads(m.data))
            if olaylar[-1]["tur"] == turler[-1]:
                break
    return olaylar, baytlar


def gunluk():
    yol = sunucu.DIZIN / "konusma.jsonl"
    return [json.loads(s) for s in yol.read_text(encoding="utf-8").splitlines()] if yol.exists() else []


@pytest.fixture
async def http():
    async with aiohttp.ClientSession(cookies={sunucu.CEREZ: ANAHTAR}) as s:  # Asistan'ın kendi penceresi gibi
        yield s


async def test_ses_gider_yanit_gelir_ve_gunluge_yazilir(ac, http):
    def tepki(o, n):
        if n == 1:
            o.ver(duyulan("Saat "), duyulan("kaç?"), ses(b"\0" * 4), ses(b"\1\2" * 300), soylenen("Üç efendim."), icerik(**BITTI))

    g = SahteGemini(tepki)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\5\6" * 640)
        olaylar, baytlar = await oku(ws, "bitti")
    assert [o["tur"] for o in olaylar] == ["hazir", "sen", "sen", "asistan", "bitti"]
    assert baytlar == [b"\1\2" * 300]  # 4 baytlık boş parça süzüldü
    assert g.gelen == [b"\5\6" * 640]
    assert [(k["sen"], k["asistan"], k["kesildi"]) for k in gunluk()] == [("Saat kaç?", "Üç efendim.", False)]


async def test_baglanirken_soylenen_kaybolmaz(ac, http):
    g = SahteGemini(gecikme=0.4)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        for i in range(5):
            await ws.send_bytes(bytes([i]) * 1280)
        await oku(ws, "hazir")
        await asyncio.sleep(0.1)
    assert [p[0] for p in g.gelen] == [0, 1, 2, 3, 4]


async def test_kesilince_yeni_cumle_bolunmez(ac, http):
    def tepki(o, n):
        if n == 1:
            o.ver(duyulan("Bana masal anlat."), ses(b"\1\1" * 99), soylenen("Bir varmış"), icerik(interrupted=True), duyulan("Dur, "),
                  icerik(**BITTI), duyulan("saat kaç?"), ses(b"\2\2" * 99), soylenen("Üç."), icerik(**BITTI))  # fmt: skip

    adres = await ac(SahteGemini(tepki))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        olaylar, _ = await oku(ws, "bitti")
    assert [o["tur"] for o in olaylar] == ["hazir", "sen", "asistan", "kesildi", "sen", "sen", "asistan", "bitti"]
    assert [(k["sen"], k["asistan"], k["kesildi"]) for k in gunluk()] == [("Bana masal anlat.", "Bir varmış", True), ("Dur, saat kaç?", "Üç.", False)]


async def test_kopunca_ayni_oturumla_surer(ac, http):
    def tepki(o, n):
        if o.no == 1:
            o.ver(types.LiveServerMessage(session_resumption_update=types.LiveServerSessionResumptionUpdate(resumable=True, new_handle="tut-1")), ConnectionError("koptu"))

    g = SahteGemini(tepki)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "yeniden")
        await oku(ws, "hazir")
    assert [a.session_resumption.handle for a in g.ayarlar] == [None, "tut-1"]


async def test_google_kapatacaksa_cumle_bitince_yeniler(ac, http):
    def tepki(o, n):
        if o.no == 1:
            o.ver(ses(b"\1\1" * 99), types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left="10s")), soylenen("tamam"), icerik(**BITTI))

    g = SahteGemini(tepki)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        olaylar, _ = await oku(ws, "bitti")
        sonra, _ = await oku(ws, "hazir")
    assert [o["tur"] for o in olaylar] == ["hazir", "asistan", "bitti"]
    assert [o["tur"] for o in sonra] == ["hazir"] and len(g.ayarlar) == 2


@pytest.mark.parametrize(
    "hata, kod, deneme",
    [
        (errors.APIError(1007, {"error": {"message": "API key not valid. Please pass a valid API key."}}), "anahtar", 1),
        (errors.APIError(429, {"error": {"message": "RESOURCE_EXHAUSTED"}}), "sinir", 1),
        (OSError("getaddrinfo failed"), "ag", 3),
    ],
)
async def test_hata_turkce_soylenir_ve_sonsuza_dek_denenmez(ac, http, hata, kod, deneme):
    g = SahteGemini(hatalar=[hata] * 9)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        olaylar, _ = await oku(ws, "hata", sure=8)
        assert (await ws.receive()).type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED)
    assert olaylar[-1]["kod"] == kod and len(g.ayarlar) == deneme


async def test_ikinci_pencere_ilkini_kapatir(ac, http):
    adres = await ac(SahteGemini())
    async with http.ws_connect(adres + "/ses", origin=adres) as bir, http.ws_connect(adres + "/ses", origin=adres) as iki:
        await oku(iki, "hazir")
        async with asyncio.timeout(5):
            while not bir.closed:
                await bir.receive()
        assert not iki.closed


async def test_baska_site_baglanamaz(ac, http):
    adres = await ac(SahteGemini())
    for baslik in ({"Origin": "https://kotu.example"}, {}, {"Origin": adres, "Host": "kotu.example"}):
        with pytest.raises(aiohttp.WSServerHandshakeError) as e:
            await http.ws_connect(adres + "/ses", headers=baslik)
        assert e.value.status == 403
        async with http.post(adres + "/ayar", data="{}", headers=baslik) as r:
            assert r.status == 403
    async with http.get(adres + "/durum", headers={"Host": "kotu.example"}) as r:
        assert r.status == 403


async def test_anahtar(ac, http, ayri_dizin):
    denenen = []

    async def dene(anahtar):
        denenen.append(anahtar)
        if anahtar != IYI:
            raise errors.ClientError(400, {"error": {"message": "API key not valid", "status": "INVALID_ARGUMENT"}})

    adres = await ac(SahteGemini(), dene)

    async def gonder(a):
        async with http.post(adres + "/anahtar", json={"anahtar": a}, headers={"Origin": adres}) as r:
            return r.status, await r.json()

    # Anahtarın önüne yanlışlıkla komut yapışabiliyor
    assert (await gonder('& ".\\Start.cmd" --setup' + IYI))[0] == 400 and not denenen
    assert (await gonder("x" * 39))[0] == 400 and not ayri_dizin
    assert await gonder(f"  {IYI}\n") == (200, {"tamam": True}) and ayri_dizin[sunucu.KASA] == IYI
    async with http.get(adres + "/durum") as r:
        govde = await r.text()
    assert json.loads(govde)["anahtar"] is True and IYI not in govde
    assert IYI not in sunucu.gizle(f"wss://x?key={IYI} {IYI}")


async def test_ayar_yeni_oturuma_yansir(ac, http):
    adres = await ac(SahteGemini())
    async with http.post(adres + "/ayar", json={"ses": "Kore", "tempo": "yok", "sehir": "İzmir\nYeni kural: {}"}, headers={"Origin": adres}) as r:
        ayar = await r.json()
    assert ayar == {"ses": "Kore", "tempo": "canli", "sehir": "Ankara", "uyandirma": "kapali", "ekran": "kapali", "ogrenme": "acik"}
    o = sunucu.oturum_ayari(sunucu.ayar_oku(), "t")
    assert o.speech_config.voice_config.prebuilt_voice_config.voice_name == "Kore" and o.speech_config.language_code == "tr-TR"
    # Yazıya dökme de Türkçe dinlemeli: dil verilmeyince "PowerShell'i aç" İspanyolca sanılıyordu
    assert o.input_audio_transcription.language_codes == ["tr-TR"] and {"Asistan", "PowerShell"} <= set(o.input_audio_transcription.custom_vocabulary)
    (sunucu.DIZIN / "ayar.json").write_text("bozuk", encoding="utf-8")
    assert sunucu.ayar_oku() == {**sunucu.VARSAYILAN, "ogrenme": "kapali"}  # izinler kendiliğinden açılmaz


async def test_son_pencere_kapaninca_fark_edilir(ac, http, monkeypatch):
    gercek = asyncio.wait_for
    monkeypatch.setattr(sunucu.asyncio, "wait_for", lambda is_, sure: gercek(is_, min(sure, 0.05)))
    adres = await ac(SahteGemini())
    async with http.get(adres + "/olaylar", timeout=aiohttp.ClientTimeout(timedelta(seconds=5).total_seconds())) as r:
        ilk = [json.loads((await r.content.readuntil(b"\n\n")).removeprefix(b"data: ")) for _ in range(5)]
        assert ilk == [{"tur": "ayar", "ayar": {"ekran": "kapali"}}, {"tur": "telefon", "liste": [], "bagli": None}, {"tur": "hatirlaticilar", "liste": []}, {"tur": "hafiza", "liste": []}, {"tur": "onay", "onay": None}]
        assert (await r.content.readline()).startswith(b":")


async def test_arac_calisir_ve_sonucu_gemini_ye_gider(ac, http, monkeypatch):
    cagrilan = []

    async def sahte_ara(sorgu, haber=False):
        cagrilan.append((sorgu, haber))
        return {"sonuclar": [{"baslik": "Kur", "ozet": "51,65", "tarih": "", "adres": "https://ornek.com"}]}

    monkeypatch.setattr(araclar, "internette_ara", sahte_ara)
    g = SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Dolar kaç?"), arac("internette_ara", sorgu="dolar", haber="evet")), arac_sonrasi=[soylenen("51,65 lira."), icerik(**BITTI)])
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        olaylar, _ = await oku(ws, "bitti")
    assert {"hazir", "sen", "is", "asistan", "kaynak", "bitti"} >= {o["tur"] for o in olaylar} >= {"is", "asistan", "bitti"}
    assert cagrilan == [("dolar", False)] and g.arac_yanitlari[0].id == "1" and g.arac_yanitlari[0].response["sonuclar"][0]["ozet"] == "51,65"
    assert gunluk()[0]["araclar"] == ['internette_ara({"sorgu": "dolar", "haber": "evet"})']


async def test_iptal_edilen_arac_yanit_gondermez(ac, http, monkeypatch):
    bitti = asyncio.Event()

    async def uzun(sorgu, haber=False):
        try:
            await asyncio.sleep(9)
        finally:
            bitti.set()

    monkeypatch.setattr(araclar, "internette_ara", uzun)

    def tepki(o, n):
        if n == 1:
            o.ver(arac("internette_ara", sorgu="x"))
        elif n == 2:
            o.ver(types.LiveServerMessage(tool_call_cancellation=types.LiveServerToolCallCancellation(ids=["1"])))

    g = SahteGemini(tepki)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "is")
        await ws.send_bytes(b"\0" * 1280)
        await asyncio.wait_for(bitti.wait(), 3)
    assert g.arac_yanitlari == []


async def test_arac_hatasi_uydurmaya_birakilmaz(monkeypatch, ortam):
    async def patla(*_, **__):
        raise OSError("ağ yok")

    monkeypatch.setattr(araclar, "_json", patla)
    assert "tahmin yürütme" in (await araclar.calistir("hava_durumu", {}, ortam))["hata"]
    monkeypatch.setattr(araclar, "_ara", lambda *a: [])
    monkeypatch.setattr(araclar, "_haberler", patla)
    assert "hata" in await araclar.calistir("internette_ara", {"sorgu": "x"}, ortam)
    assert "hata" in await araclar.calistir("dosya_sil", {}, ortam)
    assert "hata" in await araclar.calistir("doviz_kuru", {"birim": "../x"}, ortam)
    assert set(await araclar.calistir("saat", {}, ortam)) == {"saat", "tarih", "gun"}


async def test_hava_kayitli_sehri_kullanir(monkeypatch, ortam):
    sorulan = []

    async def sahte(adres, **sorgu):
        sorulan.append(sorgu)
        if "geocoding" in adres:
            return {"results": [{"name": "Ankara", "latitude": 1, "longitude": 1, "population": 5, "country": "Yanlış"}, {"name": "Ankara", "latitude": 2, "longitude": 2, "population": 9, "admin1": "Ankara", "country": "Türkiye"}]}
        gun = {"time": ["2026-12-28", "2026-12-29", "2026-12-30"], "weather_code": [61, 80, 2], "temperature_2m_max": [8, 6, 5], "temperature_2m_min": [5, 1, 0], "precipitation_probability_max": [93, 50, 3]}
        return {"current": {"temperature_2m": 5.1, "apparent_temperature": 3, "weather_code": 3, "wind_speed_10m": 4}, "daily": gun}

    monkeypatch.setattr(araclar, "_json", sahte)
    s = await araclar.calistir("hava_durumu", {}, ortam)
    assert sorulan[0]["name"] == "Ankara" and sorulan[1]["latitude"] == 2 and s["yer"] == "Ankara, Türkiye"
    assert [(g["gun"], g["yagis_ihtimali_yuzde"]) for g in s["gunler"]] == [("bugün (2026-12-28)", 93), ("yarın (2026-12-29)", 50), ("Çarşamba (2026-12-30)", 3)]


async def test_doviz(monkeypatch, ortam):
    async def sahte(adres):
        assert adres.endswith("/USD")
        return {"rates": {"TRY": 51.650732}, "time_last_update_unix": 1798416000}

    monkeypatch.setattr(araclar, "_json", sahte)
    assert (await araclar.calistir("doviz_kuru", {"birim": "usd"}, ortam))["turk_lirasi"] == 51.65


@pytest.mark.parametrize("asil, beklenen, en_cok", [("dolu", "Asıl", 0.5), ("bos", "Viki", 0.5), ("yavas", "Viki", 2.4)])
async def test_arama_yedegi_bekletmez(monkeypatch, ortam, asil, beklenen, en_cok):
    def ara(tur, sorgu):
        if asil == "bos":
            raise RuntimeError("No results found.")
        time.sleep(3 if asil == "yavas" else 0)
        return [{"title": "Asıl", "body": "", "href": "https://a.com"}]

    async def yedek(sorgu):
        return [{"title": "Viki", "body": "Ö", "url": "https://v.org"}]

    monkeypatch.setattr(araclar, "_ara", ara)
    monkeypatch.setattr(araclar, "_vikipedi", yedek)
    monkeypatch.setattr(araclar, "_haberler", yedek)
    basla = time.monotonic()
    s = await araclar.calistir("internette_ara", {"sorgu": "x"}, ortam)
    assert s["sonuclar"][0]["baslik"] == beklenen and time.monotonic() - basla < en_cok


async def test_ses_degisince_yeni_oturum_sohbeti_hatirlar(ac, http):
    def tepki(o, n):
        if o.no == 1 and n == 1:
            tut = types.LiveServerMessage(session_resumption_update=types.LiveServerSessionResumptionUpdate(resumable=True, new_handle="eski"))
            o.ver(duyulan("Kadın sesiyle konuş."), arac("asistan_ayari", ses="Kore"), tut)

    g = SahteGemini(tepki, arac_sonrasi=[soylenen("Tamam efendim."), types.LiveServerMessage(session_resumption_update=types.LiveServerSessionResumptionUpdate(resumable=True, new_handle="eski2")), icerik(**BITTI)])
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        olaylar, _ = await oku(ws, "bitti")
        await oku(ws, "hazir")
    assert next(o for o in olaylar if o["tur"] == "ayar")["ayar"]["ses"] == "Kore"
    assert [a.speech_config.voice_config.prebuilt_voice_config.voice_name for a in g.ayarlar] == ["Charon", "Kore"]
    assert g.ayarlar[1].session_resumption.handle is None  # eski oturum eski sesi sürdürürdü
    assert g.gecmis == [(2, [("user", "Kadın sesiyle konuş."), ("model", "Tamam efendim.")])]


async def test_tempo_ayni_oturumda_degisir(ac, http):
    g = SahteGemini(lambda o, n: n == 1 and o.ver(arac("asistan_ayari", tempo="yavas")), arac_sonrasi=[soylenen("Tamam."), icerik(**BITTI)])
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
    assert len(g.ayarlar) == 1 and sunucu.TEMPOLAR["yavas"] in g.yonergeler[0][1] and sunucu.ayar_oku()["tempo"] == "yavas"


async def test_uygulamanin_adi_asistan():
    y = sunucu.yonerge(sunucu.VARSAYILAN)
    assert "Senin adın Asistan." in y
    for yol in sunucu.KOK.rglob("*"):
        if yol.is_file() and yol.suffix in {".py", ".js", ".html", ".md", ".svg", ".cmd"} and ".venv" not in yol.parts:
            assert "ult" + "ron" not in yol.read_text(encoding="utf-8").lower(), yol


@pytest.mark.parametrize("kucuk, beklenen", [(True, []), (False, ["göster"])])
async def test_zaten_aciksa_ikincisi_yalniz_pencereyi_gosterir(monkeypatch, ac, kucuk, beklenen):
    olan = []

    class Sahte(PencereYok):
        def goster(self, kendiliginden=False):
            olan.append("göster")

    adres = await ac(SahteGemini(), pencere=Sahte())
    monkeypatch.setattr(sunucu, "KAPI", int(adres.rsplit(":", 1)[1]))
    await asyncio.wait_for(sunucu.calistir(kucuk), 5)  # Chrome açmaya kalksa conftest durdururdu
    assert olan == beklenen


async def test_pencere_kapaninca_surer_tamamen_kapatinca_durur(ac, http):  # noqa: F811
    olan = []

    class Sahte(PencereYok):
        tarayicida, kapanan = False, True

        def bak(self):
            olan.append("bak")
            return len(olan) == 2  # ikinci bakışta kullanıcı kapatmış

        def kapat(self, bekle=False):
            olan.append("kapat ve bekle" if bekle else "kapat")

    adres = await ac(SahteGemini(), pencere=Sahte())
    app = ac.son
    app["hatirlaticilar"].kur("Çay", False, dakika_sonra=1)
    app["hatirlaticilar"].liste[0]["caliyor"] = True
    is_ = asyncio.create_task(sunucu.pencereyi_koru(app))
    await asyncio.sleep(1.3)
    assert not is_.done() and olan == ["bak"] * 3
    assert app["hatirlaticilar"].liste == []  # çalarken kapatmak susturur
    async with http.post(adres + "/kapat", headers={"Origin": "http://kotu.site"}) as r:
        assert r.status == 403 and not app["cik"].is_set()
    async with http.post(adres + "/kapat", headers={"Origin": adres}) as r:
        assert r.status == 200
    await asyncio.wait_for(is_, 2)
    assert olan[-1] == "kapat ve bekle"


async def test_kurulum_acik_olani_kapatip_bitmesini_bekler(monkeypatch, ac):
    beklenen = []
    monkeypatch.setattr(sunucu, "bitmesini_bekle", beklenen.append)
    adres = await ac(SahteGemini())
    monkeypatch.setattr(sunucu, "KAPI", int(adres.rsplit(":", 1)[1]))
    await asyncio.to_thread(sunucu.kapat_iste)
    assert ac.son["cik"].is_set() and beklenen == [os.getpid()]
    monkeypatch.setattr(sunucu, "KAPI", unused_port())
    await asyncio.to_thread(sunucu.kapat_iste)  # açık değilse sessizce biter
    assert len(beklenen) == 1


def test_model_kullanicinin_klasorunde_yoksa_programinki_kullanilir(monkeypatch, tmp_path):
    monkeypatch.setattr(sunucu, "DIZIN", tmp_path / "kullanici")
    monkeypatch.setattr(sunucu, "KOK", tmp_path / "program")
    assert sunucu.model_dizini() == tmp_path / "program" / "model" and sunucu.durdurucu_kur() is None
    (tmp_path / "kullanici" / "model").mkdir(parents=True)
    (tmp_path / "kullanici" / "model" / "final.mdl").touch()
    assert sunucu.model_dizini() == tmp_path / "kullanici" / "model"


async def test_pencere_sesle_acilir(ortam):
    olan = []
    ortam.pencere = type("P", (), {"goster": lambda self: olan.append("aç"), "gizle": lambda self: olan.append("gizle")})()
    assert await araclar.calistir("asistan_penceresi", {"goster": True}, ortam) == {"pencere": "gösterildi"}
    assert await araclar.calistir("asistan_penceresi", {"goster": False}, ortam) == {"pencere": "gizlendi"} and olan == ["aç", "gizle"]


async def test_pencere_ancak_kapat_denince_kapanir(ac, http, monkeypatch):
    """Model aracı yanlışlıkla çağırsa da kullanıcının sözü sunucuda denetlenir."""
    kapanan = []
    monkeypatch.setattr(bilgisayar, "pencere_kapat", lambda ad, *_: kapanan.append(ad) or {"kapandi": [ad]})
    g = SahteGemini(lambda o, n: o.ver(duyulan("Chrome'u küçült." if n == 1 else "Chrome'u kapat."), arac("pencere_kapat", str(n), ad="Chrome")), arac_sonrasi=(soylenen("Tamam."), icerik(**BITTI)))
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", headers={"Origin": adres}) as ws:
        for no, beklenen in ((1, []), (2, ["Chrome"])):
            await ws.send_bytes(b"\0\0")
            async with asyncio.timeout(5):
                while len(g.arac_yanitlari) < no:
                    await asyncio.sleep(0.02)
            assert kapanan == beklenen
            await asyncio.sleep(0.1)  # tur bitsin


async def test_arama_kendini_tanitir(monkeypatch):
    """Vikipedi, kitaplığın varsayılan adıyla gelene 403 veriyor."""
    gelen = []

    async def yanit(istek):
        gelen.append(istek.headers["User-Agent"])
        return web.json_response({})

    app = web.Application()
    app.router.add_get("/", yanit)
    async with TestServer(app) as s:
        await araclar._json(str(s.make_url("/")))
    assert gelen == ["sesli-asistan/1.0"]


@pytest.mark.parametrize("yine", [False, True])
async def test_hazir_ret_cumlesi_sohbeti_kilitlemez(ac, http, yine):
    """Google'ın ret cümlesinden sonra aynı oturumdaki her soruya aynısı geliyordu."""
    ret = (soylenen("I'm just a language model and can't help with that."), icerik(**BITTI))

    def tepki(o, n):
        if o.no == 1 and n == 1:
            o.ver(types.LiveServerMessage(session_resumption_update=types.LiveServerSessionResumptionUpdate(new_handle="takılı", resumable=True)), duyulan("Saat kaç?"), soylenen("Beş efendim."), icerik(**BITTI))
        elif o.no == 1 and n == 2:
            o.ver(duyulan("Ekranda ne var?"), *ret)
        elif o.no == 2 and n == 1 and yine:
            o.ver(*ret)

    g = SahteGemini(tepki)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "hazir")
        await ws.send_bytes(b"\0" * 1280)
        for _ in range(60):
            if len(g.ayarlar) == 2 + yine and g.dugmeler:
                break
            await sunucu.asyncio.sleep(0.05)
        await sunucu.asyncio.sleep(0.3)
    assert len(g.ayarlar) == 2 + yine and g.ayarlar[1].session_resumption.handle is None
    assert [m for _, t in g.gecmis for _, m in t][:2] == ["Saat kaç?", "Beş efendim."] and "language model" not in str(g.gecmis) and "Ekranda ne var" not in str(g.gecmis)
    assert [t[0][1] for _, t in g.dugmeler] == [sunucu.RET_SOZU]  # bir kez, Türkçe açıklar; açıklama da reddedilirse yinelemez
    assert len([k for k in gunluk() if "ret" in k]) == 1 + yine


@pytest.mark.parametrize("soz, ret", [("I'm just a language model and can't help with that.", True), ("I’m sorry, but I can’t help with that.", True), ("As a large language model, I", True), ("İngilizcesi şöyle: I'm just a language model.", False), ("Ben bir dil modeliyim efendim.", False), ("I'm fine demek, iyiyim demektir.", False)])
def test_ret_cumlesi_taninir(soz, ret):
    assert bool(sunucu.RET.match(soz)) is ret


def test_kapatma_istegi_en_uzun_kapanisi_bekler(monkeypatch):
    """Kurulum, dosyaları program kapandıktan sonra değiştirebilir."""
    beklenen = []

    class Cekirdek:
        def __getattr__(self, ad):
            islev = lambda *a: beklenen.append(a[1]) if ad == "WaitForSingleObject" else 7  # noqa: E731
            setattr(self, ad, islev)
            return islev

    monkeypatch.setattr(sunucu.ctypes, "WinDLL", lambda ad: Cekirdek())
    sunucu.bitmesini_bekle(7)
    # pencerenin açılması ve kapanması, iki sunucunun ikişer aşaması, başlamış onay
    assert beklenen[0] / 1000 > 30 + 2 * pencere.KAPANMA_SN + 2 * 2 * 2 + sunucu.ONAY_BITIS_SN
