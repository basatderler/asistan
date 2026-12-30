"""Kalıcı dosyalar: bozulan, kilitlenen, yarıda kesilen kayıt hiçbir şeyi sessizce silmez. Günlüğe gizli bilgi yazılmaz."""

import _winapi
import asyncio
import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler

import aliskanlik
import araclar
import pytest
import sunucu
from aliskanlik import Aliskanlik, sozler
from conftest import BITTI, SahteGemini, arac, duyulan, icerik, soylenen
from ekran import EkranYok
from google.genai import types
from hafiza import Hafiza
from hatirlatici import Hatirlaticilar
from telefon import Telefonlar
from test_ekran import bekle_ki
from test_sunucu import gunluk, http, oku  # noqa: F401

OKUNUR, KAPALI = 1, 0  # başkası dosyayı okuyabilir ama değiştiremez; okuyamaz da


@contextmanager
def tutulan(yol, paylasim):
    """Antivirüsün veya yedekleme programının yaptığı gibi dosyayı açık tutar."""
    t = _winapi.CreateFile(str(yol), 0x80000000, paylasim, 0, 3, 0, 0)
    try:
        yield
    finally:
        _winapi.CloseHandle(t)


def json_oku(yol):
    return json.loads(yol.read_text(encoding="utf-8"))


ALARM = {"no": 1, "metin": "Uyan", "zaman": "2099-01-01T07:00:00", "alarm": True, "caliyor": False}
BILGI = {"no": 1, "bilgi": "Adı Deniz", "tarih": "x"}
TELEFON = {"no": 1, "ad": "Galaxy", "ozet": "ab", "eklendi": "x"}


# -- okuma


def test_bozuk_kayit_otekileri_dusurmez(tmp_path, caplog):
    yol = tmp_path / "h.json"
    eksik = {"no": 2, "metin": "Çay", "zaman": "2099-01-01T08:00:00"}  # alarm ve caliyor yok
    ham = json.dumps([ALARM, eksik, {**ALARM, "no": 3, "zaman": "yarın"}, 5, None, {"no": 4}, {**ALARM, "no": 5, "zaman": "2099-01-01T09:00:00+03:00"}, {**ALARM, "no": 6, "tekrar": "her_gun", "asil": "bozuk"}, {**ALARM, "no": 7, "caliyor": True}, {**ALARM, "no": float("inf")}])
    yol.write_text(ham, encoding="utf-8")
    h = Hatirlaticilar(yol)
    assert [(x["no"], x["alarm"], x["caliyor"], x.get("tekrar")) for x in h.goster()] == [(1, True, False, None), (2, False, False, None), (6, True, False, "her gün"), (7, True, False, None)]
    assert not h.zamani_gelen() and "h.json" in caplog.text and (tmp_path / "h.json.bozuk").read_text(encoding="utf-8") == ham


def test_bozuk_bilgi_ve_telefon_otekileri_dusurmez(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps([{"no": "x"}, BILGI, 7, {**BILGI, "no": 2, "tur": "kural"}]), encoding="utf-8")
    assert [(b["no"], b["tur"]) for b in Hafiza(tmp_path / "a.json").liste] == [(1, "bilgi"), (2, "kural")]
    (tmp_path / "t.json").write_text(json.dumps([1, {**TELEFON, "ozet": 5}, {**TELEFON, "ozet": "ş"}, TELEFON]), encoding="utf-8")
    t = Telefonlar(tmp_path / "t.json")
    assert [x["no"] for x in t.liste] == [1] and t.tani("Bearer yanlis") is None


@pytest.mark.parametrize("ham", ["", '[{"no": 1, "met', "{}", "\0" * 40])
@pytest.mark.parametrize("sinif", [Hatirlaticilar, Hafiza, Telefonlar])
def test_okunamayan_dosya_saklanir(tmp_path, caplog, sinif, ham):
    yol = tmp_path / "liste.json"
    yol.write_text(ham, encoding="utf-8")
    assert sinif(yol).liste == [] and "liste.json" in caplog.text
    assert (tmp_path / "liste.json.bozuk").read_text(encoding="utf-8") == ham


@pytest.mark.parametrize("sinif, kayit", [(Hatirlaticilar, ALARM), (Hafiza, BILGI), (Telefonlar, TELEFON)])
def test_kisa_kilit_beklenir(tmp_path, sinif, kayit):
    yol = tmp_path / "liste.json"
    yol.write_text(json.dumps([kayit]), encoding="utf-8")
    kilit = tutulan(yol, KAPALI)
    kilit.__enter__()
    threading.Timer(0.03, kilit.__exit__, (None, None, None)).start()
    assert [x["no"] for x in sinif(yol).liste] == [1]


