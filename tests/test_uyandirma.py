"""4. aşama: "Asistan" deyince uyanma."""

import asyncio
import json
from pathlib import Path

import pytest
import sunucu
import uyandirma
from aiohttp import WSMsgType
from conftest import BITTI, SahteGemini, arac, duyulan, icerik, soylenen
from test_sunucu import http, oku  # noqa: F401

SESLER = Path(__file__).parent / "sesler"
MODEL = Path.home() / ".asistan" / "model"
SUS, SOZ = b"\0" * 1280, b"\x07" * 1280


class SahteKulak:
    def dinle(self, parca):
        return b"\x07" * 6000 if parca == SOZ else None


async def gonder(ws, parca, adet=5):
    for _ in range(adet):
        await ws.send_bytes(parca)
        await asyncio.sleep(0.01)


async def test_uyurken_google_a_ses_gitmez_uyaninca_soz_kaybolmaz(ac, http):  # noqa: F811
    g = SahteGemini(gecikme=0.2)
    adres = await ac(g, uyandirici=SahteKulak)
    async with http.ws_connect(adres + "/ses?bekle=1", origin=adres) as ws:
        await oku(ws, "bekliyor")
        await gonder(ws, SUS, 30)
        assert g.ayarlar == [] and g.gelen == []
        await ws.send_bytes(SOZ)
        await oku(ws, "uyandi")
        await gonder(ws, b"\x09" * 1280)  # bağlanırken söylenenler
        await oku(ws, "hazir")
        await asyncio.sleep(0.2)
        assert b"".join(g.gelen) == b"\x07" * 6000 + b"\x09" * 1280 * 5
        await ws.send_json({"tur": "uyu"})
        await oku(ws, "bekliyor")
        adet = len(g.gelen)
        await gonder(ws, SUS, 20)
        assert len(g.gelen) == adet and len(g.ayarlar) == 1
        await ws.send_json({"tur": "uyan"})  # düğme
        await oku(ws, "hazir")
        assert len(g.ayarlar) == 2


async def test_uyandirma_kapaliyken_uyutulamaz(ac, http):  # noqa: F811
    g = SahteGemini(lambda o, n: n == 8 and o.ver(soylenen("Buradayım."), icerik(**BITTI)))
    adres = await ac(g, uyandirici=SahteKulak)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await oku(ws, "hazir")
        await ws.send_json({"tur": "uyu"})
        await gonder(ws, SUS, 10)
        await oku(ws, "bitti")
        await ws.send_json({"tur": "bekleme", "acik": True})
        await ws.send_json({"tur": "uyu"})
        await oku(ws, "bekliyor")


async def test_test_kipinde_baglanmaz(ac, http):  # noqa: F811
    g = SahteGemini()
    adres = await ac(g, uyandirici=SahteKulak)
    async with http.ws_connect(adres + "/ses?bekle=1", origin=adres) as ws:
        await ws.send_json({"tur": "deneme", "acik": True})
        for _ in range(3):
            await ws.send_bytes(SOZ)
            await oku(ws, "uyandi")
        assert g.ayarlar == []
        await ws.send_json({"tur": "deneme", "acik": False})
        await ws.send_bytes(SOZ)
        await oku(ws, "hazir")


async def test_baglanti_hatasindan_sonra_yine_bekler(ac, http):  # noqa: F811
    g = SahteGemini(hatalar=[Exception("429 quota")])
    adres = await ac(g, uyandirici=SahteKulak)
    async with http.ws_connect(adres + "/ses?bekle=1", origin=adres) as ws:
        await ws.send_bytes(SOZ)
        assert (await oku(ws, "hata"))[0][-1]["kod"] == "sinir"
        await oku(ws, "bekliyor")
        await ws.send_bytes(SOZ)
        await oku(ws, "hazir")


async def test_model_yoksa_acikca_soyler_ve_baglanmaz(ac, http):  # noqa: F811
    g = SahteGemini()
    adres = await ac(g)
    assert (await (await http.get(adres + "/durum")).json())["uyandirma_var"] is False
    async with http.ws_connect(adres + "/ses?bekle=1", origin=adres) as ws:
        assert (await oku(ws, "hata"))[0][-1]["kod"] == "uyandirma"
    assert g.ayarlar == []


async def test_yeni_pencere_eskisine_nedenini_bildirir(ac, http):  # noqa: F811
    adres = await ac(SahteGemini(), uyandirici=SahteKulak)
    async with http.ws_connect(adres + "/ses?bekle=1", origin=adres, autoclose=False) as eski, http.ws_connect(adres + "/ses?bekle=1", origin=adres) as yeni:
        await oku(yeni, "bekliyor")
        while (m := await eski.receive()).type is WSMsgType.TEXT:
            pass
        assert (m.type, m.data) == (WSMsgType.CLOSE, sunucu.BASKA_PENCERE)


async def test_sesle_kapatilabilir(ac, http):  # noqa: F811
    g = SahteGemini(lambda o, n: n == 3 and o.ver(duyulan("Adını söyleyince uyanma."), arac("asistan_ayari", uyandirma="kapali")))
    sunucu.ayar_yaz({"uyandirma": "acik"})
    adres = await ac(g, uyandirici=SahteKulak)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await gonder(ws, SUS)
        assert (await oku(ws, "ayar"))[0][-1]["ayar"]["uyandirma"] == "kapali"
    assert sunucu.ayar_yaz({"uyandirma": "belki"})["uyandirma"] == "kapali"


@pytest.mark.skipif(not uyandirma.var_mi(MODEL), reason="tanıma modeli kurulu değil")
def test_gercek_sesler():
    def dinlet(ses):
        ses = bytes(16000) + ses + bytes(48000)
        k = uyandirma.Uyandirma(uyandirma.model_yukle(MODEL))
        return [(i / 32000, s) for i in range(0, len(ses), 1280) if (s := k.dinle(ses[i : i + 1280]))]

    benzer, soz, hava = ((SESLER / f"{ad}.pcm").read_bytes() for ad in ("benzer_sozler", "asistan", "asistan_hava"))
    assert dinlet(benzer) == []  # Pakistan, istasyon, destan...
    assert len(dinlet(soz)) == 1
    once = benzer[: 32000 * 6]
    [(an, giden)] = dinlet(once + hava)[:1]
    # Sözden önceki konuşma dışarı gitmez: giden ses, sözün kaydının başından önceye uzanmaz
    assert giden in bytes(16000) + once + hava + bytes(48000) and an + 0.04 - len(giden) / 32000 > 0.5 + 6 - 0.1


@pytest.mark.skipif(not uyandirma.var_mi(MODEL), reason="tanıma modeli kurulu değil")
def test_dur_yerelde_taninir_baska_komutta_durmaz():
    k = uyandirma.Durdurma(uyandirma.model_yukle(MODEL))

    def kac(ad):
        ses = bytes(16000) + (SESLER / f"{ad}.pcm").read_bytes() + bytes(32000)
        return sum(k.dinle(ses[i : i + 1280]) for i in range(0, len(ses), 1280))

    assert (kac("dur"), kac("komutlar"), kac("benzer_sozler")) == (3, 0, 0)  # "Dur!", "Asistan, dur!", "Dur artık."


def test_bekleme_ayari_bozuk_kayitta_kapali_kalir():
    (sunucu.DIZIN / "ayar.json").write_text(json.dumps({"uyandirma": True}), encoding="utf-8")
    assert sunucu.ayar_oku()["uyandirma"] == "kapali"
