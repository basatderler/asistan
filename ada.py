"""WinRust'ın dinamik adası Asistan'ın yeridir: dinlerken salınan renkler, altında cevabı yazan baloncuk.

WinRust'a dokunmaz (saatlik güncellemesi değişikliği silerdi): adanın üstüne ve altına kendi saydam
pencerelerini çizer. Ada yoksa baloncuk ekranın üst ortasında çıkar.
"""

from __future__ import annotations

import array
import ctypes
import logging
import math
import threading
import time
from collections.abc import Callable
from ctypes import wintypes as w

log = logging.getLogger("asistan")

SINIF = "topbar_island"
KARE = 1 / 60
BOSTA = 0.25  # hiçbir şey kıpırdamazken adaya bu aralıkla bakar
OKUMA_SN = 6  # konuşma bittikten sonra baloncuk bu kadar kalır
HAP = (196, 24)  # ada ince çizgiye dönmüşken (büyütülmüş pencere varken) çizilen hap, mantıksal piksel
# (renk, hız, faz, yarıçap): adanın içinde birbirinin içinden geçen dört renk
RENKLER = ((0x2DD4BF, 1.15, 0.0, 1.0), (0x3B82F6, -0.85, 2.1, 1.15), (0xA78BFA, 0.65, 4.0, 0.95), (0x22D3EE, -1.45, 5.3, 0.8))
# durum: (sessizken genlik, hız çarpanı)
HAREKET = {"baglaniyor": (0.25, 1.0), "dinliyor": (0.3, 1.0), "bakiyor": (0.35, 2.0), "konusuyor": (0.55, 1.5)}


_Olay = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.LONG, w.LONG, w.DWORD, w.DWORD)


class _Nokta(ctypes.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG)]


class _Boy(ctypes.Structure):
    _fields_ = [("cx", w.LONG), ("cy", w.LONG)]


class _Dik(ctypes.Structure):
    _fields_ = [(k, ctypes.c_float) for k in ("x", "y", "en", "boy")]


class _Karisim(ctypes.Structure):
    _fields_ = [("islem", ctypes.c_ubyte), ("bayrak", ctypes.c_ubyte), ("alfa", ctypes.c_ubyte), ("bicim", ctypes.c_ubyte)]


class _Bitmap(ctypes.Structure):
    _fields_ = [("boyut", w.DWORD), ("en", w.LONG), ("boy", w.LONG), ("duzlem", w.WORD), ("bit", w.WORD), ("gerisi", w.DWORD * 7)]


class _Baslat(ctypes.Structure):
    _fields_ = [("surum", ctypes.c_uint32), ("geri", ctypes.c_void_p), ("a", w.BOOL), ("b", w.BOOL)]


def _kitapliklar():
    u, g, p = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32"), ctypes.WinDLL("gdiplus")
    for f in (u.FindWindowW, u.CreateWindowExW, u.GetWindow, u.GetDC, g.CreateCompatibleDC, g.CreateDIBSection, g.SelectObject):
        f.restype = ctypes.c_void_p
    u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, *[ctypes.c_void_p] * 4]
    u.GetWindow.argtypes = [ctypes.c_void_p, w.UINT]
    u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_int] * 4, w.UINT]
    u.SetThreadDpiAwarenessContext.argtypes, u.SetThreadDpiAwarenessContext.restype = [ctypes.c_void_p], ctypes.c_void_p
    for f in (u.IsWindowVisible, u.DestroyWindow, u.GetDpiForWindow, u.IsWindow, g.DeleteDC, g.DeleteObject):
        f.argtypes = [ctypes.c_void_p]
    u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.ReleaseDC.argtypes = g.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    u.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, w.DWORD]
    u.UpdateLayeredWindow.argtypes = [ctypes.c_void_p, ctypes.c_void_p, *[ctypes.c_void_p] * 4, w.DWORD, ctypes.c_void_p, w.DWORD]
    u.SetWinEventHook.argtypes, u.SetWinEventHook.restype = [w.UINT, w.UINT, ctypes.c_void_p, _Olay, w.DWORD, w.DWORD, w.UINT], ctypes.c_void_p
    u.UnhookWinEvent.argtypes = [ctypes.c_void_p]
    g.CreateCompatibleDC.argtypes = [ctypes.c_void_p]
    g.CreateDIBSection.argtypes = [ctypes.c_void_p, ctypes.c_void_p, w.UINT, ctypes.c_void_p, ctypes.c_void_p, w.DWORD]
    return u, g, p


