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
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import androidx.core.content.ContextCompat

/**
 * Keeps FamilyAI alive while a question is worked on in the background (stage 9), so the pill stays up to date
 * while other apps are in front. The server does the work; this only ticks every few seconds for the app to look
 * ([onTick]), because Android pauses an app's own timers once it's behind another.
 */
class JobService : Service() {
  private val main = Handler(Looper.getMainLooper())
  private val began = System.currentTimeMillis()
  private val tick = object : Runnable {
    override fun run() {
      if (System.currentTimeMillis() - began > LONGEST) return stopSelf()
      onTick?.invoke()
      main.postDelayed(this, EVERY)
    }
  }

  override fun onBind(intent: Intent?): IBinder? = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent == null) {
      stopSelf()
      return START_NOT_STICKY
    }
    val chat = intent.getStringExtra("chat").orEmpty()
    channel(this, WORKING, "Working in the background", NotificationManager.IMPORTANCE_LOW)
    val n = Notices.builder(this, WORKING)
      .setContentTitle("FamilyAI is working on your question")
      .setOngoing(true)
      .setContentIntent(open(this, chat, 4))
      .build()
    try {
      if (Build.VERSION.SDK_INT >= 29) startForeground(ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
      else startForeground(ID, n)
    } catch (e: Exception) {
      stopSelf()
      return START_NOT_STICKY
    }
    started = true
    Status.begin(this, "job")
    main.removeCallbacks(tick)
    if (wanted) main.postDelayed(tick, EVERY) else stopSelf()
    return START_NOT_STICKY
  }

  override fun onDestroy() {
    started = false
    Status.end(this, "job")
    main.removeCallbacks(tick)
    super.onDestroy()
  }

  companion object {
    var onTick: (() -> Unit)? = null
    // Android ends an app that stops a service it has only just asked for, so that waits until it has started.
    @Volatile private var wanted = false
    @Volatile private var started = false
    private const val WORKING = "familyai-working-quiet"
    private const val READY = "familyai-ready"
    private const val ID = 7102
    private const val READY_ID = 7103
    private const val EVERY = 3000L
    private const val LONGEST = 20 * 60_000L // a job has 15 minutes

    private fun channel(ctx: Context, id: String, name: String, importance: Int) {
      val nm = ctx.getSystemService(NOTIFICATION_SERVICE) as NotificationManager
      if (id == READY) {  // answers that are ready: something waits, so these keep the badge
        if (nm.getNotificationChannel(id) == null) nm.createNotificationChannel(NotificationChannel(id, name, importance))
      } else QuietChannels.make(nm, id, name, importance)
    }

    private fun open(ctx: Context, chat: String, request: Int) = PendingIntent.getActivity(
      ctx, request, Pill.openIntent(ctx, chat), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun start(ctx: Context, chat: String) {
      wanted = true
      (ctx.getSystemService(NOTIFICATION_SERVICE) as NotificationManager).cancel(READY_ID)
      runCatching { ContextCompat.startForegroundService(ctx, Intent(ctx, JobService::class.java).putExtra("chat", chat)) }
    }

    fun stop(ctx: Context) {
      wanted = false
      if (started) runCatching { ctx.stopService(Intent(ctx, JobService::class.java)) }
    }

    /** False when the person has FamilyAI's notifications off. The question isn't shown: it may be private. */
    fun ready(ctx: Context, chat: String, title: String): Boolean {
      val nm = ctx.getSystemService(NOTIFICATION_SERVICE) as NotificationManager
      if (!nm.areNotificationsEnabled()) return false
      channel(ctx, READY, "Answers that are ready", NotificationManager.IMPORTANCE_DEFAULT)
      return runCatching {
        nm.notify(READY_ID, Notices.builder(ctx, READY)
          .setOnlyAlertOnce(false)
          .setContentTitle(title)
          .setContentText("Tap to open it.")
          .setAutoCancel(true)
          .setContentIntent(open(ctx, chat, 5))
          .build())
      }.isSuccess
    }
  }
}
