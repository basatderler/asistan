"""Uyandırma sözü "Asistan" ve ekran kullanılırken "Dur". Tamamen bu bilgisayarda çalışır, hiçbir ses dışarı gitmez.

İki aşama: küçük sözlüklü tanıyıcı sürekli dinler ve benzer her sesi yakalar; şüpheli
an, geniş sözlükle bir kez daha dinlenir ("Pakistan" ve "istasyon" burada elenir).
"""

import json
import re
from functools import cache
from pathlib import Path

from vosk import KaldiRecognizer, Model, SetLogLevel

SOZ = "asistan"
HZ = 16000
SANIYE = HZ * 2  # 16 bitlik ses
BELLEK = int(2.6 * SANIYE)
BAS, SON = 0.2, 0.33  # ikinci dinlemede sesin iki yanına eklenen sessizlik (sn)
PAY = 0.15  # sözün başından bu kadar önce kes
DUR_PAY = 1.0  # "dur" ancak bu kadar sonra tanınıyor: daha azı sözün başını keser
SECENEK = 15  # geniş sözlüğün bu kadar tahminine bakılır
# Sık kelimeler: gündelik konuşma bunlara uyar, ikinci aşamaya daha az iş düşer
SIK = """acaba adam akşam altında ama anladım ankara ancak arasında artık aslında asla asıl ay aynı ayrıca az başka baş bazı belki ben benim beş biliyor bin bir biraz
birçok biz bizim böyle bu bugün büyük bütün çocuk çok çünkü da daha dakika de dedi değil devlet diye dört dün dünya eğer el en etmek etti ev evet fakat gece geldi gerek gibi
gitti göre göz gün güzel hala hangi hayır hem hemen her hiç için içinde iki ile ilk insan ise istasyon istiyorum iş iyi kadar kadın karşı kendi ki kim küçük lazım mi mı
müzik nasıl ne neden nerede o olan olarak oldu olduğu olmak olsun olur on ona onlar onu önce öyle pakistan para resim saat sadece sen sistem siz son sonra su sürekli şehir şey şimdi şu
tamam tane tarafından türkiye tüm üç ülke üzerinde var ve veya ya yani yapmak yaptı yarın yeni yer yıl yok yol yüz zaman""".split()

# "Dur"a benzeyenler: küçük sözlükte olmazlarsa hepsi "dur" diye duyulur
BENZER = "durum durma durmadan durak dört doğru dün tur dil türk duru dolar artık şunu".split()
DUR_ILK = re.compile(r"((asistan|hayır|tamam) )*(dur|durdur)( .*)?")
DUR_TAM = re.compile(r"((asistan|hayır|tamam) )*(dur|durdur)( (dur|durdur|artık|asistan|lütfen|hemen|şunu|tamam|yeter))*")

SetLogLevel(-1)


class Uyandirma:
    def __init__(self, model: Model) -> None:
        self.model = model
        self.bellek = bytearray()
        self.adet = 0
        self.tani = KaldiRecognizer(model, HZ, json.dumps([SOZ, f"hey {SOZ}", *SIK, "[unk]"], ensure_ascii=False))
        self.genis = KaldiRecognizer(model, HZ)
        self.genis.SetMaxAlternatives(SECENEK)
        self.genis.SetWords(True)
        self.dinlenen = 0.0  # geniş tanıyıcının saati hiç sıfırlanmıyor

    def dinle(self, parca: bytes) -> bytes | None:
        """Söz duyulduysa, sözün başından bu ana kadarki sesi döndürür. Öncesini döndürmez: o, dışarı gitmemeli."""
        self.bellek += parca
        del self.bellek[:-BELLEK]
        bitti = self.tani.AcceptWaveform(parca)
        metin = json.loads(self.tani.Result() if bitti else self.tani.PartialResult())
        self.adet = self.adet + 1 if SOZ in (metin.get("text") or metin.get("partial") or "").split() else 0
        if not self.adet or (self.adet < 3 and not bitti):
            return None
        self.adet = 0
        self.tani.Reset()
        ses = bytes(self.bellek)
        bas = self._sozun_basi(ses)
        if bas is None:
            return None
        self.bellek.clear()
        return ses[int(max(0.0, bas - PAY) * HZ) * 2 :]

    def _sozun_basi(self, ses: bytes) -> float | None:
        """Geniş sözlük de aynı sözü duyduysa sözün başladığı saniye."""
        r, once = self.genis, self.dinlenen
        dolgulu = bytes(int(BAS * HZ) * 2) + ses + bytes(int(SON * HZ) * 2)
        self.dinlenen += len(dolgulu) / SANIYE
        r.Reset()
        r.AcceptWaveform(dolgulu)
        for tahmin in json.loads(r.FinalResult())["alternatives"]:
            for k in tahmin.get("result", []):
                if k["word"].startswith(SOZ):
                    return k["start"] - once - BAS
        return None


class Durdurma:
    """Söz yalnızca "dur"dan ibaretse duyar. Google bunu bazen "Dört" diye yazıya döküyor, durdurma ona kalmasın."""

    def __init__(self, model: Model) -> None:
        self.tani = KaldiRecognizer(model, HZ, json.dumps(["dur", "durdur", "asistan", "hayır", "tamam", *BENZER, "[unk]"], ensure_ascii=False))
        self.genis = KaldiRecognizer(model, HZ)
        self.genis.SetMaxAlternatives(5)
        self.bellek = bytearray()
        self.adet = 0

    def sifirla(self) -> None:
        self.tani.Reset()
        self.bellek.clear()
        self.adet = 0

    def dinle(self, parca: bytes) -> bool:
        self.bellek += parca
        bitti = self.tani.AcceptWaveform(parca)
        metin = json.loads(self.tani.Result() if bitti else self.tani.PartialResult())
        metin = metin.get("text") or metin.get("partial") or ""
        self.adet = self.adet + 1 if DUR_ILK.fullmatch(metin) else 0
        duyuldu = bool(self.adet) and (bitti or self.adet % 6 == 4) and self._dogrula()
        if duyuldu:
            self.sifirla()
        elif bitti or not metin:  # önceki söz bitti: sonrakiyle karışmasın
            del self.bellek[: -int(DUR_PAY * SANIYE)]
        else:
            del self.bellek[: -2 * SANIYE]
        return duyuldu

    def _dogrula(self) -> bool:
        self.genis.Reset()
        self.genis.AcceptWaveform(bytes(int(BAS * HZ) * 2) + bytes(self.bellek) + bytes(int(SON * HZ) * 2))
        return any(DUR_TAM.fullmatch(t["text"].strip()) for t in json.loads(self.genis.FinalResult())["alternatives"])


def var_mi(dizin: Path) -> bool:
    return (dizin / "final.mdl").exists()


@cache
def model_yukle(dizin: Path) -> Model:
    return Model(str(dizin))