class _Yuzey:
    """Ekrana saydam basılan bitmap."""

    def __init__(self, u, g, p, en: int, boy: int) -> None:
        self.u, self.g, self.p, self.en, self.boy = u, g, p, en, boy
        self.dc = g.CreateCompatibleDC(None)
        bas, bit = _Bitmap(40, en, -boy, 1, 32), ctypes.c_void_p()
        self.dib = g.CreateDIBSection(self.dc, ctypes.byref(bas), 0, ctypes.byref(bit), None, 0)
        self.bit, self.eski = bit, g.SelectObject(self.dc, self.dib)
        self.son, self.cs = ctypes.c_void_p(), ctypes.c_void_p()
        p.GdipCreateBitmapFromScan0(en, boy, en * 4, 0xE200B, bit, ctypes.byref(self.son))
        p.GdipGetImageGraphicsContext(self.son, ctypes.byref(self.cs))
        p.GdipSetSmoothingMode(self.cs, 4)

    def firca(self, renk: int) -> ctypes.c_void_p:
        f = ctypes.c_void_p()
        self.p.GdipCreateSolidFill(w.DWORD(renk), ctypes.byref(f))
        return f

    def bas(self, pencere: int, x: int, y: int, alfa: float = 1.0) -> None:
        self.u.UpdateLayeredWindow(pencere, None, ctypes.byref(_Nokta(x, y)), ctypes.byref(_Boy(self.en, self.boy)), self.dc, ctypes.byref(_Nokta(0, 0)), 0, ctypes.byref(_Karisim(0, 0, int(alfa * 255), 1)), 2)

    def kapat(self) -> None:
        self.p.GdipDeleteGraphics(self.cs)
        self.p.GdipDisposeImage(self.son)
        self.g.SelectObject(self.dc, self.eski)
        self.g.DeleteObject(self.dib)
        self.g.DeleteDC(self.dc)


class _Tuval(_Yuzey):
    """Adanın üstü. Renkler ara bitmape, oradan yumuşak kenarlı hapın içine."""

    def __init__(self, u, g, p, en: int, boy: int) -> None:
        super().__init__(u, g, p, en, boy)
        self.ara, self.ca, self.hap = (ctypes.c_void_p() for _ in range(3))
        p.GdipCreateBitmapFromScan0(en, boy, 0, 0xE200B, None, ctypes.byref(self.ara))
        p.GdipGetImageGraphicsContext(self.ara, ctypes.byref(self.ca))
        p.GdipSetSmoothingMode(self.ca, 4)
        pay, cap = 1.0, boy - 2.0  # adanın ince kenar çizgisi açıkta kalsın
        f = ctypes.c_float
        p.GdipCreatePath(0, ctypes.byref(self.hap))
        p.GdipAddPathArc(self.hap, f(pay), f(pay), f(cap), f(cap), f(90), f(180))
        p.GdipAddPathArc(self.hap, f(en - pay - cap), f(pay), f(cap), f(cap), f(270), f(180))
        p.GdipClosePathFigure(self.hap)

    def ciz(self, evre: float, genlik: float, zeminli: bool = False, alfa: float = 1.0, nokta: float = 0.0) -> None:
        """`alfa`: renklerin, `nokta`: "Asistan" denmesini beklediğini gösteren turkuaz noktanın görünürlüğü."""
        p, f, en, boy = self.p, ctypes.c_float, self.en, self.boy
        p.GdipGraphicsClear(self.ca, w.DWORD(int(255 * alfa) << 24 | 0x141416 if zeminli else 0))
        for renk, hiz, faz, yaricap in RENKLER if alfa > 0.02 else ():
            a = evre * hiz + faz
            x = en * (0.5 + 0.46 * math.sin(a))
            y = boy * (0.5 + 0.3 * genlik * math.sin(a * 2.3 + faz))
            rx, ry = boy * yaricap * (1.7 + 2.6 * genlik), boy * yaricap * (0.55 + 0.75 * genlik)
            yol, firca = ctypes.c_void_p(), ctypes.c_void_p()
            p.GdipCreatePath(0, ctypes.byref(yol))
            p.GdipAddPathEllipse(yol, f(x - rx), f(y - ry), f(2 * rx), f(2 * ry))
            p.GdipCreatePathGradientFromPath(yol, ctypes.byref(firca))
            p.GdipSetPathGradientCenterColor(firca, w.DWORD(int((85 + 70 * genlik) * alfa) << 24 | renk))  # altındaki saat okunabilsin
            kenar, bir = (w.DWORD * 1)(renk), ctypes.c_int(1)
            p.GdipSetPathGradientSurroundColorsWithCount(firca, kenar, ctypes.byref(bir))
            p.GdipFillPath(self.ca, firca, yol)
            p.GdipDeleteBrush(firca)
            p.GdipDeletePath(yol)
        doku = ctypes.c_void_p()
        p.GdipCreateTexture(self.ara, 0, ctypes.byref(doku))
        p.GdipGraphicsClear(self.cs, w.DWORD(0))
        p.GdipFillPath(self.cs, doku, self.hap)
        p.GdipDeleteBrush(doku)
        if nokta > 0.02 and not zeminli:
            firca, cap = self.firca(int(255 * nokta) << 24 | 0x2DD4BF), boy * 0.18
            p.GdipFillEllipse(self.cs, firca, f(boy * 0.29 - cap / 2), f((boy - cap) / 2), f(cap), f(cap))
            p.GdipDeleteBrush(firca)
        p.GdipFlush(self.cs, 1)

    def kapat(self) -> None:
        self.p.GdipDeletePath(self.hap)
        self.p.GdipDeleteGraphics(self.ca)
        self.p.GdipDisposeImage(self.ara)
        super().kapat()


