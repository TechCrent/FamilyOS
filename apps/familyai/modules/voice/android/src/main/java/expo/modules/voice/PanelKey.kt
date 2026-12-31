package expo.modules.voice

import android.content.Context
import java.io.File
import java.io.RandomAccessFile
import java.security.SecureRandom

/**
 * How the panel knows a link came from FamilyAI itself. Any web page or app can open familyai://assist, so
 * only a link carrying this phone's own key starts the microphone; any other just shows the panel.
 * The key goes with the link's own time, so it can't be carried over to another link.
 * The same link is made in phone-actions (PanelLink.kt), which only reads the key.
 */
object PanelKey {
  private const val FILE = "panel-key"
  private val shape = Regex("[0-9a-f]{32}")

  /** Made once and kept. The wake word runs in its own process, so the file is locked while it's made. */
  @Synchronized
  fun get(filesDir: File): String? = runCatching {
    RandomAccessFile(File(filesDir, FILE), "rw").use { f ->
      f.channel.lock().use {
        val kept = ByteArray(f.length().coerceAtMost(64).toInt()).also(f::readFully).toString(Charsets.US_ASCII)
        if (shape.matches(kept)) kept else newKey().also { made ->
          f.setLength(0)
          f.seek(0)
          f.write(made.toByteArray(Charsets.US_ASCII))
        }
      }
    }
  }.getOrNull()

  private fun newKey() = ByteArray(16).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }

  fun link(ctx: Context): String = link(System.currentTimeMillis().toString(), get(ctx.filesDir))

  fun link(time: String, key: String?): String = "familyai://assist?t=$time" + (key?.let { "&k=$time-$it" } ?: "")

  fun mine(key: String?, time: String, given: String): Boolean =
    key != null && time.isNotEmpty() && given == "$time-$key"
}
