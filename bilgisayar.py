"""Bu bilgisayarda yapılan işler: uygulama ve site açma, pencere kapatma, mesaj taslağı, ses düzeyi."""

from __future__ import annotations

import ctypes
import difflib
import ipaddress
import os
import re
import subprocess
import time
import uuid
import webbrowser
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import SplitResult, quote, unquote_plus, urlencode, urlsplit

_uygulamalar: list[tuple[str, str]] = []
_UYKU = uuid.UUID("238c9fa8-0aad-41ed-83f4-97be242c8f20").bytes_le  # Windows güç ayarlarında "Uyku" bölümü
_UYKU_SURESI = uuid.UUID("29f6c1db-86da-48c5-9fdb-f2b67b1f44da").bytes_le  # "Şu kadar süre sonra uyku", saniye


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


girdi_ani = 0  # `one_getir`in ürettiği girdinin anı: ekran gözcüsü bunu kullanıcının eli sanmasın


def one_getir(h: int) -> bool:
    """Pencereyi öne alır. Windows bunu yalnızca son girdiyi üretene bırakıyor: önce fareyi yerinden oynatmayan boş bir hareket yollanır."""
    global girdi_ani
    u = ctypes.windll.user32
    for _ in range(3):
        u.mouse_event(0x0001, 0, 0, 0, 0)  # MOVE
        girdi_ani = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        u.SetForegroundWindow(ctypes.c_void_p(h))
        time.sleep(0.1)
        if u.GetForegroundWindow() == h:
            return True
    return False


def ac_ve_gor(hedef: str) -> bool:
    """Açar ve penceresini bekler: "açtım" demeden önce gerçekten görünsün. Arkada açılırsa öne getirir."""
    u, once = ctypes.windll.user32, _pencereler()
    ondeki = u.GetForegroundWindow()
    os.startfile(hedef)
    son, yeni = time.monotonic() + 3, []
    while time.monotonic() < son:
        time.sleep(0.15)
        simdi, on = _pencereler(), u.GetForegroundWindow()
        if on != ondeki and on in simdi:
            return True
        if not yeni and (yeni := [h for h in simdi if h not in once]):
            son = min(son, time.monotonic() + 0.5)  # kendiliğinden öne gelmesi için
    if yeni:
        one_getir(yeni[0])
    return bool(yeni)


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


# -- pencere kapatma ----------------------------------------------------------------------

TARAYICI = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi"}
UCBIRIM = {"windowsterminal", "conhost", "openconsole", "cmd", "powershell", "pwsh"}
# Başlığında adı yazmayan programların söylenen adları
LAKAP = {
    "chrome": "Google Chrome tarayıcı", "msedge": "Microsoft Edge tarayıcı", "firefox": "Mozilla Firefox tarayıcı", "explorer": "Dosya Gezgini klasör", "winword": "Word", "powerpnt": "PowerPoint",
    "code": "Visual Studio VS Code", "taskmgr": "Görev Yöneticisi", "regedit": "Kayıt Defteri", **dict.fromkeys(UCBIRIM, "Windows Terminal PowerShell komut satırı istemi cmd"),
}  # fmt: skip


@dataclass(frozen=True)
class Acik:
    """Alt+Tab'da görünen bir pencere."""

    h: int
    baslik: str
    program: str  # dosya adı, uzantısız ve küçük harf
    kucuk: bool = False  # simge durumunda

    def uyar(self, aranan: list[str]) -> tuple[bool, bool]:
        """(uyuyor mu, kesin mi). Tarayıcıda yalnız sekmenin adı, uçbirimde yalnız program adı uyduysa kesin değildir: yanlış iş kapanabilir."""
        def icinde(yazi: str) -> bool:
            return all(any(k.startswith(a) for k in sade(yazi).split()) for a in aranan)

        baslikta, adinda = icinde(self.baslik), icinde(f"{self.program} {LAKAP.get(self.program, '')}")
        return baslikta or adinda or icinde(f"{self.baslik} {self.program}"), adinda if self.program in TARAYICI else baslikta if self.program in UCBIRIM else True


