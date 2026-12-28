package com.basatderler.asistan

import android.graphics.Bitmap
import androidx.compose.runtime.Composable
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.platform.ViewRootForTest
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.junit4.ComposeContentTestRule
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.core.graphics.ColorUtils
import java.io.File
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** captureToImage bu ortamda çizimi beklerken takılıyor: görünüm doğrudan resme çizilir. */
fun ComposeContentTestRule.ciz(alan: Rect? = null): Bitmap {
  waitForIdle()
  val gorunum = (onRoot().fetchSemanticsNode().root as ViewRootForTest).view
  val resim = Bitmap.createBitmap(gorunum.width, gorunum.height, Bitmap.Config.ARGB_8888)
  runOnUiThread { gorunum.draw(android.graphics.Canvas(resim)) }
  return if (alan == null) resim else Bitmap.createBitmap(resim, alan.left.toInt(), alan.top.toInt(), alan.width.toInt(), alan.height.toInt())
}

/** Ekranların görüntüsünü build/gorsel klasörüne yazar: tasarım gözle denetlenir. */
@RunWith(RobolectricTestRunner::class)
@Config(qualifiers = "w384dp-h832dp-port-420dpi")
class GorselTest {
  @get:Rule val kural = createComposeRule()
  private val bagli = Durum(eslesti = true, bilgisayar = "DESKTOP-EV", baglanti = Baglanti.BAGLI)
  private val masaustu = Bitmap.createBitmap(1280, 720, Bitmap.Config.ARGB_8888).apply {
    val c = android.graphics.Canvas(this)
    val p = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
    c.drawColor(0xFF2B5D8A.toInt())
    p.color = 0xFFF7F7F7.toInt(); c.drawRect(160f, 80f, 1120f, 620f, p)
    p.color = 0xFFDDDDDD.toInt(); c.drawRect(160f, 80f, 1120f, 116f, p)
    p.color = 0xFF222222.toInt(); p.textSize = 24f; c.drawText("Adsız - Not Defteri", 180f, 106f, p); c.drawText("Yarın saat üçte toplantı var", 190f, 170f, p)
    p.color = 0xFF0067C0.toInt(); c.drawRect(940f, 560f, 1080f, 600f, p)
    p.color = 0xFFFFFFFF.toInt(); c.drawText("Kaydet", 970f, 588f, p)
  }
  private val konusma = bagli.yazdim("Not Defteri’ne yarın saat üçte toplantı var yaz, sonra kaydet").copy(satirlar = bagli.yazdim("Not Defteri’ne yarın saat üçte toplantı var yaz, sonra kaydet").satirlar + Satir(2, Kim.ASISTAN, "Tamam, yazdım. Şimdi kaydediyorum."))
  private val isler = konusma.copy(ekranAcik = true, ekranIzni = true, kare = masaustu, asama = Asama.BAKIYOR, suAn = "Bakıyor", hedef = Hedef(1, "tikla", "“Kaydet” öğesine tıklıyorum", .789f, .805f))

  private fun cek(ad: String, once: () -> Unit = {}, icerik: @Composable () -> Unit) {
    kural.setContent { Tema { icerik() } }
    once()
    kural.mainClock.advanceTimeBy(1500)
    val dosya = File("build/gorsel/$ad.png").apply { parentFile!!.mkdirs() }
    val resim = kural.ciz()
    dosya.outputStream().use { resim.compress(Bitmap.CompressFormat.PNG, 100, it) }
    okunuyorMu(ad, resim)
  }

  /** Her yazının kendi alanındaki en açık ve en koyu yeri karşılaştırır: yazı zeminle aynı renkteyse fark çıkmaz. */
  private fun okunuyorMu(ad: String, resim: Bitmap) {
    val yazili = SemanticsMatcher("yazılı") { SemanticsProperties.Text in it.config || SemanticsProperties.EditableText in it.config }
    val dugumler = kural.onAllNodes(yazili, useUnmergedTree = true).fetchSemanticsNodes().filter { it.boundsInRoot.width > 4 && it.boundsInRoot.height > 4 }
    check(dugumler.size > 1) { "$ad: yazı bulunamadı" }
    for (n in dugumler) {
      val yazi = n.config.getOrNull(SemanticsProperties.Text)?.joinToString(" ") ?: n.config[SemanticsProperties.EditableText].text
      if (yazi.isBlank() || generateSequence(n) { it.parent }.any { SemanticsProperties.Disabled in it.config }) continue
      val b = n.boundsInRoot
      val parlakliklar = (b.left.toInt() until b.right.toInt()).flatMap { x -> (b.top.toInt() until b.bottom.toInt()).map { y -> ColorUtils.calculateLuminance(resim.getPixel(x.coerceIn(0, resim.width - 1), y.coerceIn(0, resim.height - 1))) } }
      val karsitlik = (parlakliklar.max() + .05) / (parlakliklar.min() + .05)
      assertTrue("$ad: “$yazi” okunmuyor (karşıtlık %.1f)".format(karsitlik), karsitlik >= 4.5)
    }
  }

  @Composable private fun Ana(d: Durum) = AnaEkran(d, false, { .05f }, Eylemler())

  @Test fun eslesme() = cek("1-eslesme") { EslesmeEkrani("100.126.1.2", "Kod yanlış veya süresi dolmuş.", { _, _ -> "" }, {}) }
  @Test fun bos() = cek("2-bos") { Ana(bagli) }
  @Test fun ekran() = cek("3-ekran") { Ana(isler) }
  @Test fun onay() = cek("4-onay") { Ana(isler.copy(mikrofon = true, onay = Onay(1, "“Gönder” düğmesine basıp mesajı Ayşe’ye göndereyim mi?", "Gönder"), hedef = isler.hedef!!.copy(sonuc = Sonuc.ONAY))) }
  @Test fun ulasilamiyor() = cek("5-ulasilamiyor") { Ana(konusma.copy(baglanti = Baglanti.BAGLANIYOR, ulasilamiyor = true)) }
  @Test fun kilitli() = cek("10-kilitli") { Ana(konusma.copy(kilitli = true, mikrofon = true, hata = "Gemini’ye bağlanılamadı, yeniden deniyorum.")) }
  @Test @Config(qualifiers = "w832dp-h384dp-land-420dpi") fun yanBos() = cek("11-yan-bos") { Ana(bagli) }
  @Test fun ayarlar() = cek("6-ayarlar", { kural.onNodeWithContentDescription("Ayarlar").performClick() }) { Ana(bagli) }
  @Test @Config(qualifiers = "w832dp-h384dp-land-420dpi") fun yan() = cek("7-yan") { Ana(isler.copy(onay = Onay(1, "“Gönder” düğmesine basayım mı?", "Gönder"))) }
  @Test @Config(qualifiers = "w832dp-h384dp-land-420dpi") fun tam() = cek("8-tam", { kural.onNodeWithContentDescription("Bilgisayarın ekranı").performClick() }) { Ana(isler.copy(hedef = Hedef(2, "surukle", "Dosyayı klasöre sürüklüyorum", .2f, .3f, .6f, .6f))) }
  @Test @Config(qualifiers = "w384dp-h832dp-port-420dpi", fontScale = 1.5f) fun buyukYazi() = cek("9-buyuk-yazi") { Ana(isler.copy(onay = Onay(1, "“Gönder” düğmesine basıp mesajı Ayşe’ye göndereyim mi?", "Gönder"))) }
}
