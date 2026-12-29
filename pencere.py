"""Asistan'ın penceresi. Mikrofon ve hoparlör onda olduğu için hep açıktır, ama çoğunlukla görünmez.

Pencerenin kendisi `webpencere.py`dir (WebView2) ve ayrı bir süreçtir: çökerse Asistan etkilenmez, yenisi açılır.

Kullanıcı pencereyi kapatınca program kapanmaz: `bak` bunu görür ve yerine görünmez bir pencere açar.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import os
import subprocess
import sys
import threading
import time
import webbrowser
import winreg
import winsound
from collections.abc import Callable
from ctypes import wintypes as w
from pathlib import Path

log = logging.getLogger("asistan")

BASLIK = "Asistan"
BIP_ADET, BIP_ARA_SN = 40, 1.0  # yedek alarm sesi yaklaşık bir dakika sürer
WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
# Görünmezken de sayfa tam hızda çalışsın ve ses, düğmeye basılmadan çalabilsin
BAYRAKLAR = ("--autoplay-policy=no-user-gesture-required", "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows")


def webview2_var() -> bool:
    """Windows 11'de hep vardır, Windows 10'da çoğunlukla. Kurulum programı yoksa kurar."""
    for kok, yol in ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\{WEBVIEW2}"), (winreg.HKEY_CURRENT_USER, rf"Software\{WEBVIEW2}")):
        try:
            with winreg.OpenKey(kok, yol) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            continue
    return False


def _komut_satiri(pid: int) -> str:
    k, n = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k.OpenProcess.restype, k.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    n.NtQueryInformationProcess.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.c_void_p]
    if not (surec := k.OpenProcess(0x1000, False, pid)):  # QUERY_LIMITED_INFORMATION
        return ""
    try:
        t = ctypes.create_string_buffer(65536)
        if n.NtQueryInformationProcess(surec, 60, t, len(t), None):  # ProcessCommandLineInformation
            return ""
        boy = int.from_bytes(t[:2], "little")
        return ctypes.wstring_at(int.from_bytes(t[8:16], "little"), boy // 2)
    finally:
        k.CloseHandle(surec)


def _bip() -> None:
    with contextlib.suppress(RuntimeError):  # ses aygıtı yok
        winsound.Beep(880, 250)
        winsound.Beep(1175, 350)


def _ileti(metin: str) -> None:
    """Kullanıcı "Tamam" diyene kadar bekler."""
    ctypes.WinDLL("user32").MessageBoxW(None, metin, BASLIK, 0x30 | 0x40000)  # ICONWARNING | TOPMOST


class PencereYok:
    h: int | None = None
    tarayicida = acilamadi = False

    def goster(self, kendiliginden: bool = False) -> None: ...

    def birak(self) -> None: ...

    def gizle(self) -> None: ...

    def bizim(self, h: int) -> bool:
        return False

    def uyar(self, metin: str, surer: Callable[[], bool], tamam: Callable[[], None]) -> None: ...


class Pencere(PencereYok):
    def __init__(self, adres: str, profil: Path, ek: tuple[str, ...] = ()) -> None:
        self.adres, self.profil, self.ek = adres, profil, ek
        self.surec: subprocess.Popen | None = None
        self.gorunsun = self.kendiliginden = False
        self.gorundu = False  # şu anki pencere en son kullanıcının önünde miydi
        self.kilit = threading.Lock()
        self.u = ctypes.WinDLL("user32")
        self.u.SetWindowPos.argtypes = [w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT]

    def _bul(self) -> int | None:
        """Bu profille açılmış pencere. Aynı adı taşıyan başka pencerelere dokunmaz."""
        u, bulunan = self.u, []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def gor(h, _):
            ad = ctypes.create_unicode_buffer(64)
            u.GetWindowTextW(h, ad, 64)
            if ad.value == BASLIK and str(self.profil) in _komut_satiri(self._surec(h)):
                bulunan.append(h)
            return True

        u.EnumWindows(gor, 0)
        return bulunan[0] if bulunan else None

    def _surec(self, h: int) -> int:
        pid = w.DWORD()
        self.u.GetWindowThreadProcessId(w.HWND(h), ctypes.byref(pid))
        return pid.value

    def bizim(self, h: int) -> bool:
        """Asistan'ın kendi penceresi veya baloncuğu mu? Model, kendi sorduğu onaya kendisi basamasın."""
        pid = self._surec(h)
        return pid == os.getpid() or str(self.profil) in _komut_satiri(pid)

    def bak(self) -> bool:
        """Pencere yoksa görünmez olarak açar. True: görünen pencere az önce kapatılmış. Çöken veya görünmezken yok olan sayılmaz."""
        if self.tarayicida or self.h and self.u.IsWindow(self.h):
            return False
        kapandi = self.h is not None and self.gorundu and not self._coktu()
        with self.kilit:
            if self.h is not None:
                self.gorunsun = self.kendiliginden = self.gorundu = False
            self.h = None
        try:
            h = self._bul() or self._ac()  # program yeniden başladıysa eski pencere duruyor olabilir
        except OSError as hata:
            log.warning("Pencere başlatılamadı: %s", hata)
            h = None
        self.acilamadi = not h and not self.tarayicida
        if h:
            with self.kilit:
                self.h = h
                if self.gorunsun:
                    self._one()
                else:
                    self.u.ShowWindow(h, 0)
        return kapandi

    def _coktu(self) -> bool:
        """Süreç hatayla mı bitti? Kapatılan pencereninki 0 ile biter."""
        with contextlib.suppress(subprocess.TimeoutExpired):
            return self.surec is not None and self.surec.wait(5) != 0
        return False

    def _ac(self) -> int | None:
        if not webview2_var():
            log.warning("WebView2 yok: pencere varsayılan tarayıcıda açılıyor")
            self.tarayicida = True
            webbrowser.open(self.adres)
            return None
        if getattr(sys, "frozen", False):  # kurulum dosyasıyla kurulan sürüm
            program = [str(Path(sys.executable).with_name("AsistanPencere.exe"))]
        else:
            program = [sys.executable, str(Path(__file__).with_name("webpencere.py"))]
        ortam = {**os.environ, "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": " ".join((*BAYRAKLAR, *self.ek))}
        self.surec = subprocess.Popen([*program, self.adres, str(self.profil)], env=ortam)
        son = time.monotonic() + 30
        while time.monotonic() < son:
            if h := self._bul():
                return h
            if self.surec.poll() is not None:
                break
            time.sleep(0.01)
        log.warning("Pencere açılmadı (çıkış kodu %s), yeniden denenecek", self.surec.poll())
        return None

    def _one(self) -> None:
        u, h, r, alan = self.u, self.h, w.RECT(), w.RECT()
        if u.IsIconic(h):
            u.ShowWindow(h, 4 if self.kendiliginden else 9)  # SHOWNOACTIVATE, RESTORE
        elif not u.IsWindowVisible(h) or u.GetWindowRect(h, ctypes.byref(r)) and r.left < -10000:
            u.GetWindowRect(h, ctypes.byref(r))
            u.SystemParametersInfoW(0x30, 0, ctypes.byref(alan), 0)  # görev çubuğu dışındaki alan
            x, y = (alan.left + alan.right - r.right + r.left) // 2, (alan.top + alan.bottom - r.bottom + r.top) // 2
            u.SetWindowPos(h, None, x, max(alan.top, y), 0, 0, 0x0001 | 0x0004 | 0x0010)
            u.ShowWindow(h, 4 if self.kendiliginden else 5)
        for ust in (-1, -2):  # HWND_TOPMOST, sonra HWND_NOTOPMOST
            u.SetWindowPos(h, ust, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        if not self.kendiliginden:
            u.SetForegroundWindow(h)
        self.gorundu = bool(u.IsWindowVisible(h))

    def goster(self, kendiliginden: bool = False) -> None:
        """`kendiliginden`: alarm için, klavyeyi ele geçirmeden. İşi bitince `birak` yeniden gizler."""
        with self.kilit:
            acikti = bool(self.h and self.u.IsWindowVisible(self.h))
            self.kendiliginden = kendiliginden and not (acikti and not self.kendiliginden)
            self.gorunsun = True
            if self.h:
                self._one()

    def birak(self) -> None:
        if self.kendiliginden:
            self.gizle()

    def gizle(self) -> None:
        with self.kilit:
            self.gorunsun = self.kendiliginden = self.gorundu = False
            if self.h:
                self.u.ShowWindow(self.h, 0)

    def uyar(self, metin: str, surer: Callable[[], bool], tamam: Callable[[], None]) -> None:
        """Pencere açılamıyorken alarmı Windows'un kendi iletisi ve sesiyle duyurur; beklemeden döner. `surer` olduğu sürece ses çıkar."""
        kapandi = threading.Event()

        def cal() -> None:
            for _ in range(BIP_ADET):
                if not surer():
                    return
                _bip()
                if kapandi.wait(BIP_ARA_SN):
                    return

        def goster() -> None:
            _ileti(metin)
            kapandi.set()
            tamam()

        for is_ in (cal, goster):
            threading.Thread(target=is_, daemon=True, name="yedek-alarm").start()

    def kapat(self, bekle: bool = False) -> None:
        """`bekle`: program kapanırken. Kurulum, dosyaları ancak pencere de bitince değiştirebilir."""
        if self.h:
            self.u.PostMessageW(self.h, 0x10, 0, 0)  # WM_CLOSE
        if bekle and self.surec:
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.surec.wait(5)
