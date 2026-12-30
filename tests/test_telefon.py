"""Telefondaki uygulama: eşleşme, tek mikrofon, yazı, canlı ekran, basmadan önce gösterme."""

import asyncio
import json
import re
import time

import aiohttp
import pytest
import sunucu
import telefon
from aiohttp import WSMsgType
from conftest import BITTI, SahteGemini, arac, duyulan, icerik, ses, soylenen
from ekran import Ekran, Nesne
from google.genai import types
from playwright.async_api import expect
from test_ekran import SahteAygit
from test_pencere import IYI, sayfa  # noqa: F401
from test_sunucu import gunluk, http, oku  # noqa: F401


class SahteTailscale:
    def __init__(self, hata=""):
        self.hata, self.acik = hata, False

    def ac(self, kapi):
        if self.hata:
            raise OSError(self.hata)
        self.acik = True
        return "100.64.0.7"

    def kapat(self, kapi):
        self.acik = False


@pytest.fixture
def hizli(monkeypatch):
    monkeypatch.setattr(sunucu, "ONIZLEME_SN", 0.15)
    monkeypatch.setattr(sunucu, "YAYIN_ARA_SN", 0.02)


async def bekle_ki(kosul, sure=4.0):
    son = time.monotonic() + sure
    while not kosul():
        assert time.monotonic() < son, "beklenen olmadı"
        await asyncio.sleep(0.01)


async def esles(ac, http, adres, ad="Galaxy"):  # noqa: F811
    s = await (await http.post(adres + "/telefon", json={"islem": "kod"}, headers={"Origin": adres})).json()
    tel = f"http://127.0.0.1:{ac.son['telefon_kapisi']}"
    r = await (await http.post(tel + "/esle", json={"kod": s["kod"], "ad": ad})).json()
    return tel, {"Authorization": f"Bearer {r['anahtar']}"}


class Telefon:
    """Uygulamanın yaptığını yapar: olayları toplar, gelen görüntüyü aldığını bildirir."""

    def __init__(self, ws, alindi=True):
        self.ws, self.olaylar, self.kareler, self.sesler, self.alindi = ws, [], [], [], alindi
        self.is_ = asyncio.create_task(self._dinle())

    async def _dinle(self):
        async for m in self.ws:
            if m.type is WSMsgType.TEXT:
                self.olaylar.append(json.loads(m.data))
            elif m.data[0] == 1:
                self.sesler.append(m.data[1:])
            else:
                assert m.data[0] == 2
                self.kareler.append(m.data[1:])
                if self.alindi:
                    await self.ws.send_json({"tur": "kare"})

    def turler(self):
        return [o["tur"] for o in self.olaylar]

    def son(self, tur):
        return next((o for o in reversed(self.olaylar) if o["tur"] == tur), None)

    async def bekle(self, tur, adet=1):
        await bekle_ki(lambda: self.turler().count(tur) >= adet)
        return self.son(tur)

    async def de(self, **k):
        await self.ws.send_json(k)


# -- eşleşme ------------------------------------------------------------------------------


def test_kod_tek_kullanimlik_ve_anahtar_dosyada_acik_durmaz(tmp_path):
    t = telefon.Telefonlar(tmp_path / "t.json")
    assert "hata" in t.esle("000000", "x")  # kod istenmeden
    kod = t.kod_uret()["kod"]
    assert len(kod) == 6 and kod.isdigit()
    anahtar = t.esle(kod, "Galaxy S24\n<b>")["anahtar"]
    assert "hata" in t.esle(kod, "x")
    assert anahtar not in (tmp_path / "t.json").read_text(encoding="utf-8") and t.goster()[0]["ad"] == "Galaxy S24b"
    yeni = telefon.Telefonlar(tmp_path / "t.json")  # program yeniden açıldı
    assert yeni.tani(f"Bearer {anahtar}")["no"] == 1
    assert not any(yeni.tani(b) for b in (None, "", anahtar, "Bearer ", "Bearer yanlis", f"Basic {anahtar}"))
    assert yeni.sil(1) and not yeni.sil(1) and yeni.tani(f"Bearer {anahtar}") is None


def test_kod_denenerek_bulunamaz_ve_suresi_dolar(tmp_path, monkeypatch):
    t = telefon.Telefonlar(tmp_path / "t.json")
    kod = t.kod_uret()["kod"]
    yanlis = f"{(int(kod) + 1) % 10**6:06d}"
    assert all("hata" in t.esle(yanlis, "x") for _ in range(telefon.EN_COK_DENEME))
    assert "yeni kod" in t.esle(kod, "x")["hata"]
    kod = t.kod_uret()["kod"]
    simdi = time.monotonic()
    monkeypatch.setattr(telefon.time, "monotonic", lambda: simdi + telefon.KOD_SN + 1)
    assert "süresi" in t.esle(kod, "x")["hata"]


