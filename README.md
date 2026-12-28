# Asistan

Türkçe sesli asistan. Ekranın üstündeki dinamik adada (WinRust) yaşar, Gemini Live ile konuşur.

https://github.com/user-attachments/assets/0e25c161-0081-40d5-a16e-ee265cff97f6

41 saniyelik tanıtım. Oynatıcı sessiz başlar, sesini hoparlör simgesinden aç. Görüntüdeki masaüstü, kişiler ve iletiler uydurmadır.

- **Aç:** `Asistan` kısayoluna (veya `Asistan.cmd`) çift tıkla. İlk açılışta Gemini anahtarını pencereye gir. Zaten çalışıyorsa kısayol penceresini gösterir.
- **Konuş:** Düğmeye, Boşluk'a veya her yerden Ctrl+Alt+Boşluk'a bas.
- **Adıyla uyandır:** “Asistan” deyince uyan seçeneğini aç, sonra "Asistan, bugün hava nasıl?" de. 15 saniye sessizlikten sonra yeniden adını bekler. Beklerken ses yalnızca bu bilgisayarda dinlenir, Google'a gitmez.
- **Bilgisayarla birlikte başlar:** Başlangıç klasöründeki `Asistan` kısayolu (`sunucu.py --kucuk`) programı penceresini göstermeden açar. İstemezsen Görev Yöneticisi > Başlangıç uygulamaları'ndan kapat.
- **Ada:** Soldaki turkuaz nokta "Asistan" denmesini beklediğini gösterir. Dinlerken renkler salınır, duyduğu söz ve cevabı adanın altındaki baloncukta çıkar. Baloncuğa sol tık pencereyi açar, sağ tık baloncuğu kapatır.
- **Pencere:** "Pencereni aç" de, baloncuğa tıkla veya kısayola bas. Pencereyi kapatınca program durmaz: mikrofon Chrome'da olduğu için yerine görünmez bir pencere açılır. Alarm çalınca pencere kendiliğinden gelir.
- **Ekranı kullandır:** Pencereden “Ekranımı görüp kullanabilsin” seçeneğini aç, sonra "Not Defteri'ne şunu yaz", "bu listede kahveyi işaretle" gibi iste. Ekrana yalnızca sen isteyince bakar; o sırada ekranın çevresi turkuaz olur.
  - Durdurmak için "dur" de veya iki kez Esc'e bas. "Dur" bu bilgisayarda çevrimdışı da dinlenir. Fareyi veya klavyeyi kullanırsan bekler, bırakınca sürdürür.
  - Gönder, Sil, Öde, Paylaş gibi düğmelere ve mesaj kutusunda Enter'a basmadan önce "evet" demeni bekler. Şifre kutusuna, komut satırına ve kendi penceresine dokunmaz.
  - Ekran görüntüleri Gemini'ye gider, bu bilgisayara kaydedilmez. Ücretsiz anahtarda Google bunları ürünlerini geliştirmek için kullanabilir ve görevliler görebilir: o sırada özel bir şey açık olmasın.
- **Pencere kapat:** "PowerShell'i kapat", "bu pencereyi kapat". Ekran izni gerekmez, komut satırı dahil her pencerede çalışır ve X'e basmakla aynıdır: kaydedilmemiş iş varsa program yine sorar. Birden çok pencere uyarsa veya bir tarayıcı sekmesinin adı söylenirse önce sorar, "bütün pencereleri kapat" için "evet" bekler.
- **Telefondan kullan:** Android uygulaması `android/` klasöründe. Telefon bilgisayara yalnızca Tailscale üzerinden ulaşır, internete kapı açılmaz.
  1. Telefonda ve bilgisayarda Tailscale aynı hesapla açık olsun.
  2. Bilgisayardaki pencerede **Telefon bağla**, sonra **Kod al**. Kod 5 dakika ve tek kullanım geçerlidir.
  3. Telefondaki uygulamada adresi ve kodu gir.
  - Yazarak veya konuşarak iste. Ekran kullanılırken görüntü telefona gelir; basılacak yer basmadan önce işaretlenir, onay düğmeleri de telefonda çıkar. **Durdur** hemen durdurur.
  - Aynı anda tek yer dinler: telefon bağlanınca bilgisayardaki pencere bırakır, düğmesine basınca geri alır.
  - Telefon kaybolursa **Telefon bağla** penceresinden kaldır.
  - Ekran uyumuşsa veya dizüstünün kapağı kapalıysa Asistan ekranı uyandırır; etkin ekran yoksa RustDesk'in kurduğu sanal ekranı takar, iş bitip telefon ayrılınca çıkarır. Telefon bağlıyken (ekran izni açıksa) bilgisayar uyumaz ve kendiliğinden kilitlenmez.
  - Windows gerçekten kilitlenmişse (parola istiyorsa) ekran kullanılamaz, konuşma çalışır. Kilidi RustDesk ile açıp devam edebilirsin.
