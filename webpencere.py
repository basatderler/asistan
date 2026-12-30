"""Asistan'ın penceresi: `web/` sayfasını WebView2 ile gösterir. Ayrı bir süreçtir; `pencere.py` açar, gizler ve kapatır.

WebView2 Windows ile gelir, kullanıcının hangi tarayıcıyı kurduğu fark etmez.
Kullanım: webpencere.py <adres> <profil klasörü>, sayfayı bir kez açan anahtar ASISTAN_PENCERE_ANAHTARI ortam değişkeninde
"""

import ctypes
import os
import sys
from pathlib import Path

import webview

BASLIK = "Asistan"
SIMGE = Path(__file__).with_name("web") / "simge.ico"
KIMLIK = "basatderler.Asistan"  # görev çubuğu pencereyi Python'a değil Asistan'a ait saysın; kurulum.iss ile aynı
ZEMIN = "#101214"  # sayfanın zemini: açılırken beyaz yanıp sönmesin


def hazirla(pencere: webview.Window, adres: str) -> None:
    def izin_istenince(_, istek) -> None:
        """Mikrofonu yalnızca kendi sayfamız kullanabilir. Kamera, konum gibi öteki izinler hep kapalıdır."""
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind as Tur
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionState as Karar

        istek.State = Karar.Allow if istek.PermissionKind == Tur.Microphone and str(istek.Uri).startswith(adres) else Karar.Deny

    def acilinca(gorunum, sonuc) -> None:
        if sonuc.IsSuccess:
            gorunum.CoreWebView2.PermissionRequested += izin_istenince
            gorunum.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True  # sağ tıkla yapıştırma

    pencere.native.webview.CoreWebView2InitializationCompleted += acilinca


def main() -> None:
    adres, profil = sys.argv[-2:]
    anahtar = os.environ.pop("ASISTAN_PENCERE_ANAHTARI", "")  # açılan tarayıcı süreçlerine geçmesin
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(KIMLIK)
    pencere = webview.create_window(BASLIK, f"{adres}?anahtar={anahtar}", width=460, height=760, min_size=(360, 480), hidden=True, background_color=ZEMIN, text_select=True)
    pencere.events.before_show += lambda: hazirla(pencere, adres)
    webview.start(gui="edgechromium", private_mode=False, storage_path=profil, icon=str(SIMGE))


if __name__ == "__main__":
    main()
