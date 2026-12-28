package com.basatderler.asistan

import androidx.activity.compose.BackHandler
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.automirrored.filled.VolumeOff
import androidx.compose.material.icons.automirrored.filled.VolumeUp
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material.icons.filled.DesktopWindows
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.NorthWest
import androidx.compose.material.icons.filled.Fullscreen
import androidx.compose.material.icons.filled.FullscreenExit
import androidx.compose.material.icons.filled.Mic
import androidx.compose.material.icons.filled.MicNone
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

/** Ekranların yapabildikleri. Testlerde yerine sahtesi konur. */
class Eylemler(
  val yaz: (String) -> Boolean = { true },
  val mikrofon: (Boolean) -> Unit = {},
  val durdur: () -> Unit = {},
  val onayla: (Boolean) -> Unit = {},
  val ekranIzni: (Boolean) -> Unit = {},
  val sesli: (Boolean) -> Unit = {},
  val sozKesme: (Boolean) -> Unit = {},
  val bagla: () -> Unit = {},
  val sil: () -> Unit = {},
  val tailscaleAc: () -> Unit = {},
  val tamEkran: (Boolean) -> Unit = {},
)

private val ORNEKLER = listOf("Not Defteri’ni aç", "Bilgisayarda çalan müziği duraklat", "Ekranımda ne açık, bakar mısın?")

@Composable
fun AnaEkran(durum: Durum, caliyor: Boolean, guc: () -> Float, e: Eylemler) {
  var ayarlar by rememberSaveable { mutableStateOf(false) }
  var tamEkran by rememberSaveable { mutableStateOf(false) }
  var yazi by rememberSaveable { mutableStateOf("") }
  var izinSor by rememberSaveable { mutableStateOf(false) }
  if (izinSor) EkranIzniSor({ izinSor = false }) { e.ekranIzni(true) }
  val buyuk = tamEkran && durum.ekranAcik
  LaunchedEffect(buyuk) { e.tamEkran(buyuk) }
  LaunchedEffect(durum.ekranAcik) { if (!durum.ekranAcik) tamEkran = false }
  if (buyuk) {
    BackHandler { tamEkran = false }
    return TamEkran(durum, e) { tamEkran = false }
  }
  if (ayarlar) {
    BackHandler { ayarlar = false }
    return Ayarlar(durum, e) { ayarlar = false }
  }
  BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
    val yan = maxWidth > maxHeight && maxWidth > 560.dp && durum.ekranAcik
    val alcak = maxHeight < 420.dp
    val karsilama = durum.satirlar.isEmpty() && !durum.ekranAcik && durum.onay == null && maxHeight > 560.dp // klavye açılınca küçülür
    Row(Modifier.fillMaxSize()) {
      if (yan) Column(Modifier.weight(1.5f).fillMaxHeight().padding(12.dp), Arrangement.Center) { EkranPaneli(durum, e, dar = alcak) { tamEkran = true } }
      Column(Modifier.weight(1f).fillMaxHeight()) {
        Ust(durum, caliyor, e.sesli) { ayarlar = true }
        if (durum.ekranAcik && !yan) Box(Modifier.padding(horizontal = 12.dp).heightIn(max = this@BoxWithConstraints.maxHeight / 2)) { EkranPaneli(durum, e, dar = false) { tamEkran = true } }
        Uyarilar(durum, e)
        if (durum.satirlar.isEmpty()) Karsilama(durum, guc, buyuk = karsilama, e, { izinSor = true }, Modifier.weight(1f).fillMaxWidth()) { yazi = it } else Konusma(durum, Modifier.weight(1f).fillMaxWidth())
        durum.onay?.let { OnayKarti(it, e.onayla, Modifier.padding(horizontal = 12.dp)) }
        Alt(durum, caliyor, guc, yazi, { yazi = it }, mikrofonVar = !karsilama, e)
      }
    }
  }
}

fun durumYazisi(d: Durum, caliyor: Boolean) = when (d.baglanti) {
  Baglanti.KAPALI -> "Bağlı değil"
  Baglanti.BAGLANIYOR -> if (d.ulasilamiyor) "Bilgisayara ulaşılamıyor" else "Bağlanıyor…"
  Baglanti.BILGISAYARDA -> "Bilgisayarda kullanılıyor"
  Baglanti.BAGLI -> when {
    d.onay != null -> "Onayınızı bekliyor"
    caliyor -> "Konuşuyor"
    d.ekranAcik -> "Ekranı kullanıyor"
    d.asama == Asama.BAKIYOR -> d.suAn.ifEmpty { "Bakıyor…" }
    d.asama == Asama.BAGLANIYOR -> "Uyanıyor…"
    d.mikrofon -> "Dinliyor"
    else -> "Hazır"
  }
}