class _Balon(_Yuzey):
    """Adanın altındaki konuşma baloncuğu: duyduğu söz, cevap ve o sırada yaptığı iş."""

    EN, BOY, SATIR, PAY, UST, KUYRUK = 400, 300, 7, 15, 10, 7  # mantıksal piksel; SATIR: cevabın görünen en çok satırı
    ONAY_SATIR = 3  # onay beklenirken cevaba bu kadar yer kalır

    def __init__(self, u, g, p, olcek: float) -> None:
        super().__init__(u, g, p, round(self.EN * olcek), round(self.BOY * olcek))
        self.olcek, self.satirlar = olcek, []
        self.aile, self.kucuk, self.buyuk, self.cok, self.tek = (ctypes.c_void_p() for _ in range(5))
        p.GdipSetTextRenderingHint(self.cs, 4)
        p.GdipCreateFontFamilyFromName("Segoe UI", None, ctypes.byref(self.aile))
        for yazi, boy in ((self.kucuk, 12.5), (self.buyuk, 15.0)):
            p.GdipCreateFont(self.aile, ctypes.c_float(boy * olcek), 0, 2, ctypes.byref(yazi))
        for bicim, bayrak in ((self.cok, 0), (self.tek, 0x1000)):  # NoWrap
            p.GdipCreateStringFormat(bayrak, 0, ctypes.byref(bicim))
        p.GdipSetStringFormatTrimming(self.tek, 3)  # sığmazsa …
        self.satir = self._olc("A\nA", self.buyuk, self.cok)[1] - self._olc("A", self.buyuk, self.cok)[1]

    def _olc(self, metin: str, yazi, bicim) -> tuple[float, float]:
        ic = self.en - 2 * self.PAY * self.olcek
        sonuc = _Dik()
        self.p.GdipMeasureString(self.cs, ctypes.c_wchar_p(metin), -1, yazi, ctypes.byref(_Dik(0, 0, ic, 1e5)), bicim, ctypes.byref(sonuc), None, None)
        return sonuc.en, sonuc.boy

    def yerlestir(self, sen: str, cevap: str, is_: str, onay: str = "") -> tuple[float, float]:
        """Yazıların yerini hesaplar, baloncuğun olması gereken boyunu verir. `onay`: neyin onaylanacağı, cevabın altında başından itibaren görünür."""
        k, y, genis, self.satirlar = self.olcek, 0.0, 0.0, []
        onay = f"Onay bekliyor: {onay if len(onay) <= 340 else onay[:339] + '…'}" if onay else ""
        for metin, yazi, renk, bicim in ((sen, self.kucuk, 0xFF9AA4AB, self.tek), (cevap, self.buyuk, 0xFFF2F4F5, self.cok), (is_, self.kucuk, 0xFF2DD4BF, self.tek), (onay, self.kucuk, 0xFFFBBF24, self.cok)):
            if not metin:
                continue
            en, boy = self._olc(metin, yazi, bicim)
            satir = self.ONAY_SATIR if onay else self.SATIR
            tasan = max(0, math.ceil((boy - (satir + 0.5) * self.satir) / self.satir)) * self.satir if yazi is self.buyuk else 0.0  # uzun cevabın sonu görünür
            y += 3 * k if self.satirlar else 0
            self.satirlar.append((metin, yazi, renk, bicim, y, boy - tasan, tasan))
            y, genis = y + boy - tasan, max(genis, en)
        return genis + 2 * self.PAY * k, y + (2 * self.UST + self.KUYRUK) * k

    def ciz(self, en: float, boy: float) -> None:
        p, f, k = self.p, ctypes.c_float, self.olcek
        sol, ust, cap = (self.en - en) / 2, self.KUYRUK * k, min(32 * k, boy - self.KUYRUK * k - 1)
        sag, orta = sol + en - 1, self.en / 2
        yol, kalem, zemin = ctypes.c_void_p(), ctypes.c_void_p(), self.firca(0xF5141416)
        p.GdipCreatePath(0, ctypes.byref(yol))
        p.GdipAddPathArc(yol, f(sol), f(ust), f(cap), f(cap), f(180), f(90))
        p.GdipAddPathLine(yol, f(orta - ust), f(ust), f(orta), f(1))
        p.GdipAddPathLine(yol, f(orta), f(1), f(orta + ust), f(ust))
        p.GdipAddPathArc(yol, f(sag - cap), f(ust), f(cap), f(cap), f(270), f(90))
        p.GdipAddPathArc(yol, f(sag - cap), f(boy - 1 - cap), f(cap), f(cap), f(0), f(90))
        p.GdipAddPathArc(yol, f(sol), f(boy - 1 - cap), f(cap), f(cap), f(90), f(90))
        p.GdipClosePathFigure(yol)
        p.GdipCreatePen1(w.DWORD(0x553F4A50), f(k), 2, ctypes.byref(kalem))
        p.GdipGraphicsClear(self.cs, w.DWORD(0))
        p.GdipFillPath(self.cs, zemin, yol)
        p.GdipDrawPath(self.cs, kalem, yol)
        ic = self.en - 2 * self.PAY * k
        for metin, yazi, renk, bicim, y, gorunen, tasan in self.satirlar:
            y += ust + self.UST * k
            firca = self.firca(renk)
            p.GdipSetClipRect(self.cs, f(sol), f(y), f(en), f(max(0.0, min(gorunen, boy - y - 4 * k))), 0)
            p.GdipDrawString(self.cs, ctypes.c_wchar_p(metin), -1, yazi, ctypes.byref(_Dik(sol + self.PAY * k, y - tasan, ic, gorunen + tasan + 2)), bicim, firca)
            p.GdipResetClip(self.cs)
            p.GdipDeleteBrush(firca)
        p.GdipDeletePen(kalem)
        p.GdipDeleteBrush(zemin)
        p.GdipDeletePath(yol)
        p.GdipFlush(self.cs, 1)

    def kapat(self) -> None:
        for yazi in (self.kucuk, self.buyuk):
            self.p.GdipDeleteFont(yazi)
        for bicim in (self.cok, self.tek):
            self.p.GdipDeleteStringFormat(bicim)
        self.p.GdipDeleteFontFamily(self.aile)
        super().kapat()


