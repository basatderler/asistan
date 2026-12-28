package com.basatderler.asistan

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch

private val ADIMLAR = listOf(
  "Bu telefonda ve bilgisayarda Tailscale aynı hesapla açık olsun.",
  "Bilgisayardaki Asistan penceresinde “Telefon bağla”ya, sonra “Kod al”a basın.",
  "Orada yazan adresi ve kodu buraya yazın. Kod 5 dakika geçerlidir.",
)

@Composable
fun EslesmeEkrani(sonAdres: String, ilkHata: String, esles: suspend (String, String) -> String, tailscaleAc: () -> Unit) {
  var adres by rememberSaveable { mutableStateOf(sonAdres) }
  var kod by rememberSaveable { mutableStateOf("") }
  var hata by rememberSaveable { mutableStateOf(ilkHata) }
  var bekliyor by remember { mutableStateOf(false) }
  val kapsam = rememberCoroutineScope()
  val tamam = adres.isNotBlank() && kod.length == 6 && !bekliyor
  fun basla() {
    if (!tamam) return
    bekliyor = true
    hata = ""
    kapsam.launch {
      try {
        hata = esles(adres, kod)
        if (hata.isNotEmpty() && hata != ULASILAMADI) kod = ""
      } finally {
        bekliyor = false
      }
    }
  }
  Box(Modifier.fillMaxSize().safeDrawingPadding().imePadding(), contentAlignment = Alignment.TopCenter) {
    Column(Modifier.widthIn(max = 480.dp).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 32.dp), Arrangement.spacedBy(16.dp)) {
      Text("Asistan’ı telefona bağlayın", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
      ADIMLAR.forEachIndexed { i, adim ->
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
          Text("${i + 1}", color = Vurgu, fontWeight = FontWeight.Bold)
          Text(adim, color = Soluk)
        }
      }
      OutlinedTextField(
        adres, { adres = it.take(100) }, Modifier.fillMaxWidth().testTag("adres"), label = { Text("Adres") }, placeholder = { Text("100.x.y.z") }, singleLine = true,
        keyboardOptions = KeyboardOptions(autoCorrectEnabled = false, keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
      )
      OutlinedTextField(
        kod, { yeni -> kod = yeni.filter { it in '0'..'9' }.take(6) }, Modifier.fillMaxWidth().testTag("kod"), label = { Text("6 haneli kod") }, singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done), keyboardActions = KeyboardActions(onDone = { basla() }),
      )
      if (hata.isNotEmpty()) Text(hata, Modifier.semantics { liveRegion = LiveRegionMode.Assertive }, color = HataYazisi)
      Button({ basla() }, Modifier.fillMaxWidth(), enabled = tamam) {
        if (bekliyor) CircularProgressIndicator(Modifier.size(20.dp), color = Soluk, strokeWidth = 2.dp) else Text("Bağla")
      }
      TextButton(tailscaleAc, Modifier.align(Alignment.CenterHorizontally)) { Text("Tailscale’i aç") }
    }
  }
}
