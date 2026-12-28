package com.basatderler.asistan

import java.net.InetAddress
import java.net.UnknownHostException
import okhttp3.Dns
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test

class AdresTest {
  @Test fun `Tailscale adresleri kabul edilir`() {
    assertEquals(Adres("100.126.1.2"), adresCoz(" 100.126.1.2 "))
    assertEquals(Adres("100.64.0.1", 9000), adresCoz("http://100.64.0.1:9000/"))
    assertEquals(Adres("100.126.1.2"), adresCoz("100.126.1.2:8766"))
    assertEquals(Adres("masaustu.tail1234.ts.net"), adresCoz("Masaustu.tail1234.ts.net"))
    assertEquals("100.126.1.2", Adres("100.126.1.2").toString())
    assertEquals("100.126.1.2:9000", Adres("100.126.1.2", 9000).toString())
  }

  @Test fun `baska adresler reddedilir`() {
    for (yazi in listOf("", "192.168.1.5", "100.63.1.1", "100.128.0.1", "8.8.8.8", "100.300.1.1", "127.0.0.1", "localhost", "100.126.1.2:0", "100.126.1.2:99999", "100.126.1.2:a", "1234", "ev/yol", "kisi@ev", "-ev", "10.0.2.2")) {
      assertNull(yazi, adresCoz(yazi))
    }
    assertEquals(Adres("10.0.2.2"), adresCoz("10.0.2.2", deneme = true))
    assertNull(adresCoz("192.168.1.5", deneme = true))
  }

  @Test fun `ad yalnizca Tailscale icinde cozulur`() {
    fun dns(vararg ip: String) = TailscaleDns(object : Dns { override fun lookup(hostname: String) = ip.map(InetAddress::getByName) })
    assertEquals(listOf("100.100.1.1"), dns("192.168.1.9", "100.100.1.1").lookup("ev").map { it.hostAddress })
    assertEquals(1, dns("fd7a:115c:a1e0::1", "fe80::1").lookup("ev").size)
    assertThrows(UnknownHostException::class.java) { dns("192.168.1.9").lookup("ev") }
  }
}
