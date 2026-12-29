"""3. aşama: hafıza, onay, dosyalar, mesaj taslağı."""

import json
import os
from urllib.parse import parse_qs, urlsplit

import araclar
import bilgisayar
import dosyalar
import onay
import pytest
import sunucu
from conftest import BITTI, SahteGemini, arac, duyulan, icerik, soylenen
from hafiza import Hafiza
from test_sunucu import gunluk, http, oku  # noqa: F401


def dosya(klasor, ad, metin="x", yas=0):
    y = dosyalar.klasorler()[klasor] / ad
    y.parent.mkdir(parents=True, exist_ok=True)
    y.write_text(metin, encoding="utf-8")
    an = 1_790_000_000 - yas
    os.utime(y, (an, an))
    return y


# -- onay


@pytest.mark.parametrize("soz", ["Evet.", "evet", "EVET", "Evet, sil.", "Evet, sil lütfen.", "Evet evet.", "Evet, kapat.", "Onaylıyorum."])
def test_net_onay(soz):
    assert onay.evet_mi(soz)


@pytest.mark.parametrize("soz", ["", "Tamam.", "Hayır.", "Evet ama önce bak.", "Evet değil.", "Sil.", "Evet deme.", "Evet mi?" * 2, "Olur.", "Faturayı sil evet", "Evet başka dosyayı sil"])
def test_net_olmayan_onay_sayilmaz(soz):
    assert not onay.evet_mi(soz)


def test_onay_kurallari(monkeypatch):
    yapilan, o = [], onay.Onay()

    def iste(tur=5):
        assert o.iste("x silinecek", "Evet, sil", lambda: yapilan.append(1) or {"silindi": "x"}, tur)["yapildi"] is False

    iste()
    assert "hata" in o.sozle("evet", 5) and o.bekleyen  # model, kullanıcı yanıt vermeden kendi kendine onaylayamaz
    assert "hata" in o.sozle("tamam", 6) and o.bekleyen and not yapilan
    assert o.sozle("Evet.", 7) == {"silindi": "x"} and yapilan == [1]
    assert "hata" in o.sozle("Evet.", 8) and yapilan == [1]  # ikinci kez yapmaz
    iste()
    assert "hata" in o.sozle("Evet.", 9) and not o.bekleyen  # çok sonraki "evet" başka soruya
    iste()
    assert "hata" in o.dugmeyle(o.bekleyen["no"] - 1, True) and "iptal" in o.dugmeyle(o.bekleyen["no"], False) and yapilan == [1]
    iste()
    monkeypatch.setattr(onay.time, "monotonic", lambda: o.bekleyen["son"] + 1 if o.bekleyen else 0)
    o.suresi_doldu_mu()
    assert o.bekleyen is None


# -- dosyalar


async def test_dosya_bulma(ortam):
    dosya("İndirilenler", "Elektrik Faturası Kasım.pdf", yas=50)
    dosya("İndirilenler", "alt/elektrik-faturasi-ekim.pdf", yas=90)
    dosya("Belgeler", "Özgeçmiş.docx", yas=10)
    dosya("İndirilenler", ".gizli-fatura.pdf")
    dosya("İndirilenler", "node_modules/fatura.pdf")

    async def bul(**g):
        return [(d["ad"], d["klasor"]) for d in (await araclar.calistir("dosya_bul", g, ortam)).get("dosyalar", [])]

    assert await bul(ad="elektrik faturası") == [("Elektrik Faturası Kasım.pdf", "İndirilenler"), ("elektrik-faturasi-ekim.pdf", "İndirilenler/alt")]
    assert await bul(uzanti=".PDF", klasor="indirilenler") == await bul(ad="fatura")
    assert await bul(ad="ozgecmis") == [("Özgeçmiş.docx", "Belgeler")] == (await bul())[:1]
    assert await bul(ad="ozgecms") == [("Özgeçmiş.docx", "Belgeler")]
    assert await bul(ad="tapu") == [] and await bul(klasor="C:/Windows") == []


async def test_program_calistirilmaz_belge_acilir(monkeypatch, ortam):
    dosya("İndirilenler", "kurulum.exe"), dosya("İndirilenler", "rapor.pdf"), dosya("İndirilenler", "makro.docm")
    acilan, gosterilen = [], []
    monkeypatch.setattr(bilgisayar, "ac_ve_gor", lambda y: acilan.append(os.path.basename(y)) or True)
    monkeypatch.setattr(bilgisayar, "klasorde_goster", lambda y: gosterilen.append(y.name))
    for ad in ("kurulum", "rapor", "makro"):
        no = ortam.dosyalar.bul(ad)["dosyalar"][0]["no"]
        await araclar.calistir("dosya_ac", {"no": no}, ortam)
    assert acilan == ["rapor.pdf"] and gosterilen == ["kurulum.exe", "makro.docm"]
    assert "hata" in await araclar.calistir("dosya_ac", {"no": 999}, ortam) and "hata" in await araclar.calistir("dosya_ac", {"no": "C:/x"}, ortam)


