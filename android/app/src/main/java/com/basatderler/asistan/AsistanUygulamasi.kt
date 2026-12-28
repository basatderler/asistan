package com.basatderler.asistan

import android.app.Application
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

class AsistanUygulamasi : Application() {
  /** İlk kullanıldığında kurulur ve uygulama yaşadıkça tek kalır. */
  val asistan by lazy { Asistan(Kayit(this), TelefonSesi(this), CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate), { Servis.baslat(this) }, ::vpnAcik) }

  @Suppress("DEPRECATION") // yerine önerilen geri çağırma, o anki durumu hemen söylemez
  private fun vpnAcik(): Boolean {
    val ag = getSystemService(ConnectivityManager::class.java)
    return ag.allNetworks.any { ag.getNetworkCapabilities(it)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true }
  }
}
