import json
from datetime import datetime, timedelta

import aliskanlik
import pytest
import sunucu
from aliskanlik import Aliskanlik, ayikla, sozler
from conftest import BITTI, IYI, SahteGemini, duyulan, icerik, soylenen
from hafiza import Hafiza
from test_ekran import bekle_ki
from test_sunucu import http, oku  # noqa: F401


def an(dk: float) -> str:
    return (datetime.now() - timedelta(minutes=dk)).isoformat(timespec="milliseconds")


def yaz(dizin, *kayitlar) -> None:
    with (dizin / "konusma.jsonl").open("a", encoding="utf-8") as f:
        f.writelines(json.dumps(k, ensure_ascii=False) + "\n" for k in kayitlar)


def oneri(kural: str, *kanit) -> str:
    return json.dumps({"oneriler": [{"kural": kural, "kanit": list(kanit)}]})


class Danis:
    def __init__(self, yanit: str) -> None:
        self.yanit, self.istemler = yanit, []

    async def __call__(self, istem: str, sema: dict) -> str:
        self.istemler.append(istem)
        if isinstance(self.yanit, Exception):
            raise self.yanit
        return self.yanit


def test_gunlukten_yalniz_sozler_alinir(tmp_path):
    yaz(tmp_path, {"ts": an(50), "sen": "eski", "asistan": ""}, {"ts": an(9), "uyandi": True}, {"ts": an(8), "sen": "Asistan", "asistan": "Buyurun."}, {"ts": an(7), "sen": "Siteyi aç", "asistan": "", "araclar": ['site_ac({"adres": "https://gizli.example"})']})
    yaz(tmp_path, {"ts": an(6), "ekran": "tikla", "sonuc": ["tiklandi", "x"]}, {"ts": an(5), "sen": "", "asistan": "Açtım."}, {"ts": an(4), "sen": "Şifrem kedi123", "asistan": "Olmaz."})
    with (tmp_path / "konusma.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"ts": "20')
    liste = sozler(tmp_path / "konusma.jsonl", an(20))
    assert [(s["sen"], s["asistan"], s["araclar"]) for s in liste] == [("Siteyi aç", "Açtım.", ["site_ac"])]


@pytest.mark.parametrize("kanit, gecer", [((1, 2, 5), True), ((1, 2), False), ((1, 1, 1), False), ((3, 4, 5), False), ((1, 2, 99), False)])
def test_kanit_sayilir(kanit, gecer):
    liste = [{"ts": an(dk)} for dk in (300, 200, 3, 2, 1)]
    assert bool(ayikla(oneri("Kısa konuş", *kanit), liste)) is gecer


def test_bozuk_yanit_oneri_olmaz():
    assert ayikla("tamam", []) == ayikla("[]", []) == ayikla('{"oneriler": [{"kural": "x", "kanit": ["a"]}]}', []) == []


async def test_yeterince_konusma_birikince_onerir(tmp_path):
    h, d = Hafiza(tmp_path / "h.json"), Danis(oneri("Siteyi tek pencerede aç", 1, 2, 9))
    a = Aliskanlik(tmp_path, h, d)
    yaz(tmp_path, *({"ts": an(500 - i * 20), "sen": f"söz {i}", "asistan": ""} for i in range(9)))
    assert await a.bak() == [] and not d.istemler
    yaz(tmp_path, {"ts": an(5), "sen": "söz 9", "asistan": ""})
    assert await a.bak() == ["Siteyi tek pencerede aç"] and [x["tur"] for x in h.liste] == ["oneri"]
    assert await Aliskanlik(tmp_path, h, d).bak() == [] and len(d.istemler) == 1  # aynı konuşmalara yeniden bakmaz
    h.sil(1)  # istenmedi: önceki konuşmalar bir daha kanıt olmaz
    yaz(tmp_path, *({"ts": (datetime.now() + timedelta(seconds=i + 1)).isoformat(), "sen": f"yeni {i}", "asistan": ""} for i in range(10)))
    await Aliskanlik(tmp_path, h, d).bak()
    assert "söz 9" not in d.istemler[1] and "yeni 9" in d.istemler[1]


async def test_hata_olursa_sonra_yeniden_bakar(tmp_path):
    h, d = Hafiza(tmp_path / "h.json"), Danis(OSError("ağ yok"))
    a = Aliskanlik(tmp_path, h, d)
    yaz(tmp_path, *({"ts": an(500 - i * 20), "sen": f"söz {i}", "asistan": ""} for i in range(12)))
    assert await a.bak() == []
    d.yanit = oneri("Kısa konuş", 1, 5, 9)
    assert await a.bak() == ["Kısa konuş"]


@pytest.mark.parametrize("acik", [True, False])
async def test_konusma_bitince_bakilir(ac, http, ayri_dizin, tmp_path, monkeypatch, acik):  # noqa: F811
    ayri_dizin[sunucu.KASA] = IYI
    monkeypatch.setattr(aliskanlik, "EN_AZ_YENI", 1)
    sunucu.ayar_yaz({"ogrenme": "acik" if acik else "kapali"})
    yaz(tmp_path, *({"ts": an(500 - i * 100), "sen": f"söz {i}", "asistan": ""} for i in range(3)))
    d = Danis(oneri("Kısa konuş", 1, 2, 3))
    adres = await ac(SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Saat kaç?"), soylenen("Beş."), icerik(**BITTI))), danis=d)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        assert not d.istemler  # konuşma sürerken bakmaz
    if not acik:
        await sunucu.asyncio.sleep(0.3)
        assert not d.istemler
        return
    await bekle_ki(lambda: ac.son["hafiza"].liste)
    assert "Saat kaç?" in d.istemler[0]
    async with http.post(adres + "/hafiza", json={"no": 1, "kabul": True}, headers={"Origin": adres}) as r:
        assert "kaydedildi" in await r.json()
    assert ac.son["hafiza"].liste[0]["tur"] == "kural"
