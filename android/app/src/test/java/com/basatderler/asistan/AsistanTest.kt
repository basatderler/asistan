package com.basatderler.asistan

import android.graphics.Bitmap
import androidx.test.core.app.ApplicationProvider
import java.io.ByteArrayOutputStream
import java.net.InetAddress
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import okhttp3.Dns
import okhttp3.OkHttpClient
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

private const val MERHABA = """{"tur":"merhaba","surum":1,"bilgisayar":"MASA","telefon":"t","ayar":{"ekran":"acik"},"anahtar":true,"kilitli":false,"onay":null}"""

class SahteSes : SesAygiti {
  override val caliyor = MutableStateFlow(false)
  override var yankiEngeli = true
  override var elindenAlindi: () -> Unit = {}
  var parca: ((ByteArray, Float) -> Unit)? = null
  var acilir = true
  val calinan = CopyOnWriteArrayList<ByteArray>()
  @Volatile var susturma = 0
  override fun mikrofonAc(parca: (ByteArray, Float) -> Unit) = acilir.also { if (it) this.parca = parca }
  override fun mikrofonKapat() { parca = null }
  override fun cal(pcm: ByteArray) { calinan += pcm }
  override fun sustur() { susturma++ }
}

/** Bilgisayardaki Asistan'ın yerine geçen sunucu. */
class SahteBilgisayar : WebSocketListener() {
  val web = MockWebServer()
  val yazilar = CopyOnWriteArrayList<JSONObject>()
  val sesler = CopyOnWriteArrayList<ByteString>()
  @Volatile var ws: WebSocket? = null
  @Volatile var acilan = 0
  override fun onOpen(webSocket: WebSocket, response: Response) {
    ws = webSocket
    acilan++
    webSocket.send(MERHABA)
  }
  override fun onMessage(webSocket: WebSocket, text: String) { yazilar += JSONObject(text) }
  override fun onMessage(webSocket: WebSocket, bytes: ByteString) { sesler += bytes }
  override fun onClosing(webSocket: WebSocket, code: Int, reason: String) { webSocket.close(code, null) }
  fun baglantiBekle() = web.enqueue(MockResponse.Builder().webSocketUpgrade(this).build())
  fun turler() = yazilar.map { it.getString("tur") }
}

@RunWith(RobolectricTestRunner::class)
class AsistanTest {
  private val pc = SahteBilgisayar()
  private val ses = SahteSes()
  private val kapsam = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
  private val kayit = Kayit(ApplicationProvider.getApplicationContext())
  private val istemci = OkHttpClient.Builder().dns(object : Dns { override fun lookup(hostname: String) = listOf(InetAddress.getLoopbackAddress()) })
    .connectTimeout(2, TimeUnit.SECONDS).webSocketCloseTimeout(1, TimeUnit.SECONDS).build()
  private var simdi = 1000L
  private var vpn = true
  private var servis = 0
  private lateinit var a: Asistan

  @Before fun kur() {
    pc.web.start()
    kayit.eslesme = Kayit.Eslesme(Adres("masa", pc.web.port), "gizli", "MASA")
    a = Asistan(kayit, ses, kapsam, { servis++ }, { vpn }, false, { simdi }, istemci)
  }

  @After fun bitir() {
    a.ayril()
    kapsam.cancel()
    pc.web.close()
  }

  private fun bekle(ne: String, kosul: () -> Boolean) {
    val son = System.nanoTime() + 8_000_000_000
    while (!kosul()) {
      check(System.nanoTime() < son) { "Olmadı: $ne. Durum: ${a.durum.value}, gelen: ${pc.turler()}" }
      org.robolectric.shadows.ShadowLooper.idleMainLooper(20, TimeUnit.MILLISECONDS)
      Thread.sleep(5)
    }
  }

  private fun baglan() {
    pc.baglantiBekle()
    a.gorundu()
    bekle("bağlantı") { a.durum.value.bagli && pc.ws != null }
  }

