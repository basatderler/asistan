package com.basatderler.asistan

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class DurumTest {
  private fun Durum.al(vararg olaylar: String) = olaylar.fold(this) { d, o -> d.olay(JSONObject(o)) }
  private val bagli = Durum(eslesti = true).al("""{"tur":"merhaba","surum":1,"bilgisayar":"MASA","ayar":{"ekran":"kapali"},"anahtar":true,"kilitli":true,"onay":null}""")

  @Test fun `merhaba durumu kurar`() {
    assertTrue(bagli.bagli && bagli.kilitli && !bagli.ekranIzni && !bagli.aktif)
    assertEquals("MASA", bagli.bilgisayar)
    assertNull(bagli.onay)
    assertFalse(bagli.al("""{"tur":"kilit","kilitli":false}""").kilitli)
    assertTrue(bagli.al("""{"tur":"ayar","ayar":{"ekran":"acik"}}""").ekranIzni)
    assertTrue(bagli.al("""{"tur":"merhaba","anahtar":false}""").hata.contains("Gemini anahtarı"))
  }

  @Test fun `parca parca gelen soz tek satirda birlesir`() {
    val d = bagli.al("""{"tur":"sen","metin":"Not Def"}""", """{"tur":"sen","metin":"teri'ni aç"}""", """{"tur":"asistan","metin":" Açı"}""", """{"tur":"asistan","metin":"yorum."}""", """{"tur":"bitti"}""", """{"tur":"asistan","metin":"Açtım."}""")
    assertEquals(listOf(Kim.SEN to "Not Defteri'ni aç", Kim.ASISTAN to "Açıyorum.", Kim.ASISTAN to "Açtım."), d.satirlar.map { it.kim to it.metin })
    assertEquals(3, d.satirlar.map { it.no }.toSet().size)
  }

  @Test fun `yazilan soz sonrakiyle birlesmez`() {
    val d = bagli.yazdim("Bir").al("""{"tur":"sen","metin":"İki"}""")
    assertEquals(listOf("Bir", "İki"), d.satirlar.map { it.metin })
  }

  @Test fun `hedef oranlara cevrilir ve sonucu islenir`() {
    val d = bagli.al("""{"tur":"ekran","acik":true,"neden":""}""", """{"tur":"hedef","no":4,"islem":"surukle","metin":"Taşıyorum","bekle_ms":900,"x":250,"y":500,"x2":1000,"y2":0}""")
    assertTrue(d.ekranAcik && d.aktif && !d.kilitli)
    d.hedef!!.run { assertEquals(listOf(.25f, .5f, 1f, 0f), listOf(x, y, x2, y2)) }
    assertEquals(Sonuc.BEKLIYOR, d.al("""{"tur":"hedef_bitti","no":3,"sonuc":"oldu"}""").hedef!!.sonuc)
    assertEquals(Sonuc.OLDU, d.al("""{"tur":"hedef_bitti","no":4,"sonuc":"oldu"}""").hedef!!.sonuc)
    assertEquals(Sonuc.ONAY, d.al("""{"tur":"hedef_bitti","no":4,"sonuc":"onay"}""").hedef!!.sonuc)
    d.al("""{"tur":"hedef_bitti","no":4,"sonuc":"olmadi","neden":"Bulunamadı"}""").hedef!!.run { assertEquals(Sonuc.OLMADI to "Bulunamadı", sonuc to neden) }
    assertNull(d.al("""{"tur":"hedef","no":5,"islem":"tus","metin":"enter"}""").hedef!!.x)
    assertEquals("asagi", d.al("""{"tur":"hedef","no":6,"islem":"kaydir","metin":"Kaydırıyorum","x":1,"y":2,"yon":"asagi"}""").hedef!!.yon)
  }

  @Test fun `ekran kapaninca neden soylenir ve goruntu kalmaz`() {
    val d = bagli.al("""{"tur":"ekran","acik":true}""", """{"tur":"hedef","no":1,"islem":"tikla","metin":"a","x":1,"y":1}""", """{"tur":"ekran","acik":false,"neden":"Kullanıcı durdurdu."}""")
    assertTrue(!d.ekranAcik && d.hedef == null && d.kare == null)
    assertEquals("Kullanıcı durdurdu.", d.satirlar.last().metin)
    assertEquals(0, bagli.al("""{"tur":"ekran","acik":false,"neden":""}""").satirlar.size)
  }

  @Test fun `onay gelir ve gider`() {
    val d = bagli.al("""{"tur":"onay","onay":{"no":7,"ozet":"Gönder düğmesine basayım mı?","dugme":"Gönder"}}""")
    assertEquals(Onay(7, "Gönder düğmesine basayım mı?", "Gönder"), d.onay)
    assertTrue(d.aktif)
    assertNull(d.al("""{"tur":"onay","onay":null}""").onay)
  }

  @Test fun `kopunca gecici seyler silinir konusma kalir`() {
    val d = bagli.copy(mikrofon = true).al("""{"tur":"sen","metin":"a"}""", """{"tur":"ekran","acik":true}""").koptu()
    assertTrue(!d.bagli && !d.ekranAcik && d.satirlar.size == 1 && d.eslesti)
    assertTrue("mikrofon açıkken servis yeniden bağlanmayı beklemeli", d.aktif)
  }

  @Test fun `kaynaklarda yalnizca web adresleri`() {
    val d = bagli.al("""{"tur":"kaynak","liste":[{"ad":"A","adres":"https://a.com"},{"ad":"B","adres":"javascript:alert(1)"},{"ad":"C","adres":"intent://x"}]}""")
    assertEquals(listOf("A"), d.satirlar.single().kaynaklar.map { it.ad })
  }

  @Test fun `bozuk veya bilinmeyen olay bir seyi bozmaz`() {
    for (o in listOf("{}", """{"tur":"yeni_bir_sey"}""", """{"tur":"hedef"}""", """{"tur":"kaynak"}""", """{"tur":"sen"}""", """{"tur":"onay"}""", """{"tur":"hedef","x":"a","y":null}""", """{"tur":"hedef","x":5000,"y":-5}""")) bagli.al(o)
    bagli.al("""{"tur":"hedef","no":1,"x":5000,"y":-5}""").hedef!!.run { assertEquals(1f to 0f, x to y) }
  }

  @Test fun `konusma sinirsiz buyumez`() {
    var d = bagli
    repeat(500) { d = d.yazdim("$it") }
    assertEquals(200, d.satirlar.size)
    assertEquals("499", d.satirlar.last().metin)
  }
}
