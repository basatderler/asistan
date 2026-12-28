package com.basatderler.asistan

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

private const val DURDUR = "durdur"
private const val KANAL = "is"
private const val ONAY_KANALI = "onay"

/** Uygulama arka plandayken konuşma ve bilgisayardaki iş sürsün diye. İş bitince kendini kapatır. */
class Servis : Service() {
  private val kapsam = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
  private val bildirimler by lazy { getSystemService(NotificationManager::class.java) }
  private val asistan by lazy { (application as AsistanUygulamasi).asistan }

  override fun onBind(intent: Intent?) = null

  override fun onCreate() {
    super.onCreate()
    calisiyor = true
    // "Sessiz" bölümünde bildirim kapalı durur, Durdur düğmesi görünmez. Bu yüzden normal önemde ama sessiz
    bildirimler.createNotificationChannel(NotificationChannel(KANAL, "Asistan çalışıyor", NotificationManager.IMPORTANCE_DEFAULT).apply { setSound(null, null); enableVibration(false) })
    bildirimler.createNotificationChannel(NotificationChannel(ONAY_KANALI, "Onay istekleri", NotificationManager.IMPORTANCE_HIGH))
    if (!one(asistan.durum.value)) return stopSelf()
    kapsam.launch {
      asistan.durum.map { Gosterilen(it.aktif, it.mikrofon, metin(it)) }.distinctUntilChanged().collect {
        val d = asistan.durum.value
        when {
          !d.aktif -> kapan()
          d.mikrofon != mikrofonlu -> one(d)
          else -> bildirimler.notify(1, calisiyorBildirimi(d)) // yalnızca yazı değişti: arka plandan yeniden öne alınmaz
        }
      }
    }
    kapsam.launch {
      asistan.durum.map { it.onay }.distinctUntilChanged().collect { onay ->
        if (onay == null) bildirimler.cancel(2) else bildirimler.notify(2, bildirim(ONAY_KANALI, "Onayınız gerekiyor", onay.ozet).setAutoCancel(true).build())
      }
    }
  }

  private var mikrofonlu = false

  private data class Gosterilen(val aktif: Boolean, val mikrofon: Boolean, val metin: String)

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    one(asistan.durum.value) // startForegroundService her çağrıldığında beklenir
    if (intent?.action == DURDUR) asistan.hepsiniDurdur()
    if (!asistan.durum.value.aktif) kapan()
    return START_NOT_STICKY
  }

  private fun one(d: Durum): Boolean {
    val tur = ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK or if (d.mikrofon) ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE else 0
    return try {
      ServiceCompat.startForeground(this, 1, calisiyorBildirimi(d), tur)
      mikrofonlu = d.mikrofon
      true
    } catch (e: Exception) { // Android arka plandan başlatmaya izin vermedi: uygulama açıkken sorun değil
      Log.w("AsistanServis", "Öne alınamadı", e)
      false
    }
  }

  private fun calisiyorBildirimi(d: Durum) = bildirim(KANAL, "Asistan", metin(d)).setOngoing(true).setOnlyAlertOnce(true).build()

  /** Uygulama son kullanılanlardan atıldı: kullanıcı bitirmek istiyor. */
  override fun onTaskRemoved(rootIntent: Intent?) {
    asistan.gizlendi()
    asistan.hepsiniDurdur()
  }

  private fun kapan() {
    ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
    stopSelf()
  }

  private fun metin(d: Durum) = when {
    !d.bagli -> "Yeniden bağlanıyor"
    d.onay != null -> "Onayınızı bekliyor"
    d.ekranAcik -> d.hedef?.metin ?: "Bilgisayarın ekranına bakıyor"
    d.mikrofon -> "Mikrofon açık"
    else -> "Yanıt hazırlanıyor"
  }

  private fun bildirim(kanal: String, baslik: String, metin: String): NotificationCompat.Builder {
    val ac = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)
    val durdur = PendingIntent.getService(this, 1, Intent(this, Servis::class.java).setAction(DURDUR), PendingIntent.FLAG_IMMUTABLE)
    return NotificationCompat.Builder(this, kanal).setSmallIcon(R.drawable.ic_bildirim).setContentTitle(baslik).setContentText(metin).setContentIntent(ac)
      .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_IMMEDIATE).setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
      .setCategory(Notification.CATEGORY_SERVICE).addAction(0, "Durdur", durdur)
  }

  override fun onDestroy() {
    calisiyor = false
    kapsam.cancel()
    bildirimler.cancel(2)
    super.onDestroy()
  }

  companion object {
    @Volatile private var calisiyor = false

    /** Yalnızca uygulama görünürken çağrılır. */
    fun baslat(baglam: Context) {
      if (calisiyor) return
      try {
        ContextCompat.startForegroundService(baglam, Intent(baglam, Servis::class.java))
      } catch (e: IllegalStateException) { // ForegroundServiceStartNotAllowedException
        Log.w("AsistanServis", "Başlatılamadı", e)
      }
    }
  }
}
