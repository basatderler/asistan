# Üçüncü taraf bileşenler

Asistan'ın kendi kodu [MIT](https://github.com/basatderler/asistan/blob/main/LICENSE) lisanslıdır. Kurulum dosyası ayrıca şunları içerir; lisans metinleri kurulu klasörde `_internal\lisanslar` altındadır.

| Bileşen | Lisans |
|---|---|
| [Vosk](https://github.com/alphacep/vosk-api) ve `vosk-model-small-tr-0.3` ses modeli | Apache 2.0 |
| MinGW-w64 GCC çalışma kitaplıkları (Vosk ile gelir) | GPL 3.0, GCC Runtime Library Exception; winpthreads MIT |
| [Python](https://www.python.org) | PSF |
| [PyInstaller](https://pyinstaller.org) başlatıcısı | GPL 2.0, dağıtım istisnasıyla |
| [certifi](https://github.com/certifi/python-certifi), [tqdm](https://github.com/tqdm/tqdm) | MPL 2.0 (tqdm: MPL 2.0 ve MIT); değiştirilmeden kullanılır |
| Microsoft WebView2 SDK (pywebview ile gelir) | BSD benzeri Microsoft lisansı |
| aiohttp, google-genai, requests ve diğer Apache 2.0 kütüphaneleri | Apache 2.0 |
| bottle, comtypes, ddgs, keyring, lxml, primp, pycaw, pydantic, pythonnet, pywebview, Send2Trash, websockets ve diğerleri | MIT veya BSD |

Android uygulaması AndroidX, Jetpack Compose, Kotlin, kotlinx.coroutines ve OkHttp kullanır (hepsi Apache 2.0).

WebView2 çalışma ortamı, Tailscale, WinRust ve RustDesk pakete dahil değildir; WebView2 eksikse kurulum Microsoft'tan indirir. Gemini, Google'ın hizmetidir ve kendi koşullarına tabidir.
