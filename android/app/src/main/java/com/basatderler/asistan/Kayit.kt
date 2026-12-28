package com.basatderler.asistan

import android.content.Context
import androidx.core.content.edit

/** Eşleşen bilgisayar ve uygulamanın ayarları. Yalnızca bu telefonda durur, yedeklere girmez. */
class Kayit(baglam: Context) {
  private val d = baglam.getSharedPreferences("asistan", Context.MODE_PRIVATE)

  data class Eslesme(val adres: Adres, val anahtar: String, val bilgisayar: String)

  var eslesme: Eslesme?
    get() {
      val ev = d.getString("ev", null) ?: return null
      val anahtar = d.getString("anahtar", null) ?: return null
      return Eslesme(Adres(ev, d.getInt("kapi", KAPI)), anahtar, d.getString("bilgisayar", null) ?: ev)
    }
    set(e) = d.edit(commit = true) {
      if (e == null) {
        remove("anahtar").remove("bilgisayar")
      } else {
        putString("ev", e.adres.ev).putInt("kapi", e.adres.kapi).putString("anahtar", e.anahtar).putString("bilgisayar", e.bilgisayar)
      }
    }

  /** Eşleşme silinse de adres kalır: yeniden yazılmasın. */
  val sonAdres: String get() = d.getString("ev", null)?.let { Adres(it, d.getInt("kapi", KAPI)).toString() } ?: ""

  var sesli: Boolean
    get() = d.getBoolean("sesli", true)
    set(v) = d.edit { putBoolean("sesli", v) }

  var sozKesme: Boolean
    get() = d.getBoolean("sozKesme", true)
    set(v) = d.edit { putBoolean("sozKesme", v) }
}
