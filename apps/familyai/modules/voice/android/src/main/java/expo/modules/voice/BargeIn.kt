package expo.modules.voice

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.util.Log
import java.io.File
import kotlin.math.max
import kotlin.math.sqrt

/**
 * Interrupting FamilyAI in Live: while it speaks, this listens through the phone's call
 * microphone, which takes the phone's own speaker out of what it hears. When someone talks for a moment it checks
 * the voice against the owner's saved voice (the same check as the wake word), and if it's theirs, [onHeard] stops
 * the reply so Live can listen. Its own voice coming back through the microphone doesn't match, so it doesn't
 * interrupt itself. Without a saved voice it needs a longer stretch of talking.
 */
class BargeIn(private val filesDir: File, private val onHeard: () -> Unit) {
  @Volatile private var stop = false
  private val thread = Thread({ runCatching { watch() }.onFailure { Log.w(TAG, "barge-in stopped", it) } }, "familyai-barge")

  fun start() = thread.start()

  fun stop() {
    stop = true
    if (Thread.currentThread() !== thread) thread.join(1500)
  }

  @SuppressLint("MissingPermission")
  private fun watch() {
    Thread.sleep(400) // the wake word lets go of the microphone first
    if (stop) return
    val rate = WakeService.RATE
    val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    val audio = runCatching {
      // Echo-cancelled. Started only once the wake word has let go of the microphone: next to it, this input got only
      // silence on a test phone.
      AudioRecord(SOURCE, rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, max(min, rate))
    }.getOrNull() ?: return Unit.also { Log.w(TAG, "mic not available") }
    if (audio.state != AudioRecord.STATE_INITIALIZED) { audio.release(); Log.w(TAG, "mic not ready"); return }
    val aec = if (AcousticEchoCanceler.isAvailable()) runCatching { AcousticEchoCanceler.create(audio.audioSessionId)?.apply { enabled = true } }.getOrNull() else null
    val ns = if (NoiseSuppressor.isAvailable()) runCatching { NoiseSuppressor.create(audio.audioSessionId)?.apply { enabled = true } }.getOrNull() else null
    val voice = WakeService.savedVoice(filesDir)
    val checker = if (voice != null) WakeService.extractor(filesDir) else null
    val frame = ShortArray(rate / 50) // 20 ms
    val ring = ArrayDeque<FloatArray>() // the last 1.5 s, for the voice check
    val recent = ArrayDeque<Boolean>() // the last three checks: near the owner's voice or not
    var sinceCheck = 0
    var floor = 0.003f // the faintest sound lately
    var voicedMs = 0 // sound in the last 1.5 s
    val voiced = ArrayDeque<Boolean>()
    try {
      audio.startRecording()
      Log.i(TAG, "watching (owner voice ${voice != null})")
      // Checked steadily, every 0.3 s, on the last 1.5 s: a loudness gate that adapted to its own voice hardly ever
      // let a check through in long answers, so it could only be interrupted early on.
      while (!stop) {
        val n = audio.read(frame, 0, frame.size)
        if (n <= 0) continue
        val f = FloatArray(n) { frame[it] / 32768f }
        ring.addLast(f)
        val rms = sqrt(f.fold(0f) { a, x -> a + x * x } / n)
        // What's left of its own voice after echo cancelling is faint; a voice near the phone stands well above it.
        floor = if (rms < floor) rms else floor * 1.003f
        val v = rms > max(0.006f, floor * 4f)
        voiced.addLast(v)
        if (v) voicedMs += 20
        while (ring.size > 75) {
          ring.removeFirst()
          if (voiced.removeFirst()) voicedMs -= 20
        }
        sinceCheck += 20
        if (sinceCheck < 300 || ring.size < 50 || voicedMs < 500) continue
        sinceCheck = 0
        val ok = if (voice != null && checker != null) {
          val all = FloatArray(ring.sumOf { it.size }).also { out -> var i = 0; for (p in ring) { p.copyInto(out, i); i += p.size } }
          // Levelled to the loudness the owner's voice was saved at: echo cancelling makes it much quieter.
          val level = sqrt(all.fold(0f) { a, x -> a + x * x } / all.size)
          val gain = (0.08f / max(level, 1e-4f)).coerceAtMost(30f)
          for (i in all.indices) all[i] = (all[i] * gain).coerceIn(-1f, 1f)
          val print = WakeService.embed(checker, all)
          val score = voice.maxOf { WakeService.cosine(print, it) }
          Log.i(TAG, "voice while speaking: %.2f (level %.3f)".format(score, level))
          recent.addLast(score >= NEAR)
          while (recent.size > 3) recent.removeFirst()
          // One clear match, or the owner's voice twice in a row-ish: its own voice stays at about 0.25 or below.
          score >= MATCH || recent.count { it } >= 2
        } else {
          voicedMs >= 1200
        }
        if (ok) {
          onHeard()
          return
        }
      }    } finally {
      runCatching { audio.stop() }
      audio.release()
      aec?.release()
      ns?.release()
      checker?.release()
    }
  }

  companion object {
    private const val TAG = "FamilyBarge"
    /** A little under the wake word's 0.40: the call microphone's cleaning lowers scores slightly. */
    // Echo-cancelled, so its own voice is mostly taken out before the voice check.
    private const val SOURCE = MediaRecorder.AudioSource.VOICE_COMMUNICATION
    private const val MATCH = 0.33f
    private const val NEAR = 0.27f
    @Volatile var enabled = false
  }
}