async def test_okunamayan_saglam_dosyanin_ustune_yazilmaz(ac, tmp_path):
    """Açılışta kilitli olan dosyalar bırakılınca kendiliğinden okunur."""
    dosyalar = {"hatirlatici.json": [ALARM], "hafiza.json": [BILGI], "telefon.json": [TELEFON]}
    for ad, liste in dosyalar.items():
        (tmp_path / ad).write_text(json.dumps(liste), encoding="utf-8")
    with tutulan(tmp_path / "hatirlatici.json", KAPALI), tutulan(tmp_path / "hafiza.json", KAPALI), tutulan(tmp_path / "telefon.json", KAPALI):
        await ac(SahteGemini())
        app = ac.son
        ortam = araclar.Ortam("Ankara", app["hatirlaticilar"], None, app["hafiza"], app["onay"], None, 0, None)
        for ad, g in (("hatirlatici_kur", {"metin": "Çay", "dakika_sonra": 5}), ("hatirlatici_listele", {}), ("hatirlatici_sil", {}), ("aklinda_tut", {"bilgi": "Çayı şekersiz"}), ("unut", {"hepsi": True})):
            assert "hata" in await araclar.calistir(ad, g, ortam), ad
        app["telefonlar"].kod_uret()
        with pytest.raises(OSError):
            app["telefonlar"].esle(app["telefonlar"].kod, "x")
    for ad, liste in dosyalar.items():
        assert json_oku(tmp_path / ad) == liste, ad
    await bekle_ki(lambda: app["hatirlaticilar"].liste and app["hafiza"].liste and app["telefonlar"].liste)
    await bekle_ki(lambda: app["durum"].get("telefon_kosucu"))  # eşleşmiş telefon varmış: ucu da açılır
    assert (await araclar.calistir("hatirlatici_kur", {"metin": "Çay", "dakika_sonra": 5}, ortam))["no"] == 2
    assert [h["metin"] for h in json_oku(tmp_path / "hatirlatici.json")] == ["Çay", "Uyan"]


# -- yazma


@pytest.mark.parametrize("ad", ["ayar.json", "hatirlatici.json", "hafiza.json", "telefon.json", "aliskanlik.json", "sinav.json", "uyandirma.json"])
async def test_elektrik_kesilirse_eski_dosya_kalir(ac, http, tmp_path, monkeypatch, ad):  # noqa: F811
    adres = await ac(SahteGemini())
    app = ac.son

    async def yaz(n):
        match ad:
            case "ayar.json":
                sunucu.ayar_yaz({"sehir": f"Şehir {n}"})
            case "hatirlatici.json":
                app["hatirlaticilar"].kur(f"Çay {n}", dakika_sonra=5)
            case "hafiza.json":
                app["hafiza"].ekle(f"Bilgi {n}")
            case "telefon.json":
                app["telefonlar"].esle(app["telefonlar"].kod_uret()["kod"], f"Telefon {n}")
            case "aliskanlik.json":
                app["aliskanlik"]._kaydet(bakilan=str(n))
            case _:
                async with http.post(adres + "/sinav", json={"tur": ad.split(".")[0], "n": n}, headers={"Origin": adres}) as r:
                    assert r.status == 200

    await yaz(1)
    once = (tmp_path / ad).read_bytes()

    def dolu(_):
        raise OSError(28, "disk dolu")

    monkeypatch.setattr(os, "fsync", dolu)
    with pytest.raises((OSError, AssertionError)):
        await yaz(2)
    assert (tmp_path / ad).read_bytes() == once


@pytest.mark.parametrize("islem", ["ayar", "kur"])
def test_yazarken_kisa_kilit_beklenir(tmp_path, islem):
    yaz = {"ayar": lambda: sunucu.ayar_yaz({"sehir": "İzmir"}), "kur": lambda: Hatirlaticilar(tmp_path / "ayar.json").kur("Çay", dakika_sonra=5)}[islem]
    yol = tmp_path / "ayar.json"
    yol.write_text("{}" if islem == "ayar" else "[]", encoding="utf-8")
    kilit = tutulan(yol, OKUNUR)
    kilit.__enter__()
    threading.Timer(0.03, kilit.__exit__, (None, None, None)).start()
    yaz()
    assert ("İzmir" if islem == "ayar" else "Çay") in yol.read_text(encoding="utf-8")