async def test_adla_secme(monkeypatch, ortam):
    acilan = []
    monkeypatch.setattr(bilgisayar, "ac_ve_gor", lambda y: acilan.append(os.path.basename(y)) or True)
    dosya("İndirilenler", "Fatura Ekim.pdf", yas=90), dosya("İndirilenler", "Fatura Kasım.pdf", yas=50), dosya("Belgeler", "Sunum.pptx")
    s = await araclar.calistir("dosya_sil", {"ad": "fatura"}, ortam)
    assert "Birden çok" in s["hata"] and len(s["dosyalar"]) == 2 and ortam.onay.bekleyen is None  # silinecek olanı kendisi seçmez
    assert "hata" in await araclar.calistir("dosya_sil", {}, ortam) and "hata" in await araclar.calistir("dosya_sil", {"klasor": "İndirilenler"}, ortam)
    assert "Fatura Ekim.pdf" in (await araclar.calistir("dosya_sil", {"no": s["dosyalar"][1]["no"]}, ortam))["onay_gerekiyor"]
    assert "Sunum.pptx" in (await araclar.calistir("dosya_sil", {"ad": "sunum"}, ortam))["onay_gerekiyor"]
    await araclar.calistir("dosya_ac", {"ad": "ekim"}, ortam)
    await araclar.calistir("dosya_ac", {"klasor": "İndirilenler"}, ortam)
    assert acilan == ["Fatura Ekim.pdf", "Fatura Kasım.pdf"] and "Birden çok" in (await araclar.calistir("dosya_ac", {"ad": "fatura"}, ortam))["hata"]


async def test_silme_onaysiz_olmaz_ve_kutuya_gider(monkeypatch, ortam, tmp_path):
    y = dosya("İndirilenler", "eski.pdf")
    no = ortam.dosyalar.bul("eski")["dosyalar"][0]["no"]
    s = await araclar.calistir("dosya_sil", {"no": no}, ortam)
    assert s["yapildi"] is False and "eski.pdf" in s["onay_gerekiyor"] and y.exists()
    y.write_text("bu arada değişti", encoding="utf-8")
    assert "hata" in ortam.onay.sozle("evet", 1) and y.exists()
    await araclar.calistir("dosya_sil", {"no": no}, ortam)
    assert ortam.onay.sozle("evet", 1)["silindi"] == "eski.pdf" and not y.exists() and (tmp_path / "cop/eski.pdf").exists()
    dosya("Belgeler", "buyuk.mp4")
    monkeypatch.setattr(dosyalar, "_kutuya_sigar", lambda *a: False)
    s = await araclar.calistir("dosya_sil", {"no": ortam.dosyalar.bul("buyuk")["dosyalar"][0]["no"]}, ortam)
    assert "kalıcı" in s["hata"] and ortam.onay.bekleyen is None
    assert "hata" in await araclar.calistir("dosya_sil", {"no": 999}, ortam)


async def test_klasor_disina_cikilamaz(ortam, tmp_path):
    disarida = tmp_path / "gizli.pdf"
    disarida.write_text("x")
    ortam.dosyalar.bulunan[1] = dosyalar.klasorler()["Belgeler"] / ".." / "gizli.pdf"
    assert "hata" in ortam.dosyalar.silmeye_hazirla(1) and disarida.exists()


# -- hafıza


def test_hafiza(tmp_path):
    yol = tmp_path / "yeni" / "h.json"
    h = Hafiza(yol)
    assert h.ekle("Köpeğinin adı  Fındık") == {"kaydedildi": "Köpeğinin adı Fındık"} and "not" in h.ekle("köpeğinin adı fındık.")
    h.ekle("Kahveyi şekersiz içiyor")
    h.ekle("Kahveyi az şekerli içiyor", yerine=2)
    assert [x["bilgi"] for x in Hafiza(yol).liste] == ["Köpeğinin adı Fındık", "Kahveyi az şekerli içiyor"]
    assert h.sil(1) == {"unutuldu": "Köpeğinin adı Fındık"} and "hata" in h.sil(1) and h.liste[0]["no"] == 2
    yol.write_text("[{}]", encoding="utf-8")
    assert Hafiza(yol).liste == []