@Composable
private fun Ust(durum: Durum, caliyor: Boolean, sesli: (Boolean) -> Unit, ayarlar: () -> Unit) {
  Row(Modifier.fillMaxWidth().padding(start = 20.dp, end = 8.dp, top = 8.dp, bottom = 4.dp), verticalAlignment = Alignment.CenterVertically) {
    Column(Modifier.weight(1f)) {
      Text("Asistan", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
      Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Box(Modifier.size(8.dp).background(if (durum.bagli) Vurgu else Soluk, CircleShape))
        Text("${durumYazisi(durum, caliyor)} · ${durum.bilgisayar}", Modifier.semantics { liveRegion = LiveRegionMode.Polite }, color = Soluk, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
      }
    }
    IconButton({ sesli(!durum.sesli) }) {
      if (durum.sesli) Icon(Icons.AutoMirrored.Filled.VolumeUp, "Asistan’ın sesini kapat", tint = Yazi) else Icon(Icons.AutoMirrored.Filled.VolumeOff, "Asistan’ın sesini aç", tint = Soluk)
    }
    IconButton(ayarlar) { Icon(Icons.Default.Settings, "Ayarlar", tint = Yazi) }
  }
}

@Composable
private fun EkranPaneli(durum: Durum, e: Eylemler, dar: Boolean, buyut: () -> Unit) {
  Column(Modifier.clip(RoundedCornerShape(12.dp)).border(2.dp, Vurgu, RoundedCornerShape(12.dp)).background(Yuzey)) {
    Box(Modifier.weight(1f, fill = false).align(Alignment.CenterHorizontally).clickable(onClickLabel = "Tam ekran yap", onClick = buyut)) {
      CanliEkran(durum)
      Icon(Icons.Default.Fullscreen, null, Modifier.align(Alignment.TopEnd).padding(6.dp).background(Color.Black.copy(alpha = .6f), RoundedCornerShape(6.dp)).padding(2.dp).size(20.dp), Yazi)
    }
    Row(Modifier.padding(start = 12.dp, end = 8.dp, top = if (dar) 2.dp else 6.dp, bottom = if (dar) 2.dp else 6.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
      HedefYazisi(durum, Modifier.weight(1f))
      Durdur(e.durdur)
    }
  }
}

@Composable
private fun Durdur(durdur: () -> Unit) = Button(durdur, Modifier.testTag("durdur"), colors = ButtonDefaults.buttonColors(Kirmizi, Color.White)) {
  Icon(Icons.Default.Stop, null, Modifier.size(20.dp))
  Text("Durdur", Modifier.padding(start = 6.dp), fontWeight = FontWeight.SemiBold)
}

@Composable
private fun TamEkran(durum: Durum, e: Eylemler, kapat: () -> Unit) {
  Column(Modifier.fillMaxSize().background(Color.Black).safeDrawingPadding()) {
    YakinlasanEkran(durum, Modifier.weight(1f))
    durum.onay?.let { OnayKarti(it, e.onayla, Modifier.align(Alignment.CenterHorizontally).widthIn(max = 640.dp).padding(horizontal = 12.dp)) }
    Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
      HedefYazisi(durum, Modifier.weight(1f))
      IconButton(kapat) { Icon(Icons.Default.FullscreenExit, "Tam ekrandan çık", tint = Yazi) }
      Durdur(e.durdur)
    }
  }
}

@Composable
private fun Uyarilar(durum: Durum, e: Eylemler) {
  Column(Modifier.fillMaxWidth().animateContentSize().padding(horizontal = 12.dp), Arrangement.spacedBy(8.dp)) {
    if (durum.hata.isNotEmpty()) Uyari(Icons.Default.ErrorOutline, durum.hata, HataYazisi, Modifier.padding(top = 8.dp))
    if (durum.ulasilamiyor) Uyari(Icons.Default.CloudOff, "$ULASILAMADI Denemeye devam ediyorum.", HataYazisi, Modifier.padding(top = 8.dp)) { TextButton(e.tailscaleAc) { Text("Tailscale’i aç") } }
    if (durum.kilitli && durum.bagli) Uyari(Icons.Default.Lock, "Bilgisayarın ekranı kilitli. Konuşabilirsiniz ama kilit açılana kadar ekranı kullanamam.", Sari, Modifier.padding(top = 8.dp))
    if (durum.baglanti == Baglanti.BILGISAYARDA) Uyari(Icons.Default.DesktopWindows, "Asistan bilgisayardaki düğmeyle geri alındı.", Vurgu, Modifier.padding(top = 8.dp)) { TextButton(e.bagla) { Text("Buradan devam et") } }
    if (durum.baglanti == Baglanti.KAPALI) Uyari(Icons.Default.CloudOff, "Bağlantı kapalı.", Soluk, Modifier.padding(top = 8.dp)) { TextButton(e.bagla) { Text("Bağlan") } }
  }
}

/** Henüz konuşulmadı: büyük mikrofon ve neler istenebileceği. */
@Composable
private fun Karsilama(durum: Durum, guc: () -> Float, buyuk: Boolean, e: Eylemler, izinSor: () -> Unit, modifier: Modifier, ornekSec: (String) -> Unit) {
  if (durum.ekranAcik) return Spacer(modifier)
  Column(modifier.verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(16.dp, Alignment.CenterVertically), Alignment.CenterHorizontally) {
    if (buyuk) {
      Text("Bilgisayarınızda ne yapayım?", style = MaterialTheme.typography.headlineSmall, textAlign = TextAlign.Center)
      MikrofonDugmesi(durum, guc, 132.dp, e.mikrofon, Modifier.padding(vertical = 12.dp))
      Text(if (durum.mikrofon) "Konuşabilirsiniz" else "Konuşmak için dokunun", color = Soluk)
    }
    Column(Modifier.widthIn(max = 480.dp).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(Yuzey)) {
      ORNEKLER.forEachIndexed { i, ornek ->
        if (i > 0) HorizontalDivider(color = Cizgi)
        Row(Modifier.fillMaxWidth().clickable { ornekSec(ornek) }.padding(horizontal = 16.dp, vertical = 14.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
          Text(ornek, Modifier.weight(1f))
          Icon(Icons.Default.NorthWest, null, Modifier.size(18.dp), Soluk)
        }
      }
    }
    if (durum.bagli && !durum.ekranIzni) {
      Uyari(Icons.Default.DesktopWindows, "Ekranınızı görüp tıklayabilmem için izniniz gerekiyor.", Vurgu, Modifier.widthIn(max = 480.dp)) { TextButton(izinSor) { Text("İzin ver") } }
    }
  }
}

@Composable
private fun Uyari(simge: ImageVector, metin: String, renk: Color, modifier: Modifier = Modifier, dugme: @Composable () -> Unit = {}) {
  Row(modifier.fillMaxWidth().background(renk.copy(alpha = .14f), RoundedCornerShape(12.dp)).padding(start = 14.dp, end = 8.dp, top = 8.dp, bottom = 8.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
    Icon(simge, null, Modifier.size(20.dp), renk)
    Text(metin, Modifier.weight(1f).padding(vertical = 4.dp).semantics { liveRegion = LiveRegionMode.Polite }, style = MaterialTheme.typography.bodyMedium)
    dugme()
  }
}

@Composable
private fun Konusma(durum: Durum, modifier: Modifier) {
  // Ters liste: büyüyen son söz hep altta kalır. Yukarıyı okuyan kullanıcı aşağı çekilmez
  val liste = rememberLazyListState()
  val son = durum.satirlar.last()
  LaunchedEffect(son.no) { if (son.kim == Kim.SEN || liste.firstVisibleItemIndex <= 1) liste.scrollToItem(0) }
  LazyColumn(modifier.padding(horizontal = 16.dp).testTag("konusma"), liste, reverseLayout = true, verticalArrangement = Arrangement.spacedBy(8.dp, Alignment.Bottom)) {
    items(durum.satirlar.asReversed(), key = { it.no }) { s ->
      SelectionContainer {
        Column(Modifier.fillMaxWidth(), horizontalAlignment = when (s.kim) { Kim.SEN -> Alignment.End; Kim.ASISTAN -> Alignment.Start; Kim.BILGI -> Alignment.CenterHorizontally }) {
          if (s.kim == Kim.BILGI) {
            Bilgi(s)
          } else if (s.kim == Kim.SEN) {
            Text(s.metin, Modifier.padding(start = 48.dp, top = 8.dp).background(SenRengi, RoundedCornerShape(18.dp, 18.dp, 4.dp, 18.dp)).padding(horizontal = 14.dp, vertical = 10.dp))
          } else {
            Text(s.metin, Modifier.widthIn(max = 560.dp).padding(horizontal = 4.dp, vertical = 4.dp))
          }
        }
      }
    }
  }
}

@Composable
private fun Bilgi(s: Satir) {
  val ac = LocalUriHandler.current
  if (s.kaynaklar.isEmpty()) return Text(s.metin, color = Soluk, style = MaterialTheme.typography.bodySmall, textAlign = TextAlign.Center)
  Column(horizontalAlignment = Alignment.CenterHorizontally) {
    s.kaynaklar.take(5).forEach { k ->
      TextButton({ runCatching { ac.openUri(k.adres) } }) { Text("${s.metin}: ${k.ad}", color = Soluk, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = TextOverflow.Ellipsis) }
    }
  }
}

@Composable
private fun OnayKarti(onay: Onay, onayla: (Boolean) -> Unit, modifier: Modifier = Modifier) {
  // Kart tam başka bir yere dokunulurken belirebilir: düğme bir an sonra açılır
  var hazir by remember(onay.no) { mutableStateOf(false) }
  LaunchedEffect(onay.no) {
    delay(700)
    hazir = true
  }
  Column(modifier.fillMaxWidth().padding(vertical = 6.dp).background(Yuzey, RoundedCornerShape(12.dp)).border(2.dp, Sari, RoundedCornerShape(12.dp)).padding(14.dp).testTag("onay"), Arrangement.spacedBy(10.dp)) {
    Text("Onayınız gerekiyor", color = Sari, style = MaterialTheme.typography.labelLarge)
    Text(onay.ozet, Modifier.semantics { liveRegion = LiveRegionMode.Assertive }, style = MaterialTheme.typography.bodyLarge)
    Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp)) {
      OutlinedButton({ onayla(false) }, Modifier.weight(1f)) { Text("Vazgeç", color = Yazi) }
      Button({ onayla(true) }, Modifier.weight(1f), enabled = hazir) { Text(onay.dugme) }
    }
  }
}

@Composable
private fun Alt(durum: Durum, caliyor: Boolean, guc: () -> Float, yazi: String, degis: (String) -> Unit, mikrofonVar: Boolean, e: Eylemler) {
  val odak = LocalFocusManager.current
  fun gonder() {
    if (yazi.isBlank() || !e.yaz(yazi)) return
    degis("")
    odak.clearFocus() // klavye kapanır, ekran görüntüsüne yer açılır
  }
  Row(Modifier.fillMaxWidth().padding(12.dp), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
    OutlinedTextField(
      yazi, { degis(it.take(2000)) }, Modifier.weight(1f).testTag("yazi"), placeholder = { Text("Yazın veya konuşun", color = Soluk) }, maxLines = 4, shape = RoundedCornerShape(24.dp),
      keyboardOptions = KeyboardOptions(KeyboardCapitalization.Sentences, imeAction = ImeAction.Send), keyboardActions = KeyboardActions(onSend = { gonder() }),
      trailingIcon = if (yazi.isBlank()) null else { { IconButton({ gonder() }, enabled = durum.bagli) { Icon(Icons.AutoMirrored.Filled.Send, "Gönder", tint = if (durum.bagli) Vurgu else Soluk) } } },
    )
    if (!durum.ekranAcik && durum.bagli && (caliyor || durum.asama == Asama.BAKIYOR)) {
      IconButton(e.durdur, Modifier.size(52.dp).background(Kirmizi, CircleShape)) { Icon(Icons.Default.Stop, "Durdur", tint = Color.White) }
    }
    if (mikrofonVar) MikrofonDugmesi(durum, guc, 56.dp, e.mikrofon)
  }
}

@Composable
private fun MikrofonDugmesi(durum: Durum, guc: () -> Float, boy: Dp, degis: (Boolean) -> Unit, modifier: Modifier = Modifier) {
  val acik = durum.mikrofon
  IconButton(
    { degis(!acik) },
    modifier.size(boy).drawBehind { if (acik) drawCircle(Vurgu.copy(alpha = .35f), size.minDimension / 2 + (guc() * 120).coerceAtMost(12f).dp.toPx(), style = Stroke(3.dp.toPx())) }
      .background(if (acik) Vurgu else Yuzey, CircleShape).border(if (boy > 100.dp) 2.dp else 1.dp, if (durum.bagli) Vurgu else Cizgi, CircleShape),
    enabled = durum.bagli || acik,
  ) { Icon(if (acik) Icons.Default.Mic else Icons.Default.MicNone, if (acik) "Mikrofonu kapat" else "Mikrofonu aç", Modifier.size(if (boy > 100.dp) 48.dp else 26.dp), if (acik) VurguUstu else if (durum.bagli) Yazi else Soluk) }
}

@Composable
private fun Ayarlar(durum: Durum, e: Eylemler, geri: () -> Unit) {
  var izinSor by rememberSaveable { mutableStateOf(false) }
  var silSor by rememberSaveable { mutableStateOf(false) }
  Column(Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState())) {
    Row(Modifier.padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
      IconButton(geri) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Geri", tint = Yazi) }
      Text("Ayarlar", Modifier.padding(start = 8.dp), style = MaterialTheme.typography.titleLarge)
    }
    Secenek("Ekranımı görüp kullanabilsin", "Yalnızca siz isteyince bakar. Bilgisayardaki pencerede de aynı ayar değişir.", durum.ekranIzni, durum.bagli) { if (it) izinSor = true else e.ekranIzni(false) }
    Secenek("Sözünü kesebileyim", "Asistan konuşurken de sizi dinler. Kendi sesini duyup yarıda kesiliyorsa kapatın.", durum.sozKesme, true, e.sozKesme)
    Spacer(Modifier.size(12.dp))
    Text("Bilgisayar: ${durum.bilgisayar}", Modifier.padding(horizontal = 20.dp), color = Soluk)
    TextButton({ silSor = true }, Modifier.padding(horizontal = 8.dp)) { Text("Eşleşmeyi kaldır", color = HataYazisi) }
    Text("Sürüm ${BuildConfig.VERSION_NAME}", Modifier.padding(horizontal = 20.dp, vertical = 12.dp), color = Soluk, style = MaterialTheme.typography.bodySmall)
  }
  if (izinSor) EkranIzniSor({ izinSor = false }) { e.ekranIzni(true) }
  if (silSor) {
    AlertDialog(
      { silSor = false }, { Button({ silSor = false; e.sil() }) { Text("Kaldır") } }, dismissButton = { TextButton({ silSor = false }) { Text("Vazgeç") } },
      title = { Text("Eşleşme kaldırılsın mı?") }, text = { Text("Bu telefonla yeniden bağlanmak için bilgisayardan yeni kod almanız gerekir.") },
    )
  }
}