@pytest.mark.parametrize("ad, g", [("hatirlatici_kur", {"metin": "Çay", "dakika_sonra": 5}), ("hatirlatici_sil", {"no": 2}), ("aklinda_tut", {"bilgi": "Çayı şekersiz"}), ("aklinda_tut", {"bilgi": "Adı Ege", "yerine": 1}), ("unut", {"no": 1})])
async def test_yazilamayan_degisiklik_yapildi_denmez(ortam, tmp_path, ad, g):
    """Bellek ile disk ayrışırsa program yeniden açılınca silinen geri gelir, kurulan yok olur. Çalanı susturmak ayrıdır: test_alarm.py."""
    h = ortam.hatirlaticilar
    h.kur("Uyan", dakika_sonra=1)
    h.kur("İlaç", dakika_sonra=9)
    ortam.hafiza.ekle("Adı Deniz")
    h.liste[0]["caliyor"] = True
    h._kaydet()
    onceki, bilinen = json_oku(h.yol), json_oku(ortam.hafiza.yol)
    with tutulan(h.yol, OKUNUR), tutulan(ortam.hafiza.yol, OKUNUR):
        assert "hata" in await araclar.calistir(ad, g, ortam)
        assert h.liste == onceki == json_oku(h.yol) and ortam.hafiza.liste == bilinen == json_oku(ortam.hafiza.yol)
    assert "hata" not in await araclar.calistir(ad, g, ortam)


# -- bozuk dosyanın yedeği


def test_ikinci_bozulma_ilk_yedegi_ezmez(tmp_path):
    yol = tmp_path / "h.json"
    icerik_ = [json.dumps([{**ALARM, "metin": f"Uyan {i}"}])[:-1] for i in range(9)]
    for ham in icerik_[:2]:
        yol.write_text(ham, encoding="utf-8")
        assert Hatirlaticilar(yol).liste == []
    assert [y.read_text(encoding="utf-8") for y in sorted(tmp_path.glob("h.json.bozuk*"))] == icerik_[:2]
    yarim = json.dumps([ALARM, 5])
    yol.write_text(yarim, encoding="utf-8")
    for _ in range(4):  # yeniden kaydedilene kadar her açılışta aynı dosya okunur: yer kaplamasın
        assert len(Hatirlaticilar(yol).liste) == 1
    yedekler = [y.read_text(encoding="utf-8") for y in sorted(tmp_path.glob("h.json.bozuk*"))]
    assert yedekler == [*icerik_[:2], yarim]
    for ham in icerik_[2:]:
        yol.write_text(ham, encoding="utf-8")
        Hatirlaticilar(yol)
    yedekler = [y.read_text(encoding="utf-8") for y in sorted(tmp_path.glob("h.json.bozuk*"))]
    assert len(yedekler) <= 5 and yedekler[:3] == [*icerik_[:2], yarim] and yedekler[-1] == icerik_[-1]


def test_herhangi_bir_yedek_izinleri_kapali_tutar(tmp_path):
    for i in range(2):
        for ad in ("ayar.json", "aliskanlik.json"):
            (tmp_path / ad).write_text('{"basla' + str(i), encoding="utf-8")
        assert sunucu.ayar_oku()["ogrenme"] == "kapali"
        Aliskanlik(tmp_path, Hafiza(tmp_path / "h.json"), None)
    for ad in ("ayar.json", "aliskanlik.json"):
        (tmp_path / f"{ad}.bozuk").unlink()  # kullanıcı yalnızca birini sildi
    assert sunucu.ayar_oku()["ogrenme"] == "kapali" and Aliskanlik(tmp_path, Hafiza(tmp_path / "h.json"), None).durum


def test_unutunca_butun_yedekler_ve_yarim_kalan_gunluk_silinir(tmp_path):
    for i in range(3):
        (tmp_path / "hafiza.json").write_text(f'[{{"bilgi": "Fındık {i}"', encoding="utf-8")
        h = Hafiza(tmp_path / "hafiza.json")
    Aliskanlik(tmp_path, h, None)
    sunucu.gunluk(sen="Fındık hasta")
    (tmp_path / "konusma.yeni").write_text("Fındık hasta", encoding="utf-8")  # ayıklarken elektrik kesildi
    with tutulan(tmp_path / "konusma.yeni", OKUNUR):
        assert "silinemedi" in h.hepsini_sil()["unutuldu"] and h.gunluk.exists()  # günlük en son silinir: o yoksa yeniden istenemez
    assert "silinemedi" not in h.hepsini_sil()["unutuldu"]
    assert not any("Fındık" in y.read_text(encoding="utf-8") for y in tmp_path.glob("*.*") if y.is_file())


