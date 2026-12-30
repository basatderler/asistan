package com.basatderler.asistan

import android.app.Application
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

class AsistanUygulamasi : Application() {
  /** İlk kullanıldığında kurulur ve uygulama yaşadıkça tek kalır. */
  val asistan by lazy { Asistan(Kayit(this), TelefonSesi(this), CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate), { Servis.baslat(this) }, ::tailscaleAcik) }

  /** Telefonun kendisinin de Tailscale adresi olmalı: başka bir VPN açıkken anahtar oraya gitmesin. */
  @Suppress("DEPRECATION") // yerine önerilen geri çağırma, o anki durumu hemen söylemez
  internal fun tailscaleAcik(): Boolean {
    val ag = getSystemService(ConnectivityManager::class.java)
    return ag.allNetworks.any { a ->
      ag.getNetworkCapabilities(a)?.hasTransport(NetworkCapabilities.TRANSPORT_VPN) == true &&
        ag.getLinkProperties(a)?.linkAddresses.orEmpty().any { tailscaleMi(it.address) }
    }
  }
}