def yer(ada: tuple[int, int, int, int] | None, olcek: float) -> tuple[int, int, int, int, bool] | None:
    """Katmanın (x, y, en, boy, kendi zemini) yeri. None: ada yok, gizli ya da kendisi bir şey gösteriyor."""
    if not ada:
        return None
    sol, ust, sag, alt = ada
    boy = (alt - ust) / olcek
    if boy < 10:  # ince çizgi: yerine küçük bir hap
        en, yuk = round(HAP[0] * olcek), round(HAP[1] * olcek)
        return (sol + sag - en) // 2, ust, en, yuk, True
    if boy <= (28.5 if ust <= 0 else 24.9):  # saat hapı (çentik biçiminde 4 piksel daha uzun)
        return sol, ust, sag - sol, alt - ust, False
    return None  # ses düzeyi, bildirim veya fareyle açılmış ada


class AdaYok:
    tut = False  # onay beklenirken baloncuk kaybolmasın
    onay = ""  # neyin onaylanacağı: modelin sözü bunun yerini almaz
    ekranda: Callable[[], bool] = staticmethod(lambda: False)  # model şu an ekranı kullanıyor mu

    def durum(self, ad: str) -> None: ...

    def ses(self, pcm: bytes) -> None: ...

    def olay(self, o: dict) -> None: ...

    def onay_bekle(self, ozet: str) -> None: ...


