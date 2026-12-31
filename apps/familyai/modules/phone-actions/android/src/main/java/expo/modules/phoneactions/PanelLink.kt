package expo.modules.phoneactions

import java.io.File

/** The panel's link with this phone's own key, so it may listen (the voice module's PanelKey.kt makes and checks it).
 * Without a key yet, the panel still opens and waits for a tap. */
object PanelLink {
  private val shape = Regex("[0-9a-f]{32}")

  fun key(filesDir: File): String? =
    runCatching { File(filesDir, "panel-key").readText() }.getOrNull()?.takeIf(shape::matches)

  /** `show`: the chat's newest answer, without listening. */
  fun link(time: String, key: String?, show: Boolean = false): String =
    "familyai://assist?t=$time" + (if (show) "&show=$time" else "") + (key?.let { "&k=$time-$it" } ?: "")
}
