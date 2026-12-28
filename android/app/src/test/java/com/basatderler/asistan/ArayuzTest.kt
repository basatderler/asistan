package com.basatderler.asistan

import android.graphics.Bitmap
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertHasClickAction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextInput
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "w384dp-h832dp-port-420dpi")
class ArayuzTest {
  @get:Rule val kural = createComposeRule()
  private var durum by mutableStateOf(Durum(eslesti = true, bilgisayar = "MASA", baglanti = Baglanti.BAGLI))
  private var caliyor by mutableStateOf(false)
  private val yapilan = mutableListOf<String>()
  private var gonderilir = true
  private val eylemler = Eylemler(
    yaz = { yapilan += "yaz $it"; gonderilir }, mikrofon = { yapilan += "mikrofon $it" }, durdur = { yapilan += "durdur" }, onayla = { yapilan += "onay $it" }, ekranIzni = { yapilan += "izin $it" },
    sesli = { yapilan += "sesli $it" }, bagla = { yapilan += "bagla" }, sil = { yapilan += "sil" }, tamEkran = { yapilan += "tam $it" },
  )
  private val beyaz = Bitmap.createBitmap(1280, 720, Bitmap.Config.ARGB_8888).apply { eraseColor(android.graphics.Color.WHITE) }

  private fun ac() = kural.setContent { Tema { AnaEkran(durum, caliyor, { 0f }, eylemler) } }

  @Test fun `yazi gonderilir ve kutu bosalir`() {
    ac()
    kural.onNodeWithTag("yazi").performTextInput("Müziği aç")
    gonderilir = false
    kural.onNodeWithContentDescription("Gönder").performClick()
    kural.onNodeWithTag("yazi").assertTextContains("Müziği aç")
    gonderilir = true
    kural.onNodeWithContentDescription("Gönder").performClick()
    kural.onNodeWithContentDescription("Gönder").assertDoesNotExist()
    assertEquals(2, yapilan.count { it == "yaz Müziği aç" })
  }

  @Test fun `baglanti yokken gonderilemez`() {
    durum = durum.copy(baglanti = Baglanti.BAGLANIYOR, ulasilamiyor = true)
    ac()
    kural.onNodeWithTag("yazi").performTextInput("a")
    kural.onNodeWithContentDescription("Gönder").assertIsNotEnabled()
    kural.onNodeWithContentDescription("Mikrofonu aç").assertIsNotEnabled()
    kural.onNodeWithText("Tailscale’i aç").assertIsDisplayed()
  }

  @Test fun `mikrofon ve ses dugmeleri`() {
    ac()
    kural.onNodeWithContentDescription("Mikrofonu aç").performClick()
    durum = durum.copy(mikrofon = true)
    kural.onNodeWithText("Dinliyor", substring = true).assertIsDisplayed()
    kural.onNodeWithContentDescription("Mikrofonu kapat").performClick()
    kural.onNodeWithContentDescription("Asistan’ın sesini kapat").performClick()
    caliyor = true
    kural.onNodeWithContentDescription("Durdur").performClick()
    assertEquals(listOf("tam false", "mikrofon true", "mikrofon false", "sesli false", "durdur"), yapilan)
  }

  @Test fun `canli ekran hedefi ve durdur dugmesi`() {
    ac()
    durum = durum.copy(ekranAcik = true)
    kural.onNodeWithTag("ekran", true).assertIsDisplayed()
    durum = durum.copy(kare = beyaz, hedef = Hedef(1, "tikla", "“Kaydet” öğesine tıklıyorum", .5f, .5f))
    kural.onNodeWithContentDescription("Bilgisayarın ekranı").assertIsDisplayed()
    kural.onNodeWithText("“Kaydet” öğesine tıklıyorum").assertIsDisplayed()
    kural.onNodeWithTag("durdur").assertHasClickAction().performClick()
    durum = durum.copy(hedef = durum.hedef!!.copy(sonuc = Sonuc.OLMADI, neden = "Orada bir şey yok"))
    kural.onNodeWithText("Orada bir şey yok").assertIsDisplayed()
    durum = durum.copy(hedef = Hedef(2, "tus", "enter tuşuna basıyorum"))
    kural.onNodeWithTag("isaret", true).assertDoesNotExist()
    assertTrue("durdur" in yapilan)
  }

  @Test fun `isaret tam basilacak yerde`() {
    durum = durum.copy(ekranAcik = true, kare = beyaz)
    ac()
    for ((x, y) in listOf(.1f to .2f, .5f to .5f, .93f to .81f)) {
      durum = durum.copy(hedef = Hedef((x * 100).toInt(), "tikla", "a", x, y, sonuc = Sonuc.OLDU))
      kural.mainClock.advanceTimeBy(1000)
      val resim = kural.ciz(kural.onNodeWithTag("ekran", true).fetchSemanticsNode().boundsInRoot)
      var toplamX = 0L
      var toplamY = 0L
      var n = 0
      for (i in 0 until resim.width) for (j in 0 until resim.height) if (yesilMi(resim.getPixel(i, j))) { toplamX += i; toplamY += j; n++ }
      assertTrue("işaret görünmüyor", n > 50)
      assertEquals(x, toplamX.toFloat() / n / resim.width, .01f)
      assertEquals(y, toplamY.toFloat() / n / resim.height, .015f)
    }
  }

