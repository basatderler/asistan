package com.basatderler.asistan

import android.graphics.BitmapFactory
import android.os.Build
import android.os.SystemClock
import android.util.Log
import java.io.IOException
import java.net.Proxy
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONException
import org.json.JSONObject

private const val TAG = "Asistan"
private const val SURUM = 1 // bilgisayarla konuşulan dil
const val BILGISAYARDA = 4001 // Asistan bilgisayardaki düğmeyle geri alındı
const val SILINDI = 4002 // telefon bilgisayardaki listeden kaldırıldı
const val SESSIZLIK_MS = 90_000L // bu kadar kimse konuşmazsa mikrofon kapanır
const val UYKU_MS = 60_000L // mikrofon kapalıyken bu kadar iş olmazsa Gemini bağlantısı kapanır
const val GIZLI_MS = 30_000L // uygulama görünmüyor ve iş yoksa bilgisayar serbest bırakılır
private const val KONUSMA_ESIGI = 0.012f
private const val EN_COK_KUYRUK = 128 * 1024L // ağ tıkandığında eski ses birikmesin

/**
 * Bilgisayardaki Asistan ile bağlantı. Uygulama boyunca tektir; ekran döndüğünde veya uygulama arka plana geçtiğinde sürer.
 * Buradaki işlevler ana iş parçacığından çağrılır, ağ ve mikrofon kendi iş parçacıklarından yalnızca [durum]u günceller.
 */
