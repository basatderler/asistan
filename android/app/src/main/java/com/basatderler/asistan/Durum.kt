package com.basatderler.asistan

import android.graphics.Bitmap
import org.json.JSONArray
import org.json.JSONObject

enum class Baglanti { KAPALI, BAGLANIYOR, BAGLI, BILGISAYARDA }

enum class Asama { BEKLIYOR, BAGLANIYOR, DINLIYOR, BAKIYOR }

enum class Kim { SEN, ASISTAN, BILGI }

data class Kaynak(val ad: String, val adres: String)

data class Satir(val no: Long, val kim: Kim, val metin: String, val kaynaklar: List<Kaynak> = emptyList())

enum class Sonuc { BEKLIYOR, OLDU, OLMADI, ONAY }

/** Bilgisayarda yapılmak üzere olan iş. Yerler ekranın 0-1 arası oranıdır; klavye işlerinde boştur. */
data class Hedef(
  val no: Int,
  val islem: String,
  val metin: String,
  val x: Float? = null,
  val y: Float? = null,
  val x2: Float? = null,
  val y2: Float? = null,
  val yon: String = "",
  val sonuc: Sonuc = Sonuc.BEKLIYOR,
  val neden: String = "",
)

data class Onay(val no: Int, val ozet: String, val dugme: String)

/** Uygulamanın gösterdiği her şey. Bilgisayardan gelen olaylar yalnızca [olay] ile işlenir. */
data class Durum(
  val eslesti: Boolean = false,
  val bilgisayar: String = "",
  val baglanti: Baglanti = Baglanti.KAPALI,
  val ulasilamiyor: Boolean = false,
  val asama: Asama = Asama.BEKLIYOR,
  val mikrofon: Boolean = false,
  val sesli: Boolean = true,
  val sozKesme: Boolean = true,
  val satirlar: List<Satir> = emptyList(),
  val acikSatir: Kim? = null,
  val suAn: String = "",
  val ekranIzni: Boolean = false,
  val kilitli: Boolean = false,
  val ekranAcik: Boolean = false,
  val kare: Bitmap? = null,
  val hedef: Hedef? = null,
  val onay: Onay? = null,
  val hata: String = "",
) {
  val bagli get() = baglanti == Baglanti.BAGLI

  /** Bir iş sürüyor: uygulama arka plana geçse de bağlantı kalmalı. */
  val aktif get() = mikrofon || bagli && (ekranAcik || onay != null || asama != Asama.BEKLIYOR)
}

private const val EN_COK_SATIR = 200

/** Aynı kişinin süren sözüne ekler, değilse yeni satır açar. */
private fun Durum.soyle(kim: Kim, metin: String): Durum {
  if (metin.isEmpty()) return this
  val son = satirlar.lastOrNull()
  val yeni = if (acikSatir == kim && son?.kim == kim) satirlar.dropLast(1) + son.copy(metin = son.metin + metin) else satirlar + Satir((son?.no ?: 0) + 1, kim, metin.trimStart())
  return copy(satirlar = yeni.takeLast(EN_COK_SATIR), acikSatir = kim)
}

fun Durum.bilgi(metin: String, kaynaklar: List<Kaynak> = emptyList()): Durum =
  copy(satirlar = (satirlar + Satir((satirlar.lastOrNull()?.no ?: 0) + 1, Kim.BILGI, metin, kaynaklar)).takeLast(EN_COK_SATIR), acikSatir = null)

/** Yazıyla sorulan söz: bilgisayar bunu geri göndermez. */
fun Durum.yazdim(metin: String): Durum = copy(acikSatir = null).soyle(Kim.SEN, metin).copy(acikSatir = null, hata = "")

fun Durum.koptu(): Durum =
  copy(baglanti = Baglanti.KAPALI, asama = Asama.BEKLIYOR, acikSatir = null, suAn = "", ekranAcik = false, kare = null, hedef = null, onay = null)

fun Durum.olay(o: JSONObject): Durum = when (o.optString("tur")) {
  "merhaba" -> copy(
    baglanti = Baglanti.BAGLI, ulasilamiyor = false, asama = Asama.BEKLIYOR, bilgisayar = o.optString("bilgisayar", bilgisayar), ekranIzni = izin(o),
    kilitli = o.optBoolean("kilitli"), onay = onayCoz(o.optJSONObject("onay")),
    hata = if (o.optBoolean("anahtar", true)) "" else "Bilgisayardaki Asistan’a Gemini anahtarı girilmemiş. Penceresinden girin.",
  )
  "bekliyor" -> copy(asama = Asama.BEKLIYOR, suAn = "", acikSatir = null)
  "hazir" -> copy(asama = Asama.DINLIYOR, suAn = "", hata = "")
  "yeniden" -> copy(asama = Asama.BAGLANIYOR, acikSatir = null)
  "sen" -> soyle(Kim.SEN, o.optString("metin"))
  "asistan" -> soyle(Kim.ASISTAN, o.optString("metin")).copy(suAn = "", asama = Asama.DINLIYOR)
  "kesildi" -> copy(acikSatir = null)
  "bitti" -> copy(acikSatir = null, suAn = "", asama = Asama.DINLIYOR)
  "is" -> copy(suAn = o.optString("metin"), asama = Asama.BAKIYOR)
  "kaynak" -> kaynaklar(o.optJSONArray("liste")).let { if (it.isEmpty()) this else bilgi("Kaynak", it) }
  "ayar" -> copy(ekranIzni = izin(o))
  "kilit" -> copy(kilitli = o.optBoolean("kilitli"))
  "onay" -> copy(onay = onayCoz(o.optJSONObject("onay")))
  "hata" -> copy(hata = o.optString("metin"), suAn = "", acikSatir = null)
  "ekran" -> if (o.optBoolean("acik")) {
    copy(ekranAcik = true, kilitli = false, kare = null, hedef = null)
  } else {
    copy(ekranAcik = false, kare = null, hedef = null).let { d -> o.optString("neden").takeIf { it.isNotBlank() }?.let(d::bilgi) ?: d }
  }
  "hedef" -> copy(hedef = hedefCoz(o))
  "hedef_bitti" -> if (hedef?.no == o.optInt("no")) {
    copy(hedef = hedef.copy(neden = o.optString("neden"), sonuc = when (o.optString("sonuc")) { "oldu" -> Sonuc.OLDU; "onay" -> Sonuc.ONAY; else -> Sonuc.OLMADI }))
  } else {
    this
  }
  else -> this
}

private fun Durum.izin(o: JSONObject) = o.optJSONObject("ayar")?.optString("ekran")?.takeIf { it.isNotEmpty() }?.let { it == "acik" } ?: ekranIzni

private fun onayCoz(o: JSONObject?) = o?.let { Onay(it.optInt("no"), it.optString("ozet"), it.optString("dugme").ifEmpty { "Evet" }) }

private fun hedefCoz(o: JSONObject): Hedef {
  fun oran(ad: String) = if (o.has(ad)) (o.optDouble(ad) / 1000).toFloat().takeIf { it.isFinite() }?.coerceIn(0f, 1f) else null
  return Hedef(o.optInt("no"), o.optString("islem"), o.optString("metin"), oran("x"), oran("y"), oran("x2"), oran("y2"), o.optString("yon"))
}

private fun kaynaklar(liste: JSONArray?): List<Kaynak> =
  (0 until (liste?.length() ?: 0)).mapNotNull { liste?.optJSONObject(it) }.map { Kaynak(it.optString("ad"), it.optString("adres")) }.filter { it.adres.startsWith("https://") || it.adres.startsWith("http://") }
