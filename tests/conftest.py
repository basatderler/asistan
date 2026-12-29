import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from aiohttp.test_utils import unused_port
from google.genai import types

sys.path.insert(0, str(Path(__file__).parent.parent))
import araclar
import bilgisayar
import dosyalar
import pencere
import sunucu
from hafiza import Hafiza
from hatirlatici import Hatirlaticilar
from onay import Onay

IYI = "AIza" + "a1B2" * 9
ANAHTAR = "testteki-pencere-anahtari"  # asıl sunucu her açılışta yenisini üretir


def icerik(**k) -> types.LiveServerMessage:
    return types.LiveServerMessage(server_content=types.LiveServerContent(**k))


def ses(veri: bytes) -> types.LiveServerMessage:
    return icerik(model_turn=types.Content(role="model", parts=[types.Part(inline_data=types.Blob(data=veri, mime_type="audio/pcm;rate=24000"))]))


def duyulan(metin: str) -> types.LiveServerMessage:
    return icerik(input_transcription=types.Transcription(text=metin))


def soylenen(metin: str) -> types.LiveServerMessage:
    return icerik(output_transcription=types.Transcription(text=metin))


BITTI = dict(turn_complete=True)


def arac(ad: str, kimlik: str = "1", /, **girdi) -> types.LiveServerMessage:
    return types.LiveServerMessage(tool_call=types.LiveServerToolCall(function_calls=[types.FunctionCall(id=kimlik, name=ad, args=girdi)]))


class SahteGemini:
    """Gerçek SDK oturumunun arayüzü. `tepki(oturum, no, parca)` her ses parçasında çağrılır."""

    def __init__(self, tepki=None, hatalar=(), gecikme=0.0, arac_sonrasi=()) -> None:
        self.arac_sonrasi = arac_sonrasi
        self.tepki, self.hatalar, self.gecikme = tepki, list(hatalar), gecikme
        self.ayarlar: list[types.LiveConnectConfig] = []
        self.gelen: list[bytes] = []
        self.arac_yanitlari: list[types.FunctionResponse] = []
        self.yonergeler: list[tuple[int, str]] = []
        self.gecmis: list[tuple[int, list[tuple[str, str]]]] = []
        self.dugmeler: list[tuple[int, list[tuple[str, str]]]] = []
        self.kareler: list[tuple[str, bytes, str]] = []  # ("tur" ya da "video", görüntü, yanındaki yazı)
        self.sustu = 0  # mikrofonun kapandığı kaç kez bildirildi
        self.yazinca = None  # telefondan yazı gelince çağrılır: (oturum, metin)
        self.kare_sonrasi = None  # yeni kare modelin önüne gelince çağrılır

    @asynccontextmanager
    async def baglan(self, ayar):
        self.ayarlar.append(ayar)
        await asyncio.sleep(self.gecikme)
        if self.hatalar and (h := self.hatalar.pop(0)):
            raise h
        yield Oturum(self, len(self.ayarlar))


class Oturum:
    def __init__(self, gemini, no) -> None:
        self.gemini, self.no, self.sayac, self.kuyruk = gemini, no, 0, asyncio.Queue()

    def ver(self, *iletiler) -> None:
        for i in iletiler:
            self.kuyruk.put_nowait(i)

    async def send_realtime_input(self, *, audio=None, video=None, audio_stream_end=None) -> None:
        if audio_stream_end:
            self.gemini.sustu += 1
            return
        if video:
            assert video.mime_type == "image/jpeg"
            self.gemini.kareler.append(("video", video.data, ""))
            return
        assert audio.mime_type == "audio/pcm;rate=16000"
        self.sayac += 1
        self.gemini.gelen.append(audio.data)
        if self.gemini.tepki:
            self.gemini.tepki(self, self.sayac)

    async def send_tool_response(self, *, function_responses) -> None:
        self.gemini.arac_yanitlari += function_responses
        if self.gemini.arac_sonrasi:
            self.ver(*self.gemini.arac_sonrasi)

    async def send_context_update(self, *, system_instruction) -> None:
        self.gemini.yonergeler.append((self.no, system_instruction))

    async def send_client_content(self, *, turns, turn_complete) -> None:
        if (resim := turns[0].parts[0].inline_data) and turn_complete:
            self.gemini.kareler.append(("tur", resim.data, turns[0].parts[1].text))
            if self.gemini.kare_sonrasi:
                self.gemini.kare_sonrasi(self, len(self.gemini.kareler))
            return
        if turn_complete and self.gemini.yazinca and not turns[0].parts[0].text.startswith("["):
            return self.gemini.yazinca(self, turns[0].parts[0].text)
        (self.gemini.dugmeler if turn_complete else self.gemini.gecmis).append((self.no, [(t.role, t.parts[0].text) for t in turns]))

    async def receive(self):
        while True:
            m = await self.kuyruk.get()
            if isinstance(m, Exception):
                raise m
            yield m
            if m.server_content and m.server_content.turn_complete:
                return