def program(pid: int) -> str:
    """Sürecin dosya adı, küçük harf: chrome.exe"""
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype, k.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    k.QueryFullProcessImageNameW.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.LPWSTR, ctypes.c_void_p]
    if not (surec := k.OpenProcess(0x1000, False, pid)):  # QUERY_LIMITED_INFORMATION
        return ""
    try:
        yol, n = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        return os.path.basename(yol.value).lower() if k.QueryFullProcessImageNameW(surec, 0, yol, ctypes.byref(n)) else ""
    finally:
        k.CloseHandle(surec)


def _gorunur(h: int) -> bool:
    gizli = ctypes.c_int()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(h), 14, ctypes.byref(gizli), 4)  # DWMWA_CLOAKED: uykudaki mağaza uygulaması
    return bool(ctypes.windll.user32.IsWindowVisible(wintypes.HWND(h))) and not gizli.value


def acik_pencereler() -> list[Acik]:
    """En öndeki başta. Masaüstü, görev çubuğu ve ada gibi kabuk parçaları araç penceresidir, listeye girmez."""
    u, liste = ctypes.windll.user32, []
    for h, ad in _pencereler().items():
        if not u.GetWindowLongW(wintypes.HWND(h), -20) & 0x80 and _gorunur(h):  # WS_EX_TOOLWINDOW
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(pid))
            liste.append(Acik(h, ad, program(pid.value).removesuffix(".exe"), bool(u.IsIconic(wintypes.HWND(h)))))
    return liste


def _kapat(secilen: list[Acik], sure: float = 2.5) -> dict:
    """X'e basmakla aynı: program kaydetmeyi sorabilir, zorla kapatılmaz."""
    u = ctypes.WinDLL("user32", use_last_error=True)
    yetkisiz = [p for p in secilen if not u.PostMessageW(wintypes.HWND(p.h), 0x10, 0, 0) and ctypes.get_last_error() == 5]  # WM_CLOSE
    son = time.monotonic() + sure
    while (kalan := [p for p in secilen if _gorunur(p.h)]) and len(kalan) > len(yetkisiz) and time.monotonic() < son:
        time.sleep(0.05)
    sonuc: dict = {"kapandi": [p.baslik[:80] for p in secilen if p not in kalan]}
    if yetkisiz := [p.baslik[:80] for p in yetkisiz if p in kalan]:
        sonuc["yonetici_penceresi"] = yetkisiz
    if duran := [p.baslik[:80] for p in kalan if p.baslik[:80] not in yetkisiz]:
        sonuc["kapanmadi"] = duran
    if kalan:
        sonuc["not"] = "Kapanmayanı kapandı deme. Kapanmayan pencere büyük olasılıkla kaydetmeyi soruyor: kullanıcıya söyle, kaydedip kaydetmeyeceğine o karar verir. Yönetici olarak açılmış pencereyi yalnızca kullanıcı kapatabilir."
    return sonuc


def pencere_kapat(ad: str = "", no: int | None = None, hepsi: bool = False, bizim: Callable[[int], bool] = lambda h: False) -> dict:
    """`no`: önceki yanıttaki seçeneğin numarası. Ad ve no yoksa en öndeki pencere; `hepsi` ile bütün pencereler, onaydan sonra."""
    kendi = {"hata": "Bu senin kendi penceren. Gizlemek için asistan_penceresi aracını kullan."}
    aranan, acik = sade(ad).split(), [p for p in acik_pencereler() if not bizim(p.h)]
    if aranan == ["asistan"]:
        return kendi
    if no is not None:
        secilen = [p for p in acik if p.h == no]
        return _kapat(secilen) if secilen else {"hata": "O pencere artık açık değil."}
    if not aranan and hepsi:
        if not acik:
            return {"hata": "Açık pencere yok."}
        return {"ozet": f"Açık olan {len(acik)} pencerenin hepsi kapatılacak.", "dugme": "Evet, hepsini kapat", "yap": lambda: _kapat([p for p in acik if _gorunur(p.h)], 1.5)}
    if not aranan:
        if bizim(ctypes.windll.user32.GetForegroundWindow() or 0):
            return kendi
        return _kapat(onde[:1]) if (onde := [p for p in acik if not p.kucuk]) else {"hata": "Önde açık bir pencere yok."}
    uyan = [(p, kesin) for p in acik for uydu, kesin in [p.uyar(aranan)] if uydu]
    if not uyan:
        return {"hata": f"{ad} adında açık pencere yok."}
    if hepsi or len(uyan) == 1 and uyan[0][1]:
        return _kapat([p for p, _ in uyan])
    neden = "Birden çok pencere uyuyor, hangisi olduğunu veya hepsini mi istediğini sor. Liste önden arkaya sıralı; kullanıcı hangisi olduğunu zaten söylediyse sormadan onun no'suyla çağır." if len(uyan) > 1 else (
        "Bu bir tarayıcı sekmesi. Pencere kapanırsa öteki sekmeler de kapanır: kullanıcıya bunu söyleyip sor." if uyan[0][0].program in TARAYICI else "Penceresinin başlığı farklı, içinde başka bir iş sürüyor olabilir: başlığını söyleyip bunu mu istediğini sor.")  # fmt: skip
    return {"hata": f"Henüz kapatılmadı. {neden} Yanıt gelince no ile yeniden çağır.", "secenekler": [{"no": p.h, "baslik": p.baslik[:80]} for p, _ in uyan[:6]]}


