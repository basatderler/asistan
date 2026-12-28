"""Ekranı görülebilir hale getirme: uyandırma, sanal ekran, kilit perdesi."""

import hazirlik
import pytest
from hazirlik import EKRAN_YOK, KILITLI, OLMADI, Hazirlik


class SahteGuc:
    def __init__(self, ekran=1, perde=False, kilit=False, surucu=True):
        self.ekran, self.perde_, self.kilit, self.surucu, self.olan = ekran, perde, kilit, surucu, []
        self.dokununca = lambda: setattr(self, "perde_", False)

    def kilitli(self):
        return self.kilit

    def uyandir(self):
        self.olan.append("uyandır")

    def uyanik_tut(self, acik):
        self.olan.append(f"uyanık {acik}")

    def ekran_sayisi(self):
        return self.ekran

    def ekran_var(self):
        return self.ekran > 0

    def tak(self, ekle):
        self.olan.append("tak" if ekle else "çıkar")
        if self.surucu:
            self.ekran += 1 if ekle else -1
        return self.surucu

    def perde(self):
        return self.perde_

    def dokun(self):
        self.olan.append("dokun")
        self.dokununca()

    def bos(self):
        return not self.ekran or self.perde_


@pytest.fixture(autouse=True)
def hizli(monkeypatch):
    monkeypatch.setattr(hazirlik.time, "sleep", lambda s: None)
    monkeypatch.setattr(hazirlik, "SURE_SN", 0.3)


def test_acik_ekrana_dokunulmaz():
    d = SahteGuc()
    assert Hazirlik(d).hazirla() == "" and d.olan == ["uyandır"]


def test_kapali_kapak_ve_perde_asilir_is_bitince_ekran_cikarilir():
    d = SahteGuc(ekran=0, perde=True)
    h = Hazirlik(d)
    assert h.hazirla() == "" and d.olan == ["uyandır", "tak", "dokun"]
    assert h.hazirla() == "" and d.olan.count("tak") == 1
    h.cikar()
    h.cikar()
    assert d.olan.count("çıkar") == 1 and d.ekran == 0


def test_baskasinin_sanal_ekrani_cikarilmaz():
    d = SahteGuc()
    h = Hazirlik(d)
    h.hazirla()
    h.cikar()
    assert "çıkar" not in d.olan


def test_kilitli_oturuma_dokunulmaz():
    d = SahteGuc(ekran=0, perde=True, kilit=True)
    h = Hazirlik(d)
    assert h.hazirla() == KILITLI and d.olan == []
    h.tut(True)
    assert d.olan == ["uyanık True"]


def test_perde_kalkarken_kilitlendigi_anlasilirsa_birakir():
    d = SahteGuc(perde=True)
    d.dokununca = lambda: setattr(d, "kilit", True)
    assert Hazirlik(d).hazirla() == KILITLI and d.olan.count("dokun") == 1


def test_kalkmayan_perde_ve_olmayan_surucu_soylenir():
    d = SahteGuc(perde=True)
    d.dokununca = lambda: None
    assert Hazirlik(d).hazirla() == OLMADI and d.olan.count("dokun") == 1  # durmadan tuşa basmaz
    d = SahteGuc(ekran=0, surucu=False)
    h = Hazirlik(d)
    assert h.hazirla() == EKRAN_YOK and not h.taktik


def test_telefon_bagliyken_uyanik_kalir_kapak_acilinca_sanal_ekran_cikar():
    d = SahteGuc(ekran=0, perde=True)
    h = Hazirlik(d)
    h.tut(True)
    assert d.olan == ["uyanık True", "uyandır", "dokun"]  # görüntü istenene kadar sanal ekran takılmaz
    h.tut(True)
    assert len(d.olan) == 3
    h.hazirla()
    d.ekran = 2
    h.tut(True)
    assert d.olan[-1] == "çıkar"
    h.tut(False)
    assert d.olan[-1] == "uyanık False"


def test_is_surerken_ekran_giderse_yerine_takilir():
    d = SahteGuc()
    h = Hazirlik(d)
    h.yenile()
    assert d.olan == []
    d.ekran = 0
    h.yenile(bekle=True)
    assert d.olan == ["tak"] and h.taktik
