package com.basatderler.asistan

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.os.Process
import android.os.SystemClock
import android.util.Log
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import kotlin.math.sqrt
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow

/** Telefonun mikrofonu ve hoparlörü. */
interface SesAygiti {
  /** Asistanın sesi şu an duyuluyor mu? */
  val caliyor: StateFlow<Boolean>

  /** Telefon, kendi hoparlöründen çıkan sesi mikrofondan ayıklayabiliyor mu? */
  val yankiEngeli: Boolean

  /** Mikrofon başka bir uygulamaya (ör. gelen arama) verilmek zorunda kalınca çağrılır. */
  var elindenAlindi: () -> Unit

  /** `parca`: 40 ms'lik, 16 kHz, 16 bit ses ve gücü (0-1). Açılamazsa false. */
  fun mikrofonAc(parca: (ByteArray, Float) -> Unit): Boolean

  fun mikrofonKapat()

  /** 24 kHz, 16 bit ses. Hemen döner. */
  fun cal(pcm: ByteArray)

  fun sustur()
}

private const val TAG = "AsistanSes"
private const val GIRIS_HZ = 16_000
private const val CIKIS_HZ = 24_000
private const val PARCA = 640
private const val DILIM = 1920 // 40 ms: susturulunca en çok bu kadar daha duyulur

class TelefonSesi(baglam: Context) : SesAygiti {
  private val ses = baglam.getSystemService(AudioManager::class.java)
  override val caliyor = MutableStateFlow(false)
  override val yankiEngeli = AcousticEchoCanceler.isAvailable()
  override var elindenAlindi: () -> Unit = {}

  private class Kayit(val aygit: AudioRecord) {
    @Volatile var acik = true
  }

  private class Parca(val nesil: Int, val pcm: ByteArray)

  private var kayit: Kayit? = null
  private val kuyruk = LinkedBlockingQueue<Parca>()
  @Volatile private var nesil = 0
  @Volatile private var konusma = false // mikrofon açık: ses, yankının engellendiği görüşme yolundan çıkar

  private val odak = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
    .setAudioAttributes(nitelik(true))
    .setOnAudioFocusChangeListener { if (it == AudioManager.AUDIOFOCUS_LOSS || it == AudioManager.AUDIOFOCUS_LOSS_TRANSIENT) elindenAlindi() }
    .build()