async def test_konusma_biterken_yazilamayan_sayac_uyandirmayi_kapatmaz(ac, http):  # noqa: F811
    adres = await ac(SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Selam."), soylenen("Selam."), icerik(**BITTI))), uyandirici=lambda: type("K", (), {"dinle": lambda self, p: None})())
    h = ac.son["hafiza"]
    h.ekle("Siteyi tek pencerede aç", tur="oneri")
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_json({"tur": "bekleme", "acik": True})
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        with tutulan(h.yol, OKUNUR):
            await ws.send_json({"tur": "uyu"})
            olaylar, _ = await oku(ws, "bekliyor")
    assert not any(o["tur"] == "hata" for o in olaylar) and h.sorulacak()


# -- ayarlar


@pytest.mark.parametrize("ham", ["", "[]", '{"ogrenme": "kap', '{"ogrenme": 0, "ekran": 1}'])
def test_bozuk_ayar_izinleri_acmaz(tmp_path, ham):
    sunucu.ayar_yaz({"ogrenme": "kapali", "ekran": "acik", "ses": "Kore"})
    (tmp_path / "ayar.json").write_text(ham, encoding="utf-8")
    for _ in range(2):  # sonraki okumada da
        assert (sunucu.ayar_oku()["ogrenme"], sunucu.ayar_oku()["ekran"]) == ("kapali", "kapali")
    assert sunucu.ayar_yaz({"ses": "Puck"})["ogrenme"] == "kapali" and sunucu.ayar_oku() == {**sunucu.VARSAYILAN, "ses": "Puck", "ogrenme": "kapali"}
    assert sunucu.ayar_yaz({"ogrenme": "acik"})["ogrenme"] == sunucu.ayar_oku()["ogrenme"] == "acik"


def test_kilitli_ayar_izinleri_acmaz_ve_silinmez(tmp_path):
    ayar = sunucu.ayar_yaz({"sehir": "İzmir", "ekran": "acik"})
    assert ayar["ogrenme"] == "acik"
    with tutulan(tmp_path / "ayar.json", KAPALI):
        assert (sunucu.ayar_oku()["ogrenme"], sunucu.ayar_oku()["ekran"]) == ("kapali", "kapali")
        with pytest.raises(OSError):
            sunucu.ayar_yaz({"ses": "Kore"})
    assert sunucu.ayar_oku() == ayar


def test_eski_surumun_ayarinda_ogrenme_acik_baslar(tmp_path):
    (tmp_path / "ayar.json").write_text('{"ses": "Kore"}', encoding="utf-8")
    assert sunucu.ayar_oku() == {**sunucu.VARSAYILAN, "ses": "Kore"}


def test_bozuk_aliskanlik_kaydi_eski_konusmalara_dondurmez(tmp_path):
    """Hangi konuşmalara bakılmayacağı orada yazıyordu: bilinmiyorsa hiçbirine bakılmaz."""
    assert Aliskanlik(tmp_path, Hafiza(tmp_path / "h.json"), None).durum == {}
    (tmp_path / "aliskanlik.json").write_text('{"basla', encoding="utf-8")
    basla = datetime.now().isoformat()
    for _ in range(2):
        assert Aliskanlik(tmp_path, Hafiza(tmp_path / "h.json"), None).durum["baslangic"] >= basla


# -- konuşma günlüğü


def an(**once) -> str:
    return (datetime.now() - timedelta(**once)).isoformat(timespec="milliseconds")


def test_gunluk_siniri_asinca_yalniz_iki_haftadan_eskisi_atilir(tmp_path, monkeypatch):
    monkeypatch.setattr(sunucu, "GUNLUK_SINIR", 5000, raising=False)
    monkeypatch.setattr(sunucu, "_gunluk_boyu", 0, raising=False)
    yol = tmp_path / "konusma.jsonl"
    satir = lambda ts, i: json.dumps({"ts": ts, "sen": f"söz {i}", "asistan": "ş" * 40}, ensure_ascii=False) + "\n"  # noqa: E731
    yol.write_text("".join(satir(an(days=30 if i < 60 else 13), i) for i in range(70)) + "yarım satır\n", encoding="utf-8")
    sunucu.gunluk(sen="yeni", asistan="")
    assert [k["sen"] for k in gunluk()] == [f"söz {i}" for i in range(60, 70)] + ["yeni"]
    with yol.open("a", encoding="utf-8") as f:
        f.writelines(satir(an(days=13), i) for i in range(100))  # hepsi korunacak: her satırda baştan okunmasın
    okunan = []
    asil = sunucu.gunlugu_ayikla
    monkeypatch.setattr(sunucu, "gunlugu_ayikla", lambda y: (okunan.append(1), asil(y)))
    for i in range(20):
        sunucu.gunluk(sen=f"son {i}", asistan="")
    assert len(okunan) == 1 and len(gunluk()) == 11 + 100 + 20


def test_ayiklanamayan_gunluk_her_satirda_yeniden_denenmez(tmp_path, monkeypatch):
    monkeypatch.setattr(sunucu, "GUNLUK_SINIR", 100)
    monkeypatch.setattr(sunucu, "_gunluk_boyu", 0)
    denenen = []

    def olmaz(yol):
        denenen.append(1)
        raise PermissionError

    monkeypatch.setattr(sunucu, "gunlugu_ayikla", olmaz)
    sunucu.gunluk(sen="a" * 1000)
    for i in range(3):
        sunucu.gunluk(sen=str(i))
    assert len(denenen) == 1 and len(gunluk()) == 4


def test_kesilmis_harf_ve_satir_ayraci_gunlugu_okunmaz_yapmaz(tmp_path):
    yol = tmp_path / "konusma.jsonl"
    yol.write_bytes(json.dumps({"ts": an(minutes=5), "sen": "Siteyi\u2028aç", "asistan": ""}, ensure_ascii=False).encode() + b"\n" + "ş".encode()[:1] + b"\n")
    assert len(sozler(yol, an(days=1))) == 1
    sunucu.gunlugu_ayikla(yol)
    assert [k["sen"] for k in map(json.loads, yol.read_text(encoding="utf-8").strip().split("\n"))] == ["Siteyi\u2028aç"]


def test_gunluk_yazilamazsa_konusma_surer(tmp_path, caplog):
    sunucu.gunluk(sen="bir")
    with tutulan(tmp_path / "konusma.jsonl", OKUNUR):
        sunucu.gunluk(sen="iki")
    assert [k["sen"] for k in gunluk()] == ["bir"] and "günlü" in caplog.text


def test_program_gunlugu_sinirsiz_buyumez(tmp_path):
    e = sunucu.log_dosyasi(tmp_path / "sunucu.log")
    try:
        assert isinstance(e, RotatingFileHandler) and 0 < e.maxBytes <= 2_000_000 and e.backupCount == 1
    finally:
        e.close()


async def test_gunluk_okunurken_program_beklemez(tmp_path, monkeypatch):
    okuyan = []

    def yavas(*_):
        okuyan.append(threading.current_thread())
        time.sleep(0.3)
        return []

    monkeypatch.setattr(aliskanlik, "sozler", yavas)
    a = Aliskanlik(tmp_path, Hafiza(tmp_path / "h.json"), None)
    is_, adim = asyncio.gather(a.bak(), a.bak()), 0
    while not is_.done():
        await asyncio.sleep(0.01)
        adim += 1
    assert adim > 5 and len(okuyan) == 1 and okuyan[0] is not threading.main_thread()


async def test_okunurken_unutulan_konusma_gonderilmez(tmp_path, monkeypatch):
    h, sorulan = Hafiza(tmp_path / "h.json"), []

    async def danis(istem, sema):
        sorulan.append(istem)
        return "{}"

    a = Aliskanlik(tmp_path, h, danis)

    def oku_(*_):
        h.hepsini_sil()
        return [{"ts": an(minutes=i), "sen": "söz", "asistan": "", "araclar": []} for i in range(20, 0, -1)]

    monkeypatch.setattr(aliskanlik, "sozler", oku_)
    assert await a.bak() == [] and sorulan == []


# -- gizli bilgi


@pytest.mark.parametrize(
    "ad, girdi, yazilan",
    [("aklinda_tut", {"bilgi": "Wi-Fi şifresi kedi123"}, '{"bilgi": "***"}'), ("aklinda_tut", {"bilgi": "Annesi hasta", "yerine": 2}, '{"bilgi": "(12 harf)", "yerine": 2}'), ("tercih_ogren", {"kural": "Kısa konuş"}, '{"kural": "(10 harf)"}'),
     ("yaz", {"x": 5, "metin": "kedi123", "yerine": True}, '{"x": 5, "metin": "(7 harf)", "yerine": true}'), ("mesaj_hazirla", {"kanal": "whatsapp", "metin": "Geç kalacağım", "kime": "05321234567"}, '{"kanal": "whatsapp", "metin": "(13 harf)", "kime": "(11 harf)"}'),
     ("internette_ara", {"sorgu": "4543 1234 5678 9012", "haber": False}, '{"sorgu": "***", "haber": false}'), ("internette_ara", {"sorgu": "dolar"}, '{"sorgu": "dolar"}')],
)  # fmt: skip
async def test_arac_girdisindeki_gizli_bilgi_gunluge_gecmez(ac, http, monkeypatch, ad, girdi, yazilan):  # noqa: F811
    async def yap(*_):
        return {"tamam": True}

    monkeypatch.setattr(araclar, "calistir", yap)
    adres = await ac(SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Yap."), arac(ad, **girdi)), arac_sonrasi=[soylenen("Tamam."), icerik(**BITTI)]))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
    assert next(k for k in gunluk() if "sen" in k)["araclar"] == [f"{ad}({yazilan})"]


@pytest.mark.parametrize("sen, asistan, beklenen", [("Parolam kedi123, unutma.", "kedi123 sözünü yazamam.", ("***", "***")), ("Adım ne?", "Şifreniz kedi123.", ("Adım ne?", "***")), ("Adım ne?", "Deniz.", ("Adım ne?", "Deniz."))])
async def test_sozdeki_gizli_bilgi_gunluge_gecmez(ac, http, sen, asistan, beklenen):  # noqa: F811
    adres = await ac(SahteGemini(lambda o, n: n == 1 and o.ver(duyulan(sen), soylenen(asistan), icerik(**BITTI))))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        olaylar, _ = await oku(ws, "bitti")
    assert olaylar[1]["metin"] == sen  # pencerede yine görünür
    assert [(k["sen"], k["asistan"]) for k in gunluk()] == [beklenen] and ("kedi123" in str(gunluk())) is False


async def test_yazilamayan_sifre_ekran_kapanirken_gunluge_gecmez(ac, http):  # noqa: F811
    """Şifre kutusuna yazılmaz; neyin olmadığı günlüğe metniyle geçiyordu."""

    class E(EkranYok):
        yapilan, olmayan = [], ["yaz: kedi123 (olmadı)", "tikla: Şifre: kedi123 (olmadı)", "tikla: Kaydet (olmadı)"]

        def kapat(self, *_):
            pass

    adres = await ac(SahteGemini(lambda o, n: n == 1 and o.ver(soylenen("Olmadı."), arac("ekran_kapat"))), ekran=E())
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: any(k.get("ekran") == "ekran_kapat" for k in gunluk()))
    assert next(k for k in gunluk() if k.get("ekran") == "ekran_kapat")["sonuc"] == ["olmayan", ["yaz", "***", "tikla: Kaydet (olmadı)"]]


async def test_gizli_sozun_sonradan_gelen_yaniti_da_gunluge_gecmez(ac, http):  # noqa: F811
    yanit = (soylenen("Bakıyorum."), icerik(**BITTI), soylenen("kedi123 olmaz."), icerik(**BITTI), duyulan("Peki."), soylenen("Buyurun."), icerik(**BITTI))
    adres = await ac(SahteGemini(lambda o, n: n == 1 and o.ver(duyulan("Parolam kedi123."), *yanit)))
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        for _ in range(3):
            await oku(ws, "bitti")
    assert [(k["sen"], k["asistan"]) for k in gunluk()] == [("***", "***"), ("", "***"), ("Peki.", "Buyurun.")]


def test_gizli_yanit_aliskanlik_ararken_gonderilmez(tmp_path):
    kayitlar = [("Adım ne?", "Şifreniz kedi1."), ("Siteyi aç", "Açtım."), ("Parolam kedi2", "Olmaz."), ("", "kedi2 sözünü yazamam."), ("***", "***"), ("", "kedi3 olmaz."), ("Kısa söyle", "Peki."), ("", "Şifre kedi4.")]
    (tmp_path / "k.jsonl").write_text("".join(json.dumps({"ts": an(minutes=50 - i), "sen": s, "asistan": a}) + "\n" for i, (s, a) in enumerate(kayitlar)), encoding="utf-8")
    assert [(s["sen"], s["asistan"]) for s in sozler(tmp_path / "k.jsonl", an(days=1))] == [("Adım ne?", ""), ("Siteyi aç", "Açtım."), ("Kısa söyle", "Peki.")]


# -- her şeyi unut


async def test_her_seyi_unut_konusmalari_da_siler_ve_model_unutur(ac, http, tmp_path):  # noqa: F811
    (tmp_path / "hafiza.json").write_text(json.dumps([{**BILGI, "bilgi": "Köpeğinin adı Fındık"}, 5]), encoding="utf-8")  # bozuk kayıt: aslı da saklanır
    (tmp_path / "konusma.jsonl").write_text(json.dumps({"ts": an(days=1), "sen": "Köpeğim Fındık hasta", "asistan": ""}) + "\n", encoding="utf-8")

    def tepki(o, n):
        if n == 1:
            o.ver(duyulan("Her şeyi unut."), arac("unut", "1", hepsi=True))
        elif n == 2:
            o.ver(soylenen("Hepsi silinsin mi?"), icerik(**BITTI))
        elif n == 3:
            o.ver(duyulan("Evet."), arac("onay_ver", "2"))

    g = SahteGemini(tepki)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 1)
        assert "konuşma" in g.arac_yanitlari[0].response["onay_gerekiyor"].lower() and "Fındık" in str(gunluk())
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
    assert "unutuldu" in g.arac_yanitlari[1].response
    assert "Fındık" in g.ayarlar[0].system_instruction and "Fındık" not in g.yonergeler[-1][1]
    assert not any("Fındık" in y.read_text(encoding="utf-8") for y in tmp_path.glob("*.*") if y.is_file())


