package com.basatderler.asistan

import android.net.ConnectivityManager
import android.net.LinkAddress
import android.net.LinkProperties
import android.net.NetworkCapabilities
import androidx.test.core.app.ApplicationProvider
import java.net.InetAddress
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.shadows.ShadowNetwork
import org.robolectric.shadows.ShadowNetworkCapabilities
import org.robolectric.util.ReflectionHelpers
import org.robolectric.util.ReflectionHelpers.ClassParameter

@RunWith(RobolectricTestRunner::class)
class TailscaleTest {
  private val uygulama = ApplicationProvider.getApplicationContext<AsistanUygulamasi>()

  /** Tek ağı bu olan telefonda Tailscale açık sayılır mı? */
  private fun acik(tasima: Int, vararg ip: String): Boolean {
    val ag = shadowOf(uygulama.getSystemService(ConnectivityManager::class.java))
    ag.clearAllNetworks()
    val bu = ShadowNetwork.newInstance(7)
    ag.addNetwork(bu, null)
    ag.setNetworkCapabilities(bu, ShadowNetworkCapabilities.newInstance().also { shadowOf(it).addTransportType(tasima) })
    ag.setLinkProperties(bu, LinkProperties().apply { setLinkAddresses(ip.map(::adres)) })
    return uygulama.tailscaleAcik()
  }

  private fun adres(ip: String): LinkAddress = InetAddress.getByName(ip).let {
    ReflectionHelpers.callConstructor(LinkAddress::class.java, ClassParameter.from(InetAddress::class.java, it), ClassParameter.from(Int::class.javaPrimitiveType!!, it.address.size * 8))
  }

  @Test fun `Tailscale acikken baglanilir`() {
    assertEquals(true, acik(NetworkCapabilities.TRANSPORT_VPN, "100.101.1.2", "fd7a:115c:a1e0::5"))
    assertEquals("yalnızca IPv6", true, acik(NetworkCapabilities.TRANSPORT_VPN, "fd7a:115c:a1e0::5"))
  }

  @Test fun `baska VPN Tailscale sayilmaz`() {
    assertEquals(false, acik(NetworkCapabilities.TRANSPORT_VPN, "10.8.0.2", "fd00::2"))
    assertEquals(false, acik(NetworkCapabilities.TRANSPORT_VPN))
  }

  @Test fun `operatorun verdigi 100lu adres Tailscale sayilmaz`() {
    assertEquals(false, acik(NetworkCapabilities.TRANSPORT_CELLULAR, "100.101.1.2"))
  }
}
