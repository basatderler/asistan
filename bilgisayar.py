"""Bu bilgisayarda yapılan işler: uygulama ve site açma, mesaj taslağı, ses düzeyi, pencereyi öne getirme."""

from __future__ import annotations

import ctypes
import difflib
import ipaddress
import os
import re
import subprocess
import time
import webbrowser
from ctypes import wintypes
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

_uygulamalar: list[tuple[str, str]] = []


def sade(s: str) -> str:
    s = s.replace("I", "ı").replace("İ", "i").lower().translate(str.maketrans("çğıöşüâîû", "cgiosuaiu"))
    return " ".join(re.findall(r"[a-z0-9]+", s))


def uygulamalar(yenile: bool = False) -> list[tuple[str, str]]:
    """Başlat menüsündeki (ad, kimlik) listesi. Kaldırma araçları ve belge bağlantıları hariç."""
    global _uygulamalar
    if yenile or not _uygulamalar:
        komut = '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ForEach-Object { $_.Name + "`t" + $_.AppID }'
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", komut], capture_output=True, timeout=8, creationflags=0x08000000)
        satirlar = [s.split("\t", 1) for s in r.stdout.decode("utf-8", "replace").splitlines() if "\t" in s]
        _uygulamalar = [(ad, kimlik) for ad, kimlik in satirlar if not re.search(r"uninstall|kaldır", ad, re.I) and not kimlik.lower().startswith("http")]
    return _uygulamalar


def uygulama_bul(ad: str, liste: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Tek eşleşme varsa bir, belirsizse birkaç, yoksa sıfır uygulama."""
    aranan = sade(ad).split()
    if not aranan:
        return []
    if tam := [u for u in liste if sade(u[0]).split() == aranan]:
        return tam[:1]
    uyan = [u for u in liste if all(any(k.startswith(a) for k in sade(u[0]).split()) for a in aranan)]
    if uyan:
        kisa = min(len(sade(u[0]).split()) for u in uyan)
        return [u for u in uyan if len(sade(u[0]).split()) == kisa][:4]
    adlar = {sade(u[0]): u for u in liste}
    return [adlar[y] for y in difflib.get_close_matches(" ".join(aranan), adlar, n=1, cutoff=0.8)]


def _pencereler() -> dict[int, str]:
    u, bulunan = ctypes.windll.user32, {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def gor(h, _):
        if u.IsWindowVisible(h) and (n := u.GetWindowTextLengthW(h)):
            ad = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, ad, n + 1)
            bulunan[h] = ad.value
        return True

    u.EnumWindows(gor, 0)
    return bulunan


def ac_ve_gor(hedef: str) -> bool:
    """Açar ve penceresini bekler: "açtım" demeden önce gerçekten görünsün."""
    once, ondeki = _pencereler(), ctypes.windll.user32.GetForegroundWindow()
    os.startfile(hedef)
    son = time.monotonic() + 3
    while time.monotonic() < son:
        time.sleep(0.15)
        simdi, on = _pencereler(), ctypes.windll.user32.GetForegroundWindow()
        if set(simdi) - set(once) or (on != ondeki and on in simdi):
            return True
    return False


def klasorde_goster(yol: Path) -> None:
    subprocess.Popen(f'explorer.exe /select,"{yol}"')


def uygulama_ac(ad: str) -> dict:
    bulunan = uygulama_bul(ad, uygulamalar()) or uygulama_bul(ad, uygulamalar(yenile=True))
    if not bulunan:
        return {"hata": f"{ad} bu bilgisayarda yüklü değil.", "oneri": "Bilinen bir web sitesi varsa site_ac ile aç."}
    if len(bulunan) > 1:
        return {"hata": "Birden çok uygulama uyuyor, hangisi olduğunu sor.", "secenekler": [u[0] for u in bulunan]}
    ad, kimlik = bulunan[0]
    if ac_ve_gor(f"shell:AppsFolder\\{kimlik}"):
        return {"acildi": True, "uygulama": ad}
    return {"acildi": "belirsiz", "uygulama": ad, "not": "Başlatıldı ama penceresi henüz görünmedi. Kullanıcıya böyle söyle."}


def site_ac(adres: str) -> dict:
    adres = adres.strip()
    if "://" not in adres:
        adres = "https://" + adres
    olmaz = {"hata": "Bu adres açılamaz. Yalnızca normal web siteleri açılabilir."}
    try:
        p = urlsplit(adres)
        ev = (p.hostname or "").rstrip(".")
    except ValueError:
        return olmaz
    try:
        ipaddress.ip_address(ev)
        return olmaz  # çıplak IP adresi: ev ağı veya bu bilgisayar olabilir
    except ValueError:
        pass
    if p.scheme not in ("http", "https") or p.username or not re.fullmatch(r"[\w-]+(\.[\w-]+)+", ev) or ev.endswith((".local", ".localhost", ".internal")):
        return olmaz
    return {"tarayiciya_gonderildi": True, "site": ev} if webbrowser.open(p.geturl()) else {"hata": "Tarayıcı açılamadı."}


def mesaj_hazirla(kanal: str, metin: str, kime: str = "", konu: str = "") -> dict:
    """Mesajı yazılmış halde açar. Göndermez: Gönder'e kullanıcı basar."""
    if kanal == "whatsapp":
        no = re.sub(r"\D", "", kime)
        no = "90" + no.lstrip("0") if re.fullmatch(r"0?5\d{9}", no) else no
        if no and not 10 <= len(no) <= 15:
            return {"hata": "Telefon numarası anlaşılamadı. Numarayı sor veya kişi seçmesi için boş bırak."}
        adres = f"https://wa.me/{no}?text={quote(metin)}"
    elif kanal == "eposta":
        if kime and not re.fullmatch(r"[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+", kime):
            return {"hata": "E-posta adresi anlaşılamadı. Adresi sor veya boş bırak."}
        adres = "https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": 1, "to": kime, "su": konu, "body": metin}, quote_via=quote)
    else:
        return {"hata": "Yalnızca WhatsApp mesajı veya e-posta hazırlanabilir."}
    if not webbrowser.open(adres):
        return {"hata": "Tarayıcı açılamadı."}
    return {"gonderildi": False, "taslak_acildi": True, "not": "Mesaj yazılı halde açıldı ama gönderilmedi. " + ("" if kime else "Alıcıyı seçip ") + "Gönder'e kendisi basacak."}


def _hoparlor():
    from pycaw.pycaw import AudioUtilities

    return AudioUtilities.GetSpeakers().EndpointVolume


def ses_duzeyi(islem: str, yuzde: float | None = None) -> dict:
    h = _hoparlor()
    duzey = round(h.GetMasterVolumeLevelScalar() * 100)
    if islem in ("sustur", "sesi_ac"):
        h.SetMute(islem == "sustur", None)
    elif islem in ("ayarla", "artir", "azalt"):
        if islem == "ayarla" and yuzde is None:
            return {"hata": "Yüzde kaç olacağını sor."}
        adim = 10 if yuzde is None else yuzde
        yeni = {"ayarla": adim, "artir": duzey + adim, "azalt": duzey - adim}[islem]
        h.SetMasterVolumeLevelScalar(max(0, min(100, yeni)) / 100, None)
        if islem != "azalt":
            h.SetMute(False, None)
    elif islem != "oku":
        return {"hata": "Böyle bir ses işlemi yok."}
    return {"onceki_yuzde": duzey, "simdiki_yuzde": round(h.GetMasterVolumeLevelScalar() * 100), "sessizde": bool(h.GetMute())}