  private fun yesilMi(p: Int): Boolean {
    val (r, g, b) = listOf(p shr 16 and 255, p shr 8 and 255, p and 255)
    return kotlin.math.abs(r - 0x4A) < 12 && kotlin.math.abs(g - 0xDE) < 12 && kotlin.math.abs(b - 0x80) < 12
  }

  @Test fun `tam ekran acilir is bitince kapanir`() {
    durum = durum.copy(ekranAcik = true, kare = beyaz)
    ac()
    kural.onNodeWithContentDescription("Bilgisayarın ekranı").performClick()
    kural.onNodeWithContentDescription("Tam ekrandan çık").assertIsDisplayed()
    kural.onNodeWithTag("durdur").assertIsDisplayed()
    durum = durum.copy(onay = Onay(1, "Göndereyim mi?", "Gönder"))
    kural.onNodeWithTag("onay").assertIsDisplayed()
    durum = durum.copy(ekranAcik = false, kare = null, onay = null)
    kural.onNodeWithTag("yazi").assertIsDisplayed()
    assertEquals(listOf("tam false", "tam true", "tam false"), yapilan)
  }

  @Test fun `onay dugmesi hemen acilmaz`() {
    ac()
    kural.mainClock.autoAdvance = false
    kural.runOnUiThread { durum = durum.copy(onay = Onay(1, "Mesaj gönderilsin mi?", "Gönder")) }
    androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
    kural.mainClock.advanceTimeBy(200)
    kural.onNodeWithText("Gönder").assertIsNotEnabled()
    kural.mainClock.advanceTimeBy(1000)
    kural.onNodeWithText("Gönder").assertIsEnabled().performClick()
    kural.onNodeWithText("Vazgeç").performClick()
    assertEquals(listOf("onay true", "onay false"), yapilan.filter { it.startsWith("onay") })
  }

  @Test fun `ekran izni uyari okunmadan acilmaz`() {
    ac()
    kural.onNodeWithContentDescription("Ayarlar").performClick()
    kural.onNodeWithText("Ekranımı görüp kullanabilsin").performClick()
    kural.onNodeWithText("Ekranınız Google’a gönderilecek").assertIsDisplayed()
    kural.onNodeWithText("Vazgeç").performClick()
    assertTrue(yapilan.none { it.startsWith("izin") })
    kural.onNodeWithText("Ekranımı görüp kullanabilsin").performClick()
    kural.onNodeWithText("Anladım, aç").performClick()
    durum = durum.copy(ekranIzni = true)
    kural.onNodeWithText("Ekranımı görüp kullanabilsin").performClick()
    assertEquals(listOf("izin true", "izin false"), yapilan.filter { it.startsWith("izin") })
    kural.onNodeWithText("Eşleşmeyi kaldır").performClick()
    kural.onNodeWithText("Kaldır").performClick()
    assertTrue("sil" in yapilan)
  }

  @Test fun `bilgisayar geri alinca buradan devam edilir`() {
    durum = durum.copy(baglanti = Baglanti.BILGISAYARDA)
    ac()
    kural.onNodeWithText("Buradan devam et").performClick()
    assertTrue("bagla" in yapilan)
  }

  @Test fun `uzun konusmada son soz gorunur`() {
    ac()
    repeat(60) { durum = durum.yazdim("Satır $it ${"uzun ".repeat(12)}") }
    durum = durum.copy(satirlar = durum.satirlar + Satir(999, Kim.ASISTAN, "En son söz"))
    kural.onNodeWithText("En son söz").assertIsDisplayed()
  }

  @Test @Config(qualifiers = "w832dp-h384dp-land-420dpi") fun `yan tutulunca ekran ve konusma yan yana`() {
    durum = durum.copy(ekranAcik = true, kare = beyaz, onay = Onay(1, "Göndereyim mi?", "Gönder"), hedef = Hedef(1, "tikla", "Tıklıyorum", .5f, .5f)).yazdim("Merhaba")
    ac()
    for (etiket in listOf("ekran", "durdur", "yazi", "onay")) kural.onNodeWithTag(etiket, true).assertIsDisplayed()
  }

  @Test fun `eslesme ekrani`() {
    var yanit = "Kod yanlış."
    val girilen = mutableListOf<Pair<String, String>>()
    kural.setContent { Tema { EslesmeEkrani("", "", { a, k -> girilen += a to k; yanit }, {}) } }
    kural.onNodeWithText("Bağla").assertIsNotEnabled()
    kural.onNodeWithTag("adres").performTextInput("100.126.1.2")
    kural.onNodeWithTag("kod").performTextInput("12a34567")
    kural.onNodeWithText("Bağla").assertIsEnabled().performClick()
    kural.onNodeWithText("Kod yanlış.").assertIsDisplayed()
    kural.onNodeWithText("Bağla").assertIsNotEnabled() // yanlış kod silinir
    assertEquals(listOf("100.126.1.2" to "123456"), girilen)
  }
}
