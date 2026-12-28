package expo.modules.phoneactions

import android.app.Notification
import android.app.RemoteInput
import android.content.Intent
import android.os.Bundle
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import androidx.core.app.NotificationCompat

/**
 * Stage 7a, part 2 (ADR 0005 C45-C49): keeps the chosen apps' message notifications for 24 hours on this phone, so
 * FamilyAI can answer "what did I miss?". Nothing is sent from here. It ignores every app the person didn't choose,
 * codes and passwords, and notifications that aren't messages. It never dismisses, replies to or opens one.
 */
class FamilyNotificationService : NotificationListenerService() {
  companion object {
    @Volatile var instance: FamilyNotificationService? = null
      private set
    private val SKIP = setOf(Notification.CATEGORY_TRANSPORT, Notification.CATEGORY_SERVICE, Notification.CATEGORY_SYSTEM,
      Notification.CATEGORY_PROGRESS, Notification.CATEGORY_NAVIGATION, Notification.CATEGORY_ALARM)
  }

  override fun onListenerConnected() {
    instance = this
    takeShowing()
  }

  override fun onListenerDisconnected() { instance = null }
  override fun onDestroy() { instance = null; super.onDestroy() }

  override fun onNotificationPosted(sbn: StatusBarNotification?) {
    if (sbn == null || !wanted(sbn)) return
    NotificationStore.add(this, items(sbn, emptyList()))
  }

  /** What is on the phone right now, e.g. from before the switch was turned on. */
  fun takeShowing() {
    if (!NotificationStore.enabled(this)) return
    val all = try { activeNotifications?.toList() ?: emptyList() } catch (e: Exception) { emptyList() }
    NotificationStore.add(this, all.filter { wanted(it) }.flatMap { items(it, all) })
  }

  // --- Replying from a message notice's own reply box -----------------------------------------------------
  // Used only when the person asked FamilyAI to answer a message. It lists who each waiting notice is from (never
  // what it says, and nothing is kept or sent anywhere), and sends one reply through the reply box the app gave it.

  private fun showing(): List<StatusBarNotification> =
    try { activeNotifications?.toList() ?: emptyList() } catch (e: Exception) { emptyList() }

  private fun replyBox(sbn: StatusBarNotification): Pair<Notification.Action, RemoteInput>? {
    val n = sbn.notification ?: return null
    if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) return null
    for (a in n.actions ?: return null) {
      val input = a.remoteInputs?.firstOrNull { it.allowFreeFormInput } ?: continue
      return a to input
    }
    return null
  }

  fun replyChats(packages: Set<String>): List<Map<String, Any>> =
    showing().filter { it.packageName in packages && !NotificationRules.neverRead(it.packageName) && replyBox(it) != null }
      .map { sbn ->
        val n = sbn.notification
        val style = try { NotificationCompat.MessagingStyle.extractMessagingStyleFromNotification(n) } catch (e: Exception) { null }
        val group = style?.isGroupConversation == true || n.extras.getBoolean(Notification.EXTRA_IS_GROUP_CONVERSATION)
        val title = style?.conversationTitle?.toString()?.takeIf { it.isNotBlank() }
          ?: n.extras.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
        mapOf("key" to sbn.key, "title" to title.take(120), "group" to group)
      }

  /** Sends `text` through the reply box of the notice with this key; throws a plain reason if it can't. */
  fun sendReply(key: String, text: String): String {
    val sbn = showing().firstOrNull { it.key == key && !NotificationRules.neverRead(it.packageName) }
      ?: throw PhoneError("That message isn't in your notifications any more.")
    val (action, input) = replyBox(sbn) ?: throw PhoneError("That chat has no reply box any more.")
    val intent = Intent()
    RemoteInput.addResultsToIntent(arrayOf(input), intent, Bundle().apply { putCharSequence(input.resultKey, text) })
    try {
      action.actionIntent.send(this, 0, intent)
    } catch (e: Exception) {
      throw PhoneError("The reply couldn't be sent.")
    }
    return "Reply sent"
  }

  private fun wanted(sbn: StatusBarNotification): Boolean {
    if (!NotificationStore.enabled(this) || sbn.packageName !in NotificationStore.chosen(this)) return false
    val n = sbn.notification ?: return false
    if (n.flags and (Notification.FLAG_ONGOING_EVENT or Notification.FLAG_FOREGROUND_SERVICE) != 0) return false
    return n.category !in SKIP && !n.extras.containsKey(Notification.EXTRA_MEDIA_SESSION) &&
      n.extras.getInt(Notification.EXTRA_PROGRESS_MAX, 0) == 0
  }

  private fun items(sbn: StatusBarNotification, showing: List<StatusBarNotification>): List<NotificationRules.Item> {
    val n = sbn.notification
    val app = try {
      packageManager.getApplicationLabel(packageManager.getApplicationInfo(sbn.packageName, 0)).toString()
    } catch (e: Exception) { sbn.packageName }
    fun one(who: String, text: String, at: Long) = NotificationRules.clean(sbn.packageName, app, who, text, at)

    val chat = try { NotificationCompat.MessagingStyle.extractMessagingStyleFromNotification(n) } catch (e: Exception) { null }
    if (chat != null && chat.messages.isNotEmpty()) {
      val group = chat.conversationTitle?.toString().orEmpty()
      return chat.messages.mapNotNull { m ->
        val from = m.person?.name?.toString() ?: "You"
        one(if (group.isNotEmpty() && group != from) "$from in $group" else from, m.text?.toString().orEmpty(), m.timestamp)
      }
    }
    // "5 new messages": the messages themselves come as their own notifications.
    if (n.flags and Notification.FLAG_GROUP_SUMMARY != 0) {
      val others = showing.ifEmpty { try { activeNotifications?.toList() ?: emptyList() } catch (e: Exception) { emptyList() } }
      if (others.any { it.key != sbn.key && it.groupKey == sbn.groupKey }) return emptyList()
    }
    val x = n.extras
    val title = x.getCharSequence(Notification.EXTRA_TITLE)?.toString().orEmpty()
    val text = x.getCharSequence(Notification.EXTRA_BIG_TEXT)?.toString()?.takeIf { it.isNotBlank() }
      ?: x.getCharSequenceArray(Notification.EXTRA_TEXT_LINES)?.joinToString("\n")?.takeIf { it.isNotBlank() }
      ?: x.getCharSequence(Notification.EXTRA_TEXT)?.toString().orEmpty()
    return listOfNotNull(one(title, text, sbn.postTime))
  }
}
