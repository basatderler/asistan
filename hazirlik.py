"""Ekranı görülebilir hale getirir: uyuyan ekranı uyandırır, bağlı ekran yoksa sanal ekran takar, parola istemeyen kilit perdesini kaldırır.

Windows 5 dakika boşta kalınca ekranı kapatıp kilit perdesini (LockApp) indirir ama oturumu hemen kilitlemez: o arada tek tuş
yeter, parola istenmez. Kapağı kapalı dizüstünde ise hiç ekran olmayabilir. İki durumda da görüntü simsiyah gelir ve hata çıkmaz.
Gerçekten kilitli oturuma dokunulmaz.
"""

import ctypes
import logging
import threading
import time
import uuid
from ctypes import wintypes as w

log = logging.getLogger("asistan")

KILITLI = "Bilgisayar kilitli, ekran görülemiyor. Kullanıcı kilidi bilgisayardan veya RustDesk gibi bir uzak masaüstünden açınca yeniden istesin."
EKRAN_YOK = "Bilgisayara bağlı açık bir ekran yok, sanal ekran da takılamadı. Dizüstünün kapağı kapalıysa açılması veya bir monitör bağlanması gerekiyor."
OLMADI = "Bilgisayarın ekranı uyandırılamadı, görüntü alınamıyor."
SURE_SN = 6.0


class Hazirlik:
    """`d`: gerçek Windows (`Guc`) ya da testlerdeki yerine geçen."""

    def __init__(self, d) -> None:
        self.d, self.taktik, self.tutuyor = d, False, False
        self.kilit = threading.RLock()  # telefon bağlantısı ve ekran_ac aynı anda gelebilir: iki sanal ekran takılmasın

    def hazirla(self, ekran_gerek: bool = True) -> str:
        """Hazırsa boş, değilse kullanıcıya söylenecek neden."""
        with self.kilit:
            d, bas, yapilan, dokunus, iyi = self.d, time.monotonic(), [], 0.0, 0
            if d.kilitli():
                return KILITLI
            d.uyandir()
            while time.monotonic() - bas < SURE_SN:
                if d.kilitli():
                    return KILITLI
                if ekran_gerek and not d.ekran_var():
                    iyi = 0
                    if "sanal ekran takıldı" not in yapilan:
                        if not d.tak(True):
                            log.warning("Etkin ekran yok, sanal ekran da takılamadı")
                            return EKRAN_YOK
                        self.taktik = True
                        yapilan.append("sanal ekran takıldı")
                elif d.perde():
                    iyi = 0
                    if time.monotonic() - dokunus > 0.7:
                        try:
                            d.dokun()
                        except OSError:  # tam o anda kilitlendi: döngünün başı söyler
                            pass
                        dokunus = time.monotonic()
                        if "perde kaldırıldı" not in yapilan:
                            yapilan.append("perde kaldırıldı")
                elif ekran_gerek and d.bos():
                    iyi = 0
                else:
                    iyi += 1
                    if iyi > bool(yapilan):  # bir şey değiştiyse oturduğundan emin ol
                        if yapilan:
                            log.info("Ekran hazırlandı: %s (%.1f sn)", ", ".join(yapilan), time.monotonic() - bas)
                        return ""
                time.sleep(0.1)
            if ekran_gerek and not d.ekran_var() or d.perde():
                log.warning("Ekran uyandırılamadı (%s)", ", ".join(yapilan) or "bir şey yapılmadı")
                return OLMADI
            log.warning("Ekran görüntüsü tek renk")  # tam ekran siyah bir uygulama olabilir: karar kullanıcının
            return ""

    def tut(self, acik: bool) -> None:
        """Telefon bağlı oldukça bilgisayar uyumasın ve boşta diye kilitlenmesin."""
        with self.kilit:
            if acik != self.tutuyor:
                self.tutuyor = acik
                self.d.uyanik_tut(acik)
                if acik:
                    self.hazirla(ekran_gerek=False)
            if self.taktik and acik and self.d.ekran_sayisi() > 1:  # kapak açıldı veya monitör bağlandı
                self.cikar()

    def yenile(self, bekle: bool = False) -> None:
        """İş sürerken ekran gittiyse yerine sanalını takar (RustDesk ayrılırken kendi taktığını çıkarır)."""
        if self.d.ekran_var():
            return
        with self.kilit:
            if not self.d.ekran_var() and self.d.tak(True):
                self.taktik = True
                log.info("Ekran iş sürerken gitti, sanal ekran takıldı")
        son = time.monotonic() + 3
        while bekle and time.monotonic() < son and (not self.d.ekran_var() or self.d.bos()):
            time.sleep(0.1)

    def cikar(self) -> None:
        """Yalnızca bizim taktığımızı çıkarır."""
        with self.kilit:
            if self.taktik:
                self.taktik = False
                self.d.tak(False)
                log.info("Sanal ekran çıkarıldı")