- **Tamamen kapat:** Penceredeki **Tamamen kapat** düğmesi. Yeniden açılana kadar hatırlatıcılar da çalmaz.

| Dosya | İşi |
|---|---|
| `sunucu.py` | Pencere ile Gemini arasındaki köprü, ayarlar, kısayol tuşu |
| `araclar.py` | Araçların tanımları; hava durumu, döviz kuru, arama, saat |
| `bilgisayar.py` | Uygulama ve site açma, mesaj taslağı, bilgisayarın sesi |
| `hatirlatici.py` | Hatırlatıcılar ve alarmlar |
| `hafiza.py` | Kullanıcı hakkında aklında tuttukları |
| `dosyalar.py` | Dosya bulma, açma, Geri Dönüşüm Kutusu'na taşıma |
| `onay.py` | Silmeden önce onay: kararı model değil, kullanıcının sözü veya düğme verir |
| `ekran.py` | Ekranı görme, fare, klavye; basmadan önce Windows'a orada ne olduğunu sorar |
| `telefon.py` | Telefon eşleştirme (kod, anahtar), Tailscale kapısı |
| `hazirlik.py` | Ekranı görülebilir hale getirme: uyandırma, sanal ekran, parola istemeyen kilit perdesi |
| `uyandirma.py` | "Asistan" sözünü ve ekran kullanılırken "dur"u çevrimdışı tanır (Vosk) |
| `ada.py` | Dinamik adadaki renkler, nokta ve cevap baloncuğu. WinRust'ı değiştirmez, üstüne kendi saydam pencerelerini çizer |
| `pencere.py` | Chrome penceresini görünmez tutar, gösterir, kapatılırsa yeniden açar |
| `web/` | Pencere: mikrofon, hoparlör, yazılar, alarm sesi, 20 cümlelik test |
| `android/` | Telefon uygulaması (Kotlin, Compose) |
| `tests/` | `uv run pytest` (Chrome gerekir) |

Anahtar Windows Kimlik Bilgileri Yöneticisi'nde (`asistan-gemini`); ayarlar, hatırlatıcılar, hafıza ve konuşma günlüğü `%USERPROFILE%\.asistan` klasöründe durur.
Model `ASISTAN_MODEL` ortam değişkeniyle değiştirilebilir.
Uyandırma için [vosk-model-small-tr-0.3](https://alphacephei.com/vosk/models) (Apache 2.0) içeriği `%USERPROFILE%\.asistan\model` klasöründe olmalı. Yoksa uyandırma kapalı kalır, "dur" da yalnızca Google'ın yazıya dökmesinden anlaşılır.
Telefon uygulaması: `android` klasöründe `gradlew :app:testDebugUnitTest :app:assembleRelease`, çıktı `app/build/outputs/apk/release/app-release.apk`. İmza için `android/asistan.jks` ve `android/keystore.properties` gerekir; ikisi de depoda yok, yedeğini ayrı sakla. Kaybolursa telefondaki uygulama güncellenemez, kaldırılıp yeniden kurulur. `-Pdeneme` yalnızca öykünücü içindir, telefona o sürümü kurma.
