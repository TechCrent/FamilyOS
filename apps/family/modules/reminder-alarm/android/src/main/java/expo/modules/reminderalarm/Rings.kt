package expo.modules.reminderalarm

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.RingtoneManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.app.NotificationCompat
import org.json.JSONArray
import org.json.JSONObject

/**
 * What this phone rings for. The list is kept on the phone, so it rings without the internet and after a restart.
 * Only the reminder's own words, place and time are kept, and they go when the person signs out.
 */
object Rings {
  private const val STORE = "reminder_rings"
  private const val LIST = "list"
  private const val ON = "on"
  private const val SOUND = "sound"
  private const val CHANNEL = "reminder-rings-"
  private const val QUIET = "reminder-unanswered"
  private const val SNOOZED = "snoozed:"
  private const val SNOOZE_MS = 10 * 60_000L
  private const val HUSH_AFTER_MS = 5 * 60_000L
  private const val KEEP_MS = 24 * 60 * 60_000L // an unanswered one can still be snoozed
  private const val LATE_MS = 15 * 60_000L // the phone was off at the time: later than this, it doesn't ring

  const val RING = "expo.modules.reminderalarm.RING"
  const val HUSH = "expo.modules.reminderalarm.HUSH"
  const val STOP = "expo.modules.reminderalarm.STOP"
  const val SNOOZE = "expo.modules.reminderalarm.SNOOZE"

  private fun store(ctx: Context) = ctx.getSharedPreferences(STORE, Context.MODE_PRIVATE)

  private fun read(ctx: Context): List<JSONObject> = runCatching {
    val list = JSONArray(store(ctx).getString(LIST, "[]"))
    (0 until list.length()).map { list.getJSONObject(it) }
  }.getOrDefault(emptyList())

  private fun write(ctx: Context, rings: List<JSONObject>) {
    store(ctx).edit().putString(LIST, JSONArray(rings).toString()).commit()
  }

  private fun intent(ctx: Context, action: String, key: String) =
    Intent(ctx, RingReceiver::class.java).setAction(action).setData(Uri.fromParts("ring", key, null))

  private fun pending(ctx: Context, action: String, key: String): PendingIntent =
    PendingIntent.getBroadcast(ctx, 0, intent(ctx, action, key), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)

  private fun alarms(ctx: Context) = ctx.getSystemService(Context.ALARM_SERVICE) as AlarmManager

