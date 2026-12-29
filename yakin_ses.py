"""Yalnızca yakındaki kullanıcının sesini geçirir. Televizyon ve odanın öbür ucundaki konuşmalar yerine sessizlik gider.

Ölçü, kullanıcının "Asistan" derkenki ses düzeyidir: her uyandırmada yeniden öğrenilir, yani uzaktan
seslenen de duyulur. Sayfada otomatik ses yükseltme kapalı olmalı: açıkken uzaktaki sesi yakına getiriyor.
"""

import array
import collections
import math

ORNEK = 640  # 40 ms, 16 kHz
FARK_DB = 5  # kullanıcının düzeyinden bu kadar kısık ses uzaktan sayılır
PENCERE = 5  # düzey bu kadar parçanın (200 ms) ortalamasıdır: tek bir tıkırtı veya vurgulu hece kapıyı açmasın
ONCE = 12  # kapı açılınca önceki bu kadar parça da gider: sözün kısık başı kesilmesin
SONRA = 15  # söz arasındaki kısa duraklarda kapanmasın
EN_AZ = 0.004  # bundan kısık ses kullanıcının düzeyi sayılmaz
HEDEF = 0.1  # otomatik yükseltme kapalı: kısık mikrofonda kullanıcının sesi buna çıkarılır
EN_COK_KAT = 8.0


def enerji(parca: bytes) -> float:
    a = array.array("h", parca[: len(parca) & ~1])
    return sum(x * x for x in a) / (len(a) or 1) / 32768**2


class YakinSes:
    def __init__(self) -> None:
        self.duzey: float | None = None  # bilinmiyorsa her ses geçer
        self.tepe = 0.0  # son sorulduğundan beri geçen en yüksek ses
        self.sifirla()

    def sifirla(self) -> None:
        self.son: collections.deque[float] = collections.deque(maxlen=PENCERE)
        self.bekleyen: collections.deque[bytes] = collections.deque(maxlen=ONCE)
        self.kalan = 0

    @property
    def esik(self) -> float:
        return (self.duzey or 0.0) * 10 ** (-FARK_DB / 20)

    def ogren(self, soz: bytes) -> None:
        """`soz`: kullanıcının uyandırma sözü."""
        self.sifirla()
        e = [enerji(soz[i : i + 2 * ORNEK]) for i in range(0, len(soz) - 2 * ORNEK + 1, 2 * ORNEK)]
        n = min(PENCERE, len(e))
        if n and (duzey := math.sqrt(max(sum(e[i : i + n]) / n for i in range(len(e) - n + 1)))) >= EN_AZ:
            self.duzey = duzey
            self.kalan = SONRA  # uyandırma sözünün ardından ara vermeden söylenen kesilmesin

    def fark(self) -> int | None:
        """Son sözün, uyandırma sözüne göre düzeyi (dB). Günlükte durur: televizyon hâlâ geçiyorsa eşik buna göre ayarlanır."""
        tepe, self.tepe = self.tepe, 0.0
        return round(20 * math.log10(tepe / self.duzey)) if tepe and self.duzey else None

    def yukselt(self, ses: bytes) -> bytes:
        kat = min(EN_COK_KAT, HEDEF / self.duzey) if self.duzey else 1.0
        if kat <= 1:
            return ses
        return array.array("h", [max(-32768, min(32767, int(x * kat))) for x in array.array("h", ses[: len(ses) & ~1])]).tobytes()

    def gecir(self, parca: bytes) -> bytes:
        if self.duzey is None:
            return parca
        self.son.append(enerji(parca))
        if (simdi := math.sqrt(sum(self.son) / PENCERE)) >= self.esik:
            self.kalan, self.tepe = SONRA, max(self.tepe, simdi)
        elif self.kalan:
            self.kalan -= 1
        if not self.kalan:
            self.bekleyen.append(parca)
            return bytes(len(parca))
        ses = b"".join(self.bekleyen) + parca
        self.bekleyen.clear()
        return self.yukselt(ses)