@Composable
private fun EkranIzniSor(kapat: () -> Unit, izinVer: () -> Unit) = AlertDialog(
  kapat, { Button({ kapat(); izinVer() }) { Text("Anladım, aç") } }, dismissButton = { TextButton(kapat) { Text("Vazgeç") } },
  title = { Text("Ekranınız Google’a gönderilecek") }, text = {
    Text("Ekranda bir iş istediğinizde, iş bitene kadar bilgisayarınızın ekran görüntüleri Gemini’ye ve bu telefona gider. Ücretsiz Gemini anahtarında Google bunları ürünlerini geliştirmek için kullanabilir ve görevliler görebilir.\n\nO sırada ekranda şifre, banka, kimlik veya başkasına ait özel bir şey açık olmasın.")
  },
)

@Composable
private fun Secenek(baslik: String, aciklama: String, acik: Boolean, etkin: Boolean, degis: (Boolean) -> Unit) {
  Row(Modifier.fillMaxWidth().toggleable(acik, etkin, Role.Switch, degis).padding(horizontal = 20.dp, vertical = 12.dp), Arrangement.spacedBy(16.dp), Alignment.CenterVertically) {
    Column(Modifier.weight(1f)) {
      Text(baslik, color = if (etkin) Yazi else Soluk)
      Text(aciklama, color = Soluk, style = MaterialTheme.typography.bodySmall)
    }
    Switch(acik, null, enabled = etkin)
  }
}