@pytest.mark.parametrize("icerik_", ["", "{", '{"a": 1}', '[1, {"no": 1}]'])
def test_bozuk_dosya_programi_durdurmaz(tmp_path, icerik_):
    (tmp_path / "t.json").write_text(icerik_, encoding="utf-8")
    assert telefon.Telefonlar(tmp_path / "t.json").liste == []


async def test_eslesmeyen_telefon_ve_web_sayfasi_baglanamaz(ac, http):  # noqa: F811
    ts = SahteTailscale()
    adres = await ac(SahteGemini(), tailscale=ts)
    tel = f"http://127.0.0.1:{ac.son['telefon_kapisi']}"
    with pytest.raises(aiohttp.ClientConnectionError):  # istenmeden hiçbir şey açılmaz
        await http.post(tel + "/esle", json={"kod": "1"})
    assert not ts.acik
    tel, basliklar = await esles(ac, http, adres)
    assert ts.acik
    assert (await http.get(tel + "/ses")).status == 401
    assert (await http.get(tel + "/ses", headers={"Authorization": "Bearer yanlis"})).status == 401
    assert (await http.get(tel + "/durum", headers=basliklar)).status == 404  # pencerenin uçları burada yok
    assert (await http.post(tel + "/esle", json={"kod": "1"}, headers={"Origin": "http://kotu.example"})).status == 403
    assert (await http.post(tel + "/esle", data=b"bozuk")).status == 400
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        m = await t.bekle("merhaba")
        assert m["surum"] == 1 and m["ayar"] == {"ekran": "kapali"} and m["kilitli"] is False
        await http.post(adres + "/telefon", json={"islem": "sil", "no": 1}, headers={"Origin": adres})
        await bekle_ki(lambda: ws.closed)
        assert ws.close_code == sunucu.TELEFON_SILINDI
    assert not ts.acik and ac.son["telefonlar"].liste == []
    with pytest.raises(aiohttp.ClientConnectionError):
        await http.get(tel + "/ses", headers=basliklar)


async def test_tailscale_yoksa_nedeni_soylenir(ac, http):  # noqa: F811
    adres = await ac(SahteGemini(), tailscale=SahteTailscale("Tailscale bağlı değil."))
    r = await http.post(adres + "/telefon", json={"islem": "kod"}, headers={"Origin": adres})
    assert r.status == 400 and (await r.json())["hata"] == "Tailscale bağlı değil."


# -- konuşma ------------------------------------------------------------------------------