  // Mikrofon kapalıyken yalnızca yanıt duyulur: çalan müzik durmaz, o sırada kısılır
  private val calmaOdagi = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK).setAudioAttributes(nitelik(false)).setOnAudioFocusChangeListener {}.build()

  init {
    thread(name = "asistan-hoparlor", isDaemon = true) { hoparlor() }
  }

  @SuppressLint("MissingPermission") // izin düğmeye basılınca MainActivity'de istenir; yoksa SecurityException yakalanır
  override fun mikrofonAc(parca: (ByteArray, Float) -> Unit): Boolean {
    if (kayit != null) return true
    if (ses.requestAudioFocus(odak) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) return false
    ses.mode = AudioManager.MODE_IN_COMMUNICATION
    hoparloruSec()
    konusma = true
    val aygit = try {
      val boy = AudioRecord.getMinBufferSize(GIRIS_HZ, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
      AudioRecord(MediaRecorder.AudioSource.VOICE_COMMUNICATION, GIRIS_HZ, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(boy, PARCA * 2) * 4)
    } catch (e: Exception) {
      Log.w(TAG, "Mikrofon açılamadı", e)
      null
    }
    if (aygit?.state != AudioRecord.STATE_INITIALIZED) {
      aygit?.release()
      birak()
      return false
    }
    // Bazı telefonlarda görüşme kaynağı bunları kendiliğinden açmaz. Kayıtla birlikte kapanırlar
    if (AcousticEchoCanceler.isAvailable()) AcousticEchoCanceler.create(aygit.audioSessionId)?.enabled = true
    if (NoiseSuppressor.isAvailable()) NoiseSuppressor.create(aygit.audioSessionId)?.enabled = true
    val bu = Kayit(aygit)
    kayit = bu
    thread(name = "asistan-mikrofon", isDaemon = true) { dinle(bu, parca) }
    return true
  }

  private fun dinle(bu: Kayit, parca: (ByteArray, Float) -> Unit) {
    Process.setThreadPriority(Process.THREAD_PRIORITY_URGENT_AUDIO)
    val ornek = ShortArray(PARCA)
    var hatali = false
    try {
      bu.aygit.startRecording()
      while (bu.acik) {
        val n = bu.aygit.read(ornek, 0, PARCA)
        if (n < 0) {
          hatali = true
          break
        }
        if (n == 0) continue
        val pcm = ByteArray(n * 2)
        var toplam = 0.0
        for (i in 0 until n) {
          val v = ornek[i].toInt()
          pcm[2 * i] = v.toByte()
          pcm[2 * i + 1] = (v shr 8).toByte()
          toplam += (v / 32768.0) * (v / 32768.0)
        }
        if (bu.acik) parca(pcm, sqrt(toplam / n).toFloat())
      }
    } catch (e: Exception) {
      Log.w(TAG, "Mikrofon durdu", e)
      hatali = true
    } finally {
      bu.aygit.release()
    }
    if (hatali && bu.acik) elindenAlindi()
  }

  override fun mikrofonKapat() {
    val bu = kayit ?: return
    kayit = null
    bu.acik = false // iş parçacığı en çok 40 ms sonra aygıtı kendisi bırakır
    birak()
  }

  private fun birak() {
    konusma = false
    ses.clearCommunicationDevice()
    ses.mode = AudioManager.MODE_NORMAL
    ses.abandonAudioFocusRequest(odak)
  }

  /** Kulaklık takılıysa o, değilse kulağa tutulan ahize yerine hoparlör. */
  private fun hoparloruSec() {
    val aygitlar = ses.availableCommunicationDevices
    val sira = listOf(
      AudioDeviceInfo.TYPE_BLE_HEADSET, AudioDeviceInfo.TYPE_BLUETOOTH_SCO, AudioDeviceInfo.TYPE_HEARING_AID,
      AudioDeviceInfo.TYPE_WIRED_HEADSET, AudioDeviceInfo.TYPE_WIRED_HEADPHONES, AudioDeviceInfo.TYPE_USB_HEADSET, AudioDeviceInfo.TYPE_BUILTIN_SPEAKER,
    )
    sira.firstNotNullOfOrNull { tur -> aygitlar.firstOrNull { it.type == tur } }?.let { if (!ses.setCommunicationDevice(it)) Log.w(TAG, "Ses çıkışı seçilemedi: ${it.type}") }
  }

  override fun cal(pcm: ByteArray) {
    if (pcm.size >= 2) kuyruk.put(Parca(nesil, pcm))
  }

  override fun sustur() {
    nesil++
    kuyruk.clear()
  }

  private fun nitelik(gorusme: Boolean) = AudioAttributes.Builder()
    .setUsage(if (gorusme) AudioAttributes.USAGE_VOICE_COMMUNICATION else AudioAttributes.USAGE_MEDIA)
    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()

  private fun izAc(gorusme: Boolean): AudioTrack {
    val bicim = AudioFormat.Builder().setSampleRate(CIKIS_HZ).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()
    val boy = AudioTrack.getMinBufferSize(CIKIS_HZ, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
    return AudioTrack.Builder().setAudioAttributes(nitelik(gorusme)).setAudioFormat(bicim).setBufferSizeInBytes(maxOf(boy, CIKIS_HZ / 5 * 2)).setTransferMode(AudioTrack.MODE_STREAM).build().apply {
      setStartThresholdInFrames(CIKIS_HZ / 20) // varsayılan, tampon dolana kadar bekler: "Evet." hiç duyulmazdı
      play()
    }
  }

  /** AudioTrack'e yalnızca bu iş parçacığı dokunur. */
  private fun hoparlor() {
    Process.setThreadPriority(Process.THREAD_PRIORITY_AUDIO)
    var iz: AudioTrack? = null
    var gorusme = false
    var buNesil = 0
    var yazilan = 0L
    var sonIlerleme = 0L
    var sonYer = 0L
    fun sustu() {
      if (caliyor.value && !gorusme) ses.abandonAudioFocusRequest(calmaOdagi)
      caliyor.value = false
    }
    fun kapat() {
      runCatching { iz?.release() }
      iz = null
      yazilan = 0
      sonYer = 0
      sustu()
    }
    while (true) {
      val p = kuyruk.poll(40, TimeUnit.MILLISECONDS)
      try {
        if (buNesil != nesil) {
          buNesil = nesil
          kapat()
        }
        if (p != null && p.nesil == buNesil) {
          if (iz != null && gorusme != konusma) kapat()
          val bu = iz ?: izAc(konusma).also {
            iz = it
            gorusme = konusma
          }
          if (!caliyor.value && !gorusme) ses.requestAudioFocus(calmaOdagi)
          caliyor.value = true
          var i = 0
          val son = p.pcm.size and 1.inv()
          while (i < son && buNesil == nesil) {
            val n = bu.write(p.pcm, i, minOf(DILIM, son - i))
            if (n <= 0) throw IllegalStateException("AudioTrack.write: $n")
            i += n
            yazilan += n / 2
          }
          sonIlerleme = SystemClock.elapsedRealtime()
        } else if (iz != null && caliyor.value) {
          val yer = iz!!.playbackHeadPosition.toLong() and 0xFFFFFFFFL
          val simdi = SystemClock.elapsedRealtime()
          if (yer != sonYer) {
            sonYer = yer
            sonIlerleme = simdi
          }
          if (yer >= yazilan || simdi - sonIlerleme > 600) sustu()
        } else if (iz != null && SystemClock.elapsedRealtime() - sonIlerleme > 10_000) {
          kapat()
        }
      } catch (e: Exception) {
        Log.w(TAG, "Ses çalınamadı", e)
        kapat()
      }
    }
  }
}