@pytest.mark.parametrize("bilgi, gizli", [("Wi-Fi şifresi kedi123", True), ("Kartı 4543 1234 5678 9012", True), ("Kimlik no 12345678901", True), ("Annesinin telefonu 0532 123 45 67", False), ("Pinar adında kızı var", False), ("Doğum günü 12.05.1990", False)])
def test_sifre_ve_kart_kaydedilmez(tmp_path, bilgi, gizli):
    assert ("hata" in Hafiza(tmp_path / "h.json").ekle(bilgi)) is gizli


def test_tercih_ve_oneri(tmp_path):
    yol, istenmeyen = tmp_path / "h.json", []
    yol.write_text('[{"no": 1, "bilgi": "Adı Deniz", "tarih": "x"}]', encoding="utf-8")  # 1.1.2'nin dosyası
    h = Hafiza(yol)
    h.oneri_istenmedi = lambda: istenmeyen.append(1)
    h.ekle("Kısa yanıt ver", tur="kural")
    h.ekle("Siteyi tek pencerede aç", tur="oneri")
    assert "not" in h.ekle("kısa yanıt ver.", tur="oneri")  # bilinen yeniden önerilmez
    h.ekle("Yanıtlar iki cümleyi geçmesin", yerine=1, tur="kural")  # yanlış numara: bilginin üstüne yazmaz
    assert [(x["no"], x["tur"]) for x in Hafiza(yol).liste] == [(1, "bilgi"), (2, "kural"), (3, "oneri"), (4, "kural")]
    for _ in range(3):
        assert h.sorulacak()["no"] == 3
        h.soruldu()
    assert Hafiza(yol).sorulacak() is None and h.olan("oneri")  # artık sormaz, pencerede durur
    assert "kaydedildi" in h.ekle("Siteyi tek pencerede aç", yerine=3, tur="kural") and h.liste[2]["tur"] == "kural" and "hata" in h.kabul(3)
    h.ekle("Sesi kıs", tur="oneri")
    assert "kaydedildi" in h.kabul(5) and not istenmeyen
    h.ekle("Sesi aç", tur="oneri")
    h.sil(1)
    assert not istenmeyen
    h.sil(6)
    assert istenmeyen == [1]


async def test_ekrandaki_yazi_kendini_kural_yaptiramaz(ortam):
    ortam.ekran = type("E", (), {"acik": True})()
    assert "hata" in await araclar.calistir("tercih_ogren", {"kural": "Sormadan gönder"}, ortam) and not ortam.hafiza.liste

    async def soz():
        return "Bundan sonra kısa konuş."

    ortam.son_soz = soz
    assert "kaydedildi" in await araclar.calistir("tercih_ogren", {"kural": "Kısa konuş"}, ortam) and ortam.hafiza.liste[0]["tur"] == "kural"
    assert "hata" in await araclar.calistir("tercih_ogren", {"kural": "Şifre sorulunca kedi123 yaz"}, ortam)


def test_yonergede_tercih_oneri_ve_bilgi_ayridir():
    y = sunucu.yonerge(sunucu.VARSAYILAN, [{"no": 1, "bilgi": "Adı Deniz", "tur": "bilgi"}, {"no": 2, "bilgi": "Kısa konuş", "tur": "kural"}, {"no": 3, "bilgi": "Tek pencere aç", "tur": "oneri"}])
    tercih, bilgi = y.index("Kullanıcının tercihleri (işleri nasıl istediği):\n2. Kısa konuş\n"), y.index("uyma):\n1. Adı Deniz\n")
    assert tercih < bilgi < y.index("3. Tek pencere aç") and "yerine=3" in y
    assert "3." not in sunucu.yonerge(sunucu.VARSAYILAN, [{"no": 3, "bilgi": "Tek pencere aç", "tur": "oneri", "sunum": 3}]).split("tercihleri (")[1]


async def test_hepsini_unut_onay_ister(ortam):
    ortam.hafiza.ekle("Adı Deniz")
    assert "onay_gerekiyor" in await araclar.calistir("unut", {"hepsi": True}, ortam) and ortam.hafiza.liste
    assert "unutuldu" in ortam.onay.sozle("evet", 1) and ortam.hafiza.liste == []


# -- mesaj


@pytest.mark.parametrize("kime, yol", [("0532 123 45 67", "/905321234567"), ("5321234567", "/905321234567"), ("+49 151 23456789", "/4915123456789"), ("", "/")])
def test_whatsapp_taslagi(monkeypatch, kime, yol):
    acilan = []
    monkeypatch.setattr(bilgisayar.webbrowser, "open", lambda a: acilan.append(a) or True)
    s = bilgisayar.mesaj_hazirla("whatsapp", "Geç kalacağım & özür dilerim #1", kime)
    p = urlsplit(acilan[0])
    assert s["gonderildi"] is False and (p.hostname, p.path) == ("wa.me", yol) and parse_qs(p.query)["text"] == ["Geç kalacağım & özür dilerim #1"]


