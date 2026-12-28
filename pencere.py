"""Asistan'ın Chrome penceresi. Mikrofon ve hoparlör onda olduğu için hep açıktır, ama çoğunlukla görünmez.

Kullanıcı pencereyi kapatınca program kapanmaz: `bak` bunu görür ve yerine görünmez bir pencere açar.
"""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import threading
import time
import webbrowser
from ctypes import wintypes as w
from pathlib import Path

log = logging.getLogger("asistan")

BASLIK = "Asistan"
SINIF = "Chrome_WidgetWin_1"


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


class PencereYok:
    def goster(self, kendiliginden: bool = False) -> None: ...

    def birak(self) -> None: ...

    def gizle(self) -> None: ...

    def bizim(self, h: int) -> bool:
        return False


class Pencere(PencereYok):
    def __init__(self, adres: str, profil: Path, ek: tuple[str, ...] = ()) -> None:
        self.adres, self.profil, self.ek = adres, profil, ek
        self.h: int | None = None
        self.gorunsun = self.kendiliginden = self.tarayicida = False
        self.kilit = threading.Lock()
        self.u = ctypes.WinDLL("user32")
        self.u.SetWindowPos.argtypes = [w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT]

    def _bul(self) -> int | None:
        """Bu profille açılmış Chrome penceresi. Kullanıcının kendi Chrome'una dokunmaz."""
        u, bulunan = self.u, []

        @ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        def gor(h, _):
            ad = ctypes.create_unicode_buffer(64)
            u.GetClassNameW(h, ad, 64)
            if ad.value == SINIF:
                u.GetWindowTextW(h, ad, 64)
                if (u.IsWindowVisible(h) or ad.value == BASLIK) and str(self.profil) in _komut_satiri(self._surec(h)):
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
        """Pencere yoksa görünmez olarak açar. True: az önce kapatılmış."""
        if self.tarayicida or self.h and self.u.IsWindow(self.h):
            return False
        with self.kilit:
            kapandi, self.h = self.h is not None, None
            if kapandi:
                self.gorunsun = self.kendiliginden = False
        if not (h := self._bul()):  # program yeniden başladıysa eski pencere duruyor olabilir
            h = self._ac()
        if h:
            with self.kilit:
                self.h = h
                if self.gorunsun:
                    self._one()
                else:
                    self.u.ShowWindow(h, 0)
        return kapandi

    def _ac(self) -> int | None:
        for kok in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            chrome = Path(os.environ.get(kok, "")) / "Google/Chrome/Application/chrome.exe"
            if chrome.exists():
                break
        else:
            self.tarayicida = True
            webbrowser.open(self.adres)
            return None
        subprocess.Popen([
            str(chrome), f"--app={self.adres}", f"--user-data-dir={self.profil}", "--window-size=460,760", "--window-position=-32000,-32000", "--no-first-run",
            "--no-default-browser-check", "--hide-crash-restore-bubble", "--autoplay-policy=no-user-gesture-required",
            "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows", *self.ek,
        ])  # fmt: skip
        son = time.monotonic() + 30
        while time.monotonic() < son:
            if h := self._bul():
                return h
            time.sleep(0.01)
        log.warning("Chrome penceresi açılmadı, yeniden denenecek")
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
            self.gorunsun = self.kendiliginden = False
            if self.h:
                self.u.ShowWindow(self.h, 0)

    def kapat(self) -> None:
        if self.h:
            self.u.PostMessageW(self.h, 0x10, 0, 0)  # WM_CLOSE
