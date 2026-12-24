package expo.modules.voice

import android.app.NotificationChannel
import android.app.NotificationManager

/** Status notifications (listening, working, Live) show no badge on the app icon: a badge means something waits. A channel's badge can't change once it's made, so these use new ids and the old ones go. */
object QuietChannels {
  private val OLD = listOf("familyai-wake", "familyai-heard", "familyai-working", "familyai-live")

  fun make(nm: NotificationManager, id: String, name: String, importance: Int) {
    for (old in OLD) if (nm.getNotificationChannel(old) != null) runCatching { nm.deleteNotificationChannel(old) }
    if (nm.getNotificationChannel(id) != null) return
    nm.createNotificationChannel(NotificationChannel(id, name, importance).apply { setShowBadge(false) })
  }
}