async def test_yazi_ve_ses(ac, http):  # noqa: F811
    g = SahteGemini(lambda o, n: n == 3 and o.ver(duyulan("Merhaba."), soylenen("Buyurun."), ses(b"\x01\x02" * 50), icerik(**BITTI)))
    g.yazinca = lambda o, m: o.ver(soylenen(f"Yazdınız: {m}"), icerik(**BITTI))
    adres = await ac(g, tailscale=SahteTailscale())
    tel, basliklar = await esles(ac, http, adres)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        await asyncio.sleep(0.15)
        assert g.ayarlar == []  # konuşulmadan Google'a bağlanılmaz
        await t.de(tur="yazi", metin="Saat kaç?")
        await t.bekle("bitti")
        assert t.son("asistan")["metin"] == "Yazdınız: Saat kaç?" and "telefonundan bağlı" in g.ayarlar[0].system_instruction
        await t.de(tur="uyan")
        for _ in range(3):
            await ws.send_bytes(b"\x03" * 1280)
        await t.de(tur="sustu")
        await t.bekle("bitti", 2)
        await bekle_ki(lambda: g.sustu == 1 and t.sesler)
        assert g.gelen == [b"\x03" * 1280] * 3 and t.sesler == [b"\x01\x02" * 50] and t.son("sen")["metin"] == "Merhaba."
        await t.de(tur="uyu")
        await t.bekle("bekliyor", 2)
    kayit = [json.loads(s) for s in (sunucu.DIZIN / "konusma.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(k["sen"], k["asistan"]) for k in kayit if "sen" in k] == [("Saat kaç?", "Yazdınız: Saat kaç?"), ("Merhaba.", "Buyurun.")]


async def test_model_konusurken_yazilan_onay_gecerli(ac, http):  # noqa: F811
    """Soru daha okunurken "evet" yazmak: kesilen turun bitişi sözü silmemeli."""
    yapildi = []

    def yazinca(o, m):
        if m == "Sil":
            ac.son["onay"].iste("Silinecek", "Evet", lambda: yapildi.append(1) or {"silindi": "x"}, ac.son["durum"]["kopru"].tur_no)
            o.ver(soylenen("Silinsin mi"), ses(b"\x01\x02" * 50))
        else:
            o.ver(icerik(interrupted=True), icerik(**BITTI), arac("onay_ver", "7"))

    g = SahteGemini()
    g.yazinca = yazinca
    adres = await ac(g, tailscale=SahteTailscale())
    tel, basliklar = await esles(ac, http, adres)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Sil")
        await bekle_ki(lambda: t.sesler)
        assert (await t.bekle("onay"))["onay"]["dugme"] == "Evet"
        await t.de(tur="yazi", metin="Evet")
        await bekle_ki(lambda: yapildi)
        await bekle_ki(lambda: t.son("onay")["onay"] is None)


async def test_gemini_koparsa_yazi_kaybolmaz(ac, http):  # noqa: F811
    g = SahteGemini(hatalar=[Exception("koptu"), Exception("koptu")])
    g.yazinca = lambda o, m: o.ver(soylenen(m), icerik(**BITTI))
    adres = await ac(g, tailscale=SahteTailscale())
    tel, basliklar = await esles(ac, http, adres)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Orada mısın?")
        assert (await t.bekle("asistan"))["metin"] == "Orada mısın?" and len(g.ayarlar) == 3


# -- tek mikrofon -------------------------------------------------------------------------


async def test_telefon_bagliyken_pencere_dinlemez_ayrilinca_haber_alir(ac, http):  # noqa: F811
    adres = await ac(SahteGemini(), uyandirici=lambda: type("K", (), {"dinle": lambda s, p: None})(), tailscale=SahteTailscale())
    tel, basliklar = await esles(ac, http, adres)
    kuyruk = asyncio.Queue()
    ac.son["durum"]["pencereler"].add(kuyruk)

    def bagli():
        son = "yok"
        while not kuyruk.empty():
            if (o := json.loads(kuyruk.get_nowait()))["tur"] == "telefon":
                son = o["bagli"]
        return son

    async with http.ws_connect(adres + "/ses?bekle=1", origin=adres, autoclose=False) as pencere:
        await oku(pencere, "bekliyor")
        async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
            t = Telefon(ws)
            await t.bekle("bekliyor")
            while (m := await pencere.receive()).type is WSMsgType.TEXT:
                pass
            assert (m.type, m.data) == (WSMsgType.CLOSE, sunucu.BASKA_PENCERE) and bagli() == "Galaxy"
            async with http.ws_connect(adres + "/ses?bekle=1", origin=adres, autoclose=False) as yine:  # kendiliğinden geri alamaz
                assert (await yine.receive()).data == sunucu.BASKA_PENCERE
            assert not ws.closed
            async with http.ws_connect(adres + "/ses", origin=adres) as dugme:  # düğmeye basılırsa alır
                await oku(dugme, "hazir")
                await bekle_ki(lambda: ws.closed)
                assert ws.close_code == sunucu.BASKA_PENCERE
                await bekle_ki(lambda: ac.son["telefonlar"].bagli is None)
        assert bagli() is None


async def test_telefon_yeniden_baglaninca_pencere_araya_giremez(ac, http):  # noqa: F811
    adres = await ac(SahteGemini(), tailscale=SahteTailscale())
    tel, basliklar = await esles(ac, http, adres)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as eski:
        await Telefon(eski).bekle("bekliyor")
        kuyruk = asyncio.Queue()
        ac.son["durum"]["pencereler"].add(kuyruk)
        async with http.ws_connect(tel + "/ses", headers=basliklar) as yeni:
            await Telefon(yeni).bekle("bekliyor")
            await bekle_ki(lambda: eski.closed)
            await asyncio.sleep(0.1)
            assert ac.son["telefonlar"].bagli == "Galaxy"
            assert all(o["bagli"] for o in (json.loads(kuyruk.get_nowait()) for _ in range(kuyruk.qsize())) if o["tur"] == "telefon")
        await bekle_ki(lambda: ac.son["telefonlar"].bagli is None)


# -- ekran --------------------------------------------------------------------------------


async def ekranla(ac, http, g, aygit=None, izin=True):  # noqa: F811
    if izin:
        sunucu.ayar_yaz({"ekran": "acik"})
    e = Ekran(aygit or SahteAygit())
    adres = await ac(g, ekran=e, tailscale=SahteTailscale())
    return e, *(await esles(ac, http, adres))


async def test_basmadan_once_yeri_gosterilir(ac, http, hizli):  # noqa: F811
    a, g = SahteAygit(), SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    g.kare_sonrasi = lambda o, n: o.ver(*{1: (arac("tikla", "2", x=250, y=1500, hedef="Kahve"),), 2: (arac("yaz", "3", metin="süt"),), 3: (arac("ekran_kapat", "4"), soylenen("Bitti."), icerik(**BITTI))}.get(n, ()))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Kahveyi seç")
        h = await t.bekle("hedef")
        assert {k: h[k] for k in ("no", "islem", "x", "y", "metin")} == {"no": 1, "islem": "tikla", "x": 250, "y": 1000, "metin": "“Kahve” öğesine tıklıyorum"}
        assert not any(o[0] == "sol" for o in a.olan) and t.kareler  # henüz basılmadı, görüntü telefonda
        await bekle_ki(lambda: t.turler().count("hedef_bitti") == 2)
        y = [o for o in t.olaylar if o["tur"] in ("hedef", "hedef_bitti")]
        assert [(o["no"], o.get("sonuc")) for o in y] == [(1, None), (1, "oldu"), (2, None), (2, "oldu")] and y[2]["metin"] == "“süt” yazıyorum" and "x" not in y[2]
        await bekle_ki(lambda: t.son("ekran")["acik"] is False)
    assert [o for o in t.olaylar if o["tur"] == "ekran"][0]["acik"] is True and not e.acik


@pytest.mark.parametrize("nasil", [{"tur": "dur"}, {"tur": "yazi", "metin": "Dur!"}])
async def test_gosterilirken_durdurulursa_basilmaz(ac, http, monkeypatch, hizli, nasil):  # noqa: F811
    monkeypatch.setattr(sunucu, "ONIZLEME_SN", 2.0)
    a, g = SahteAygit(), SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=10, y=10, hedef="Sil"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Bas")
        await t.bekle("hedef")
        an = time.monotonic()
        await t.de(**nasil)
        assert "durdurdu" in (await t.bekle("hedef_bitti"))["neden"] and time.monotonic() - an < 1
        await bekle_ki(lambda: g.dugmeler)
        await bekle_ki(lambda: t.son("ekran")["acik"] is False)
        assert "telefondan durdurdu" in g.dugmeler[0][1][0][1] and t.son("ekran") == {"tur": "ekran", "acik": False, "neden": "Kullanıcı telefondan durdurdu."}
    assert not e.acik and not any(o[0] == "sol" for o in a.olan)


async def test_durdurunca_bir_kez_soylenir_sonraki_istek_yapilir(ac, http, monkeypatch, hizli):  # noqa: F811
    monkeypatch.setattr(sunucu, "ONIZLEME_SN", 1.0)
    a, g, istek = SahteAygit(), SahteGemini(), []

    def yazinca(o, m):
        istek.append(m)
        o.ver(arac("ekran_ac", "1") if len(istek) == 1 else arac("tikla", "9", x=20, y=20, hedef="Süt"))  # ikincide ekranı açmayı unutuyor

    g.yazinca = yazinca
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=10, y=10, hedef="Süt"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Hepsini işaretle")
        await t.bekle("hedef")
        await t.de(tur="dur")
        await bekle_ki(lambda: any(y.id == "2" for y in g.arac_yanitlari))
        y = next(y for y in g.arac_yanitlari if y.id == "2")
        assert "durdurdu" in y.response["hata"] and y.scheduling == types.FunctionResponseScheduling.SILENT  # "Durdum"u yalnızca aşağıdaki söyletir
        assert len(g.dugmeler) == 1
        await t.de(tur="yazi", metin="Şimdi işaretle")
        await bekle_ki(lambda: any(y.id == "9" for y in g.arac_yanitlari))
        y = next(y for y in g.arac_yanitlari if y.id == "9")
        assert "ekran_ac" in y.response["hata"] and "durdurdu" not in y.response["hata"] and y.scheduling is None


async def test_kaydirmanin_yonu_ve_kilit_telefona_gider(ac, http, monkeypatch, hizli):  # noqa: F811
    monkeypatch.setattr(sunucu, "KILIT_ARA_SN", 0.05)
    a, g = SahteAygit(), SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("kaydir", "2", x=10, y=10, yon="asagi"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Kaydır")
        assert (await t.bekle("hedef"))["yon"] == "asagi"
        a.kilit = True
        await bekle_ki(lambda: t.son("kilit") == {"tur": "kilit", "kilitli": True})
        a.kilit = False
        await bekle_ki(lambda: t.son("kilit") == {"tur": "kilit", "kilitli": False})
        assert a.uyanik_mi  # telefon bağlı ve ekran izni açık: bilgisayar uyumaz, kendiliğinden kilitlenmez
    await bekle_ki(lambda: not a.uyanik_mi and a.birakilan)


@pytest.mark.parametrize("kabul", [True, False])
async def test_kritik_dugme_telefondan_onaylanir(ac, http, hizli, kabul):  # noqa: F811
    a, g = SahteAygit({(7, 7): Nesne("Gönder", 50000, pencere=5, baslik="Posta")}), SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=7, y=7, hedef="Gönder"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Gönder")
        await bekle_ki(lambda: (o := t.son("onay")) and o["onay"])
        o = t.son("onay")["onay"]
        await bekle_ki(lambda: t.son("hedef_bitti") and t.son("hedef_bitti")["sonuc"] == "onay")
        assert "Gönder" in o["ozet"] and not any(x[0] == "sol" for x in a.olan)
        await t.de(tur="onay", no=o["no"], kabul=kabul)
        await bekle_ki(lambda: t.son("hedef_bitti")["sonuc"] == ("oldu" if kabul else "olmadi"))
        assert any(x[0] == "sol" for x in a.olan) is kabul and t.son("onay")["onay"] is None


async def test_telefon_goruntu_alamiyorsa_is_durur(ac, http, monkeypatch, hizli):  # noqa: F811
    monkeypatch.setattr(sunucu, "YAYIN_KOPUK_SN", 0.3)
    g = SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    e, tel, basliklar = await ekranla(ac, http, g)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws, alindi=False)
        await t.de(tur="yazi", metin="Bak")
        await bekle_ki(lambda: t.kareler)
        await bekle_ki(lambda: (t.son("ekran") or {}).get("acik") is False)
        assert len(t.kareler) == 1 and "ulaşmadığı" in e.durdu


async def test_yayin_hatasi_ekrani_kapatir(ac, http, hizli):  # noqa: F811
    class Bozuk(SahteAygit):
        def goruntu(self, kalite=80):
            if kalite != 80:
                raise OSError("alınamadı")
            return super().goruntu()

    g = SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    e, tel, basliklar = await ekranla(ac, http, g, Bozuk())
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Bak")
        await bekle_ki(lambda: "gönderilemediği" in e.durdu)
        assert not e.acik


async def test_baglanti_kopunca_ekran_kapanir(ac, http, hizli):  # noqa: F811
    g = SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    e, tel, basliklar = await ekranla(ac, http, g)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Bak")
        await bekle_ki(lambda: t.kareler)
        assert e.acik
    await bekle_ki(lambda: not e.acik and ac.son["telefonlar"].bagli is None)


async def test_ekran_izni_telefondan_verilir_baska_ayar_degismez(ac, http):  # noqa: F811
    e, tel, basliklar = await ekranla(ac, http, SahteGemini(), izin=False)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        await t.de(tur="ayar", ekran="acik", ses="Kore")
        await bekle_ki(lambda: (t.son("ayar") or {}).get("ayar") == {"ekran": "acik"})
        assert sunucu.ayar_oku()["ekran"] == "acik" and sunucu.ayar_oku()["ses"] == "Charon"
        await t.de(tur="ayar", ekran="kapali")
        await bekle_ki(lambda: t.son("ayar")["ayar"] == {"ekran": "kapali"})


async def test_bozuk_ileti_baskasini_etkilemez(ac, http):  # noqa: F811
    e, tel, basliklar = await ekranla(ac, http, SahteGemini())
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        for k in ({}, {"tur": "yok"}, {"tur": "yazi", "metin": "  "}, {"tur": "onay", "no": 99, "kabul": True}, {"tur": "ayar", "ekran": "belki"}, {"tur": "sustu"}, {"tur": "dur"}, {"tur": "kare"}):
            await t.de(**k)
        await asyncio.sleep(0.2)
        assert not ws.closed and sunucu.ayar_oku()["ekran"] == "acik"


# -- bilgisayardaki pencere ----------------------------------------------------------------


async def test_telefon_penceresi(ac, sayfa, ayri_dizin):  # noqa: F811
    ayri_dizin[sunucu.KASA], ts = IYI, SahteTailscale()
    adres = await ac(SahteGemini(), tailscale=ts)
    await sayfa.goto(adres)
    await expect(sayfa.locator("#telefonac")).to_have_text("Telefon bağla")
    await sayfa.click("#telefonac")
    await expect(sayfa.locator("#telefonbos")).to_be_visible()
    await expect(sayfa.locator("#telefonkod")).to_be_hidden()
    assert not ts.acik  # pencereyi açmak kapıyı açmaz, "Kod al" açar
    await sayfa.click("#kodal")
    await expect(sayfa.locator("#telefonadres")).to_contain_text("100.64.0.7")
    await expect(sayfa.locator("#kod")).to_have_text(re.compile(r"^\d{3} ?\d{3}$"))
    await expect(sayfa.locator("#telefonbilgi")).to_contain_text("daha geçerli")
    assert ts.acik
    kod = (await sayfa.locator("#kod").inner_text()).replace(" ", "")
    async with aiohttp.ClientSession() as http:
        y = await http.post(f"http://127.0.0.1:{ac.son['telefon_kapisi']}/esle", json={"kod": kod, "ad": "Galaxy <b>S24</b>"})
        assert y.status == 200
    await expect(sayfa.locator("#telefonbilgi")).to_have_text("Telefon eşleşti.")
    await expect(sayfa.locator("#telefonkod")).to_be_hidden()
    await expect(sayfa.locator("#telefonac")).to_have_text("Telefon (1)")
    await expect(sayfa.locator("#telefonlar li")).to_contain_text("Galaxy")
    await expect(sayfa.locator("#telefonlar li b")).to_have_count(0)  # telefonun verdiği ad sayfaya biçim sokamaz
    await sayfa.click("#telefonlar button")
    await expect(sayfa.locator("#telefonlar li")).to_have_count(0)
    await expect(sayfa.locator("#telefonac")).to_have_text("Telefon bağla")


async def test_telefon_penceresi_tailscale_yoksa_soyler(ac, sayfa, ayri_dizin):  # noqa: F811
    ayri_dizin[sunucu.KASA] = IYI
    await sayfa.goto(await ac(SahteGemini(), tailscale=SahteTailscale("Tailscale açık değil.")))
    await sayfa.click("#telefonac")
    await sayfa.click("#kodal")
    await expect(sayfa.locator("#telefonbilgi")).to_contain_text("Tailscale")
    await expect(sayfa.locator("#telefonkod")).to_be_hidden()


async def test_telefonda_gercekten_basilacak_yer_gosterilir(ac, http, hizli):  # noqa: F811
    """Model yanındaki düğmeyi gösterirse, adı tutan düğmeye basılır: işaret de orada olmalı."""
    a, g = SahteAygit({(100, 50): Nesne("Taslak", 50000, pencere=1), (130, 50): Nesne("Kaydet", 50000, pencere=1)}), SahteGemini()
    a.dugmeler = [("Kaydet", 130, 50)]
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=100, y=50, hedef="Kaydet"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Kaydet")
        h = await t.bekle("hedef")
        assert (h["x"], h["y"]) == (130, 50) and not any(o[0] == "sol" for o in a.olan)
        assert (await t.bekle("hedef_bitti"))["sonuc"] == "oldu" and a.olan == [("sol", 130, 50)]


@pytest.mark.parametrize("sonraki, basilir", [("Hesabı kapat", False), ("Beğen (13)", True)])
async def test_gosterilen_degisirse_yeniden_gosterilmeden_basilmaz(ac, http, monkeypatch, hizli, sonraki, basilir):  # noqa: F811
    monkeypatch.setattr(sunucu, "ONIZLEME_SN", 0.4)
    a, g = SahteAygit({(100, 50): Nesne("Beğen (12)", 50000, pencere=1)}), SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    g.kare_sonrasi = lambda o, n: n < 3 and o.ver(arac("tikla", str(n + 1), x=100, y=50, hedef="Düğme"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Beğen")
        await t.bekle("hedef")
        a.yerler[100, 50] = Nesne(sonraki, 50000, pencere=1)
        b = await t.bekle("hedef_bitti")
        assert (b["sonuc"], a.olan) == (("oldu", [("sol", 100, 50)]) if basilir else ("olmadi", []))
        if not basilir:
            assert "değişti" in b["neden"]
            await t.bekle("hedef_bitti", 2)  # yeni görüntüye bakıp yeniden istedi: bu kez gösterilen basılan
            assert t.turler().count("hedef") == 2 and a.olan == [("sol", 100, 50)]


async def test_basilacak_yer_ogrenilemezse_basilmaz(ac, http, monkeypatch, hizli):  # noqa: F811
    monkeypatch.setattr(sunucu, "HEDEF_SN", 0.1, raising=False)
    a, g, sure = SahteAygit(), SahteGemini(), [0.5]
    a.nesne = lambda x, y: (sure and sunucu.time.sleep(sure.pop())) or Nesne("Kaydet", 50000, pencere=1)  # pencere ilk soruda donmuş
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=100, y=50, hedef="Kaydet"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Kaydet")
        assert (await t.bekle("hedef_bitti"))["sonuc"] == "olmadi" and a.olan == []


async def test_onay_beklerken_telefonda_yeni_yer_gosterilmez(ac, http, hizli):  # noqa: F811
    a, g = SahteAygit({(7, 7): Nesne("Gönder", 50000, pencere=5, baslik="Posta")}), SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1") if m == "Gönder" else arac("tikla", "3", x=50, y=50, hedef="Alıcı"))
    g.kare_sonrasi = lambda o, n: n == 1 and o.ver(arac("tikla", "2", x=7, y=7, hedef="Gönder"))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Gönder")
        await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
        await t.de(tur="yazi", metin="Alıcıyı seç")
        await bekle_ki(lambda: len(g.arac_yanitlari) == 3)
        assert "Onay bekliyor" in g.arac_yanitlari[2].response["hata"] and t.turler().count("hedef") == 1 and a.olan == []
        await t.de(tur="yazi", metin="Dur")
        await bekle_ki(lambda: ac.son["onay"].goster() is None and not e.acik)


async def test_gecici_goruntu_hatasindan_sonra_yayin_surer(ac, http, hizli):  # noqa: F811
    class Bozulan(SahteAygit):
        bozuk = True

        def goruntu(self, kalite=80):
            if kalite != 80 and self.bozuk:
                raise OSError("alınamadı")
            return super().goruntu()

    a, g = Bozulan(), SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", m))
    e, tel, basliklar = await ekranla(ac, http, g, a)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="1")
        await bekle_ki(lambda: "gönderilemediği" in e.durdu)
        await bekle_ki(lambda: (t.son("ekran") or {}).get("acik") is False)
        a.bozuk = False
        await t.de(tur="yazi", metin="2")
        await bekle_ki(lambda: t.kareler)
        assert e.acik


async def test_yayin_yoksa_ekran_acilmaz(ac, http, hizli, monkeypatch):  # noqa: F811
    async def biten(self):
        return None

    monkeypatch.setattr(sunucu.TelefonKoprusu, "yayinla", biten)
    g = SahteGemini()
    g.yazinca = lambda o, m: o.ver(arac("ekran_ac", "1"))
    e, tel, basliklar = await ekranla(ac, http, g)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Bak")
        await bekle_ki(lambda: g.arac_yanitlari)
        assert "görüntü gönderilemiyor" in g.arac_yanitlari[0].response["hata"] and not e.acik


async def test_ekran_kapaliyken_yazilan_dur_onayi_dusurur(ac, http):  # noqa: F811
    e, tel, basliklar = await ekranla(ac, http, SahteGemini())
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", dict, 0)
        await bekle_ki(lambda: (t.son("onay") or {}).get("onay"))
        await t.de(tur="yazi", metin="Dur")
        await bekle_ki(lambda: ac.son["onay"].goster() is None)


def surende(yapilan, sure):
    return lambda: asyncio.to_thread(lambda: time.sleep(sure) or yapilan.append(1) or {"silindi": "eski.pdf"})


@pytest.mark.parametrize("sure", [0.15, 0.8])  # yeni oturumdan önce ve sonra biter
async def test_telefondan_verilen_onay_oturum_kopsa_da_biter(ac, http, sure):  # noqa: F811
    g, oturum, yapilan = SahteGemini(), [], []
    g.yazinca = lambda o, m: oturum.append(o)
    e, tel, basliklar = await ekranla(ac, http, g)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.de(tur="yazi", metin="Eski dosyayı sil")
        await bekle_ki(lambda: oturum)
        ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", surende(yapilan, sure), 0)
        await t.de(tur="onay", no=1, kabul=True)
        await bekle_ki(lambda: ac.son["onay"].goster() is None)
        oturum[0].ver(RuntimeError("koptu"))
        await bekle_ki(lambda: g.dugmeler)
        assert yapilan == [1] and g.dugmeler[0][0] == 2 and "silindi" in g.dugmeler[0][1][0][1]
    assert [k["sonuc"] for k in gunluk() if "dugme" in k] == [{"silindi": "eski.pdf"}]


async def test_telefon_uyurken_verilen_karar_uyaninca_soylenir(ac, http):  # noqa: F811
    g = SahteGemini()
    e, tel, basliklar = await ekranla(ac, http, g)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", surende([], 0.05), 0)
        await t.de(tur="onay", no=1, kabul=True)
        await bekle_ki(lambda: any("dugme" in k for k in gunluk()))
        await t.de(tur="uyan")
        await bekle_ki(lambda: g.dugmeler)
        assert "silindi" in g.dugmeler[0][1][0][1]


@pytest.mark.parametrize("sonuc, yazi", [({"hata": "Dosya açık."}, "Dosya açık."), ({"silindi": "eski.pdf", "not": "Geri alınabilir."}, "Silindi: eski.pdf. Geri alınabilir."), ({"tiklandi": "Gönder"}, "Yapıldı.")])
async def test_uyuyan_telefona_sonuc_yaziyla_gider(ac, http, sonuc, yazi):  # noqa: F811
    e, tel, basliklar = await ekranla(ac, http, SahteGemini())
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        ac.son["onay"].iste("Yapılacak", "Evet", lambda: sonuc, 0)
        await t.de(tur="onay", no=1, kabul=True)
        assert (await t.bekle("ekran")) == {"tur": "ekran", "acik": False, "neden": yazi}
        await asyncio.sleep(0.2)
        assert t.turler().count("ekran") == 1


@pytest.mark.parametrize("pencere", [False, True])  # araya bilgisayardaki pencere girse de
async def test_is_biterken_bagli_olmayan_telefon_sonucu_baglaninca_ogrenir(ac, http, pencere):  # noqa: F811
    g, yapilan = SahteGemini(), []
    e, tel, basliklar = await ekranla(ac, http, g)
    ac.son["uyandirici"] = lambda: type("K", (), {"dinle": lambda s, p: None})()
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", surende(yapilan, 0.6), 0)
        await t.de(tur="onay", no=1, kabul=True)
        await bekle_ki(lambda: ac.son["onay"].goster() is None)
    if pencere:
        adres = f"http://127.0.0.1:{ac.son['kapi']}"
        async with http.ws_connect(adres + "/ses?bekle=1", origin=adres) as p:
            await oku(p, "bekliyor")
            await bekle_ki(lambda: yapilan)
    await bekle_ki(lambda: any("dugme" in k for k in gunluk()))
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        assert "eski.pdf" in (await t.bekle("ekran"))["neden"]
        await t.de(tur="uyan")
        await bekle_ki(lambda: g.dugmeler)
        await asyncio.sleep(0.2)
        assert len(g.dugmeler) == 1 and "silindi" in g.dugmeler[0][1][0][1]


async def test_sesle_onaylanan_is_telefon_ayrilinca_da_ogrenilir(ac, http):  # noqa: F811
    g, yapilan = SahteGemini(), []
    g.yazinca = lambda o, m: o.ver(arac("onay_ver", "1"))
    e, tel, basliklar = await ekranla(ac, http, g)
    ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", surende(yapilan, 0.8), -1)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        await Telefon(ws).de(tur="yazi", metin="evet")
        await bekle_ki(lambda: ac.son["onay"].suruyor)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:  # iş bitmeden geri geldi
        t = Telefon(ws)
        await t.bekle("bekliyor")
        assert not yapilan and "eski.pdf" in (await t.bekle("ekran"))["neden"]


async def test_eski_karar_soylenmez(ac, http, monkeypatch):  # noqa: F811
    monkeypatch.setattr(sunucu, "KARAR_SN", 0.1)
    g = SahteGemini()
    e, tel, basliklar = await ekranla(ac, http, g)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", surende([], 0.3), 0)
        await t.de(tur="onay", no=1, kabul=True)
        await bekle_ki(lambda: ac.son["onay"].goster() is None)
    await bekle_ki(lambda: any("dugme" in k for k in gunluk()))
    await asyncio.sleep(0.2)
    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        await t.de(tur="uyan")
        await t.bekle("hazir")
        await asyncio.sleep(0.2)
        assert t.son("ekran") is None and not g.dugmeler


async def test_telefon_yeniden_baglaninca_yazilan_evet_gecerli(ac, http):  # noqa: F811
    """Uyuma, uyanma ve kopma tur sayılırsa onay, kullanıcı hiç konuşmadan eskir."""
    g, yapilan = SahteGemini(), []
    g.yazinca = lambda o, m: o.ver(*((arac("onay_ver", "1"),) if m == "evet" else (duyulan(""), soylenen("Silinsin mi?"), icerik(**BITTI))))
    e, tel, basliklar = await ekranla(ac, http, g)
    for i in range(4):
        async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
            t = Telefon(ws)
            await t.bekle("bekliyor")
            if i == 0:
                await t.de(tur="yazi", metin="Eski dosyayı sil")
                await t.bekle("asistan")
                ac.son["onay"].iste("eski.pdf silinecek", "Evet, sil", lambda: yapilan.append(1) or {"silindi": "eski.pdf"}, ac.son["durum"]["kopru"].tur_no - 1)
            elif i == 3:
                await t.de(tur="yazi", metin="evet")
                await bekle_ki(lambda: g.arac_yanitlari)
        await asyncio.sleep(0.1)
    assert g.arac_yanitlari[0].response == {"silindi": "eski.pdf"} and yapilan == [1]


async def test_telefondan_kapatilan_izin_kaydedilemezse_soylenir(ac, http, monkeypatch):  # noqa: F811
    e, tel, basliklar = await ekranla(ac, http, SahteGemini())

    def yaz(*a, **k):
        raise PermissionError("dosya kullanımda")

    async with http.ws_connect(tel + "/ses", headers=basliklar) as ws:
        t = Telefon(ws)
        await t.bekle("bekliyor")
        e.ac()
        monkeypatch.setattr(sunucu.kayit, "yaz", yaz)
        await t.de(tur="ayar", ekran="kapali")
        assert "kaydedilemedi" in (await t.bekle("hata"))["metin"]
        assert t.son("ayar")["ayar"] == {"ekran": "acik"} and not e.acik
