package expo.modules.voice

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import java.io.File

/** How every FamilyAI notice looks: its own mark, in green. */
object Notices {
  private const val BRAND = 0xFF52B788.toInt()

  fun builder(ctx: Context, channel: String): Notification.Builder =
    Notification.Builder(ctx, channel).setSmallIcon(R.drawable.ic_familyai_notice).setColor(BRAND).setOnlyAlertOnce(true)

  /** Opens the floating panel, listening. */
  fun talk(ctx: Context): Intent =
    Intent(Intent.ACTION_VIEW, Uri.parse("familyai://assist?t=${System.currentTimeMillis()}")).setPackage(ctx.packageName)
      // no opening animation: the panel just appears over what was open
      .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_NO_ANIMATION)

  fun talkAction(ctx: Context, request: Int): Notification.Action = Notification.Action.Builder(null, "Talk",
    PendingIntent.getActivity(ctx, request, talk(ctx), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)).build()
}

/**
 * FamilyAI is always in the notification bar while it's switched on. When it's listening for its
 * name, working, in Live or downloading, that notice says so; the rest of the time this one says it's ready. It only
 * needs the notice itself: nothing runs to keep it there. Android 14 and later let people swipe it away; it's back the
 * next time FamilyAI opens or finishes something.
 */
object Status {
  private const val CHANNEL = "familyai-status"
  private const val ID = 7000
  // A marker file per busy thing, because Live, jobs and downloads run in the main process and the wake word in its own:
  // each has to see the other's state before it puts the "ready" notice back. A marker older than this is left over
  // from an app that was killed, and is ignored.
  private const val STALE_MS = 3 * 60 * 60 * 1000L

  private fun wantedFile(ctx: Context) = File(ctx.filesDir, "status-on")
  private fun marker(ctx: Context, what: String) = File(ctx.filesDir, "status-busy-$what")
  private fun anyBusy(ctx: Context): Boolean {
    val now = System.currentTimeMillis()
    return ctx.filesDir.listFiles()?.any { it.name.startsWith("status-busy-") && now - it.lastModified() < STALE_MS } == true
  }

  /** After a restart or an update nothing is running, so any marker left over is stale. */
  fun reset(ctx: Context) {
    ctx.filesDir.listFiles()?.filter { it.name.startsWith("status-busy-") }?.forEach { it.delete() }
    refresh(ctx)
  }

  fun keep(ctx: Context, on: Boolean) {
    runCatching { if (on) wantedFile(ctx).writeText("on") else wantedFile(ctx).delete() }
    refresh(ctx)
  }

  @Synchronized fun begin(ctx: Context, what: String) {
    runCatching { marker(ctx, what).writeText("on") }
    refresh(ctx)
  }

  @Synchronized fun end(ctx: Context, what: String) {
    if (marker(ctx, what).delete()) refresh(ctx)
  }

  /** `listening`: whether the wake word's own notice is up, when the caller knows better than Android does yet. */
  @Synchronized fun refresh(ctx: Context, listening: Boolean = WakeService.running(ctx)) {
    val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
    if (!wantedFile(ctx).exists() || listening || anyBusy(ctx)) {
      nm.cancel(ID)
      return
    }
    QuietChannels.make(nm, CHANNEL, "FamilyAI is ready", NotificationManager.IMPORTANCE_LOW)
    val open = ctx.packageManager.getLaunchIntentForPackage(ctx.packageName) ?: return
    val n = Notices.builder(ctx, CHANNEL)
      .setContentTitle("FamilyAI is ready")
      .setOngoing(true)
      .setShowWhen(false)
      .setContentIntent(PendingIntent.getActivity(ctx, 6, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
      .addAction(Notices.talkAction(ctx, 7))
      .build()
    runCatching { nm.notify(ID, n) }
  }
}