YOL_UZUN = 40  # bundan uzun yol, sorgu gibi bilgi taşıyabilir


def _adres(adres: str) -> tuple[SplitResult, str] | None:
    """Açılabilecek adres ve alan adı."""
    adres = adres.strip()
    if "://" not in adres:
        adres = "https://" + adres
    try:
        p = urlsplit(adres)
        ev = (p.hostname or "").rstrip(".")
    except ValueError:
        return None
    try:
        ipaddress.ip_address(ev)
        return None  # çıplak IP adresi: ev ağı veya bu bilgisayar olabilir
    except ValueError:
        pass
    if p.scheme not in ("http", "https") or p.username or not re.fullmatch(r"[\w-]+(\.[\w-]+)+", ev) or ev.endswith((".local", ".localhost", ".internal")):
        return None
    return p, ev


def tasidigi_bilgi(adres: str, bilinen: list[str]) -> str:
    """Adres siteye bir bilgi götürüyor mu? Kullanıcıya söylenecek özet. `bilinen`: aramada çıkan adresler sorulmaz."""
    if not (c := _adres(adres)) or not (c[0].query or c[0].fragment or len(c[0].path) > YOL_UZUN):
        return ""
    yer = lambda p, ev: (ev.removeprefix("www."), p.path.rstrip("/"))  # noqa: E731
    if any(yer(*b) == yer(*c) and c[0].query in ("", b[0].query) and c[0].fragment in ("", b[0].fragment) for b in map(_adres, bilinen) if b):
        return ""
    return f"{c[1]} açılacak. Adresteki bilgi: “{unquote_plus(c[0]._replace(scheme='', netloc='').geturl())}”"


def site_ac(adres: str) -> dict:
    if not (c := _adres(adres)):
        return {"hata": "Bu adres açılamaz. Yalnızca normal web siteleri açılabilir."}
    return {"tarayiciya_gonderildi": True, "site": c[1]} if webbrowser.open(c[0].geturl()) else {"hata": "Tarayıcı açılamadı."}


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


def uyku_sn() -> int:
    """Bilgisayar kullanılmayınca kaç saniyede uykuya geçiyor? 0: geçmiyor veya bilinmiyor. Yalnızca okur."""
    try:
        p, guc, plan, sn = ctypes.WinDLL("powrprof"), (ctypes.c_ubyte * 12)(), ctypes.c_void_p(), wintypes.DWORD()
        ctypes.WinDLL("kernel32").GetSystemPowerStatus(guc)
        if p.PowerGetActiveScheme(None, ctypes.byref(plan)):
            return 0
        k = ctypes.WinDLL("kernel32")
        k.LocalFree.argtypes = [ctypes.c_void_p]
        oku = p.PowerReadDCValueIndex if guc[0] == 0 else p.PowerReadACValueIndex  # pilde mi, fişte mi
        try:
            return 0 if oku(None, plan, _UYKU, _UYKU_SURESI, ctypes.byref(sn)) else sn.value
        finally:
            k.LocalFree(plan)
    except (OSError, AttributeError):
        return 0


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