  private fun resim(en: Int = 64, boy: Int = 36) = ByteArrayOutputStream().also { it.write(2); Bitmap.createBitmap(en, boy, Bitmap.Config.ARGB_8888).compress(Bitmap.CompressFormat.JPEG, 60, it) }.toByteArray().toByteString()

  @Test fun `anahtarla baglanir ve yazi gonderir`() {
    baglan()
    val istek = pc.web.takeRequest()
    assertEquals("/ses" to "Bearer gizli", istek.url.encodedPath to istek.headers["Authorization"])
    assertNull(istek.headers["Origin"])
    assertTrue(a.yaz("  Not Defteri'ni aç "))
    bekle("yazı") { pc.yazilar.isNotEmpty() }
    assertEquals("Not Defteri'ni aç", pc.yazilar[0].getString("metin"))
    assertEquals("Not Defteri'ni aç", a.durum.value.satirlar.single().metin)
    assertTrue("servis iş başlayınca açılmalı", servis > 0)
    assertFalse(a.yaz("   "))
  }

  @Test fun `bagli degilken yazi kaybolmaz`() {
    assertFalse(a.yaz("Merhaba"))
    assertTrue(a.durum.value.satirlar.isEmpty())
  }

  @Test fun `eslesme`() {
    kayit.eslesme = null
    val yeni = Asistan(kayit, ses, kapsam, {}, { vpn }, false, { simdi }, istemci)
    fun esles(adres: String, kod: String) = runBlocking(Dispatchers.Default) { yeni.esles(adres, kod) }
    val adres = "masa:${pc.web.port}"
    assertTrue(esles("192.168.1.1", "123456").contains("Tailscale"))
    assertTrue(esles(adres, "12").contains("6 haneli"))
    vpn = false
    assertEquals(TAILSCALE_KAPALI, esles(adres, "123456"))
    vpn = true
    assertEquals("Tailscale kapalıyken hiçbir şey gönderilmemeli", 0, pc.web.requestCount)
    pc.web.enqueue(MockResponse(403, body = """{"hata":"Kod yanlış."}"""))
    assertEquals("Kod yanlış.", esles(adres, "123456"))
    pc.web.enqueue(MockResponse(200, body = "<html>"))
    assertEquals("Bu adreste Asistan yok.", esles(adres, "123456"))
    assertNull(kayit.eslesme)
    pc.web.enqueue(MockResponse(200, body = """{"anahtar":"yeni","bilgisayar":"MASA","ad":"t"}"""))
    pc.baglantiBekle()
    assertEquals("", esles(adres, "123 456"))
    assertEquals("yeni", kayit.eslesme!!.anahtar)
    bekle("eşleşince bağlanma") { yeni.durum.value.bagli }
    yeni.ayril()
    val istek = (1..3).map { pc.web.takeRequest() }.last()
    assertEquals("123456", JSONObject(istek.body!!.utf8()).getString("kod"))
  }

  @Test fun `Tailscale kapaliyken anahtar gonderilmez acilinca baglanir`() {
    vpn = false
    a.gorundu()
    assertTrue(a.durum.value.ulasilamiyor)
    assertEquals(0, pc.web.requestCount)
    pc.baglantiBekle()
    vpn = true
    bekle("VPN açılınca bağlanma") { a.durum.value.bagli }
    assertFalse(a.durum.value.ulasilamiyor)
  }

  @Test fun `mikrofon sesi gider kapaninca sustu denir`() {
    baglan()
    a.mikrofonAc()
    ses.parca!!(ByteArray(1280) { 1 }, .2f)
    bekle("ses") { pc.sesler.isNotEmpty() }
    assertEquals(1280, pc.sesler[0].size)
    a.mikrofonKapat()
    bekle("sustu") { "sustu" in pc.turler() }
    assertEquals(listOf("uyan", "sustu"), pc.turler())
    assertFalse(a.durum.value.mikrofon)
  }