class _Guid(ctypes.Structure):
    _fields_ = [("b", ctypes.c_byte * 16)]


class _Neden(ctypes.Structure):  # REASON_CONTEXT
    _fields_ = [("surum", w.ULONG), ("bayrak", w.DWORD), ("metin", w.LPCWSTR), ("bos", ctypes.c_void_p * 2)]


# RustDesk'in kurduğu Amyuni sanal ekranı (usbmmidd). Komutlar RustDesk'in virtual_display_manager.rs dosyasındakilerle aynı.
_ARAYUZ = _Guid((ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("b5ffd75f-da40-4353-8ff8-b6daf6f1d8ca").bytes_le))
_TAK_CIKAR = 2307084


class Guc:
    """Windows çağrıları. `aygit`: ekran.Windows (kilit durumu, tuş, görüntü ondan)."""

    def __init__(self, aygit) -> None:
        self.a, self.u, self.istek = aygit, ctypes.WinDLL("user32"), None
        self.u.GetForegroundWindow.restype = ctypes.c_void_p
        self.u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.k = k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = k.PowerCreateRequest.restype = ctypes.c_void_p
        k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, ctypes.c_void_p]
        k.DeviceIoControl.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.c_void_p]
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.PowerSetRequest.argtypes = k.PowerClearRequest.argtypes = [ctypes.c_void_p, ctypes.c_int]
        k.SetThreadExecutionState.argtypes = [w.DWORD]

    def kilitli(self) -> bool:
        return self.a.kilitli()

    def bos(self) -> bool:
        return self.a.tek_renk()

    def dokun(self) -> None:
        self.a.tus([0x11])  # Ctrl: perdeyi kaldırır, arkada bir uygulama açıksa ona bir şey yapmaz

    def uyandir(self) -> None:
        self.k.SetThreadExecutionState(3)  # ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED

    def uyanik_tut(self, acik: bool) -> None:
        if self.istek is None:
            self.istek = self.k.PowerCreateRequest(ctypes.byref(_Neden(0, 1, "Asistan telefondan kullanılıyor")))
        for tur in (0, 1):  # ekran, sistem
            (self.k.PowerSetRequest if acik else self.k.PowerClearRequest)(self.istek, tur)

    def ekran_sayisi(self) -> int:
        yol, kip = w.UINT(), w.UINT()
        return yol.value if self.u.GetDisplayConfigBufferSizes(2, ctypes.byref(yol), ctypes.byref(kip)) == 0 else 1  # QDC_ONLY_ACTIVE_PATHS

    def ekran_var(self) -> bool:
        return self.ekran_sayisi() > 0

    def perde(self) -> bool:
        from bilgisayar import program

        pid = w.DWORD()
        self.u.GetWindowThreadProcessId(self.u.GetForegroundWindow(), ctypes.byref(pid))
        return program(pid.value) == "lockapp.exe"

    def _surucu(self) -> str:
        c, n = ctypes.WinDLL("cfgmgr32"), w.ULONG()
        if c.CM_Get_Device_Interface_List_SizeW(ctypes.byref(n), ctypes.byref(_ARAYUZ), None, 0) or n.value < 2:
            return ""
        yollar = ctypes.create_unicode_buffer(n.value)
        return "" if c.CM_Get_Device_Interface_ListW(ctypes.byref(_ARAYUZ), None, yollar, n.value, 0) else yollar.value

    def tak(self, ekle: bool) -> bool:
        if not (yol := self._surucu()):
            return False
        h = self.k.CreateFileW(yol, 0xC0000000, 0, None, 3, 0, None)
        if h in (None, ctypes.c_void_p(-1).value):
            log.warning("Sanal ekran sürücüsü açılamadı: %d", ctypes.get_last_error())
            return False
        try:
            komut, n = (ctypes.c_byte * 4)(0x10 if ekle else 0), w.DWORD()
            return bool(self.k.DeviceIoControl(h, _TAK_CIKAR, komut, 4, None, 0, ctypes.byref(n), None))
        finally:
            self.k.CloseHandle(h)
