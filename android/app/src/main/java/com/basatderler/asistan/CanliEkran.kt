package com.basatderler.asistan

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.gestures.rememberTransformableState
import androidx.compose.foundation.gestures.transformable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Error
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.sin

private fun Durum.oran() = kare?.let { it.width.toFloat() / it.height } ?: (16f / 9)

fun Hedef.renk() = when (sonuc) {
  Sonuc.BEKLIYOR -> Vurgu
  Sonuc.OLDU -> Yesil
  Sonuc.OLMADI -> Kirmizi
  Sonuc.ONAY -> Sari
}

/** Bilgisayarın ekranı ve üzerinde basılacak yer. */
@Composable
fun CanliEkran(durum: Durum, modifier: Modifier = Modifier, buyutme: Float = 1f) {
  Box(modifier.aspectRatio(durum.oran()).background(Color.Black).testTag("ekran"), contentAlignment = Alignment.Center) {
    val kare = durum.kare
    if (kare == null) {
      CircularProgressIndicator(Modifier.size(28.dp), strokeWidth = 3.dp)
    } else {
      Image(remember(kare) { kare.asImageBitmap() }, "Bilgisayarın ekranı", Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds)
      durum.hedef?.let { Isaret(it, buyutme) }
    }
  }
}

@Composable
private fun Isaret(h: Hedef, buyutme: Float) {
  val x = h.x ?: return
  val y = h.y ?: return
  val yaklasma = remember(h.no) { Animatable(3f) }
  LaunchedEffect(h.no) { yaklasma.animateTo(1f, tween(450, easing = FastOutSlowInEasing)) }
  val nabiz by rememberInfiniteTransition(label = "nabiz").animateFloat(0f, 1f, infiniteRepeatable(tween(900, easing = LinearEasing), RepeatMode.Restart), label = "nabiz")
  Canvas(Modifier.fillMaxSize().testTag("isaret")) {
    val yer = Offset(x * size.width, y * size.height)
    val birim = 1.dp.toPx() / buyutme
    val bekliyor = h.sonuc == Sonuc.BEKLIYOR
    if (bekliyor) { // küçük ekranda yer kolay bulunsun
      cizgi(Offset(0f, yer.y), Offset(size.width, yer.y), h.renk().copy(alpha = .45f), birim)
      cizgi(Offset(yer.x, 0f), Offset(yer.x, size.height), h.renk().copy(alpha = .45f), birim)
      drawCircle(h.renk().copy(alpha = (1 - nabiz) * .6f), (14 + 16 * nabiz) * birim, yer, style = Stroke(2 * birim))
    }
    val bitis = if (h.x2 != null && h.y2 != null) Offset(h.x2 * size.width, h.y2 * size.height) else null
    when {
      bitis != null -> ok(yer, bitis, h.renk(), birim)
      h.yon == "asagi" -> ok(yer, yer + Offset(0f, 38 * birim), h.renk(), birim)
      h.yon == "yukari" -> ok(yer, yer - Offset(0f, 38 * birim), h.renk(), birim)
    }
    val yaricap = 14 * birim * yaklasma.value
    drawCircle(Color.Black.copy(alpha = .55f), yaricap, yer, style = Stroke(5 * birim)) // açık renkli pencerelerde de seçilsin
    drawCircle(h.renk(), yaricap, yer, style = Stroke(2.5f * birim))
    drawCircle(Color.Black.copy(alpha = .55f), 3.5f * birim, yer)
    drawCircle(h.renk(), 2.5f * birim, yer)
  }
}

private fun DrawScope.cizgi(a: Offset, b: Offset, renk: Color, birim: Float) = drawLine(renk, a, b, 1.5f * birim)

private fun DrawScope.ok(a: Offset, b: Offset, renk: Color, birim: Float) {
  val aci = atan2(b.y - a.y, b.x - a.x)
  val kanatlar = listOf(-2.6f, 2.6f).map { b + Offset(cos(aci + it), sin(aci + it)) * (12 * birim) }
  for ((r, kalinlik) in listOf(Color.Black.copy(alpha = .55f) to 7f, renk to 3.5f)) {
    drawLine(r, a, b, kalinlik * birim, StrokeCap.Round)
    kanatlar.forEach { drawLine(r, b, it, kalinlik * birim, StrokeCap.Round) }
  }
}

/** Ne yapıldığını söyleyen satır. */
@Composable
fun HedefYazisi(durum: Durum, modifier: Modifier = Modifier) {
  val h = durum.hedef
  Row(modifier.semantics { liveRegion = LiveRegionMode.Polite }, Arrangement.spacedBy(8.dp), Alignment.CenterVertically) {
    when (h?.sonuc) {
      null, Sonuc.BEKLIYOR -> CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
      Sonuc.OLDU -> Icon(Icons.Default.CheckCircle, "Yapıldı", Modifier.size(20.dp), Yesil)
      Sonuc.OLMADI -> Icon(Icons.Default.Error, "Yapılamadı", Modifier.size(20.dp), HataYazisi)
      Sonuc.ONAY -> Icon(Icons.Default.PanTool, "Onay bekliyor", Modifier.size(18.dp), Sari)
    }
    Text(
      when {
        h == null -> durum.suAn.ifEmpty { "Ekrana bakıyorum" }
        h.sonuc == Sonuc.OLMADI && h.neden.isNotEmpty() -> h.neden
        h.sonuc == Sonuc.ONAY -> "Onayınızı bekliyor: ${h.metin}"
        else -> h.metin
      },
      maxLines = 2, overflow = TextOverflow.Ellipsis, style = MaterialTheme.typography.bodyMedium,
    )
  }
}

/** Tam ekranda iki parmakla yakınlaştırılır, çift dokununca yakınlaşır veya sığar. */
@Composable
fun YakinlasanEkran(durum: Durum, modifier: Modifier = Modifier) {
  var olcek by remember { mutableFloatStateOf(1f) }
  var kayma by remember { mutableStateOf(Offset.Zero) }
  BoxWithConstraints(modifier.fillMaxSize().clipToBounds(), contentAlignment = Alignment.Center) {
    val en = constraints.maxWidth.toFloat()
    val boy = constraints.maxHeight.toFloat()
    fun sinirla(k: Offset, o: Float) = Offset(k.x.coerceIn(-en * (o - 1) / 2, en * (o - 1) / 2), k.y.coerceIn(-boy * (o - 1) / 2, boy * (o - 1) / 2))
    val hareket = rememberTransformableState { yakin, kay, _ ->
      olcek = (olcek * yakin).coerceIn(1f, 6f)
      kayma = sinirla(kayma + kay, olcek)
    }
    Box(
      Modifier.fillMaxSize().transformable(hareket).pointerInput(en, boy) {
        detectTapGestures(onDoubleTap = { nokta ->
          olcek = if (olcek > 1f) 1f else 2.5f
          kayma = if (olcek == 1f) Offset.Zero else sinirla((Offset(en / 2, boy / 2) - nokta) * 1.5f, olcek)
        })
      }.graphicsLayer {
        scaleX = olcek
        scaleY = olcek
        translationX = kayma.x
        translationY = kayma.y
      },
      contentAlignment = Alignment.Center,
    ) { CanliEkran(durum, buyutme = olcek) }
  }
}