  @Test fun `soz kesme kapaliyken kendi sesini dinlemez`() {
    baglan()
    a.mikrofonAc()
    a.sozKesmeYap(false)
    ses.caliyor.value = true
    ses.parca!!(ByteArray(4), .5f)
    a.sozKesmeYap(true)
    ses.yankiEngeli = false
    ses.parca!!(ByteArray(6), .5f)
    ses.yankiEngeli = true
    ses.parca!!(ByteArray(8), .5f)
    bekle("ses") { pc.sesler.isNotEmpty() }
    assertEquals(listOf(8), pc.sesler.map { it.size })
  }

  @Test fun `mikrofon acilamazsa soylenir`() {
    baglan()
    ses.acilir = false
    a.mikrofonAc()
    assertTrue(!a.durum.value.mikrofon && a.durum.value.hata.contains("Mikrofon açılamadı"))
  }

  @Test fun `gelen arama mikrofonu alinca kapanir`() {
    baglan()
    a.mikrofonAc()
    ses.elindenAlindi()
    bekle("mikrofonun kapanması") { !a.durum.value.mikrofon }
    assertTrue(a.durum.value.satirlar.last().metin.contains("başka bir uygulama"))
  }

  @Test fun `asistanin sesi calinir kesilince susar`() {
    baglan()
    pc.ws!!.send(byteArrayOf(1, 5, 6).toByteString())
    bekle("çalma") { ses.calinan.isNotEmpty() }
    assertEquals(listOf<Byte>(5, 6), ses.calinan[0].toList())
    val once = ses.susturma
    pc.ws!!.send("""{"tur":"kesildi"}""")
    bekle("susma") { ses.susturma > once }
    a.sesliYap(false)
    pc.ws!!.send(byteArrayOf(1, 7, 8).toByteString())
    pc.ws!!.send("""{"tur":"asistan","metin":"son"}""")
    bekle("sonraki olay") { a.durum.value.satirlar.isNotEmpty() }
    assertEquals(1, ses.calinan.size)
  }

  @Test fun `durdurunca yolda kalan ses calinmaz`() {
    baglan()
    ses.caliyor.value = true
    a.durdur()
    ses.caliyor.value = false
    pc.ws!!.send(byteArrayOf(1, 1, 1).toByteString())
    pc.ws!!.send("""{"tur":"kesildi"}""")
    pc.ws!!.send(byteArrayOf(1, 2, 2).toByteString())
    bekle("durdum sesi") { ses.calinan.isNotEmpty() }
    assertEquals(listOf<Byte>(2, 2), ses.calinan.single().toList())
    bekle("dur") { "dur" in pc.turler() }
  }

  @Test fun `ekran goruntusu gosterilir ve alindigi soylenir`() {
    baglan()
    pc.ws!!.send("""{"tur":"ekran","acik":true,"neden":""}""")
    pc.ws!!.send(resim())
    bekle("görüntü") { a.durum.value.kare != null && "kare" in pc.turler() }
    assertEquals(64 to 36, a.durum.value.kare!!.run { width to height })
    pc.ws!!.send("""{"tur":"ekran","acik":false,"neden":"Bitti"}""")
    pc.ws!!.send(resim())
    bekle("ikinci görüntünün alınması") { pc.turler().count { it == "kare" } == 2 }
    assertNull("ekran kapandıktan sonra görüntü kalmamalı", a.durum.value.kare)
    pc.ws!!.send(byteArrayOf(2, 0, 0, 0).toByteString()) // bozuk görüntü yayını kilitlemesin
    bekle("bozuk görüntünün alınması") { pc.turler().count { it == "kare" } == 3 }
  }

  @Test fun `onay bir kez gider`() {
    baglan()
    a.onayla(true)
    pc.ws!!.send("""{"tur":"onay","onay":{"no":3,"ozet":"Göndereyim mi?","dugme":"Gönder"}}""")
    bekle("onay") { a.durum.value.onay != null }
    a.onayla(true)
    a.onayla(true)
    bekle("yanıt") { "onay" in pc.turler() }
    pc.yazilar.single().run { assertEquals(3 to true, getInt("no") to getBoolean("kabul")) }
  }