  private fun schedule(ctx: Context, ring: JSONObject) {
    val at = ring.getLong("at")
    val fire = pending(ctx, RING, ring.getString("key"))
    val exact = Build.VERSION.SDK_INT < Build.VERSION_CODES.S || alarms(ctx).canScheduleExactAlarms()
    if (exact) alarms(ctx).setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, fire)
    else alarms(ctx).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, fire)
  }

  @Synchronized
  fun replace(ctx: Context, json: String): Int {
    val now = System.currentTimeMillis()
    val given = JSONArray(json)
    val wanted = (0 until given.length()).map { given.getJSONObject(it) }.filter { it.getLong("at") > now }
    val old = read(ctx)
    // One that is due this moment is left to ring, and a snoozed one still comes back.
    val kept = old.filter { (it.getString("key").startsWith(SNOOZED) && it.getLong("at") > now) || it.getLong("at") in (now - KEEP_MS)..now }
    val keys = (wanted + kept).map { it.getString("key") }.toSet()
    old.filter { it.getString("key") !in keys }.forEach { alarms(ctx).cancel(pending(ctx, RING, it.getString("key"))) }
    write(ctx, (wanted + kept).distinctBy { it.getString("key") })
    wanted.forEach { schedule(ctx, it) }
    return wanted.size
  }

  @Synchronized
  fun clear(ctx: Context) {
    read(ctx).forEach {
      alarms(ctx).cancel(pending(ctx, RING, it.getString("key")))
      stop(ctx, it.getString("key"))
    }
    write(ctx, emptyList())
  }

  /** After a restart, an update or a changed clock Android has forgotten them, or has them at the wrong moment. */
  @Synchronized
  fun again(ctx: Context) {
    val now = System.currentTimeMillis()
    val left = read(ctx).filter { it.getLong("at") > now - LATE_MS && !it.optBoolean("rung") }
    write(ctx, left)
    left.forEach { schedule(ctx, it) }
  }

  @Synchronized
  fun ring(ctx: Context, key: String) {
    val list = read(ctx)
    val ring = list.firstOrNull { it.getString("key") == key } ?: return
    // Kept until it's stopped or snoozed, so Snooze knows what to bring back.
    write(ctx, list.map { if (it.getString("key") == key) JSONObject(it.toString()).put("at", System.currentTimeMillis()).put("rung", true) else it })
    if (!isOn(ctx)) return
    show(ctx, key, ring, quiet = false)
    alarms(ctx).setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, System.currentTimeMillis() + HUSH_AFTER_MS, pending(ctx, HUSH, key))
  }

  /** Nobody answered for 5 minutes: the sound ends, and the reminder stays until it's answered. */
  fun hush(ctx: Context, key: String) {
    val ring = read(ctx).firstOrNull { it.getString("key") == key } ?: return
    if (manager(ctx).activeNotifications.any { it.tag == key }) show(ctx, key, ring, quiet = true)
  }

  fun stop(ctx: Context, key: String) {
    alarms(ctx).cancel(pending(ctx, HUSH, key))
    manager(ctx).cancel(key, 1)
    RingActivity.close(key)
  }

  @Synchronized
  fun snooze(ctx: Context, key: String) {
    stop(ctx, key)
    val list = read(ctx)
    val ring = list.firstOrNull { it.getString("key") == key } ?: return
    val later = JSONObject(ring.toString()).put("key", SNOOZED + key.removePrefix(SNOOZED)).put("at", System.currentTimeMillis() + SNOOZE_MS).put("rung", false)
    write(ctx, list.filter { it.getString("key") != key && it.getString("key") != later.getString("key") } + later)
    schedule(ctx, later)
  }

  // --- how it sounds and shows ---

  fun isOn(ctx: Context) = store(ctx).getBoolean(ON, true)

  fun turn(ctx: Context, on: Boolean) = store(ctx).edit().putBoolean(ON, on).apply()

  /** The sound the person chose, else the phone's own alarm sound. */
  fun sound(ctx: Context): Uri? = store(ctx).getString(SOUND, null)?.let(Uri::parse)
    ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM) ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)

  fun choose(ctx: Context, sound: Uri) = store(ctx).edit().putString(SOUND, sound.toString()).apply()

  fun soundName(ctx: Context): String =
    runCatching { RingtoneManager.getRingtone(ctx, sound(ctx))?.getTitle(ctx) }.getOrNull() ?: "The phone's alarm sound"

  /** The whole screen is covered even while the phone is in use, which Android allows only with this permission. */
  fun covers(ctx: Context) = Settings.canDrawOverlays(ctx)

  private fun manager(ctx: Context) = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

  private fun icon(ctx: Context): Int =
    ctx.resources.getIdentifier("notification_icon", "drawable", ctx.packageName).takeIf { it != 0 } ?: ctx.applicationInfo.icon

  /** Android fixes a channel's sound when it is made, so each sound has its own and the others are removed. */
  private fun channel(ctx: Context, quiet: Boolean): String {
    val sound = sound(ctx)
    val id = if (quiet) QUIET else CHANNEL + sound.toString().hashCode()
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return id
    val nm = manager(ctx)
    if (!quiet) nm.notificationChannels.filter { it.id.startsWith(CHANNEL) && it.id != id }.forEach { nm.deleteNotificationChannel(it.id) }
    if (nm.getNotificationChannel(id) != null) return id
    val made = if (quiet) NotificationChannel(id, "Reminders not answered", NotificationManager.IMPORTANCE_LOW)
    else NotificationChannel(id, "Reminders that ring", NotificationManager.IMPORTANCE_HIGH).apply {
      setSound(sound, AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
      enableVibration(true)
      vibrationPattern = longArrayOf(0, 600, 400, 600, 400)
    }
    made.lockscreenVisibility = Notification.VISIBILITY_PRIVATE
    nm.createNotificationChannel(made)
    return id
  }

  private fun show(ctx: Context, key: String, ring: JSONObject, quiet: Boolean) {
    val screen = Intent(ctx, RingActivity::class.java).setData(Uri.fromParts("ring", key, null))
      .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_USER_ACTION)
      .putExtra("text", ring.optString("text")).putExtra("place", ring.optString("place")).putExtra("link", ring.optString("link"))
    val open = PendingIntent.getActivity(ctx, key.hashCode(), screen, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    val id = channel(ctx, quiet)
    fun base() = NotificationCompat.Builder(ctx, id).setSmallIcon(icon(ctx)).setCategory(NotificationCompat.CATEGORY_ALARM)
    val place = ring.optString("place")
    val made = base()
      .setContentTitle(ring.optString("text").ifBlank { "Reminder" })
      .apply { if (place.isNotBlank()) setContentText("At $place") }
      .setPriority(if (quiet) NotificationCompat.PRIORITY_LOW else NotificationCompat.PRIORITY_MAX)
      .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
      .setPublicVersion(base().setContentTitle("Reminder").build())
      .setContentIntent(open).setOngoing(true)
      .addAction(0, "Stop", pending(ctx, STOP, key))
      .addAction(0, "In 10 minutes", pending(ctx, SNOOZE, key))
      .apply { if (!quiet) { setSound(sound(ctx), AudioManager.STREAM_ALARM); setFullScreenIntent(open, true) } }
      .build()
    if (!quiet) made.flags = made.flags or Notification.FLAG_INSISTENT // rings until it's answered, or for 5 minutes
    val nm = manager(ctx)
    if (quiet) nm.cancel(key, 1) // a quiet one in its place ends the sound
    nm.notify(key, 1, made)
    // Android shows the full screen by itself on a sleeping phone; over an app in use it needs the permission.
    if (!quiet && covers(ctx)) runCatching { ctx.startActivity(screen) }
  }
}
