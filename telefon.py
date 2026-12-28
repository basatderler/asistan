"""Telefondaki Asistan uygulamasını tanıma ve ona ulaşma.

Telefon ucu yalnızca bu bilgisayarın içini (127.0.0.1) dinler; telefona onu Tailscale taşır, yani ev ağındaki veya
internetteki başkaları göremez. Telefon bir kez 6 haneli kodla eşleşir, sonra her bağlantıda kendisine verilen
anahtarı gösterir. Burada anahtarın kendisi değil, özeti durur.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import shutil
import subprocess
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

KAPI = 8766
KOD_SN = 300
EN_COK_DENEME = 5  # sonra kod geçersiz olur: 6 hane denenerek bulunamasın


def _ozet(anahtar: str) -> str:
    return hashlib.sha256(anahtar.encode()).hexdigest()


class Telefonlar:
    def __init__(self, yol: Path, degisti: Callable[[], None] = lambda: None) -> None:
        self.yol, self.degisti = yol, degisti
        self.kod, self.son, self.kalan = "", 0.0, 0
        self.bagli: str | None = None  # şu an Asistan'ı kullanan telefonun adı
        try:
            kayitli = json.loads(yol.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            kayitli = []
        self.liste = [t for t in kayitli if isinstance(t, dict) and {"no", "ad", "ozet", "eklendi"} <= t.keys()] if isinstance(kayitli, list) else []

    def goster(self) -> list[dict]:
        return [{k: t[k] for k in ("no", "ad", "eklendi")} for t in self.liste]

    def _yaz(self) -> None:
        self.yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = self.yol.with_suffix(".yeni")
        gecici.write_text(json.dumps(self.liste, ensure_ascii=False, indent=2), encoding="utf-8")
        gecici.replace(self.yol)
        self.degisti()

    def kod_uret(self) -> dict:
        self.kod, self.son, self.kalan = f"{secrets.randbelow(10**6):06d}", time.monotonic() + KOD_SN, EN_COK_DENEME
        return {"kod": self.kod, "sure": KOD_SN}

    def esle(self, kod: str, ad: str) -> dict:
        """Kod doğruysa telefona yeni bir anahtar verir. Kod tek kullanımlıktır."""
        if not self.kod or time.monotonic() > self.son:
            self.kod = ""
            return {"hata": "Kodun süresi dolmuş. Bilgisayardaki pencereden yeni kod alın."}
        if not hmac.compare_digest(self.kod.encode(), kod.encode()):
            self.kalan -= 1
            if self.kalan <= 0:
                self.kod = ""
                return {"hata": "Kod çok kez yanlış girildi. Bilgisayardaki pencereden yeni kod alın."}
            return {"hata": "Kod yanlış. Bilgisayardaki pencerede yazan 6 haneyi girin."}
        self.kod, anahtar = "", secrets.token_urlsafe(32)
        ad = re.sub(r"[^\w .,'()+-]", "", ad).strip()[:40] or "Telefon"
        self.liste.append({"no": max((t["no"] for t in self.liste), default=0) + 1, "ad": ad, "ozet": _ozet(anahtar), "eklendi": f"{datetime.now():%d.%m.%Y}"})
        self._yaz()
        return {"anahtar": anahtar}

    def tani(self, baslik: str | None) -> dict | None:
        """`Authorization: Bearer ...` başlığındaki anahtarın sahibi."""
        if not baslik or not baslik.startswith("Bearer "):
            return None
        ozet = _ozet(baslik[7:].strip())
        return next((t for t in self.liste if hmac.compare_digest(t["ozet"], ozet)), None)

    def sil(self, no: int) -> bool:
        kalan = [t for t in self.liste if t["no"] != no]
        silindi = len(kalan) < len(self.liste)
        self.liste = kalan
        if silindi:
            self._yaz()
        return silindi


class Tailscale:
    """Telefon ucunu yalnızca kullanıcının kendi Tailscale ağına açar. Ayar Tailscale'de kalıcıdır."""

    def _calistir(self, *girdi: str) -> str:
        yol = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
        try:
            s = subprocess.run([yol, *girdi], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except FileNotFoundError:
            raise OSError("Tailscale bu bilgisayarda kurulu değil.") from None
        except subprocess.TimeoutExpired:
            raise OSError("Tailscale yanıt vermedi. Açık ve oturumunuzun bağlı olduğundan emin olun.") from None
        if s.returncode:
            raise OSError(f"Tailscale: {(s.stderr or s.stdout).strip()[:200] or 'bilinmeyen hata'}")
        return s.stdout

    def ac(self, kapi: int = KAPI) -> str:
        """Telefonun yazacağı adres."""
        adres = self._calistir("ip", "-4").split()
        if not adres:
            raise OSError("Tailscale bağlı değil. Tailscale'i açıp yeniden deneyin.")
        self._calistir("serve", "--bg", f"--tcp={kapi}", f"tcp://127.0.0.1:{kapi}")
        return adres[0]

    def kapat(self, kapi: int = KAPI) -> None:
        self._calistir("serve", f"--tcp={kapi}", "off")
