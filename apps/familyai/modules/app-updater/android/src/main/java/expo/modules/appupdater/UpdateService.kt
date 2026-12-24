package expo.modules.appupdater

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import androidx.core.content.ContextCompat

/** The update's notifications: downloading with Cancel, ready to install, stopped, or a new version is out. */
object UpdateNotices {
  private const val QUIET = "app-update-progress"
  private const val NEWS = "app-updates"
  private const val NEWS_ID = 7301

  fun manager(ctx: Context) = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

  private fun builder(ctx: Context, channel: String, name: String, importance: Int): Notification.Builder {
    @Suppress("DEPRECATION")
    if (Build.VERSION.SDK_INT < 26) return Notification.Builder(ctx)
    manager(ctx).createNotificationChannel(NotificationChannel(channel, name, importance))
    return Notification.Builder(ctx, channel)
  }

  private fun open(ctx: Context, link: String): PendingIntent =
    PendingIntent.getActivity(ctx, NEWS_ID, Intent(Intent.ACTION_VIEW, Uri.parse(link)).setPackage(ctx.packageName)
      .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

  fun downloading(ctx: Context, title: String, link: String, percent: Int): Notification {
    val cancel = PendingIntent.getService(ctx, NEWS_ID + 1, Intent(ctx, UpdateService::class.java).setAction(UpdateService.CANCEL),
      PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    return builder(ctx, QUIET, "Downloading an update", NotificationManager.IMPORTANCE_LOW)
      .setSmallIcon(android.R.drawable.stat_sys_download)
      .setContentTitle("Downloading $title")
      .setContentText("$percent%")
      .setProgress(100, percent, percent == 0)
      .setOngoing(true)
      .setOnlyAlertOnce(true)
      .setContentIntent(open(ctx, link))
      .addAction(Notification.Action.Builder(null, "Cancel", cancel).build())
      .build()
  }

  fun tell(ctx: Context, title: String, text: String, link: String) {
    runCatching {
      manager(ctx).notify(NEWS_ID, builder(ctx, NEWS, "App updates", NotificationManager.IMPORTANCE_DEFAULT)
        .setSmallIcon(android.R.drawable.stat_sys_download_done)
        .setContentTitle(title)
        .setContentText(text)
        .setAutoCancel(true)
        .setContentIntent(open(ctx, link))
        .build())
    }
  }

  fun clear(ctx: Context) = manager(ctx).cancel(NEWS_ID)
}

/** Keeps the download going when the person leaves the app. The work itself is in Updates. */
class UpdateService : Service() {
  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == CANCEL) {
      Updates.cancel()
      if (!started || !wanted) stopSelf()
      return START_NOT_STICKY
    }
    if (intent == null) {
      stopSelf()
      return START_NOT_STICKY
    }
    try {
      val n = UpdateNotices.downloading(this, title, link, percent)
      if (Build.VERSION.SDK_INT >= 29) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(ID, n)
    } catch (e: Exception) {
      stopSelf() // the download still runs while the app is open
      return START_NOT_STICKY
    }
    started = true
    if (!wanted) stopSelf()
    return START_NOT_STICKY
  }

  override fun onDestroy() {
    started = false
    super.onDestroy()
  }

  companion object {
    const val CANCEL = "expo.modules.appupdater.CANCEL"
    private const val ID = 7302
    // Android ends an app that stops a service it has only just asked for, so that waits until it has started.
    @Volatile private var wanted = false
    @Volatile private var started = false
    @Volatile private var title = ""
    @Volatile private var link = ""
    @Volatile private var percent = 0

    fun begin(ctx: Context, w: Updates.Want) {
      title = w.title
      link = w.link
      percent = 0
      wanted = true
      UpdateNotices.clear(ctx)
      runCatching { ContextCompat.startForegroundService(ctx, Intent(ctx, UpdateService::class.java)) }
    }

    fun progress(ctx: Context, done: Long, total: Long) {
      val now = if (total > 0) (done * 100 / total).toInt().coerceIn(0, 100) else 0
      if (!started || !wanted || now == percent) return
      percent = now
      runCatching { UpdateNotices.manager(ctx).notify(ID, UpdateNotices.downloading(ctx, title, link, now)) }
    }

    /** `phase`: "ready" or "failed"; null when it was cancelled. */
    fun end(ctx: Context, phase: String?) {
      wanted = false
      if (started) runCatching { ctx.stopService(Intent(ctx, UpdateService::class.java)) }
      if (phase == "ready") UpdateNotices.tell(ctx, "$title is ready", "Tap to install.", link)
      if (phase == "failed") UpdateNotices.tell(ctx, "$title didn't download", "Tap to carry on.", link)
    }
  }
}
