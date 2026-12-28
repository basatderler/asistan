import json
import time
from datetime import datetime, timedelta

import araclar
import bilgisayar
import pytest
from hatirlatici import Hatirlaticilar, soyle, zaman_bul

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
    monkeypatch.setattr(bilgisayar.os, "startfile", lambda k: (acilan.append(k), pencereler.update({2: "Hesap Makinesi"})))
    assert await araclar.calistir("uygulama_ac", {"ad": "hesap makinesi"}, ortam) == {"acildi": True, "uygulama": "Hesap Makinesi"}
    assert acilan == ["shell:AppsFolder\\id-Hesap Makinesi"]
    monkeypatch.setattr(bilgisayar.os, "startfile", lambda k: None)
    monkeypatch.setattr(bilgisayar.time, "monotonic", iter(range(0, 99, 2)).__next__)
    monkeypatch.setattr(bilgisayar.ctypes.windll.user32, "GetForegroundWindow", lambda: 1)
    assert bilgisayar.uygulama_ac("ayarlar")["acildi"] == "belirsiz"
    assert "yüklü değil" in bilgisayar.uygulama_ac("Telegram")["hata"] and "secenekler" in bilgisayar.uygulama_ac("git")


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
