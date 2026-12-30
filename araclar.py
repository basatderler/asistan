"""Asistanın gerçek işleri. Her araç {"..."} döndürür; olmazsa {"hata": ...} döner, asla uydurmaz."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

import aiohttp
import bilgisayar
from ddgs import DDGS
from dosyalar import YARIDA, Dosyalar
from ekran import KAPALI, EkranYok
from google.genai import types
from hafiza import Hafiza, gizli_mi
from hatirlatici import GUNLER, TEKRARLAR, Hatirlaticilar
from onay import Onay, bitince, kapat_dendi_mi, kapatma_yaniti_mi
from pencere import PencereYok

log = logging.getLogger("asistan")

HAVA = {
    0: "açık", 1: "az bulutlu", 2: "parçalı bulutlu", 3: "kapalı", 45: "sisli", 48: "kırağılı sis", 51: "hafif çisenti", 53: "çisenti", 55: "yoğun çisenti",
    56: "donan çisenti", 57: "donan çisenti", 61: "hafif yağmurlu", 63: "yağmurlu", 65: "kuvvetli yağmurlu", 66: "donan yağmur", 67: "donan yağmur", 71: "hafif kar yağışlı",
    73: "kar yağışlı", 75: "yoğun kar yağışlı", 77: "kar taneli", 80: "hafif sağanak", 81: "sağanak yağışlı", 82: "şiddetli sağanak", 85: "hafif kar sağanağı", 86: "kar sağanağı",
    95: "gök gürültülü fırtına", 96: "dolulu fırtına", 99: "dolulu fırtına",
}  # fmt: skip


# Vikipedi kendini tanıtmayan programlara 403 veriyor
TANITIM = {"User-Agent": "sesli-asistan/1.0"}


async def _json(adres: str, **sorgu: object) -> dict:
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6), headers=TANITIM) as s, s.get(adres, params=sorgu) as r:
        r.raise_for_status()
        return await r.json()


async def hava_durumu(sehir: str) -> dict:
    yerler = (await _json("https://geocoding-api.open-meteo.com/v1/search", name=sehir, count=5, language="tr")).get("results") or []
    if not yerler:
        return {"hata": f"{sehir} adlı yer bulunamadı."}
    yer = max(yerler, key=lambda y: y.get("population") or 0)
    h = await _json(
        "https://api.open-meteo.com/v1/forecast", latitude=yer["latitude"], longitude=yer["longitude"], timezone="auto", forecast_days=7,
        current="temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
        daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
    )  # fmt: skip
    simdi, g = h["current"], h["daily"]
    gunler = [
        {"gun": f"{('bugün', 'yarın')[i] if i < 2 else GUNLER[datetime.fromisoformat(t).weekday()]} ({t})", "hava": HAVA.get(g["weather_code"][i], "bilinmiyor"),
         "en_dusuk": g["temperature_2m_min"][i], "en_yuksek": g["temperature_2m_max"][i], "yagis_ihtimali_yuzde": g["precipitation_probability_max"][i]}
        for i, t in enumerate(g["time"])
    ]  # fmt: skip
    return {
        "yer": ", ".join(dict.fromkeys(filter(None, (yer["name"], yer.get("admin1"), yer.get("country"))))),
        "simdi": {"derece": simdi["temperature_2m"], "hissedilen": simdi["apparent_temperature"], "hava": HAVA.get(simdi["weather_code"], "bilinmiyor"), "ruzgar_km_saat": simdi["wind_speed_10m"]},
        "gunler": gunler,
    }


async def doviz_kuru(birim: str) -> dict:
    birim = birim.strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", birim):
        return {"hata": "Para birimi anlaşılamadı."}
    k = await _json(f"https://open.er-api.com/v6/latest/{birim}")
    if "TRY" not in k.get("rates", {}):
        return {"hata": f"{birim} için kur bulunamadı."}
    guncel = datetime.fromtimestamp(k["time_last_update_unix"])
    # Servis, kaynağın adının gösterilmesini istiyor
    kaynak = [{"baslik": "Rates By Exchange Rate API", "adres": "https://www.exchangerate-api.com"}]
    kur = k["rates"]["TRY"]
    adet = 1 if kur >= 0.1 else 100 if kur >= 0.01 else 1000  # zayıf paranın bir birimi 0,00 görünürdü
    cok = {"kac_birim": adet} if adet > 1 else {}
    return {"birim": birim, **cok, "turk_lirasi": round(kur * adet, 2), "guncelleme": f"{guncel:%d.%m.%Y %H:%M}", "not": "Günde bir güncellenir, anlık değildir." + (f" Tutar {adet} {birim} içindir, öyle söyle." if cok else ""), "sonuclar": kaynak}


def _ara(tur: str, sorgu: str) -> list[dict]:
    return getattr(DDGS(timeout=4), tur)(sorgu, region="tr-tr", max_results=8)


async def _haberler(sorgu: str) -> list[dict]:
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=4)) as s, s.get("https://news.google.com/rss/search", params={"q": sorgu, "hl": "tr", "gl": "TR", "ceid": "TR:tr"}) as r:
        r.raise_for_status()
        kok = ElementTree.fromstring(await r.text())
    haberler = [{"title": i.findtext("title", ""), "body": "", "date": parsedate_to_datetime(i.findtext("pubDate")).isoformat(), "url": i.findtext("link", "")} for i in kok.iter("item") if i.findtext("pubDate")]
    return sorted(haberler[:30], key=lambda h: h["date"], reverse=True)[:10]


async def _vikipedi(sorgu: str) -> list[dict]:
    j = await _json("https://tr.wikipedia.org/w/api.php", action="query", generator="search", gsrsearch=sorgu, gsrlimit=2, prop="extracts", exintro=1, explaintext=1, exsentences=3, format="json")
    return [{"title": s["title"], "body": s.get("extract", ""), "url": f"https://tr.wikipedia.org/?curid={s['pageid']}"} for s in j.get("query", {}).get("pages", {}).values() if s.get("extract")]


async def _dene(is_) -> list[dict]:
    try:
        return await is_
    except Exception as e:
        log.info("Arama kaynağı yanıt vermedi: %s: %s", type(e).__name__, str(e)[:120])
        return []


async def internette_ara(sorgu: str, haber: bool = False) -> dict:
    """Arama motorları anahtarsız istekleri ara sıra reddediyor: yedek, beklemeden devreye girer."""
    if haber:
        s = await _dene(_haberler(sorgu)) or await _dene(asyncio.to_thread(_ara, "news", sorgu))
    else:
        asil = asyncio.create_task(_dene(asyncio.to_thread(_ara, "text", sorgu)))
        await asyncio.wait({asil}, timeout=1.8)
        if not (asil.done() and asil.result()):
            viki, haberler = await asyncio.gather(_dene(_vikipedi(sorgu)), _dene(_haberler(sorgu)))
            yedek = viki + haberler[:4]
            if not asil.done() and not yedek:
                await asil
            s = (asil.result() if asil.done() else []) or yedek
        else:
            s = asil.result()
    if not s:
        return {"hata": "Aramada sonuç çıkmadı."}
    return {"sonuclar": [{"baslik": x["title"][:160], "ozet": x["body"][:400], "tarih": x.get("date", "")[:16], "adres": x.get("href") or x.get("url") or ""} for x in s]}


def _tanim(ad: str, aciklama: str, alanlar: dict, zorunlu: tuple = ()) -> types.FunctionDeclaration:
    # BLOCKING: sonuç gelmeden yanıt uydurmasın. Ekran araçlarında yanıt sessiz verilir, ardından yeni görüntü gider
    sema = {"type": "object", "properties": alanlar, "required": list(zorunlu)} if alanlar else None
    return types.FunctionDeclaration(name=ad, description=aciklama, parameters_json_schema=sema, behavior=types.Behavior.NON_BLOCKING if ad in SESSIZ else types.Behavior.BLOCKING)


EKRAN = ("ekran_ac", "tikla", "yaz", "tus", "kaydir", "surukle", "bekle")  # sonucu ancak yeni ekran görüntüsünde belli olanlar
SESSIZ = (*EKRAN, "ekran_kapat")  # yanıtı modeli konuşturmadan verilebilenler
ACAN = ("uygulama_ac", "site_ac", "dosya_ac")
EKRANI_DEGISTIREN = (*EKRAN, *ACAN, "onay_ver", "pencere_kapat")
_KOOR = {"x": {"type": "integer", "description": "0-1000, soldan sağa"}, "y": {"type": "integer", "description": "0-1000, yukarıdan aşağı"}}
_DOSYA = {
    "ad": {"type": "string", "description": "Dosya adından kelimeler, eksiz: elektrik fatura"},
    "klasor": {"type": "string", "enum": ["Masaüstü", "Belgeler", "İndirilenler", "Resimler", "Videolar", "Müzik"], "description": "Yalnızca kullanıcı söylediyse"},
    "uzanti": {"type": "string", "description": "pdf, docx, jpg gibi; söylenmediyse boş"},
}
_DOSYA_NO = {"type": "integer", "description": "Yalnızca birden çok dosya bulunduysa, listeden seçilenin numarası"}

TANIMLAR = types.Tool(function_declarations=[
    _tanim("hava_durumu", "Şu anki hava ve 7 günlük tahmin. Hava, yağmur, kar, sıcaklık sorulunca HER ZAMAN bunu çağır.",
           {"sehir": {"type": "string", "description": "Şehir veya ilçe adı. Kullanıcı yer söylemediyse boş bırak."}}),
    _tanim("internette_ara", "İnternette arar. Fiyat, haber, skor, etkinlik, çalışma saati gibi değişen veya emin olmadığın her bilgi için çağır.",
           {"sorgu": {"type": "string", "description": "Kısa, Türkçe arama sorgusu"}, "haber": {"type": "boolean", "description": "Güncel haber isteniyorsa true"}}, ("sorgu",)),
    _tanim("doviz_kuru", "Bir para biriminin Türk lirası karşılığı. Dolar, euro, sterlin gibi kurlar sorulunca bunu çağır.",
           {"birim": {"type": "string", "description": "Üç harfli kod: USD, EUR, GBP..."}}, ("birim",)),
    _tanim("saat", "Şu anki tarih, gün ve saat. Saat veya tarih sorulunca çağır.", {}),
    _tanim("uygulama_ac", "Bilgisayarda yüklü bir uygulamayı açar.", {"ad": {"type": "string", "description": "Uygulamanın kullanıcının söylediği adı, eksiz: Hesap Makinesi, Not Defteri, Chrome"}}, ("ad",)),
    _tanim("pencere_kapat", "Açık bir pencereyi veya uygulamayı kapatır; PowerShell ve sistem araçları dahil her pencerede çalışır. YALNIZCA kullanıcı kapatmanı isteyince ('kapat', 'kapatır mısın', 'çık') çağır, o zaman ekranı açma. Bir pencereye yazman, orada bir şey yapman istenirse veya sözü tam anlamadıysan ASLA çağırma: içindeki iş kaybolur.",
           {"ad": {"type": "string", "description": "Uygulamanın veya pencerenin adı, eksiz: Chrome, PowerShell. 'Bu pencereyi kapat' denirse boş bırak: en öndeki kapanır"},
            "no": {"type": "integer", "description": "Yalnızca önceki yanıtta seçenekler geldiyse, seçilenin numarası"}, "hepsi": {"type": "boolean", "description": "Yalnızca kullanıcı hepsini istediyse true. ad boşsa bütün pencereler"}}),
    _tanim("site_ac", "Tarayıcıda bir web sitesi açar. YouTube, Gmail, Instagram, WhatsApp gibi hizmetler için de bunu kullan.",
           {"adres": {"type": "string", "description": "Tam adres. Sitede arama istenirse arama sayfasının adresi: https://www.youtube.com/results?search_query=..."}}, ("adres",)),
    _tanim("bilgisayar_sesi", "Bilgisayarın hoparlör düzeyi. 'Sesi kıs', 'sesi aç', 'sesi yüzde 30 yap' gibi isteklerde çağır.",
           {"islem": {"type": "string", "enum": ["ayarla", "artir", "azalt", "sustur", "sesi_ac", "oku"], "description": "sesi_ac: susturmayı kaldırır"},
            "yuzde": {"type": "number", "description": "ayarla: yeni düzey. artir/azalt: ne kadar değişeceği, söylenmediyse boş bırak"}}, ("islem",)),
    _tanim("hatirlatici_kur", "Tek seferlik veya tekrarlayan hatırlatıcı ya da alarm kurar. Saatin sabah mı akşam mı olduğu belirsizse önce sor.",
           {"metin": {"type": "string", "description": "Neyin hatırlatılacağı, kısa: Çayın altını kapat"}, "alarm": {"type": "boolean", "description": "Uyandırma veya alarm isteniyorsa true"},
            "dakika_sonra": {"type": "number", "description": "'10 dakika sonra' gibi isteklerde. tekrar ile kullanılmaz"}, "saat": {"type": "string", "description": "24 saat biçiminde SS:DD, ör. 07:00"},
            "gun": {"type": "string", "description": "bugün, yarın, gün adı (Cuma) veya YYYY-AA-GG. Söylenmediyse boş bırak"},
            "tekrar": {"type": "string", "enum": [*TEKRARLAR], "description": "Yalnızca yinelenmesi istenince, saat ile. 'Her sabah 7'de uyandır': her_gun. 'Hafta içi': hafta_ici. 'Her Salı': her_hafta, gun=Salı. 'Her ayın 15'inde': her_ay, gun=ayın 15'i olan bir tarih (31'i veya ayın son günü için 31 çeken bir ay). Haftalık ve aylıkta gün söylenmediyse sor"}}, ("metin",)),
    _tanim("hatirlatici_listele", "Kurulu hatırlatıcı ve alarmları verir.", {}),
    _tanim("hatirlatici_sil", "Çalan alarmı susturur veya bir hatırlatıcıyı siler. Çalan tekrarlıyorsa yalnızca bu seferlik susar, sonraki zamanında yine çalar. Tekrarlayanın tek bir gününü atlayamazsın, istenirse söyle.",
           {"no": {"type": "integer", "description": "hatirlatici_listele'den gelen no. Çalanı susturmak için ('sustur', 'kapat', 'tamam') boş bırak"},
            "tamamen": {"type": "boolean", "description": "Tekrarlayanı silmek için gerekir. Yalnızca bir daha hiç çalmaması istenirse true: 'bunu bir daha çalma', 'her sabahki alarmı kaldır'"}}),
    _tanim("aklinda_tut", "Kullanıcı hakkında kalıcı bir bilgiyi hafızana yazar. 'Aklında tut', 'unutma' denince veya kullanıcı kendisi hakkında kalıcı bir şey söyleyince (adı, yakınları, evcil hayvanı, alışkanlığı, tercihi) çağır. Hatırlatıcı değildir.",
           {"bilgi": {"type": "string", "description": "Tek cümle, üçüncü kişiyle: Köpeğinin adı Fındık"}, "yerine": {"type": "integer", "description": "Bildiklerinden biri değiştiyse onun numarası"}}, ("bilgi",)),
    _tanim("tercih_ogren", "Kullanıcının bir işi NASIL istediğini kalıcı kural olarak yazar; bundan sonra hep uyarsın. Yaptığını veya konuşma biçimini düzeltince ('öyle değil, önce şunu yap', 'bunu sormadan yap', 'daha kısa söyle') ve 'hep', 'bundan sonra', 'bir daha yapma' denince çağır. Yalnız o anki işe özel istekte (bu seferki renk, boy, yer, yeniden deneme) çağırma. Kullanıcı hakkındaki bilgi için aklinda_tut kullan.",
           {"kural": {"type": "string", "description": "Tek cümle, sana emir; hangi durumda geçerli olduğu ve ne yapılacağı: Paint'te renk değiştirmeden önce çizilen şeklin seçimini kaldır"}, "yerine": {"type": "integer", "description": "Var olan bir tercih değiştiyse veya önerdiğin alışkanlık onaylandıysa onun numarası"}}, ("kural",)),
    _tanim("unut", "Hafızandaki bir bilgiyi, tercihi, öneriyi veya hepsini siler.", {"no": {"type": "integer", "description": "Bildiklerin, tercihler veya öneri listesindeki numara"}, "hepsi": {"type": "boolean", "description": "Yalnızca her şeyi unutman istenirse true"}}),
    _tanim("dosya_bul", "Masaüstü, Belgeler, İndirilenler, Resimler, Videolar ve Müzik klasörlerinde dosya arar; en yenisi başta. Yalnızca 'hangi dosya', 'nerede' gibi sorularda çağır.", _DOSYA),
    _tanim("dosya_ac", "Bir dosyayı adıyla bulup açar; eski Office dosyalarında (doc, xls, ppt, rtf) önce onay ister. Son dosya istenirse ad'ı boş bırak.", {**_DOSYA, "no": _DOSYA_NO}),
    _tanim("dosya_sil", "Bir dosyayı adıyla bulur ve silmek için onay başlatır; kendisi silmez. Silme istenince kendin sormadan HEMEN bunu çağır, soruyu bunun sonucundan sonra sor.", {**_DOSYA, "no": _DOSYA_NO}),
    _tanim("onay_ver", "Bekleyen işlemi yapar. Yalnızca sen sorduktan sonra kullanıcı 'evet' veya 'onaylıyorum' derse çağır.", {}),
    _tanim("onay_iptal", "Bekleyen işlemden vazgeçer. Kullanıcı hayır, vazgeç, dur derse çağır.", {}),
    _tanim("mesaj_hazirla", "WhatsApp mesajını veya e-postayı yazılmış halde tarayıcıda açar. Göndermez, Gönder'e kullanıcı basar. Numarayı veya adresi bilmiyorsan sorma, kime alanını boş bırakıp yine çağır: kişiyi kullanıcı açılan sayfada seçer.",
           {"kanal": {"type": "string", "enum": ["whatsapp", "eposta"]}, "metin": {"type": "string", "description": "Kullanıcının ağzından, gönderilecek tam metin"},
            "kime": {"type": "string", "description": "Telefon numarası veya e-posta adresi, yalnızca biliyorsan. Asla uydurma; bilmiyorsan boş bırak"}, "konu": {"type": "string", "description": "E-posta konusu"}}, ("kanal", "metin")),
    _tanim("asistan_ayari", "Senin kendi sesini, konuşma tempoyu kullanıcının kayıtlı şehrini veya 'Asistan' denince uyanma özelliğini değiştirir. 'Yavaş konuş', 'kadın sesiyle konuş', 'adını söyleyince uyanma' gibi isteklerde çağır.",
           {"ses": {"type": "string", "enum": ["Charon", "Orus", "Puck", "Kore", "Aoede"], "description": "Erkek: Charon tok, Orus net, Puck neşeli. Kadın: Kore net, Aoede sıcak"},
            "tempo": {"type": "string", "enum": ["canli", "normal", "yavas"]}, "sehir": {"type": "string"}, "uyandirma": {"type": "string", "enum": ["acik", "kapali"], "description": "Uyandırma sözü"}}),
    _tanim("asistan_penceresi", "Senin kendi pencereni (yazışma, ayarlar, hafıza listesi) gösterir veya gizler: 'pencereni aç', 'ayarlarını göster', 'pencereni kapat'. Gizliyken de çalışırsın. Tamamen kapatılman istenirse pencereyi göster ve en alttaki 'Tamamen kapat' düğmesini söyle.",
           {"goster": {"type": "boolean", "description": "true gösterir, false gizler"}}, ("goster",)),
    _tanim("ekran_ac", "Kullanıcının ekranını görmeni ve fareyle klavyeyi kullanmanı sağlar. Açık bir uygulamada veya sayfada tıklama, yazma, form doldurma, ayar değiştirme istenince ya da 'ekranımda ne var', 'buna bak' denince çağır. Hazır bir aracın olan işlerde (uygulama veya site açma, ses, dosya, hatırlatıcı) çağırma.", {}),
    _tanim("tikla", "Ekranda bir noktaya tıklar.", {**_KOOR, "hedef": {"type": "string", "description": "Tıklanan şeyin ekranda yazan adı; yazısı yoksa üzerine gelince çıkan adı: Dikdörtgen, Oval, Kaydet"}, "tur": {"type": "string", "enum": ["sol", "cift", "sag"], "description": "Söylenmezse sol. Masaüstü simgesi ve dosya açmak için cift"}}, ("x", "y", "hedef")),
    _tanim("yaz", "Yazı kutusuna yazar. Kutu odakta değilse x ve y ver, önce oraya tıklar.", {**_KOOR, "metin": {"type": "string", "description": "Yazılacak tam metin"}, "yerine": {"type": "boolean", "description": "Kutudaki eski yazı silinip yenisi yazılacaksa true"}}, ("metin",)),
    _tanim("tus", "Klavyede bir tuşa veya birleşime basar.", {"tuslar": {"type": "string", "description": "enter, tab, esc, bosluk, backspace, delete, home, end, pageup, pagedown, yukari, asagi, sol, sag, f5, ctrl+s, alt+f4 gibi"}}, ("tuslar",)),
    _tanim("kaydir", "Verilen noktadaki sayfayı veya listeyi kaydırır.", {**_KOOR, "yon": {"type": "string", "enum": ["asagi", "yukari"]}, "adet": {"type": "integer", "description": "Fare tekerleğinin kaç diş döneceği, 1-20. Söylenmezse 5"}}, ("x", "y", "yon")),
    _tanim("surukle", "Bir şeyi tutup başka yere bırakır veya fareyle çizer. Bitişi x2 ve y2 ile ya da sag_px ve asagi_px ile ver.", {**_KOOR, "x2": {"type": "integer", "description": "Bırakılacak yer, 0-1000"}, "y2": {"type": "integer", "description": "Bırakılacak yer, 0-1000"},
            "sag_px": {"type": "integer", "description": "x2 yerine: kaç piksel sağa, sola ise eksi. Kare ve dairede asagi_px ile aynı sayı"}, "asagi_px": {"type": "integer", "description": "y2 yerine: kaç piksel aşağı, yukarı ise eksi"},
            "hedef": {"type": "string", "description": "Neyin nereye sürüklendiği veya ne çizildiği"}}, ("x", "y", "hedef")),
    _tanim("bekle", "Sayfa veya uygulama hâlâ yükleniyorsa bekler, sonra yeni görüntü gelir.", {"saniye": {"type": "number", "description": "En çok 5"}}),
    _tanim("ekran_kapat", "Ekranı görmeyi bırakır; bekleyen ekran onayı da düşer. Ekrandaki iş bitince veya kullanıcı bırakmanı isteyince çağır.", {}),
])  # fmt: skip
YAPARKEN = {
    "hava_durumu": "Hava durumuna bakıyorum", "internette_ara": "İnternette arıyorum", "doviz_kuru": "Kura bakıyorum", "saat": "Saate bakıyorum",
    "uygulama_ac": "Uygulamayı açıyorum", "pencere_kapat": "Pencereyi kapatıyorum", "site_ac": "Siteyi açıyorum", "bilgisayar_sesi": "Sesi ayarlıyorum", "hatirlatici_kur": "Hatırlatıcıyı kuruyorum",
    "hatirlatici_listele": "Hatırlatıcılara bakıyorum", "hatirlatici_sil": "Hatırlatıcıyı kapatıyorum", "asistan_ayari": "Ayarımı değiştiriyorum",
    "aklinda_tut": "Aklıma yazıyorum", "tercih_ogren": "Böyle istediğinizi not ediyorum", "unut": "Hafızama bakıyorum", "dosya_bul": "Dosyalara bakıyorum", "dosya_ac": "Dosyayı açıyorum", "dosya_sil": "Onayınızı bekliyorum",
    "onay_ver": "Onayı kontrol ediyorum", "onay_iptal": "Vazgeçiyorum", "mesaj_hazirla": "Mesajı hazırlıyorum",
    "asistan_penceresi": "Penceremi ayarlıyorum", "ekran_ac": "Ekranınıza bakıyorum", "yaz": "Yazıyorum", "kaydir": "Kaydırıyorum", "surukle": "Sürüklüyorum", "bekle": "Açılmasını bekliyorum",
    "ekran_kapat": "Ekrana bakmayı bıraktım",
}  # fmt: skip


def yaparken(ad: str, g: dict) -> str:
    if ad == "tikla" and (hedef := str(g.get("hedef") or "").strip()[:40]):
        return f"“{hedef}” öğesine tıklıyorum"
    return f"{str(g.get('tuslar'))[:20]} tuşuna basıyorum" if ad == "tus" else YAPARKEN.get(ad, "Bakıyorum")


async def _dis_yok() -> None: ...


@dataclass
class Ortam:
    """Araçların asistanın kendisinden ihtiyaç duydukları."""

    sehir: str
    hatirlaticilar: Hatirlaticilar
    ayar_degistir: Callable[[dict], Awaitable[dict]]
    hafiza: Hafiza
    onay: Onay
    dosyalar: Dosyalar
    tur: int  # kaçıncı konuşma turu: onay, sorulduğu turda verilemez
    son_soz: Callable[[], Awaitable[str]]  # kullanıcının bu turda söylediği
    pencere: PencereYok = field(default_factory=PencereYok)
    ekran: EkranYok = field(default_factory=EkranYok)
    ekran_izni: bool = False  # kullanıcı penceredeki ayardan verir
    onceki_soz: str = ""  # bu turdan önce söylediği son söz
    soru: str = ""  # asistanın, kullanıcının bu sözünden hemen önce söylediği
    # Kullanıcının son sözünden beri modele arama sonucu veya ekran görüntüsü geldiyse aramada çıkan adresler, gelmediyse None
    dis: Callable[[], Awaitable[list[str] | None]] = _dis_yok
    gosterilen: tuple | None = None  # telefonda işaretlenen yer


def _no(deger: object) -> int | None:
    return int(s) if (s := _sayi(deger)) is not None else None


def _sayi(deger: object) -> float | None:
    return float(deger) if isinstance(deger, int | float) and not isinstance(deger, bool) else None


OKUNAMADI = {"hata": "Kayıtlar şu an diskten okunamıyor, hiçbir şey yapılmadı. Kullanıcıya bunu söyle; kayıt yok deme, biraz sonra yeniden istesin."}


def uyku_uyarisi(h: Hatirlaticilar, no: int) -> dict:
    an = next(datetime.fromisoformat(x["zaman"]) for x in h.liste if x["no"] == no)
    if not (sn := bilgisayar.uyku_sn()) or (an - datetime.now()).total_seconds() <= sn:
        return {}
    return {"uyari": f"Bu bilgisayar {max(1, round(sn / 60))} dakika kullanılmayınca uykuya geçiyor. Uykudayken çalmaz, uyanınca çalar: bunu bu konuşmada bir kez, kısaca söyle."}


_SEHIR = re.compile(r"[^\W\d_]+((, ?(?=[A-ZÇĞİÖŞÜ])|[ '’-])[^\W\d_]+){0,3}")  # "Kadıköy, İstanbul" da olur


def sehir_adi(metin: str) -> str:
    """Şehir yönergeye girer: yalnızca bir ad olabilir. Uygun değilse boş."""
    metin = metin.strip()
    return metin if len(metin) <= 40 and _SEHIR.fullmatch(metin) else ""


async def _hafizaya(metin: str, yerine: int | None, tur: str, o: Ortam) -> dict:
    """Dışarıdan gelen bir metin kendini kalıcı yaptıramasın: kullanıcı ondan sonra konuşmadıysa onay istenir."""
    metin = " ".join(metin.split())
    ekle = lambda: o.hafiza.ekle(metin, yerine, tur)  # noqa: E731
    if not metin or gizli_mi(metin) or await o.dis() is None:
        return ekle()
    eski = next((h["bilgi"] for h in o.hafiza.liste if h["no"] == yerine), "")
    return o.onay.iste(f"Hafızama {f'“{eski}” yerine ' if eski else ''}şu yazılacak: “{metin}”", "Evet, kaydet", ekle, o.tur)


async def ekranda(ad: str, g: dict, o: Ortam) -> dict:
    e, metin = o.ekran, lambda k, sinir=80: str(g.get(k) or "").strip()[:sinir]
    if ad == "ekran_kapat":
        ozet = {"yapilan": e.yapilan[-12:], "olmayan": e.olmayan[-6:], "not": "Gerçekten olanlar yalnızca yapilan listesinde. İstenen iş orada yoksa bitmedi: ekran_ac ile sürdür ya da olmadığını söyle, “yaptım” deme."} if e.yapilan or e.olmayan else {}
        e.kapat()
        o.onay.dusur(yalniz_ekran=True)
        return {"ekran": "kapandı", **ozet}
    if not o.ekran_izni:
        e.kapat()
        return {"hata": "Ekranı kullanma izni kapalı. Kullanıcıya bunu penceredeki “Ekranımı görüp kullanabilsin” seçeneğinden açabileceğini söyle. İzni sen açamazsın."}
    if ad == "ekran_ac":
        return await asyncio.wrap_future(e.havuz.submit(e.ac)) if e.havuz else e.ac()
    if not e.acik:
        return {"hata": e.durdu or KAPALI}
    o.onay.suresi_doldu_mu()
    if o.onay.goster():  # bekle de olmaz: her yeni görüntü bir tur açar, kullanıcının "evet"i eskir
        return {"hata": "Onay bekliyor; önce kullanıcının yanıtını al ya da onay_iptal çağır. Bu işlem yapılmadı."}
    x, y, x2, y2 = (_sayi(g.get(k)) for k in ("x", "y", "x2", "y2"))
    match ad:
        case "tikla" if None not in (x, y):
            is_ = (e.tikla, x, y, metin("hedef"), metin("tur") if g.get("tur") in ("cift", "sag") else "sol", o.gosterilen)
        case "yaz" if str(g.get("metin") or ""):
            is_ = (e.yaz, str(g["metin"])[:2000], x, y, g.get("yerine") is True)
        case "tus":
            is_ = (e.tus, metin("tuslar", 40))
        case "kaydir" if None not in (x, y):
            is_ = (e.kaydir, x, y, metin("yon"), _no(g.get("adet")) or 5)
        case "surukle" if None not in (x, y, x2, y2):
            is_ = (e.surukle, x, y, x2, y2, metin("hedef"))
        case "bekle":
            is_ = (e.bekle, _sayi(g.get("saniye")) or 1.0)
        case _:
            return {"hata": "Koordinat veya bilgi eksik."}

    def kaydet(h: dict) -> dict:
        """Olanı ekran_kapat özetine yazar."""
        olmadi = h.get("hata") or h.get("yapilmadi")
        (e.olmayan if olmadi else e.yapilan).append(f"{ad}: {str(h.get('tiklandi') or metin('hedef') or metin('tuslar') or metin('metin', 40) or metin('yon'))[:60]}{f' ({olmadi[:80]})' if olmadi else ''}")
        return h

    h = await asyncio.wrap_future(e.havuz.submit(*is_))
    if "yap" not in h:
        return h if ad == "bekle" else kaydet(h)
    s = o.onay.iste(h["ozet"], h["dugme"], lambda: asyncio.to_thread(lambda: kaydet(h["yap"]())), o.tur, ekran=True)
    return {**s, "not": f"{s['not']} {h['not']}"} if "not" in h else s


async def calistir(ad: str, g: dict, o: Ortam) -> dict:
    metin = lambda k, sinir=200: str(g.get(k) or "").strip()[:sinir]  # noqa: E731
    try:
        async with asyncio.timeout(20 if ad in (*EKRAN, "onay_ver") else 12):
            match ad:
                case "ekran_ac" | "tikla" | "yaz" | "tus" | "kaydir" | "surukle" | "bekle" | "ekran_kapat":
                    return await ekranda(ad, g, o)
                case "hava_durumu":
                    return await hava_durumu(metin("sehir", 80) or o.sehir)
                case "doviz_kuru":
                    return await doviz_kuru(metin("birim"))
                case "internette_ara" if metin("sorgu"):
                    return await internette_ara(metin("sorgu"), g.get("haber") is True)
                case "saat":
                    s = datetime.now()
                    return {"saat": f"{s:%H:%M}", "tarih": f"{s:%d.%m.%Y}", "gun": GUNLER[s.weekday()]}
                case "uygulama_ac" if metin("ad"):
                    return await asyncio.to_thread(bilgisayar.uygulama_ac, metin("ad", 80))
                case "pencere_kapat":
                    if g.get("no") is not None and _no(g["no"]) is None:
                        return {"hata": "Pencere numarası geçersiz. Pencereyi adıyla kapat."}
                    if g.get("no") is None and not kapat_dendi_mi(soz := await o.son_soz(), o.onceki_soz, g.get("hepsi") is True):
                        if not kapatma_yaniti_mi(soz, o.soru):
                            return {"hata": "Kullanıcının sözünde 'kapat' duyulmadı, hiçbir pencere kapatılmadı. Başka bir şey istediyse onu yap veya yapamadığını söyle; kapatmak istiyorsa 'kapat' demesini iste."}
                        if not metin("ad"):  # "en öndeki", bütün pencerelerin değil sorulanların öndekidir
                            return {"hata": "Hangi pencere olduğu belli değil, hiçbiri kapatılmadı. Seçenekler geldiyse seçilenin no'suyla, gelmediyse adıyla hemen yeniden çağır; kullanıcıya yeniden sorma."}
                    h = await asyncio.to_thread(bilgisayar.pencere_kapat, metin("ad", 80), _no(g.get("no")), g.get("hepsi") is True, o.pencere.bizim)
                    return o.onay.iste(h["ozet"], h["dugme"], lambda: asyncio.to_thread(h["yap"]), o.tur) if "yap" in h else h
                case "site_ac" if metin("adres"):
                    adres = metin("adres", 500)
                    # Dışarıdan gelen bir metin, adresin içinde siteye bilgi taşıtamasın
                    if (ozet := bilgisayar.tasidigi_bilgi(adres, [])) and (bilinen := await o.dis()) is not None and bilgisayar.tasidigi_bilgi(adres, bilinen):
                        return o.onay.iste(ozet, "Evet, aç", lambda: bilgisayar.site_ac(adres), o.tur)
                    return bilgisayar.site_ac(adres)
                case "bilgisayar_sesi":
                    return bilgisayar.ses_duzeyi(metin("islem"), _sayi(g.get("yuzde")))
                case "hatirlatici_kur" | "hatirlatici_listele" | "hatirlatici_sil" if o.hatirlaticilar.eksik:
                    return OKUNAMADI
                case "aklinda_tut" | "tercih_ogren" | "unut" if o.hafiza.eksik:
                    return OKUNAMADI
                case "hatirlatici_kur":
                    h = o.hatirlaticilar.kur(metin("metin"), g.get("alarm") is True, metin("tekrar"), saat=metin("saat"), gun=metin("gun"), dakika_sonra=_sayi(g.get("dakika_sonra")))
                    return {**h, **uyku_uyarisi(o.hatirlaticilar, h["no"])} if "kuruldu" in h else h
                case "hatirlatici_listele":
                    return {"kurulu": o.hatirlaticilar.goster()}
                case "hatirlatici_sil":
                    if g.get("no") is not None and _no(g["no"]) is None:
                        return {"hata": "Hatırlatıcı numarası geçersiz. Numarayı hatirlatici_listele'den al."}
                    return o.hatirlaticilar.sil(_no(g.get("no")), g.get("tamamen") is True)
                case "asistan_ayari":
                    yeni = {k: v for k, v in g.items() if k not in ("ekran", "ogrenme")}  # o izinleri yalnızca kullanıcı verir
                    if metin("sehir"):
                        if not (sehir := sehir_adi(metin("sehir"))):
                            return {"hata": "Şehir adında yalnızca harf, boşluk, virgül, tire ve kesme işareti olabilir, en çok dört sözcük. Hiçbir ayar değişmedi; yalnızca şehrin adıyla yeniden dene."}
                        yeni["sehir"] = sehir
                        if sehir != o.sehir and await o.dis() is not None:
                            return o.onay.iste(f"Kayıtlı şehir “{sehir}” olarak değişecek{', istenen öteki ayarlarla birlikte' if len(yeni) > 1 else ''}.", "Evet, değiştir", lambda: o.ayar_degistir(yeni), o.tur)
                    return await o.ayar_degistir(yeni)
                case "asistan_penceresi":
                    ac = g.get("goster") is not False
                    await asyncio.to_thread(o.pencere.goster if ac else o.pencere.gizle)
                    return {"pencere": "gösterildi" if ac else "gizlendi"}
                case "tercih_ogren":
                    return await _hafizaya(metin("kural", 300), _no(g.get("yerine")), "kural", o)
                case "aklinda_tut":
                    return await _hafizaya(metin("bilgi", 300), _no(g.get("yerine")), "bilgi", o)
                case "unut" if g.get("hepsi") is True:
                    if not o.hafiza.liste and not (o.hafiza.gunluk and o.hafiza.gunluk.exists()):
                        return {"not": "Kayıtlı bir bilgi yok."}
                    return o.onay.iste(f"Hafızamdaki {len(o.hafiza.liste)} kaydın hepsi silinecek: hakkınızda bildiklerim ve işleri nasıl istediğiniz. Konuşma günlüğündeki eski konuşmalar da silinecek. Bu geri alınamaz.", "Evet, hepsini unut", o.hafiza.hepsini_sil, o.tur)
                case "unut":
                    no = _no(g.get("no"))
                    kayit = lambda: next((h["bilgi"] for h in o.hafiza.liste if h["no"] == no), "")  # noqa: E731
                    if not (bilgi := kayit()) or await o.dis() is None:
                        return o.hafiza.sil(no)
                    return o.onay.iste(f"Hafızamdan şu silinecek: “{bilgi}”", "Evet, sil", lambda: o.hafiza.sil(no) if kayit() == bilgi else {"hata": "Bu kayıt bu arada değişti, silinmedi."}, o.tur)
                case "dosya_bul":
                    return await asyncio.to_thread(o.dosyalar.bul, metin("ad", 100), metin("klasor"), metin("uzanti", 10))
                case "dosya_ac" | "dosya_sil":
                    sil = ad == "dosya_sil"
                    if g.get("no") is not None and _no(g["no"]) is None:
                        return {"hata": "Dosya numarası geçersiz. Dosyayı adıyla ara."}
                    no = await asyncio.to_thread(o.dosyalar.sec, _no(g.get("no")), metin("ad", 100), metin("klasor"), metin("uzanti", 10), not sil)
                    if isinstance(no, dict):
                        return no
                    yarida = f" {YARIDA}" if o.dosyalar.yarida else ""
                    h = await asyncio.to_thread(o.dosyalar.silmeye_hazirla if sil else o.dosyalar.ac, no)
                    if "yap" in h:
                        return o.onay.iste(h["ozet"] + yarida, h["dugme"], h["yap"] if sil else lambda: asyncio.to_thread(h["yap"]), o.tur)
                    return {**h, "not": f"{h.get('not', '')}{yarida}".strip()} if yarida else h
                case "onay_ver":
                    return await bitince(o.onay.sozle(await o.son_soz(), o.tur))
                case "onay_iptal":
                    return o.onay.iptal()
                case "mesaj_hazirla" if metin("metin", 1500):
                    return bilgisayar.mesaj_hazirla(metin("kanal"), metin("metin", 1500), metin("kime", 100), metin("konu"))
            return {"hata": "Böyle bir işlem yok veya bilgi eksik."}
    except Exception as e:
        if isinstance(e, TimeoutError) and ad in (*EKRAN, "onay_ver"):
            o.ekran.vazgec()  # "yapılamadı" denen iş arkada sürüp sonradan yapılmasın
        log.warning("Araç %s: %s: %s", ad, type(e).__name__, str(e)[:200])
        return {"hata": "Bu iş yapılamadı. Kullanıcıya bunu söyle, yapmış gibi konuşma ve tahmin yürütme."}