  @Test fun `kopunca yeniden baglanir ve mikrofon surer`() {
    baglan()
    a.mikrofonAc()
    bekle("uyan") { "uyan" in pc.turler() }
    pc.baglantiBekle()
    pc.ws!!.close(1001, null)
    bekle("yeniden bağlanma") { pc.acilan == 2 && a.durum.value.bagli }
    bekle("yeniden uyan") { pc.turler().count { it == "uyan" } == 2 }
    assertTrue(a.durum.value.mikrofon)
  }

  @Test fun `bilgisayar geri alinca kendiliginden geri almaz`() {
    baglan()
    a.mikrofonAc()
    pc.ws!!.close(BILGISAYARDA, null)
    bekle("bırakma") { a.durum.value.baglanti == Baglanti.BILGISAYARDA }
    assertFalse(a.durum.value.mikrofon)
    org.robolectric.shadows.ShadowLooper.idleMainLooper(10, TimeUnit.SECONDS)
    a.gizlendi()
    a.gorundu()
    assertEquals(Baglanti.BILGISAYARDA, a.durum.value.baglanti)
    assertEquals(1, pc.web.requestCount)
    pc.baglantiBekle()
    a.bagla()
    bekle("geri alma") { a.durum.value.bagli }
  }

  @Test fun `silinen telefon eslesme ekranina doner`() {
    pc.web.enqueue(MockResponse(401))
    a.gorundu()
    bekle("eşleşmenin silinmesi") { !a.durum.value.eslesti }
    assertNull(kayit.eslesme)
    assertEquals("masa:${pc.web.port}", a.sonAdres)
    assertTrue(a.durum.value.hata.contains("Yeniden eşleştirin"))
  }

  @Test fun `bagliyken bilgisayardan silinince de eslesme ekranina doner`() {
    baglan()
    a.mikrofonAc()
    pc.ws!!.close(SILINDI, null)
    bekle("eşleşmenin silinmesi") { !a.durum.value.eslesti }
    assertNull(kayit.eslesme)
    assertFalse(a.durum.value.mikrofon)
  }

  @Test fun `ulasilamayinca soylenir`() {
    val kapi = pc.web.port
    pc.web.close()
    a.gorundu()
    bekle("uyarı") { a.durum.value.ulasilamiyor }
    assertEquals(kapi, kayit.eslesme!!.adres.kapi)
  }

  @Test fun `sessizlikte mikrofon kapanir bosta uyur gizliyken ayrilir`() {
    baglan()
    a.mikrofonAc()
    simdi += SESSIZLIK_MS - 1000
    ses.parca!!(ByteArray(2), .3f)
    simdi += SESSIZLIK_MS - 1000
    a.nobet()
    assertTrue("konuşma süreyi yeniler", a.durum.value.mikrofon)
    ses.parca!!(ByteArray(2), .001f)
    simdi += 2000
    a.nobet()
    assertFalse(a.durum.value.mikrofon)
    pc.ws!!.send("""{"tur":"hazir"}""")
    bekle("hazır") { a.durum.value.asama == Asama.DINLIYOR }
    simdi += UYKU_MS + 1
    a.nobet()
    bekle("uyu") { "uyu" in pc.turler() }
    pc.ws!!.send("""{"tur":"ekran","acik":true}""")
    bekle("ekran") { a.durum.value.ekranAcik }
    a.gizlendi()
    simdi += GIZLI_MS * 3
    a.nobet()
    assertTrue("iş sürerken bağlantı kesilmez", a.durum.value.bagli)
    pc.ws!!.send("""{"tur":"ekran","acik":false}""")
    bekle("ekranın kapanması") { !a.durum.value.ekranAcik }
    simdi += GIZLI_MS + 1
    a.nobet()
    assertEquals(Baglanti.KAPALI, a.durum.value.baglanti)
    pc.baglantiBekle()
    a.gorundu()
    bekle("geri gelince bağlanma") { a.durum.value.bagli }
  }

  @Test fun `surum uyusmazligi soylenir`() {
    baglan()
    pc.ws!!.send(MERHABA.replace("\"surum\":1", "\"surum\":2"))
    bekle("sürüm uyarısı") { a.durum.value.hata.contains("sürümü uyuşmuyor") }
  }
}
