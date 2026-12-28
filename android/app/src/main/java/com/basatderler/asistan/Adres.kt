package com.basatderler.asistan

import java.net.InetAddress
import java.net.UnknownHostException
import java.util.Locale
import okhttp3.Dns

const val KAPI = 8766

/** Bilgisayarın Tailscale adresi. Bağlantı şifresini Tailscale sağladığı için başka adres kabul edilmez. */
data class Adres(val ev: String, val kapi: Int = KAPI) {
  override fun toString() = if (kapi == KAPI) ev else "$ev:$kapi"
}

private val IP = Regex("""\d{1,3}(\.\d{1,3}){3}""")
private val AD = Regex("""[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*""")

/** `deneme`: öykünücünün bilgisayara ulaştığı adrese de izin verir, yalnızca geliştirme sürümünde. */
fun adresCoz(yazi: String, deneme: Boolean = false): Adres? {
  val duz = yazi.filterNot { it.isWhitespace() }.lowercase(Locale.ROOT).removePrefix("http://").trimEnd('/')
  val ev = duz.substringBefore(':')
  val kapi = if (':' in duz) duz.substringAfter(':').toIntOrNull()?.takeIf { it in 1..65535 } ?: return null else KAPI
  return when {
    IP.matches(ev) -> {
      val sayilar = ev.split('.').map { it.toInt() }
      if (sayilar.any { it > 255 }) return null
      Adres(sayilar.joinToString("."), kapi).takeIf { tailscaleMi(sayilar[0], sayilar[1]) || deneme && ev == "10.0.2.2" }
    }
    !AD.matches(ev) || ev.none { it.isLetter() } || ev == "localhost" -> null
    else -> Adres(ev, kapi)
  }
}

private fun tailscaleMi(a: Int, b: Int) = a == 100 && b in 64..127

/** 100.64.0.0/10 ve fd7a:115c:a1e0::/48 */
fun tailscaleMi(ip: InetAddress): Boolean {
  val b = ip.address.map { it.toInt() and 0xFF }
  return if (b.size == 4) tailscaleMi(b[0], b[1]) else b.take(6) == listOf(0xFD, 0x7A, 0x11, 0x5C, 0xA1, 0xE0)
}

/** Bilgisayarın adı yazıldıysa o ad yalnızca Tailscale içinde aranır: aynı adı taşıyan başka bir yere anahtar gitmez. */
class TailscaleDns(private val asil: Dns = Dns.SYSTEM) : Dns {
  override fun lookup(hostname: String): List<InetAddress> =
    asil.lookup(hostname).filter(::tailscaleMi).ifEmpty { throw UnknownHostException("$hostname Tailscale ağında değil") }
}