class Asistan(
  private val kayit: Kayit,
  private val ses: SesAygiti,
  private val kapsam: CoroutineScope,
  private val servisiBaslat: () -> Unit = {},
  private val vpnAcik: () -> Boolean = { true },
  private val deneme: Boolean = BuildConfig.DENEME,
  private val saat: () -> Long = SystemClock::elapsedRealtime,
  istemci: OkHttpClient? = null,
) {
  private val istemci = istemci ?: OkHttpClient.Builder()
    .dns(TailscaleDns()).proxy(Proxy.NO_PROXY).followRedirects(false)
    .connectTimeout(6, TimeUnit.SECONDS).pingInterval(10, TimeUnit.SECONDS).webSocketCloseTimeout(2, TimeUnit.SECONDS)
    .build()

  private val _durum = MutableStateFlow(kayit.eslesme.let { Durum(eslesti = it != null, bilgisayar = it?.bilgisayar ?: "", sesli = kayit.sesli, sozKesme = kayit.sozKesme) })
  val durum: StateFlow<Durum> = _durum.asStateFlow()
  val caliyor: StateFlow<Boolean> get() = ses.caliyor
  val sonAdres get() = kayit.sonAdres

  /** Mikrofonun o anki gücü, düğmenin çevresindeki halka için. */
  val guc = MutableStateFlow(0f)

  @Volatile private var soket: WebSocket? = null
  @Volatile private var sonHareket = saat()
  @Volatile private var sessizeKadar = 0L // durdurulan sözün yolda kalan parçaları çalınmaz
  private var istenen = false // kullanıcı bağlı kalmak istiyor: koparsa yeniden bağlan
  private var gorunuyor = false
  private var basarisiz = 0
  private var yeniden: Job? = null

  init {
    ses.elindenAlindi = { kapsam.launch { if (_durum.value.mikrofon) mikrofonKapat("Mikrofonu başka bir uygulama aldı, kapattım.") } }
    kapsam.launch {
      while (isActive) {
        delay(1000)
        nobet()
      }
    }
  }

  // -- eşleşme ------------------------------------------------------------------------------

  /** Olmazsa kullanıcıya söylenecek neden, olursa boş. */
  suspend fun esles(adres: String, kod: String): String {
    val a = adresCoz(adres, deneme) ?: return "Bu bir Tailscale adresine benzemiyor. Bilgisayardaki pencerede yazan, 100 ile başlayan adresi girin."
    val rakam = kod.filter { it in '0'..'9' }
    if (rakam.length != 6) return "Kod 6 haneli olmalı."
    if (!yolAcik(a)) return TAILSCALE_KAPALI
    val govde = JSONObject().put("kod", rakam).put("ad", "${Build.MANUFACTURER} ${Build.MODEL}".trim()).toString().toRequestBody("application/json".toMediaType())
    val yanit = withContext(Dispatchers.IO) {
      try {
        istemci.newCall(Request.Builder().url("http://${a.ev}:${a.kapi}/esle").post(govde).build()).execute().use { it.body.string() }.let(::JSONObject)
      } catch (e: IOException) {
        Log.i(TAG, "Eşleşme: ${e.javaClass.simpleName}")
        null
      } catch (e: JSONException) {
        JSONObject().put("hata", "Bu adreste Asistan yok.")
      }
    } ?: return ULASILAMADI
    val anahtar = yanit.optString("anahtar")
    if (anahtar.isEmpty()) return yanit.optString("hata").ifEmpty { "Eşleşme olmadı." }
    kayit.eslesme = Kayit.Eslesme(a, anahtar, yanit.optString("bilgisayar", a.ev))
    _durum.update { it.copy(eslesti = true, bilgisayar = yanit.optString("bilgisayar", a.ev), hata = "") }
    bagla()
    return ""
  }

  fun eslesmeyiSil(neden: String = "") {
    ayril()
    kayit.eslesme = null
    _durum.update { Durum(sesli = it.sesli, sozKesme = it.sozKesme, hata = neden) }
  }

  // -- bağlantı -----------------------------------------------------------------------------

  fun gorundu() {
    gorunuyor = true
    hareket()
    if (_durum.value.baglanti != Baglanti.BILGISAYARDA) bagla()
  }

  fun gizlendi() {
    gorunuyor = false
    hareket()
  }

  /** 100.64.0.0/10 aralığını mobil operatörler de kullanır: Tailscale kapalıyken anahtar yabancı birine gitmesin. */
  private fun yolAcik(a: Adres) = vpnAcik() || deneme && a.ev == "10.0.2.2"

  fun bagla() {
    val e = kayit.eslesme ?: return
    istenen = true
    if (soket != null) return
    yeniden?.cancel()
    if (!yolAcik(e.adres)) {
      if (_durum.value.mikrofon) mikrofonKapat()
      _durum.update { it.copy(baglanti = Baglanti.BAGLANIYOR, ulasilamiyor = true) }
      yeniden = kapsam.launch {
        delay(2000)
        bagla()
      }
      return
    }
    _durum.update { it.copy(baglanti = Baglanti.BAGLANIYOR) }
    soket = istemci.newWebSocket(Request.Builder().url("http://${e.adres.ev}:${e.adres.kapi}/ses").header("Authorization", "Bearer ${e.anahtar}").build(), Dinleyici())
  }

  /** Bilgisayarı serbest bırakır: oradaki pencere yeniden "Asistan" denmesini bekler. */
  fun ayril() {
    istenen = false
    yeniden?.cancel()
    if (_durum.value.mikrofon) mikrofonKapat()
    ses.sustur()
    val eski = soket
    soket = null
    eski?.close(1000, null)
    _durum.update { it.koptu() }
  }

  private inner class Dinleyici : WebSocketListener() {
    override fun onMessage(webSocket: WebSocket, text: String) {
      if (webSocket !== soket) return
      try {
        isle(webSocket, JSONObject(text))
      } catch (e: JSONException) {
        Log.w(TAG, "Anlaşılmayan ileti")
      }
    }

    override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
      if (webSocket !== soket || bytes.size < 2) return
      when (bytes[0].toInt()) {
        1 -> if (_durum.value.sesli) {
          hareket()
          if (saat() >= sessizeKadar) ses.cal(bytes.substring(1).toByteArray())
        }
        2 -> {
          val veri = bytes.toByteArray()
          val kare = BitmapFactory.decodeByteArray(veri, 1, veri.size - 1)
          if (kare != null) _durum.update { if (it.ekranAcik) it.copy(kare = kare) else it }
          webSocket.send("""{"tur":"kare"}""") // bir sonraki görüntü bundan sonra gelir
        }
      }
    }

    override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
      webSocket.close(1000, null)
      kapsam.launch { koptu(webSocket, code) }
    }

    override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
      Log.i(TAG, "Bağlantı: ${response?.code ?: t.javaClass.simpleName}")
      kapsam.launch { koptu(webSocket, response?.code ?: 0) }
    }
  }

  private fun isle(ws: WebSocket, o: JSONObject) {
    hareket()
    val tur = o.optString("tur")
    if (tur == "kesildi") {
      sessizeKadar = 0
      ses.sustur()
    }
    val konusuyordu = _durum.value.mikrofon // bağlantı kopmadan önce açılmıştı
    _durum.update { it.olay(o) }
    if (tur == "merhaba") {
      kapsam.launch {
        basarisiz = 0
        if (o.optInt("surum") != SURUM) _durum.update { it.copy(hata = "Bilgisayardaki Asistan ile bu uygulamanın sürümü uyuşmuyor. İkisini de güncelleyin.") }
      }
      if (konusuyordu) ws.send("""{"tur":"uyan"}""")
    }
    kapsam.launch { servisGerekirse() }
  }

  private fun koptu(ws: WebSocket, kod: Int) {
    if (ws !== soket) return
    soket = null
    ses.sustur()
    val vardi = _durum.value
    _durum.update { it.koptu() }
    when {
      kod == 401 || kod == SILINDI -> eslesmeyiSil("Bu telefon bilgisayardan kaldırılmış. Yeniden eşleştirin.")
      kod == BILGISAYARDA -> {
        istenen = false
        if (_durum.value.mikrofon) mikrofonKapat()
        _durum.update { it.copy(baglanti = Baglanti.BILGISAYARDA) }
      }
      istenen -> {
        if (vardi.ekranAcik) _durum.update { it.bilgi("Bağlantı koptu, bilgisayardaki iş durduruldu.") }
        basarisiz++
        val ulasilamiyor = basarisiz >= 2
        if (ulasilamiyor && _durum.value.mikrofon) mikrofonKapat("Bilgisayara ulaşılamıyor, mikrofonu kapattım.")
        _durum.update { it.copy(baglanti = Baglanti.BAGLANIYOR, ulasilamiyor = ulasilamiyor) }
        if (!gorunuyor && ulasilamiyor) return ayril()
        yeniden = kapsam.launch {
          delay(minOf(5000L, 500L shl minOf(basarisiz, 4)))
          bagla()
        }
      }
    }
  }

  private fun gonder(tur: String, vararg alanlar: Pair<String, Any>): Boolean {
    hareket()
    val o = JSONObject().put("tur", tur)
    alanlar.forEach { (k, v) -> o.put(k, v) }
    return _durum.value.bagli && soket?.send(o.toString()) == true
  }

  private fun hareket() {
    sonHareket = saat()
  }

  // -- kullanıcının yaptıkları ----------------------------------------------------------------

  /** Gönderilemediyse false: yazı kutuda kalsın. */
  fun yaz(metin: String): Boolean {
    val duz = metin.trim().take(2000)
    if (duz.isEmpty() || !gonder("yazi", "metin" to duz)) return false
    sozuKes()
    _durum.update { it.yazdim(duz).let { d -> if (d.asama == Asama.BEKLIYOR) d.copy(asama = Asama.BAGLANIYOR) else d } }
    servisGerekirse()
    return true
  }

  fun mikrofonAc() {
    if (_durum.value.mikrofon || !_durum.value.bagli) return
    if (!ses.mikrofonAc(::sesGeldi)) return _durum.update { it.copy(hata = "Mikrofon açılamadı. Başka bir uygulama kullanıyor olabilir.") }
    _durum.update { it.copy(mikrofon = true, hata = "", asama = if (it.asama == Asama.BEKLIYOR) Asama.BAGLANIYOR else it.asama) }
    gonder("uyan")
    servisGerekirse()
  }

  fun mikrofonKapat(neden: String = "") {
    ses.mikrofonKapat()
    guc.value = 0f
    gonder("sustu")
    _durum.update { it.copy(mikrofon = false).let { d -> if (neden.isEmpty()) d else d.bilgi(neden) } }
  }

  private fun sesGeldi(pcm: ByteArray, siddet: Float) {
    val d = _durum.value
    if (!d.mikrofon) return
    val konusuyor = ses.caliyor.value
    guc.value = siddet
    if (siddet > KONUSMA_ESIGI && !konusuyor) hareket()
    if (!d.bagli || konusuyor && !(d.sozKesme && ses.yankiEngeli)) return
    soket?.let { if (it.queueSize() < EN_COK_KUYRUK) it.send(pcm.toByteString()) }
  }

  fun durdur() {
    sozuKes()
    gonder("dur")
  }

  private fun sozuKes() {
    if (ses.caliyor.value) sessizeKadar = saat() + 1500 // "kesildi" gelince daha erken biter
    ses.sustur()
  }

  /** Bildirimdeki düğme: iş, mikrofon ve bağlantı birlikte biter. */
  fun hepsiniDurdur() {
    durdur()
    if (_durum.value.mikrofon) mikrofonKapat()
    if (gorunuyor) gonder("uyu") else ayril()
  }

  fun onayla(kabul: Boolean) {
    val onay = _durum.value.onay ?: return
    if (gonder("onay", "no" to onay.no, "kabul" to kabul)) _durum.update { if (it.onay?.no == onay.no) it.copy(onay = null) else it }
  }

  fun ekranIzni(acik: Boolean) {
    if (gonder("ayar", "ekran" to if (acik) "acik" else "kapali")) _durum.update { it.copy(ekranIzni = acik) }
  }

  fun uyar(metin: String) = _durum.update { it.copy(hata = metin) }

  fun sesliYap(acik: Boolean) {
    kayit.sesli = acik
    if (!acik) ses.sustur()
    _durum.update { it.copy(sesli = acik) }
  }

  fun sozKesmeYap(acik: Boolean) {
    kayit.sozKesme = acik
    _durum.update { it.copy(sozKesme = acik) }
  }

  // -- boşta kalınca --------------------------------------------------------------------------

  internal fun nobet() {
    val d = _durum.value
    if (ses.caliyor.value || d.ekranAcik || d.onay != null) return hareket()
    val gecen = saat() - sonHareket
    when {
      d.mikrofon -> if (gecen > SESSIZLIK_MS) mikrofonKapat("Uzun süre konuşma olmadı, mikrofonu kapattım.")
      !gorunuyor && gecen > GIZLI_MS && istenen -> ayril()
      d.bagli && d.asama != Asama.BEKLIYOR && gecen > UYKU_MS -> gonder("uyu")
    }
  }

  private fun servisGerekirse() {
    if (gorunuyor && _durum.value.aktif) servisiBaslat()
  }
}

const val TAILSCALE_KAPALI = "Telefonda Tailscale kapalı. Açıp yeniden deneyin."
const val ULASILAMADI = "Bilgisayara ulaşılamadı. Telefonda Tailscale bağlı mı, bilgisayar açık ve uyanık mı?"
