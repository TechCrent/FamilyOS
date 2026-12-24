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
 * Keeps the microphone allowed while Live is minimised to the floating orb: Android lets an app
 * in the background hear only while it shows an ongoing notification. Started while the panel is still in front,
 * stopped when the orb goes. It records nothing itself; the panel's own listening carries on.
 */
class LiveService : Service() {
  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent == null) {
      stopSelf()
      return START_NOT_STICKY
    }
    val nm = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
    QuietChannels.make(nm, CHANNEL, "Live talk", NotificationManager.IMPORTANCE_LOW)
    val open = packageManager.getLaunchIntentForPackage(packageName)?.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
    val n = Notices.builder(this, CHANNEL)
      .setContentTitle("FamilyAI Live is on")
      .setContentText("Tap to open it.")
      .setOngoing(true)
      .apply { open?.let { setContentIntent(PendingIntent.getActivity(this@LiveService, 3, it, PendingIntent.FLAG_IMMUTABLE)) } }
      .build()
    try {
      if (Build.VERSION.SDK_INT >= 30) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
      else startForeground(ID, n)
      Status.begin(this, "live")
    } catch (e: Exception) {
      stopSelf()
    }
    return START_NOT_STICKY
  }

  override fun onDestroy() {
    Status.end(this, "live")
    super.onDestroy()
  }

  companion object {
    private const val CHANNEL = "familyai-live-quiet"
    private const val ID = 7101

    fun start(ctx: Context) {
      runCatching { ContextCompat.startForegroundService(ctx, Intent(ctx, LiveService::class.java)) }
    }

    fun stop(ctx: Context) {
      runCatching { ctx.stopService(Intent(ctx, LiveService::class.java)) }
    }
  }
}
