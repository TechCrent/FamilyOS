package expo.modules.voice

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.content.ContextCompat

/**
 * Shows a voice file downloading, with Cancel, and lets it carry on when the person leaves FamilyAI. The download itself runs in VoiceModule; this keeps Android from pausing it.
 */
class DownloadService : Service() {
  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == CANCEL) {
      onCancel?.invoke()
      if (!started || !wanted) stopSelf()
      return START_NOT_STICKY
    }
    if (intent == null) {
      stopSelf()
      return START_NOT_STICKY
    }
    try {
      val n = notice(this)
      if (Build.VERSION.SDK_INT >= 29) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
      else startForeground(ID, n)
    } catch (e: Exception) {
      stopSelf() // the download still runs while FamilyAI is open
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
    private const val CHANNEL = "familyai-downloading"
    private const val DONE = "familyai-files"
    private const val CANCEL = "expo.modules.voice.DOWNLOAD_CANCEL"
    private const val ID = 7104
    private const val DONE_ID = 7105
    var onCancel: (() -> Unit)? = null
    // Android ends an app that stops a service it has only just asked for, so that waits until it has started.
    @Volatile private var wanted = false
    @Volatile private var started = false
    @Volatile private var title = ""
    @Volatile private var percent = 0

    private fun manager(ctx: Context) = ctx.getSystemService(NOTIFICATION_SERVICE) as NotificationManager

    private fun open(ctx: Context) = ctx.packageManager.getLaunchIntentForPackage(ctx.packageName)?.let {
      PendingIntent.getActivity(ctx, 8, it, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
    }

    private fun notice(ctx: Context): Notification {
      QuietChannels.make(manager(ctx), CHANNEL, "Downloading", NotificationManager.IMPORTANCE_LOW)
      val cancel = PendingIntent.getService(ctx, 9, Intent(ctx, DownloadService::class.java).setAction(CANCEL),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
      return Notices.builder(ctx, CHANNEL)
        .setContentTitle("Downloading $title")
        .setContentText("$percent%")
        .setProgress(100, percent, percent == 0)
        .setOngoing(true)
        .setContentIntent(open(ctx))
        .addAction(Notification.Action.Builder(null, "Cancel", cancel).build())
        .build()
    }

    fun begin(ctx: Context, what: String) {
      title = what
      percent = 0
      wanted = true
      manager(ctx).cancel(DONE_ID)
      Status.begin(ctx, "download")
      runCatching { ContextCompat.startForegroundService(ctx, Intent(ctx, DownloadService::class.java)) }
    }

    fun progress(ctx: Context, done: Long, total: Long) {
      val now = if (total > 0) (done * 100 / total).toInt().coerceIn(0, 100) else 0
      if (!started || !wanted || now == percent) return
      percent = now
      runCatching { manager(ctx).notify(ID, notice(ctx)) }
    }

    /** `outcome`: what to say if FamilyAI isn't on screen to show it; null when the person cancelled. */
    fun end(ctx: Context, outcome: String?) {
      wanted = false
      if (started) runCatching { ctx.stopService(Intent(ctx, DownloadService::class.java)) }
      Status.end(ctx, "download")
      if (outcome == null || PanelWindow.resumed) return
      val nm = manager(ctx)
      if (nm.getNotificationChannel(DONE) == null) {
        nm.createNotificationChannel(NotificationChannel(DONE, "Finished downloads", NotificationManager.IMPORTANCE_DEFAULT))
      }
      runCatching {
        nm.notify(DONE_ID, Notices.builder(ctx, DONE).setContentTitle(outcome).setAutoCancel(true).setContentIntent(open(ctx)).build())
      }
    }
  }
}