@pytest.fixture(autouse=True)
def ayri_dizin(tmp_path, monkeypatch):
    """Testler gerçek ayarlara, günlüğe ve parola kasasına dokunmaz."""
    kasa: dict[str, str] = {}
    monkeypatch.setattr(sunucu, "DIZIN", tmp_path)
    monkeypatch.setattr(sunucu, "TEPKI_SN", 0)  # sahte Gemini anında yanıt verir

    def yasak(*a, **k):
        raise AssertionError(f"test gerçek bir şey açmaya çalıştı: {a}")

    monkeypatch.setattr(pencere.Pencere, "_ac", yasak)
    monkeypatch.setattr(pencere, "_ileti", yasak)
    monkeypatch.setattr(pencere, "_bip", yasak)
    monkeypatch.setattr(pencere, "_iletiyi_kapat", yasak, raising=False)
    monkeypatch.setattr(bilgisayar, "uyku_sn", lambda: 0)  # bu bilgisayarın güç ayarı sonucu değiştirmesin
    monkeypatch.setattr(sunucu, "uyar", yasak)
    monkeypatch.setattr(bilgisayar.os, "startfile", yasak)
    monkeypatch.setattr(bilgisayar.webbrowser, "open", yasak)
    monkeypatch.setattr(bilgisayar, "_hoparlor", yasak)
    monkeypatch.setattr(bilgisayar, "klasorde_goster", yasak)
    monkeypatch.setattr(bilgisayar, "_kapat", yasak)  # kullanıcının açık pencereleri
    kokler = {"İndirilenler": tmp_path / "ind", "Belgeler": tmp_path / "bel"}
    for k in (*kokler.values(), tmp_path / "cop"):
        k.mkdir()
    monkeypatch.setattr(dosyalar, "klasorler", lambda: kokler)
    monkeypatch.setattr(dosyalar, "send2trash", lambda y: Path(y).rename(tmp_path / "cop" / Path(y).name))
    monkeypatch.setattr(sunucu.keyring, "get_password", lambda ad, kim: kasa.get(ad))
    monkeypatch.setattr(sunucu.keyring, "set_password", lambda ad, kim, deger: kasa.__setitem__(ad, deger))
    return kasa


@pytest.fixture
def ortam(tmp_path):
    async def degistir(yeni):
        return {"degisti": yeni}

    async def soz():
        return ""

    return araclar.Ortam("Ankara", Hatirlaticilar(tmp_path / "h.json"), degistir, Hafiza(tmp_path / "hafiza.json"), Onay(), dosyalar.Dosyalar(), 0, soz)


@pytest.fixture
async def ac(aiohttp_server):
    async def _ac(gemini, dene=None, uyandirici=None, ada=None, pencere=None, ekran=None, durdurucu=None, tailscale=None, danis=None):
        async def kabul(anahtar):
            return None

        async def danisilmaz(istem, sema):
            raise AssertionError("test gerçek modele sormaya çalıştı")

        kapi = unused_port()
        _ac.son = sunucu.uygulama(gemini.baglan, dene or kabul, kapi, uyandirici, ada, pencere, ekran, durdurucu, tailscale, unused_port(), danis or danisilmaz)
        _ac.son["pencere_anahtari"] = ANAHTAR
        await aiohttp_server(_ac.son, port=kapi)
        return f"http://127.0.0.1:{kapi}"

    return _ac