class Ada(AdaYok):
    def __init__(self, tiklaninca: Callable[[], None] = lambda: None) -> None:
        self.tiklaninca = tiklaninca
        self.ad = "kapali"
        self.hedef = 0.0
        self.sen = self.cevap = self.is_yazi = self.son_onay = ""
        self.yeni = True  # sıradaki yazı yeni bir konuşma turunun
        self.bitis = 0.0  # baloncuk bu ana kadar görünür
        self.is_: threading.Thread | None = None
        self.kimlik = 0
        self.kilit = threading.Lock()

    def durum(self, ad: str) -> None:
        if self.ad in ("konusuyor", "bakiyor"):
            self.bitis = time.monotonic() + OKUMA_SN
        self.ad, self.hedef = ad, 0.0
        self._canlandir()

    def ses(self, pcm: bytes) -> None:
        """Mikrofondan gelen parça: konuşma yükseldikçe salınım büyür."""
        if self.ad in HAREKET and pcm:
            a = array.array("h", pcm)
            self.hedef = min(1.0, math.sqrt(sum(x * x for x in a) / len(a)) / 32768 * 9)

    def olay(self, o: dict) -> None:
        """Pencereye giden her haber buradan da geçer: yazıları baloncuğa koyar."""
        tur, metin = o["tur"], o.get("metin", "")
        if tur in ("sen", "asistan", "is", "hata"):
            if self.yeni or tur == "hata":
                self.sen = self.cevap = self.is_yazi = ""
            self.yeni = tur == "hata"
            if tur == "sen":
                self.sen += metin
            elif tur == "is":
                self.is_yazi = f"{metin}…"
                self.cevap += " " if self.cevap else ""
            else:
                self.cevap += metin
                self.is_yazi = ""
            self.bitis = time.monotonic() + OKUMA_SN
        elif tur in ("bitti", "kesildi", "uyandi"):
            self.yeni = True
            self.is_yazi = ""
        self._canlandir()

    def onay_bekle(self, ozet: str) -> None:
        """Bekleyen onayın özeti, yoksa boş. Aynısı yeniden söylenirse kullanıcının kapattığı baloncuk geri gelmez."""
        if ozet != self.son_onay:
            self.son_onay = self.onay = ozet
            self.tut = bool(ozet)
            self._canlandir()

    def _balonlu(self) -> bool:
        return bool(self.onay) or time.monotonic() < self.bitis and bool((self.sen + self.cevap + self.is_yazi).strip())

    def _gerek(self) -> bool:
        return self.ad != "kapali" or self._balonlu()

    def _canlandir(self) -> None:
        with self.kilit:
            if not self.is_ and self._gerek():
                self.is_ = threading.Thread(target=self._calis, daemon=True, name="ada")
                self.is_.start()
        if self.kimlik:
            ctypes.windll.user32.PostThreadMessageW(self.kimlik, 0, 0, 0)  # beklemeden yeniden çiz

    def _calis(self) -> None:
        while True:
            try:
                self._ciz()
                hatali = False
            except Exception:
                log.exception("Ada çizilemedi")
                hatali = True
            with self.kilit:
                if hatali or not self._gerek():  # tam kapanırken yeniden konuşma başladıysa çizmeye devam et
                    self.is_, self.kimlik = None, 0
                    return

    def _ciz(self) -> None:
        """Gösterecek bir şey kalmayana kadar çizer."""
        u, g, p = _kitapliklar()
        u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        zaman, jeton = ctypes.WinDLL("winmm"), ctypes.c_void_p()
        p.GdiplusStartup(ctypes.byref(jeton), ctypes.byref(_Baslat(1)), None)
        # LAYERED | TOPMOST | TOOLWINDOW | NOACTIVATE. Adanın üstündeki ayrıca TRANSPARENT: tıklamalar adaya geçer
        pencere = u.CreateWindowExW(0x080800A8, "Static", "Asistan ada", 0x80000000, 0, 0, 1, 1, None, None, None, None)
        balon = u.CreateWindowExW(0x08080088, "Static", "Asistan baloncuk", 0x80000100, 0, 0, 1, 1, None, None, None, None)
        tuval = yazi = ada = None
        evre, genlik, alfa, nokta, bakis = 0.0, 0.3, 0.0, 0.0, 0.0
        b_alfa, b_en, b_boy, b_hedef, b_metin, b_son = 0.0, 0.0, 0.0, (0.0, 0.0), None, None
        cizilen, canli, hizli, b_gecirgen = None, True, False, False
        ileti, r, gorunur, b_gorunur = w.MSG(), w.RECT(), False, False
        # Ada kendini saniyede bir öne alıyor: bir sonraki kareyi beklemeden, o anda üstüne çık
        sira = _Olay(lambda *_: gorunur and ada and self._one_al(u, pencere, ada))
        kanca = u.SetWinEventHook(0x8004, 0x8004, None, sira, 0, 0, 0)  # EVENT_OBJECT_REORDER
        self.kimlik = ctypes.windll.kernel32.GetCurrentThreadId()
        once = time.perf_counter()
        try:
            while True:
                if canli != hizli:  # yalnızca bir şey kıpırdarken: yoksa 60 yerine 30 kare
                    (zaman.timeBeginPeriod if canli else zaman.timeEndPeriod)(1)
                    hizli = canli
                son = once + (KARE if canli else BOSTA)
                while (kalan := son - time.perf_counter()) > 0:
                    u.MsgWaitForMultipleObjectsEx(0, None, max(1, int(kalan * 1000)), 0x04FF, 4)
                    while u.PeekMessageW(ctypes.byref(ileti), None, 0, 0, 1):
                        if ileti.message == 0:
                            son = once + KARE
                        elif ileti.hWnd == balon and ileti.message in (0x0202, 0x0205):  # sol, sağ düğme bırakıldı
                            self.bitis, self.sen, self.cevap, self.is_yazi, self.onay, self.yeni, son = 0.0, "", "", "", "", True, 0.0
                            if ileti.message == 0x0202:
                                threading.Thread(target=self.tiklaninca, daemon=True).start()
                        else:
                            u.DispatchMessageW(ctypes.byref(ileti))
                simdi = time.perf_counter()
                dt, once = min(0.1, simdi - once), simdi

                if not (ada and u.IsWindow(ada)) and simdi > bakis:  # WinRust güncellenince yeniden başlıyor
                    ada, bakis = u.FindWindowW(SINIF, None), simdi + 1
                acik = bool(ada and u.IsWindowVisible(ada) and u.GetWindowRect(ada, ctypes.byref(r)))
                olcek = (u.GetDpiForWindow(ada) if acik else u.GetDpiForSystem()) / 96
                konum = yer((r.left, r.top, r.right, r.bottom), olcek) if acik else None
                hareket = HAREKET.get(self.ad)
                # Müzik çalarken adanın solunda ekolayzır var: noktayı onun üstüne koyma
                noktali = self.ad == "bekliyor" and konum and not konum[4] and not 165 < konum[2] / olcek < 180
                alfa += ((1.0 if hareket and konum else 0.0) - alfa) * min(1.0, dt * 11)
                nokta += ((1.0 if noktali else 0.0) - nokta) * min(1.0, dt * 6)
                canli = bool(hareket) or alfa > 0.02 or abs(nokta - bool(noktali)) > 0.02

                if konum and (alfa > 0.02 or nokta > 0.02 and not konum[4]):
                    taban, hiz = hareket or (0.3, 1.0)
                    hedef = max(taban + 0.12 * math.sin(simdi * 5.1) * hiz, self.hedef)
                    genlik += (hedef - genlik) * min(1.0, dt * (14 if hedef > genlik else 4))
                    evre += dt * hiz * (1.3 + 2.4 * genlik)
                    x, y, en, boy, zeminli = konum
                    if canli or cizilen != konum:
                        if not tuval or (tuval.en, tuval.boy) != (en, boy):
                            if tuval:
                                tuval.kapat()
                            tuval = _Tuval(u, g, p, en, boy)
                        tuval.ciz(evre, genlik, zeminli, alfa, nokta)
                        tuval.bas(pencere, x, y)
                        cizilen = None if canli else konum
                    if not gorunur:
                        u.ShowWindow(pencere, 4)  # SHOWNOACTIVATE
                        gorunur = True
                    self._one_al(u, pencere, ada)
                elif gorunur:
                    u.ShowWindow(pencere, 0)
                    gorunur, cizilen = False, None

                if self.ad in ("konusuyor", "bakiyor") or self.tut:
                    self.bitis = max(self.bitis, time.monotonic() + OKUMA_SN)
                # Model ekranı kullanırken baloncuk ona görünmez ve tıklamaları alttaki pencereye geçirir: yoksa örttüğü düğmelere basılamıyor
                if (gecirgen := self.ekranda() and not self.tut) != b_gecirgen:
                    b_gecirgen = gecirgen
                    u.SetWindowLongPtrW(balon, -20, 0x080800A8 if gecirgen else 0x08080088)
                    u.SetWindowDisplayAffinity(balon, 0x11 if gecirgen else 0)  # WDA_EXCLUDEFROMCAPTURE
                balonlu = self._balonlu()
                b_alfa += (balonlu - b_alfa) * min(1.0, dt * (14 if balonlu else 7))
                if b_alfa > 0.02:
                    if not yazi or yazi.olcek != olcek:
                        if yazi:
                            yazi.kapat()
                        yazi, b_metin = _Balon(u, g, p, olcek), None
                    if balonlu and b_metin != (metin := (self.sen.strip(), self.cevap.strip(), self.is_yazi, self.onay)):
                        b_hedef, b_metin, b_son = yazi.yerlestir(*metin), metin, None
                        if not b_gorunur:
                            b_en, b_boy = b_hedef
                    b_en, b_boy = (a + (h - a) * min(1.0, dt * 16) if abs(h - a) > 0.5 else h for a, h in zip((b_en, b_boy), b_hedef, strict=True))
                    if b_son != (b_en, b_boy):
                        yazi.ciz(b_en, b_boy)
                        b_son = (b_en, b_boy)
                    orta = (r.left + r.right) // 2 if acik else u.GetSystemMetrics(0) // 2
                    ust = max(r.bottom, konum[1] + konum[3] if konum else 0) + 3 * olcek if acik else 10 * olcek
                    yazi.bas(balon, orta - yazi.en // 2, round(ust), b_alfa)
                    if not b_gorunur:
                        u.ShowWindow(balon, 4)
                        u.SetWindowPos(balon, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
                        b_gorunur = True
                    canli = canli or (b_en, b_boy) != b_hedef or abs(b_alfa - balonlu) > 0.02
                elif b_gorunur:
                    u.ShowWindow(balon, 0)
                    b_gorunur, b_metin = False, None
                if not self._gerek() and not gorunur and not b_gorunur:
                    return
        finally:
            if hizli:
                zaman.timeEndPeriod(1)
            for yuzey in (tuval, yazi):
                if yuzey:
                    yuzey.kapat()
            u.UnhookWinEvent(kanca)
            u.DestroyWindow(pencere)
            u.DestroyWindow(balon)
            p.GdiplusShutdown(jeton)

    @staticmethod
    def _one_al(u, pencere: int, ada: int) -> None:
        """Katman adanın altında kaldıysa üstüne çıkar."""
        h = ada
        for _ in range(20):
            h = u.GetWindow(h, 3)  # bir üstteki
            if h == pencere:
                return
            if not h:
                break
        u.SetWindowPos(pencere, ctypes.c_void_p(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010 | 0x0200)
