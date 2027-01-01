package expo.modules.quietlock

import android.app.KeyguardManager
import android.content.Context
import expo.modules.notifications.notifications.model.Notification
import expo.modules.notifications.notifications.model.NotificationBehavior
import expo.modules.notifications.service.NotificationsService
import expo.modules.notifications.service.delegates.ExpoPresentationDelegate
import expo.modules.notifications.service.interfaces.PresentationDelegate

/**
 * Notices that say less on a locked phone. The server sends the hint, and beside it the plain words
 * ("New message") as locked_title and locked_text. A notice that arrives while the phone is locked shows only those.
 */
class QuietLockService : NotificationsService() {
  override fun getPresentationDelegate(context: Context): PresentationDelegate = QuietLockPresentation(context)
}

class QuietLockPresentation(context: Context) : ExpoPresentationDelegate(context) {
  override suspend fun createNotification(notification: Notification, notificationBehavior: NotificationBehavior?): android.app.Notification {
    val built = super.createNotification(notification, notificationBehavior)
    val data = notification.notificationRequest.content.body ?: return built
    val text = data.optString("locked_text")
    if (text.isEmpty()) return built
    val title = data.optString("locked_title")
    val plain = plain(built, title, text)
    if (phoneLocked()) return plain
    // Seen first with the phone open, then left there: a phone set to hide private notices shows the plain words once locked.
    return android.app.Notification.Builder.recoverBuilder(context, built)
      .setVisibility(android.app.Notification.VISIBILITY_PRIVATE)
      .setPublicVersion(plain)
      .build()
  }

  private fun phoneLocked(): Boolean =
    (context.getSystemService(Context.KEYGUARD_SERVICE) as? KeyguardManager)?.isKeyguardLocked ?: true

  /** Made from a copy: recoverBuilder changes the notice it is given, and a notice holding itself as its public version
   *  never finishes copying, which ended the app each time one arrived with the phone open. */
  private fun plain(built: android.app.Notification, title: String, text: String): android.app.Notification =
    android.app.Notification.Builder.recoverBuilder(context, built.clone())
      .setContentTitle(title)
      .setContentText(text)
      .setStyle(android.app.Notification.BigTextStyle().bigText(text))
      .build()
}
