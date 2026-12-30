# Asistan

Windows için Türkçe sesli asistan. Gemini Live ile konuşur; uygulama ve dosya açar, hatırlatıcı kurar, internette arar, izin verirsen ekranı görüp fare ve klavyeyi kullanır. Telefondan da kullanılabilir.

*A Turkish-speaking voice assistant for Windows, built on Gemini Live, with an Android companion app. The interface and docs are in Turkish.*

**[Son sürümü indir](https://github.com/basatderler/asistan/releases/latest)**

https://github.com/user-attachments/assets/2996cf17-19bb-4d69-b1a3-c3d2604beec5

41 saniyelik tanıtım. Oynatıcı sessiz başlar, sesini hoparlör simgesinden aç. Görüntüdeki masaüstü, kişiler ve iletiler uydurmadır.

## Kurulum

**Bilgisayar** (Windows 10 1803 veya üstü, 64 bit)

1. [Son sürümden](https://github.com/basatderler/asistan/releases/latest) `Asistan-Kurulum-….exe` dosyasını indirip çalıştır. Yönetici izni istemez.
2. Dosya dijital imzalı olmadığı için Windows "bilgisayarınızı korudu" diyebilir: **Ek bilgi > Yine de çalıştır**. Dosyanın bozulmadığını sürümdeki `SHA256SUMS.txt` ile denetleyebilirsin.
3. [Google AI Studio](https://aistudio.google.com/apikey)'dan bir Gemini anahtarı al, ilk açılışta pencereye gir.

Hangi tarayıcıyı kullandığın fark etmez: pencere, Windows'un WebView2 bileşeniyle çizilir. Windows 11'de hazır gelir, eksikse kurulum Microsoft'tan indirip kurar. WinRust kuruluysa Asistan onun dinamik adasında yaşar, değilse baloncuk ekranın üst ortasında çıkar.

**Telefon** (isteğe bağlı, Android 12 veya üstü): aynı sayfadaki `Asistan-….apk` dosyasını kur, sonra [telefondan kullan](#kullanım) adımlarını izle.

**Kaldırma:** Ayarlar > Uygulamalar > Asistan. Ayarların, hafızan ve konuşma günlüğün `%USERPROFILE%\.asistan` klasöründe, anahtarın Kimlik Bilgileri Yöneticisi'nde (`asistan-gemini`) kalır; istemezsen onları da sil.

## Kullanım

- **Aç:** Başlat menüsünden Asistan'ı aç. Zaten çalışıyorsa penceresini gösterir.
- **Konuş:** Düğmeye, Boşluk'a veya her yerden Ctrl+Alt+Boşluk'a bas.
- **Adıyla uyandır:** “Asistan” deyince uyan seçeneğini aç, sonra "Asistan, bugün hava nasıl?" de. 15 saniye sessizlikten sonra yeniden adını bekler. Beklerken ses yalnızca bu bilgisayarda dinlenir, Google'a gitmez.
- **Bilgisayarla birlikte başlar:** Kurulumda işaretliyse penceresini göstermeden açılır. İstemezsen Görev Yöneticisi > Başlangıç uygulamaları'ndan kapat.
- **Ada:** Soldaki turkuaz nokta "Asistan" denmesini beklediğini gösterir. Dinlerken renkler salınır, duyduğu söz ve cevabı adanın altındaki baloncukta çıkar. Baloncuğa sol tık pencereyi açar, sağ tık baloncuğu kapatır.
- **Pencere:** "Pencereni aç" de, baloncuğa tıkla veya kısayola bas. Pencereyi kapatınca program durmaz: mikrofon pencerede olduğu için yerine görünmez bir pencere açılır. Alarm çalınca pencere kendiliğinden gelir.
- **Hatırlat:** "10 dakika sonra çayı hatırlat", "hafta içi her sabah 7'de uyandır", "her ayın 15'inde kirayı hatırlat" de. Tekrarlayan, susturulunca sonraki zamanında yine çalar; tamamen kaldırmak için "bunu bir daha çalma" de veya penceredeki **Hatırlatıcılar** listesinden sil.
  - Alarmı yalnızca sen susturursun: pencere çökerse yenisi açılıp yeniden çalar, hiç açılamazsa alarm Windows'un kendi ileti kutusuyla ve sesle gelir. Asistan tarayıcı sekmesinde açıksa (WebView2 yoksa) sekme ses çıkaramayabilir: 20 saniye içinde kapatmadığın alarm için bu kutu da çıkar.
  - Bilgisayar uykudayken çalmaz, uyanınca çalar. Windows'un uyku ayarı açıksa kurarken bunu söyler.
- **Ekranı kullandır:** Pencereden “Ekranımı görüp kullanabilsin” seçeneğini aç, sonra "Not Defteri'ne şunu yaz", "bu listede kahveyi işaretle" gibi iste. Ekrana yalnızca sen isteyince bakar; o sırada ekranın çevresi turkuaz olur.
  - Durdurmak için "dur" de veya iki kez Esc'e bas; bekleyen onay da düşer. "Dur" bu bilgisayarda çevrimdışı da dinlenir. Fareyi veya klavyeyi kullanırsan bekler, bırakınca sürdürür.
  - Gönder, Sil, Öde, Paylaş gibi düğmelere, mesaj ve ödeme sayfalarındaki kutularda, Gezgin'in kutularında ve Başlat aramasında Enter'a basmadan ve program olabilecek bir dosyayı açmadan önce "evet" demeni bekler. Neyin onaylanacağı baloncukta da yazar. Başlat açıkken düğmeye tıklamak onu kapatır: “evet”i sözle veya telefondan ver. Şifre kutusuna, komut satırına ve kendi penceresine dokunmaz.
  - Ekran görüntüleri Gemini'ye gider, bu bilgisayara kaydedilmez. Ücretsiz anahtarda Google bunları ürünlerini geliştirmek için kullanabilir ve görevliler görebilir: o sırada özel bir şey açık olmasın.
- **Pencere kapat:** "PowerShell'i kapat", "bu pencereyi kapat". Ekran izni gerekmez, komut satırı dahil her pencerede çalışır ve X'e basmakla aynıdır: kaydedilmemiş iş varsa program yine sorar. Birden çok pencere uyarsa veya bir tarayıcı sekmesinin adı söylenirse önce sorar, "bütün pencereleri kapat" için "evet" bekler.
- **Tarzını öğret:** "Bundan sonra daha kısa yanıt ver", "site açınca ayrıca tarayıcı açma" gibi düzeltmelerini kural olarak yazar ve sonraki konuşmalarda da uyar.
  - Konuşma bitince günlüğe bakıp yinelenen alışkanlıklarını bulur ve "hep böyle yapayım mı?" diye sorar. Onaylamadığına uymaz.
  - Hepsi pencerede, **Hakkımda bildiklerin** altındadır; oradan silebilir, alışkanlık aramayı kapatabilirsin. Kurallar onay adımlarını kaldıramaz.
  - Senden sonra araya bir arama sonucu veya ekran görüntüsü girdiyse hafızasını veya kayıtlı şehrini değiştirmeden ve bilgi taşıyan bir adresi açmadan önce "evet" bekler: bir sayfadaki yazı kendini kural yaptıramasın.
- **Telefondan kullan:** Android uygulaması `android/` klasöründe. Telefon bilgisayara yalnızca Tailscale üzerinden ulaşır, internete kapı açılmaz.
  1. Telefonda ve bilgisayarda Tailscale aynı hesapla açık olsun.
  2. Bilgisayardaki pencerede **Telefon bağla**, sonra **Kod al**. Kod 5 dakika ve tek kullanım geçerlidir.
  3. Telefondaki uygulamada adresi ve kodu gir.
  - Yazarak veya konuşarak iste. Ekran kullanılırken görüntü telefona gelir; basılacak yer basmadan önce işaretlenir, onay düğmeleri de telefonda çıkar. **Durdur** hemen durdurur. Onayladığın iş, konuşma kapalıyken biterse sonucu telefona yazılır; bağlantı kopuksa yarım dakika içinde bağlanınca.
  - Aynı anda tek yer dinler: telefon bağlanınca bilgisayardaki pencere bırakır, düğmesine basınca geri alır.
  - Telefon kaybolursa **Telefon bağla** penceresinden kaldır.
  - Ekran uyumuşsa veya dizüstünün kapağı kapalıysa Asistan ekranı uyandırır; etkin ekran yoksa RustDesk'in kurduğu sanal ekranı takar, iş bitip telefon ayrılınca çıkarır. Telefon bağlıyken (ekran izni açıksa) bilgisayar uyumaz ve kendiliğinden kilitlenmez.
  - Windows gerçekten kilitlenmişse (parola istiyorsa) ekran kullanılamaz, konuşma çalışır. Kilidi RustDesk ile açıp devam edebilirsin.
- **Tamamen kapat:** Penceredeki **Tamamen kapat** düğmesi. Yeniden açılana kadar hatırlatıcılar da çalmaz.

## Gizlilik

- Konuşurken sesin, ekranı kullandırırken ekran görüntüleri Google'ın Gemini hizmetine gider. "Asistan" denmesi beklenirken ses bilgisayardan çıkmaz.
- Ayarlar, hatırlatıcılar, hafıza ve konuşma günlüğü yalnızca bilgisayarında, `%USERPROFILE%\.asistan` klasöründe durur. Gemini anahtarı Windows Kimlik Bilgileri Yöneticisi'ndedir. Pencerenin sayfası yalnızca Asistan'ın kendi açtığı pencerede çalışır; Asistan onu her açılışta değişen, dosyaya yazmadığı rastgele bir anahtarla tanır.
- “Alışkanlıklarımı bulup önersin” açıkken (başta açıktır) son iki haftanın yazıya dökülmüş konuşmaları, konuşma bitince ara sıra bir kez daha Gemini'ye gider. Kullanılan araçların yalnızca adı eklenir; şifre ve kart numarasına benzeyen sözler ve yanıtlar gönderilmez.
- Konuşma günlüğüne şifre ve kart numarasına benzeyen sözler `***` olarak, yazdırdığın metinlerin yalnızca uzunluğu yazılır. Günlük 2 MB'ı aşınca iki haftadan eskisi atılır. "Her şeyi unut" deyip onaylarsan hafızayla birlikte günlük de silinir, süren konuşma bırakılıp yenisi başlar.
- Bozulan bir kayıt dosyası silinmez, aynı klasörde `.bozuk` uzantısıyla saklanır (her dosya için en çok 5 kopya). Ayar dosyası bozulursa ekran izni ve alışkanlık arama, sen yeniden açana kadar kapalı kalır.
- Hava durumu, döviz kuru ve arama için sorgular ilgili internet hizmetlerine gider.

## Kaynaktan çalıştırma

[uv](https://docs.astral.sh/uv/) ve WebView2 (Windows 11'de hazır gelir) gerekir.

```powershell
git clone https://github.com/basatderler/asistan.git
cd asistan
uv sync
.\Asistan.cmd
```

- **Uyandırma sözü:** [vosk-model-small-tr-0.3](https://alphacephei.com/vosk/models) (Apache 2.0) içeriğini `%USERPROFILE%\.asistan\model` klasörüne koy. Yoksa uyandırma kapalı kalır, "dur" da yalnızca Google'ın yazıya dökmesinden anlaşılır. Kurulum dosyası modeli yanında getirir.
- **Bilgisayarla birlikte başlatma:** `powershell -ExecutionPolicy Bypass -File otomatik-baslat.ps1` bir oturum açma görevi kurar, sonuna `-Kaldir` eklenirse kaldırır.
- **Test:** `uv run pytest`. Sayfa testleri için Google Chrome kurulu olmalı.
- **Kurulum dosyası:** `powershell -ExecutionPolicy Bypass -File paket\paketle.ps1`, çıktı `dist` klasöründe. [Inno Setup 6](https://jrsoftware.org/isinfo.php) ve ses modeli gerekir.
- **Telefon uygulaması:** `android` klasöründe `gradlew :app:testDebugUnitTest :app:assembleRelease`, çıktı `app/build/outputs/apk/release/app-release.apk`. İmza için `android/asistan.jks` ve `android/keystore.properties` gerekir; ikisi de depoda yok, yedeğini ayrı sakla. Kaybolursa telefondaki uygulama güncellenemez, kaldırılıp yeniden kurulur. `-Pdeneme` yalnızca öykünücü içindir, telefona o sürümü kurma.
- **Model:** Gemini modeli `ASISTAN_MODEL`, alışkanlık arayan metin modeli `ASISTAN_METIN_MODELI` ortam değişkeniyle değiştirilebilir.
- **Dallar:** Geliştirme `develop` dalında yapılır, `main` her zaman yayımlanan son sürümdür. Sürümler `v1.0.0` biçiminde etiketlenir.

### Dosyalar

| Dosya | İşi |
|---|---|
| `sunucu.py` | Pencere ile Gemini arasındaki köprü, ayarlar, kısayol tuşu |
| `araclar.py` | Araçların tanımları; hava durumu, döviz kuru, arama, saat |
| `bilgisayar.py` | Uygulama ve site açma, mesaj taslağı, bilgisayarın sesi |
| `hatirlatici.py` | Hatırlatıcılar ve alarmlar |
| `kayit.py` | Kalıcı dosyaların ortak okuma ve yazması: yarım kalmaz, bozulan saklanır |
| `hafiza.py` | Kullanıcı hakkında aklında tuttukları ve işleri nasıl istediği |
| `aliskanlik.py` | Konuşma günlüğünde yinelenen alışkanlıkları bulup önerir |
| `dosyalar.py` | Dosya bulma, açma, Geri Dönüşüm Kutusu'na taşıma |
| `onay.py` | Silmeden önce onay: kararı model değil, kullanıcının sözü veya düğme verir |
| `ekran.py` | Ekranı görme, fare, klavye; basmadan önce Windows'a orada ne olduğunu sorar |
| `telefon.py` | Telefon eşleştirme (kod, anahtar), Tailscale kapısı |
| `hazirlik.py` | Ekranı görülebilir hale getirme: uyandırma, sanal ekran, parola istemeyen kilit perdesi |
| `uyandirma.py` | "Asistan" sözünü ve ekran kullanılırken "dur"u çevrimdışı tanır (Vosk) |
| `yakin_ses.py` | Televizyonu ve uzaktaki konuşmaları eleme: ölçü, "Asistan" derkenki ses düzeyi |
| `ada.py` | Dinamik adadaki renkler, nokta ve cevap baloncuğu. WinRust'ı değiştirmez, üstüne kendi saydam pencerelerini çizer |
| `pencere.py` | Pencereyi görünmez tutar, gösterir, kapatılırsa yeniden açar |
| `webpencere.py` | Pencerenin kendisi: `web/` sayfasını WebView2 ile gösterir, ayrı süreçte çalışır |
| `web/` | Pencere: mikrofon, hoparlör, yazılar, alarm sesi, 20 cümlelik test |
| `android/` | Telefon uygulaması (Kotlin, Compose) |
| `tests/` | `uv run pytest` |
| `otomatik-baslat.ps1` | Kaynaktan çalıştıranlar için oturum açma görevi |
| `paket/` | Kurulum dosyasının tarifi (PyInstaller, Inno Setup) |

## Lisans

[MIT](LICENSE). Kurulum dosyasındaki diğer bileşenler: [UCUNCU_TARAF.md](UCUNCU_TARAF.md).