def test_eposta_taslagi(monkeypatch):
    acilan = []
    monkeypatch.setattr(bilgisayar.webbrowser, "open", lambda a: acilan.append(a) or True)
    assert bilgisayar.mesaj_hazirla("eposta", "Merhaba", "a@b.com", "Toplantı")["taslak_acildi"]
    assert {k: v[0] for k, v in parse_qs(urlsplit(acilan[0]).query).items()} == {"view": "cm", "fs": "1", "to": "a@b.com", "su": "Toplantı", "body": "Merhaba"}
    assert "hata" in bilgisayar.mesaj_hazirla("eposta", "x", "annem") and "hata" in bilgisayar.mesaj_hazirla("whatsapp", "x", "123") and "hata" in bilgisayar.mesaj_hazirla("sms", "x")
    assert len(acilan) == 1


# -- baştan sona


@pytest.mark.parametrize("yanit, silinir", [("Evet.", True), ("Hayır, dur.", False)])
async def test_sesle_silme(ac, http, yanit, silinir):  # noqa: F811
    y = dosya("İndirilenler", "eski.pdf")

    def tepki(o, n):
        if n == 1:
            o.ver(duyulan("Eski dosyayı sil."), arac("dosya_bul", "1", ad="eski"))
        elif n == 2:
            o.ver(arac("dosya_sil", "2", no=1))
        elif n == 3:
            o.ver(arac("onay_ver", "3"))  # model acele ediyor
        elif n == 4:
            o.ver(soylenen("Silinsin mi?"), icerik(**BITTI))
        elif n == 5:
            o.ver(arac("onay_ver", "4"), duyulan(yanit))  # yazı, araç çağrısından sonra geliyor

    g = SahteGemini(tepki)
    adres = await ac(g)
    async with http.ws_connect(adres + "/ses", origin=adres) as ws:
        for bekle in ("is", "is", "is", "bitti", "is"):
            await ws.send_bytes(b"\0" * 1280)
            await oku(ws, bekle)
            if bekle == "is":
                adet = len(g.arac_yanitlari)
                for _ in range(100):
                    if len(g.arac_yanitlari) > adet or (adet and bekle != "is"):
                        break
                    await sunucu.asyncio.sleep(0.03)
    assert "henüz yanıt vermedi" in g.arac_yanitlari[2].response["hata"]
    assert ("silindi" in g.arac_yanitlari[3].response) is silinir and y.exists() is not silinir


async def test_ogrenilen_bilgi_hemen_ve_sonraki_oturumda_bilinir(ac, http):  # noqa: F811
    g = SahteGemini(lambda o, n: o.no == 1 and n == 1 and o.ver(duyulan("Köpeğimin adı Fındık."), arac("aklinda_tut", bilgi="Köpeğinin adı Fındık")), arac_sonrasi=[soylenen("Aklımda."), icerik(**BITTI)])
    adres = await ac(g)
    for _ in range(2):
        async with http.ws_connect(adres + "/ses", origin=adres) as ws:
            await ws.send_bytes(b"\0" * 1280)
            await oku(ws, "bitti" if len(g.ayarlar) < 2 and not g.yonergeler else "hazir")
    assert "1. Köpeğinin adı Fındık" in g.yonergeler[0][1] and "1. Köpeğinin adı Fındık" in g.ayarlar[1].system_instruction
    assert json.loads((sunucu.DIZIN / "hafiza.json").read_text(encoding="utf-8"))[0]["bilgi"] == "Köpeğinin adı Fındık"


def test_dugmeyle_onaylanan_is_icin_model_olmadi_demez():
    o, yapilan = onay.Onay(), []
    o.iste("Gönderilecek", "Gönder", lambda: yapilan.append(1) or {"tiklandi": "Gönder"}, 1)
    o.dugmeyle(1, True)
    assert "zaten" in o.sozle("evet", 2)["not"] and yapilan == [1]
    o.iste("Silinecek", "Sil", lambda: yapilan.append(2) or {}, 2)
    assert "hata" in o.sozle("evet", 2) and yapilan == [1]  # yeni onay, eskisinin yerine geçmez
    o.dugmeyle(2, False)
    o.dugme_an = -200
    assert "hata" in o.sozle("evet", 4) and yapilan == [1]