async def test_hafiza_bosken_de_konusmalar_unutulur(ortam, tmp_path):
    Aliskanlik(tmp_path, ortam.hafiza, None)
    assert "not" in await araclar.calistir("unut", {"hepsi": True}, ortam)  # silinecek hiçbir şey yok
    sunucu.gunluk(sen="Selam", asistan="")
    assert "konuşma" in (await araclar.calistir("unut", {"hepsi": True}, ortam))["onay_gerekiyor"].lower()
    with tutulan(tmp_path / "konusma.jsonl", OKUNUR):
        assert "silinemedi" in ortam.onay.sozle("evet", 1)["unutuldu"]  # pencere de bunu gösterir
    await araclar.calistir("unut", {"hepsi": True}, ortam)
    assert "silinemedi" not in str(ortam.onay.sozle("evet", 1)) and gunluk() == []


def tutamac(ad: str) -> types.LiveServerMessage:
    return types.LiveServerMessage(session_resumption_update=types.LiveServerSessionResumptionUpdate(resumable=True, new_handle=ad))


@pytest.mark.parametrize("nasil", ["sesle", "düğmeyle"])
async def test_unutunca_suren_konusma_da_unutulur(ac, http, tmp_path, nasil):  # noqa: F811
    """Google'daki oturum ve son sözler bırakılır; önce "unuttum" denir. Yanıt, onayın verildiği tur kapandıktan sonra gelebiliyor."""
    (tmp_path / "hafiza.json").write_text(json.dumps([{**BILGI, "bilgi": "Köpeğinin adı Fındık"}]), encoding="utf-8")

    def tepki(o, n):
        if o.no == 1:
            o.ver(*{
                1: (tutamac("eski"), duyulan("Fındık hasta."), soylenen("Geçmiş olsun."), icerik(**BITTI)),
                2: (duyulan("Her şeyi unut."), arac("unut", "1", hepsi=True)),
                3: (soylenen("Fındık dahil hepsi silinsin mi?"), icerik(**BITTI)),
                4: (duyulan("Evet."), arac("onay_ver", "2")) if nasil == "sesle" else (),
                5: (icerik(**BITTI),),
                6: (tutamac("yeni"), soylenen("Fındık dahil hepsini unuttum."), icerik(**BITTI)),
            }.get(n, ()))  # fmt: skip
        elif n == 1:
            o.ver(duyulan("Selam."), soylenen("Buyurun."), icerik(**BITTI))

    g = SahteGemini(tepki)
    adres = await ac(g)
    durum = ac.son["durum"]
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        await ws.send_bytes(b"\0" * 1280)
        await bekle_ki(lambda: len(g.arac_yanitlari) == 1)
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        assert len(durum["gecmis"]) == 2 and durum["tutamac"][0] == "eski"
        await ws.send_bytes(b"\0" * 1280)
        if nasil == "sesle":
            await bekle_ki(lambda: len(g.arac_yanitlari) == 2)
        else:
            async with http.post(adres + "/onay", json={"no": 1, "kabul": True}, headers={"Origin": adres}) as r:
                assert "unutuldu" in await r.json()
        assert not durum["gecmis"] and durum["tutamac"][0] is None
        await ws.send_bytes(b"\0" * 1280)
        await oku(ws, "bitti")
        await asyncio.sleep(0.2)
        assert len(g.ayarlar) == 1  # daha söylemedi
        await ws.send_bytes(b"\0" * 1280)
        olaylar, _ = await oku(ws, "bitti")
        assert "unuttum" in str(olaylar)
        await bekle_ki(lambda: len(g.ayarlar) == 2)
        await asyncio.sleep(0.2)
        await ws.send_bytes(b"\0" * 1280)  # yeni oturumda konuşma ve günlük olağan hâline döner
        olaylar, _ = await oku(ws, "bitti")
        assert durum["gecmis"][-1][1:] == ("Selam.", "Buyurun.") and gunluk()[-1]["sen"] == "Selam."
    assert g.ayarlar[1].session_resumption.handle is None and "Fındık" not in g.ayarlar[1].system_instruction
    assert g.gecmis == [] and "Fındık" not in str(durum["gecmis"]) and durum["tutamac"][0] is None
    assert not any("Fındık" in y.read_text(encoding="utf-8") for y in tmp_path.glob("*.*") if y.is_file())


