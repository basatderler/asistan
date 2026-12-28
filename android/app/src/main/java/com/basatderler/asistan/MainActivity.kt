package com.basatderler.asistan

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts.RequestMultiplePermissions
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle

private const val TAILSCALE = "com.tailscale.ipn"

class MainActivity : ComponentActivity() {
  private val asistan by lazy { (application as AsistanUygulamasi).asistan }

  private val izinler = registerForActivityResult(RequestMultiplePermissions()) { sonuc ->
    when {
      sonuc[Manifest.permission.RECORD_AUDIO] == true -> asistan.mikrofonAc()
      Manifest.permission.RECORD_AUDIO in sonuc -> asistan.uyar("Mikrofon izni verilmedi. Telefonun ayarlarında Asistan’ın izinlerinden açabilir ya da yazabilirsiniz.")
    }
  }

  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    enableEdgeToEdge(SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT))
    val eylemler = Eylemler(
      yaz = asistan::yaz, mikrofon = ::mikrofon, durdur = asistan::durdur, onayla = asistan::onayla, ekranIzni = ::ekranIzni, sesli = asistan::sesliYap, sozKesme = asistan::sozKesmeYap,
      bagla = asistan::bagla, sil = asistan::eslesmeyiSil, tailscaleAc = ::tailscaleAc, tamEkran = ::tamEkran,
    )
    setContent {
      Tema {
        val durum by asistan.durum.collectAsStateWithLifecycle()
        val caliyor by asistan.caliyor.collectAsStateWithLifecycle()
        val guc = asistan.guc.collectAsStateWithLifecycle()
        val gorunum = LocalView.current
        LaunchedEffect(durum.aktif) { gorunum.keepScreenOn = durum.aktif }
        if (durum.eslesti) AnaEkran(durum, caliyor, { guc.value }, eylemler) else EslesmeEkrani(remember { asistan.sonAdres }, durum.hata, asistan::esles, ::tailscaleAc)
      }
    }
  }

  override fun onStart() {
    super.onStart()
    asistan.gorundu()
  }

  override fun onStop() {
    asistan.gizlendi()
    super.onStop()
  }

  private fun mikrofon(ac: Boolean) {
    if (!ac) return asistan.mikrofonKapat()
    if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) return asistan.mikrofonAc()
    izinler.launch(if (Build.VERSION.SDK_INT >= 33) arrayOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.POST_NOTIFICATIONS) else arrayOf(Manifest.permission.RECORD_AUDIO))
  }

  private fun ekranIzni(acik: Boolean) {
    asistan.ekranIzni(acik)
    // Onay istekleri uygulama arka plandayken de görülsün
    if (acik && Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) izinler.launch(arrayOf(Manifest.permission.POST_NOTIFICATIONS))
  }

  private fun tamEkran(acik: Boolean) {
    requestedOrientation = if (acik) ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE else ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
    WindowCompat.getInsetsController(window, window.decorView).run {
      systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
      if (acik) hide(WindowInsetsCompat.Type.systemBars()) else show(WindowInsetsCompat.Type.systemBars())
    }
  }

  private fun tailscaleAc() {
    val uygulama = packageManager.getLaunchIntentForPackage(TAILSCALE)
    try {
      startActivity(uygulama ?: Intent(Intent.ACTION_VIEW, Uri.parse("https://play.google.com/store/apps/details?id=$TAILSCALE")))
    } catch (e: ActivityNotFoundException) {
      asistan.uyar("Tailscale bulunamadı. Play Store’dan kurun.")
    }
  }
}