async def test_konusma_yokken_unutunca_son_sozler_de_silinir(ac):
    await ac(SahteGemini())
    app = ac.son
    app["hafiza"].ekle("Köpeğinin adı Fındık")
    app["durum"]["gecmis"].append((time.time(), "Fındık hasta", ""))
    app["durum"]["tutamac"] = ("eski", time.time())
    ortam = araclar.Ortam("Ankara", app["hatirlaticilar"], None, app["hafiza"], app["onay"], None, 0, None)
    assert "unutuldu" in await araclar.calistir("unut", {"no": 1}, ortam) and app["durum"]["gecmis"]  # tek bilgi: konuşma sürer
    sunucu.gunluk(sen="Selam")
    await araclar.calistir("unut", {"hepsi": True}, ortam)
    await sunucu.onay_karari(app, app["onay"].goster()["no"], True)
    assert not app["durum"]["gecmis"] and app["durum"]["tutamac"][0] is None


# -- telefon


async def test_telefon_kaydi_okunamazken_telefon_silinmez(ac, http, tmp_path):  # noqa: F811
    """401 alan telefon eşleşmesini siler."""
    (tmp_path / "telefon.json").write_text(json.dumps([TELEFON]), encoding="utf-8")
    acilan = []
    tailscale = type("T", (), {"ac": lambda self, kapi: acilan.append(kapi) or "100.64.0.1", "kapat": lambda self, kapi: acilan.append(-kapi)})()
    with tutulan(tmp_path / "telefon.json", KAPALI):
        adres = await ac(SahteGemini(), tailscale=tailscale)
        app = ac.son
        for g in ({"islem": "kod"}, {"islem": "sil", "no": 1}):
            async with http.post(adres + "/telefon", json=g, headers={"Origin": adres}) as r:
                assert r.status == 400 and "okunamıyor" in (await r.json())["hata"]
        assert acilan == [] and not app["durum"].get("telefon_kosucu") and not app["telefonlar"].kod
        await sunucu.telefonu_dinle(app)
        tel = f"http://127.0.0.1:{app['telefon_kapisi']}"
        app["telefonlar"].kod_uret()
        assert (await http.get(tel + "/ses", headers={"Authorization": "Bearer x"})).status == 503
        async with http.post(tel + "/esle", json={"kod": app["telefonlar"].kod, "ad": "Yeni"}) as r:
            assert r.status == 503 and (await r.json())["hata"] and app["telefonlar"].kod  # kod harcanmaz
    await bekle_ki(lambda: app["telefonlar"].liste)
    assert (await http.get(tel + "/ses", headers={"Authorization": "Bearer x"})).status == 401


# -- döviz


@pytest.mark.parametrize("birim, tl, beklenen", [("USD", 51.650732, (None, 51.65)), ("JPY", 0.3321, (None, 0.33)), ("TWD", 0.1, (None, 0.1)), ("KRW", 0.0351, (100, 3.51)), ("IDR", 0.003104, (1000, 3.1)), ("VND", 0.00196, (1000, 1.96))])
async def test_zayif_para_birimi_sifir_gorunmez(monkeypatch, ortam, birim, tl, beklenen):
    async def sahte(adres):
        return {"rates": {"TRY": tl}, "time_last_update_unix": 1798416000}

    monkeypatch.setattr(araclar, "_json", sahte)
    s = await araclar.calistir("doviz_kuru", {"birim": birim}, ortam)
    assert (s.get("kac_birim"), s["turk_lirasi"]) == beklenen and s["birim"] == birim
    if beklenen[0]:
        assert str(beklenen[0]) in s["not"]
    else:
        assert [*s] == ["birim", "turk_lirasi", "guncelleme", "not", "sonuclar"] and s["not"] == "Günde bir güncellenir, anlık değildir."
