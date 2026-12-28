package expo.modules.phoneactions

import android.Manifest
import android.app.AlarmManager
import android.app.KeyguardManager
import android.app.SearchManager
import android.content.ActivityNotFoundException
import android.content.Context
import android.content.ComponentName
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.Canvas
import android.net.Uri
import android.os.Build
import android.provider.AlarmClock
import android.provider.CalendarContract
import android.provider.ContactsContract
import android.provider.MediaStore
import android.provider.Settings
import android.provider.CallLog
import android.provider.Telephony
import android.util.Base64
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.ByteArrayOutputStream
import java.util.Calendar
import kotlin.math.abs

class PhoneError(message: String) : CodedException("ERR_PHONE", message, null)

/**
 * FamilyAI stage 3F: the phone side of phone actions. Each runs only after the person tapped Confirm on a card,
 * and only uses Android's standard hand-offs: the dialer and message apps open with the details filled in, and the
 * person presses Call or Send themselves. Nothing here calls, sends or reads anything by itself.
 */
class PhoneActionsModule : Module() {
  private val context get() = appContext.reactContext ?: throw PhoneError("The app isn't ready.")

  private fun agent() = FamilyAgentService.instance
    ?: throw PhoneError("Turn on FamilyAI in Android's accessibility settings first.")

  private fun start(intent: Intent, failed: String) {
    val activity = appContext.currentActivity
    try {
      if (activity != null) activity.startActivity(intent)
      else context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: ActivityNotFoundException) {
      throw PhoneError(failed)
    } catch (e: SecurityException) {
      throw PhoneError(failed)
    }
  }

  /**
   * The one app that opens for `intent`, so Android never asks "Complete action using": the
   * person's own default if they chose one, else the phone's built-in app, else the first that answers. Snapchat,
   * say, also answers for the camera.
   */
  private fun pick(intent: Intent): String? {
    val pm = context.packageManager
    val found = pm.queryIntentActivities(intent, PackageManager.MATCH_DEFAULT_ONLY)
      .ifEmpty { pm.queryIntentActivities(intent, 0) }
      .filter { pm.getLaunchIntentForPackage(it.activityInfo.packageName) != null }
    val chosen = pm.resolveActivity(intent, PackageManager.MATCH_DEFAULT_ONLY)?.activityInfo?.packageName
    val packages = found.map { it.activityInfo.packageName }
    if (chosen != null && chosen in packages) return chosen
    return found.firstOrNull { it.activityInfo.applicationInfo.flags and ApplicationInfo.FLAG_SYSTEM != 0 }
      ?.activityInfo?.packageName ?: packages.firstOrNull()
  }

  /** Opens the app that answers `intent`, as if its icon was tapped; null when none does. */
  private fun only(intent: Intent): Intent? = pick(intent)?.let { context.packageManager.getLaunchIntentForPackage(it) }

  /** An app by the name under its icon: the same words, else the one app whose name has them. */
  private fun byName(name: String): Intent {
    val pm = context.packageManager
    fun plain(s: String) = s.lowercase().filter { it.isLetterOrDigit() }
    val want = plain(name)
    val apps = pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
      .map { it.loadLabel(pm).toString() to it.activityInfo.packageName }.distinctBy { it.second }
      .filter { it.second != context.packageName }
    val hit = apps.filter { plain(it.first) == want }
      .ifEmpty { apps.filter { plain(it.first).startsWith(want) } }
      .ifEmpty { apps.filter { want.length >= 3 && plain(it.first).contains(want) } }
    if (want.isEmpty() || hit.isEmpty()) throw PhoneError("There's no app called $name on this phone.")
    if (hit.size > 1) throw PhoneError("More than one app matches $name: ${hit.take(4).joinToString(", ") { it.first }}. Say which one.")
    return pm.getLaunchIntentForPackage(hit[0].second) ?: throw PhoneError("$name couldn't be opened.")
  }

  private fun allowed(intent: Intent, off: List<String>?): Intent {
    val pkg = intent.`package` ?: intent.component?.packageName ?: return intent
    val name = runCatching { context.packageManager.run { getApplicationLabel(getApplicationInfo(pkg, 0)).toString() } }
      .getOrDefault("that app")
    if (AppRules.never(pkg, name).isNotEmpty()) throw PhoneError("FamilyAI never uses $name.")
    if (AppRules.off(pkg, off ?: emptyList())) throw PhoneError("$name is turned off in Settings, Use other apps.")
    return intent
  }

  /** An app's icon as a small PNG, for the list of apps in Settings. */
  private fun iconOf(info: ApplicationInfo): String = runCatching {
    val size = 96
    val picture = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
    context.packageManager.getApplicationIcon(info).apply { setBounds(0, 0, size, size); draw(Canvas(picture)) }
    val out = ByteArrayOutputStream()
    picture.compress(Bitmap.CompressFormat.PNG, 100, out)
    picture.recycle()
    "data:image/png;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
  }.getOrDefault("")

  /** None of these act while the phone is locked. */
  private fun needUnlocked() {
    if ((context.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager).isKeyguardLocked) {
      throw PhoneError("Unlock your phone first.")
    }
  }

  /** The apps a kind of message notice may come from. */
  private fun messagePackages(app: String): Set<String> = when (app) {
    "whatsapp" -> setOf("com.whatsapp", "com.whatsapp.w4b")
    "sms" -> setOfNotNull(Telephony.Sms.getDefaultSmsPackage(context), "com.google.android.apps.messaging",
      "com.samsung.android.messaging", "com.android.mms")
    else -> emptySet()
  }

  private val phoneDigits = Regex("^\\+?[0-9]{3,20}$")
  private val emailPattern = Regex("^[^@\\s<>,;\"'\\\\()\\[\\]]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,188}[A-Za-z0-9])?\\.[A-Za-z]{2,24}$")
  private fun words(s: String, limit: Int) = s.filter { it == '\n' || it == '\t' || it.code >= 32 }.take(limit)

  private fun twoDigits(n: Int) = n.toString().padStart(2, '0')

  /** When an alarm at hour:minute next rings: today if that time is still ahead, else tomorrow. */
  private fun nextRing(hour: Int, minute: Int): Long {
    val c = Calendar.getInstance()
    val now = c.timeInMillis
    c.set(Calendar.HOUR_OF_DAY, hour); c.set(Calendar.MINUTE, minute); c.set(Calendar.SECOND, 0); c.set(Calendar.MILLISECOND, 0)
    if (c.timeInMillis <= now) c.add(Calendar.DAY_OF_YEAR, 1)
    return c.timeInMillis
  }

  override fun definition() = ModuleDefinition {
    Name("PhoneActions")

    // A number from the phone's own contacts, when the family app has none. Needs the contacts permission, which
    // the app asks for first; one clear match only.
    AsyncFunction("findContact") { name: String ->
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED) {
        throw PhoneError("FamilyAI may not look in your phone's contacts.")
      }
      val uri = Uri.withAppendedPath(ContactsContract.CommonDataKinds.Phone.CONTENT_FILTER_URI, Uri.encode(name.trim()))
      val cols = arrayOf(
        ContactsContract.CommonDataKinds.Phone.CONTACT_ID,
        ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
        ContactsContract.CommonDataKinds.Phone.NUMBER,
        ContactsContract.CommonDataKinds.Phone.IS_SUPER_PRIMARY,
      )
      val found = linkedMapOf<Long, Pair<String, String>>()
      context.contentResolver.query(uri, cols, null, null, null)?.use { c ->
        while (c.moveToNext()) {
          val id = c.getLong(0)
          val shown = c.getString(1) ?: continue
          val number = c.getString(2) ?: continue
          if (id !in found || c.getInt(3) == 1) found[id] = shown to number
        }
      }
      when {
        found.isEmpty() -> throw PhoneError("No contact called $name is on this phone.")
        found.size > 1 -> {
          val names = found.values.map { it.first }.distinct().take(4).joinToString(", ")
          throw PhoneError("More than one contact on this phone matches $name: $names.")
        }
      }
      val (shown, number) = found.values.first()
      mapOf("name" to shown, "number" to number)
    }

    AsyncFunction("dial") { number: String ->
      start(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", number, null)), "This phone has no app for calls.")
      "Dialer opened"
    }

    AsyncFunction("alarm") { hour: Int, minute: Int, label: String ->
      val intent = Intent(AlarmClock.ACTION_SET_ALARM)
        .putExtra(AlarmClock.EXTRA_HOUR, hour)
        .putExtra(AlarmClock.EXTRA_MINUTES, minute)
        .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
      if (label.isNotBlank()) intent.putExtra(AlarmClock.EXTRA_MESSAGE, label)
      // Android accepting the request doesn't mean the clock app set it: a full clock app (Samsung's holds 100
      // alarms) drops it silently. So check: the phone's next alarm must now be this one.
      val alarms = context.getSystemService(AlarmManager::class.java)
      val expected = nextRing(hour, minute)
      start(intent, "The clock app couldn't set the alarm.")
      val time = "${twoDigits(hour)}:${twoDigits(minute)}"
      var next: Long? = null
      for (i in 0 until 20) {  // the clock app saves it a moment later
        Thread.sleep(250)
        next = alarms?.nextAlarmClock?.triggerTime
        if (next != null && abs(next - expected) < 60_000) return@AsyncFunction "Alarm set for $time"
      }
      if (next != null && next < expected) {
        // An alarm that rings earlier hides this one: Android tells apps only about the next alarm.
        return@AsyncFunction "Alarm sent to the clock app for $time. FamilyAI couldn't check it: look in Clock."
      }
      throw PhoneError("The clock app didn't set the alarm for $time. It may have too many alarms: delete some, then ask again.")
    }

    // Several alarms from one card (stage 4). Set latest-ringing first, so each new one becomes the earliest of the
    // batch and Android's "next alarm" can confirm it, unless one of the person's own rings earlier. The first one
    // the clock app drops ends the run: it's full, so the rest would be dropped too.
    AsyncFunction("alarms") { hours: List<Int>, minutes: List<Int>, label: String ->
      if (hours.isEmpty() || hours.size != minutes.size) throw PhoneError("There were no alarms to set.")
      val alarms = context.getSystemService(AlarmManager::class.java)
      val order = hours.indices.sortedByDescending { nextRing(hours[it], minutes[it]) }
      var set = 0
      var unchecked = 0
      for (i in order) {
        val expected = nextRing(hours[i], minutes[i])
        val intent = Intent(AlarmClock.ACTION_SET_ALARM)
          .putExtra(AlarmClock.EXTRA_HOUR, hours[i])
          .putExtra(AlarmClock.EXTRA_MINUTES, minutes[i])
          .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        if (label.isNotBlank()) intent.putExtra(AlarmClock.EXTRA_MESSAGE, label)
        start(intent, "The clock app couldn't set the alarms.")
        var next: Long? = null
        var ok = false
        for (t in 0 until 20) {
          Thread.sleep(250)
          val seen = alarms?.nextAlarmClock?.triggerTime
          next = seen
          if (seen != null && abs(seen - expected) < 60_000) { ok = true; break }
        }
        val last = next
        when {
          ok -> set++
          last != null && last < expected -> unchecked++
          else -> break
        }
      }
      val total = hours.size
      val missed = total - set - unchecked
      if (set + unchecked == 0) {
        throw PhoneError("The clock app didn't set any of the $total alarms. It may have too many alarms: delete some, then ask again.")
      }
      val parts = mutableListOf<String>()
      parts.add(if (missed == 0 && unchecked == 0) "All $total alarms set" else "$set of $total alarms set")
      if (unchecked > 0) parts.add("$unchecked sent to the clock app but FamilyAI couldn't check them: look in Clock")
      if (missed > 0) parts.add("$missed couldn't be set: the clock app may be full")
      parts.joinToString(". ") + "."
    }

    AsyncFunction("timer") { seconds: Int, label: String ->
      val intent = Intent(AlarmClock.ACTION_SET_TIMER)
        .putExtra(AlarmClock.EXTRA_LENGTH, seconds)
        .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
      if (label.isNotBlank()) intent.putExtra(AlarmClock.EXTRA_MESSAGE, label)
      start(intent, "The clock app couldn't start the timer.")  // Android can't tell apps about timers
      val h = seconds / 3600
      val m = (seconds % 3600) / 60
      val s = seconds % 60
      "Timer sent to the clock app for " + listOfNotNull(
        if (h > 0) "$h h" else null, if (m > 0) "$m min" else null, if (s > 0) "$s s" else null,
      ).joinToString(" ")
    }

    AsyncFunction("calendar") { title: String, begin: Double, end: Double, location: String, description: String ->
      val intent = Intent(Intent.ACTION_INSERT, CalendarContract.Events.CONTENT_URI)
        .putExtra(CalendarContract.Events.TITLE, title)
        .putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, begin.toLong())
        .putExtra(CalendarContract.EXTRA_EVENT_END_TIME, end.toLong())
      if (location.isNotBlank()) intent.putExtra(CalendarContract.Events.EVENT_LOCATION, location)
      if (description.isNotBlank()) intent.putExtra(CalendarContract.Events.DESCRIPTION, description)
      start(intent, "This phone has no calendar app.")
      "Calendar opened"
    }

    AsyncFunction("sms") { number: String, text: String ->
      val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + Uri.encode(number))).putExtra("sms_body", text)
      start(intent, "This phone has no app for text messages.")
      "Message ready to send"
    }

    // Android's own hand-overs. Each address is built here from a fixed template with the words encoded, and opens in the
    // app this phone uses for it: never an address or an app the AI supplied.
    AsyncFunction("maps") { place: String ->
      val q = Uri.encode(words(place, 200).replace('\n', ' ').trim())
      if (q.isEmpty()) throw PhoneError("Say which place.")
      start(Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=$q")), "This phone has no maps app.")
      "Maps opened"
    }

    AsyncFunction("webSearch") { query: String, site: String ->
      val q = words(query, 200).replace('\n', ' ').trim()
      if (q.isEmpty()) throw PhoneError("Say what to search for.")
      val intent = if (site == "youtube") Intent(Intent.ACTION_VIEW, Uri.parse("https://www.youtube.com/results?search_query=" + Uri.encode(q)))
      else Intent(Intent.ACTION_WEB_SEARCH).putExtra(SearchManager.QUERY, q)
      start(intent, "This phone has no app for searching.")
      "Search opened"
    }

    AsyncFunction("email") { to: String, subject: String, body: String ->
      if (!emailPattern.matches(to)) throw PhoneError("That isn't an email address.")
      val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:")).putExtra(Intent.EXTRA_EMAIL, arrayOf(to))
        .putExtra(Intent.EXTRA_SUBJECT, words(subject, 200).replace('\n', ' ')).putExtra(Intent.EXTRA_TEXT, words(body, 3000))
      pick(intent)?.let { intent.setPackage(it) }
      start(intent, "This phone has no mail app.")
      "Email ready to send"
    }

    AsyncFunction("addContact") { name: String, number: String, email: String ->
      if (number.isNotEmpty() && !phoneDigits.matches(number)) throw PhoneError("That isn't a phone number.")
      if (email.isNotEmpty() && !emailPattern.matches(email)) throw PhoneError("That isn't an email address.")
      val intent = Intent(ContactsContract.Intents.Insert.ACTION).setType(ContactsContract.RawContacts.CONTENT_TYPE)
        .putExtra(ContactsContract.Intents.Insert.NAME, words(name, 100).replace('\n', ' '))
      if (number.isNotEmpty()) intent.putExtra(ContactsContract.Intents.Insert.PHONE, number)
      if (email.isNotEmpty()) intent.putExtra(ContactsContract.Intents.Insert.EMAIL, email)
      start(intent, "This phone has no contacts app.")
      "Contact ready to save"
    }

    // Easy mode: the last move too. Never while the phone is locked.
    AsyncFunction("callNow") { number: String ->
      needUnlocked()
      if (!phoneDigits.matches(number)) throw PhoneError("That isn't a phone number.")
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.CALL_PHONE) != PackageManager.PERMISSION_GRANTED) {
        throw PhoneError("FamilyAI may not place calls.")
      }
      start(Intent(Intent.ACTION_CALL, Uri.fromParts("tel", number, null)), "This phone has no app for calls.")
      "Calling"
    }

    // `app`: whatsapp, sms, email or contact, the one just opened. `proof`: words of it that must be on the screen.
    AsyncFunction("pressOnce") { button: String, app: String, proof: String, off: List<String>? ->
      needUnlocked()
      val inApps = when (app) {
        "email" -> setOfNotNull(pick(Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:"))))
        "contact" -> setOfNotNull(pick(Intent(ContactsContract.Intents.Insert.ACTION).setType(ContactsContract.RawContacts.CONTENT_TYPE)))
        else -> messagePackages(app)
      }
      agent().pressOnce(button, inApps, proof, off ?: emptyList())
    }

    // Replying from a message notice's own reply box. Needs Android's notification access, which the person turns on.
    AsyncFunction("noticeChats") { app: String ->
      needUnlocked()
      val service = FamilyNotificationService.instance ?: throw PhoneError("FamilyAI may not read your notifications.")
      service.replyChats(messagePackages(app))
    }

    AsyncFunction("noticeReply") { key: String, text: String ->
      needUnlocked()
      val service = FamilyNotificationService.instance ?: throw PhoneError("FamilyAI may not read your notifications.")
      if (text.isBlank() || text.length > 1000) throw PhoneError("There is no message to send.")
      service.sendReply(key, text)
    }

    Function("appVersion") { pkg: String ->
      runCatching {
        val info = context.packageManager.getPackageInfo(pkg, 0)
        val code = if (Build.VERSION.SDK_INT >= 28) info.longVersionCode else info.versionCode.toLong()
        "${info.versionName ?: ""}-$code"
      }.getOrDefault("")
    }

    AsyncFunction("whatsapp") { number: String, text: String ->
      val pm = context.packageManager
      val pkg = listOf("com.whatsapp", "com.whatsapp.w4b").firstOrNull { pm.getLaunchIntentForPackage(it) != null }
        ?: throw PhoneError("WhatsApp isn't installed.")
      val digits = number.filter { it.isDigit() }
      val intent = Intent(Intent.ACTION_VIEW, Uri.parse("https://wa.me/$digits?text=" + Uri.encode(text))).setPackage(pkg)
      start(intent, "WhatsApp couldn't open the chat.")
      "Message ready to send"
    }

    // An app by kind (the phone's own camera, clock...), or any other by the name under its icon ("name:Spotify").
    // `off`: apps the person turned off for FamilyAI; those, and money and password apps, aren't opened (C63).
    AsyncFunction("openApp") { app: String, off: List<String>? ->
      val pm = context.packageManager
      fun named(vararg pkgs: String) = pkgs.firstNotNullOfOrNull { pm.getLaunchIntentForPackage(it) }
      fun kind(category: String) = only(Intent(Intent.ACTION_MAIN).addCategory(category))
        ?: Intent.makeMainSelectorActivity(Intent.ACTION_MAIN, category)
      if (app.startsWith("name:")) {
        start(allowed(byName(app.removePrefix("name:")), off).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), "That app couldn't be opened.")
        return@AsyncFunction "App opened"
      }
      val intent: Intent = when (app) {
        "whatsapp" -> named("com.whatsapp", "com.whatsapp.w4b") ?: throw PhoneError("WhatsApp isn't installed.")
        "youtube" -> named("com.google.android.youtube") ?: throw PhoneError("YouTube isn't installed.")
        "family" -> named("com.familyos.app") ?: throw PhoneError("The family app isn't installed.")
        "camera" -> only(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)) ?: Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)
        "clock" -> only(Intent(AlarmClock.ACTION_SHOW_ALARMS)) ?: Intent(AlarmClock.ACTION_SHOW_ALARMS)
        "calendar" -> kind(Intent.CATEGORY_APP_CALENDAR)
        "maps" -> kind(Intent.CATEGORY_APP_MAPS)
        "gallery" -> kind(Intent.CATEGORY_APP_GALLERY)
        "browser" -> kind(Intent.CATEGORY_APP_BROWSER)
        "settings" -> Intent(Settings.ACTION_SETTINGS)
        "phone" -> Intent(Intent.ACTION_DIAL).apply { pick(Intent(Intent.ACTION_DIAL))?.let { setPackage(it) } }
        "messages" -> kind(Intent.CATEGORY_APP_MESSAGING)
        "email" -> kind(Intent.CATEGORY_APP_EMAIL)
        "music" -> kind(Intent.CATEGORY_APP_MUSIC)
        "calculator" -> kind(Intent.CATEGORY_APP_CALCULATOR)
        else -> throw PhoneError("FamilyAI can't open that app.")
      }
      start(if (app == "settings" || app == "family") intent else allowed(intent, off), "That app isn't on this phone.")
      "App opened"
    }

    // Stage 7a: received texts (SMS) between two times, read only for a question whose answer needs them and only
    // with the SMS permission the person granted. Nothing is read in the background or kept here; the app drops
    // codes and blocked senders before anything leaves the phone.
    AsyncFunction("readTexts") { since: Double, until: Double, limit: Int ->
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_SMS) != PackageManager.PERMISSION_GRANTED) {
        throw PhoneError("FamilyAI may not read your texts.")
      }
      val earliest = System.currentTimeMillis() - 93L * 24 * 3600 * 1000
      val from = maxOf(since.toLong(), earliest)
      val cols = arrayOf(Telephony.Sms.ADDRESS, Telephony.Sms.DATE, Telephony.Sms.BODY)
      val out = mutableListOf<Map<String, Any>>()
      context.contentResolver.query(Telephony.Sms.Inbox.CONTENT_URI, cols, "${Telephony.Sms.DATE} >= ? AND ${Telephony.Sms.DATE} <= ?",
        arrayOf(from.toString(), until.toLong().toString()), "${Telephony.Sms.DATE} DESC")?.use { c ->
        while (c.moveToNext() && out.size < limit.coerceIn(1, 5000)) {
          val body = c.getString(2) ?: continue
          out.add(mapOf("from" to (c.getString(0) ?: ""), "at" to c.getLong(1).toDouble(), "text" to body))
        }
      }
      out
    }

    Function("phoneName") {
      (Settings.Global.getString(context.contentResolver, Settings.Global.DEVICE_NAME) ?: "").trim().ifEmpty { Build.MODEL }
    }

    // A source in an answer, opened where it is (C73): the conversation in the phone's own messages app. Samsung's
    // also scrolls there and marks a text, but by its own number, which can be a text or so away from Android's: so a
    // short note over it says which text it is. Other messages apps open the conversation.
    AsyncFunction("openText") { from: String, at: Double, within: Double ->
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_SMS) != PackageManager.PERMISSION_GRANTED) {
        throw PhoneError("FamilyAI may not read your texts. Allow it in Settings, under Your texts.")
      }
      val start = at.toLong()
      var found: Triple<Long, Long, String>? = null
      var foundAt = 0L
      context.contentResolver.query(Telephony.Sms.Inbox.CONTENT_URI,
        arrayOf(Telephony.Sms._ID, Telephony.Sms.THREAD_ID, Telephony.Sms.ADDRESS, Telephony.Sms.BODY, Telephony.Sms.DATE),
        "${Telephony.Sms.DATE} >= ? AND ${Telephony.Sms.DATE} <= ?",
        arrayOf(start.toString(), (start + within.toLong().coerceIn(0, 60_000)).toString()), "${Telephony.Sms.DATE} ASC")?.use { c ->
        while (c.moveToNext() && found == null) {
          if ((c.getString(2) ?: "").trim().take(60) != from) continue
          found = Triple(c.getLong(0), c.getLong(1), c.getString(3) ?: "")
          foundAt = c.getLong(4)
        }
      }
      val (id, thread, body) = found ?: throw PhoneError("That text isn't on this phone any more.")
      val intent = Intent(Intent.ACTION_VIEW, Uri.parse("content://mms-sms/conversations/$thread"))
        .putExtra("highlight_message_id", id)
        .putExtra("highlight_message_string", body.trim().split(Regex("\\s+")).take(3).joinToString(" "))
      Telephony.Sms.getDefaultSmsPackage(context)?.let { intent.setPackage(it) }
      start(intent, "The messages app didn't open.")
      val time = android.text.format.DateFormat.getTimeFormat(context).format(java.util.Date(foundAt))
      val words = body.trim().replace(Regex("\\s+"), " ")
      android.os.Handler(android.os.Looper.getMainLooper()).post {
        android.widget.Toast.makeText(context, "$time: ${if (words.length > 60) words.take(60).trim() + "\u2026" else words}",
          android.widget.Toast.LENGTH_LONG).show()
      }
      "Opened"
    }

    // Stage 7a, part 2 (ADR 0005 C45-C49): other apps' notifications, from the apps the person chose. They are kept
    // for a day by FamilyNotificationService, and read here only for a question that needs them.
    Function("notificationPrefs") {
      mapOf("enabled" to NotificationStore.enabled(context), "apps" to NotificationStore.chosen(context).toList(),
        "chosen" to NotificationStore.hasChosen(context))
    }

    AsyncFunction("setNotificationPrefs") { enabled: Boolean, apps: List<String> ->
      NotificationStore.setPrefs(context, enabled, apps)
      FamilyNotificationService.instance?.takeShowing()
      true
    }

    AsyncFunction("clearNotifications") { NotificationStore.clear(context); true }

    Function("notificationAccess") { context.packageName in NotificationManagerCompat.getEnabledListenerPackages(context) }

    AsyncFunction("openNotificationAccess") {
      val me = ComponentName(context, FamilyNotificationService::class.java)
      val list = Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
      val failed = "Android's notification access settings didn't open."
      if (Build.VERSION.SDK_INT >= 30) {
        try {
          start(Intent(Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS)
            .putExtra(Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME, me.flattenToString()), failed)
        } catch (e: PhoneError) { start(list, failed) }
      } else start(list, failed)
      "Settings opened"
    }

    // The apps on this phone that can be chosen: those with an icon, without password and code apps.
    AsyncFunction("appsForNotifications") {
      val pm = context.packageManager
      pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
        .map { it.activityInfo.packageName to it.activityInfo.applicationInfo }.distinctBy { it.first }
        .filterNot { NotificationRules.neverRead(it.first) }
        .map { (pkg, info) -> mapOf("pkg" to pkg, "name" to pm.getApplicationLabel(info).toString()) }
    }

    AsyncFunction("readNotifications") {
      if (context.packageName !in NotificationManagerCompat.getEnabledListenerPackages(context)) {
        throw PhoneError("FamilyAI may not read your notifications.")
      }
      FamilyNotificationService.instance?.takeShowing()
      NotificationStore.read(context).map { mapOf("app" to it.app, "pkg" to it.pkg, "who" to it.who, "text" to it.text, "at" to it.at.toDouble()) }
    }

    // Stage 7c (ADR 0005 C23-C29): acting inside another app, through FamilyAI's own accessibility service.
    Events("onAgent")

    OnCreate {
      FamilyAgentService.listener = { kind, why -> sendEvent("onAgent", mapOf("kind" to kind, "why" to why)) }
    }

    OnDestroy {
      FamilyAgentService.listener = null
      FamilyAgentService.instance?.end()
    }

    // Every app with an icon, for its own switch. `never`: "money" or "secret" when it is always off. The list stays
    // on the phone. Settings, the Play Store and the family's own apps aren't offered at all.
    AsyncFunction("appsForAgent") {
      val pm = context.packageManager
      pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
        .map { it.activityInfo.applicationInfo }.distinctBy { it.packageName }
        .mapNotNull { info ->
          val name = pm.getApplicationLabel(info).toString()
          val never = AppRules.never(info.packageName, name)
          if (never == "system") null
          else mapOf("pkg" to info.packageName, "name" to name, "never" to never, "icon" to iconOf(info))
        }
    }

    Function("agentReady") { FamilyAgentService.instance != null }

    AsyncFunction("openAgentSettings") {
      start(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS), "Android's accessibility settings didn't open.")
      "Settings opened"
    }

    AsyncFunction("agentStart") { blocked: List<String> -> agent().start(blocked); "Started" }

    AsyncFunction("agentRead") {
      Thread.sleep(900)  // let the screen settle after the last step
      agent().read()
    }

    AsyncFunction("agentAct") { kind: String, number: Int, text: String, direction: String, final: Boolean ->
      agent().act(kind, number, text, direction, final)
    }

    AsyncFunction("agentAsk") { question: String, seconds: Int -> agent().ask(question, seconds); "Asked" }

    AsyncFunction("agentEnd") {
      // The person stays in the app; how it went comes up over it (agentShow, C74).
      FamilyAgentService.instance?.end()
      "Ended"
    }

    AsyncFunction("agentShow") { agent().showPanel(); "Shown" }

    // Stage 7c (C29): Android's own quick switch; the person taps it.
    AsyncFunction("openPanel") { panel: String ->
      if (android.os.Build.VERSION.SDK_INT < 29) {
        start(Intent(Settings.ACTION_WIRELESS_SETTINGS), "That switch didn't open.")
        return@AsyncFunction "Settings opened"
      }
      val action = when (panel) {
        "wifi" -> Settings.Panel.ACTION_WIFI
        "internet" -> Settings.Panel.ACTION_INTERNET_CONNECTIVITY
        "nfc" -> Settings.Panel.ACTION_NFC
        "volume" -> Settings.Panel.ACTION_VOLUME
        "bluetooth" -> Settings.ACTION_BLUETOOTH_SETTINGS
        else -> throw PhoneError("FamilyAI can't open that switch.")
      }
      start(Intent(action), "That switch didn't open.")
      "Switch opened"
    }

    // Stage 7b: calls made, received or missed between two times, read only for a question whose answer needs them
    // and only with the call-log permission the person granted. The app keeps only the calls that match before
    // anything leaves the phone; nothing is read in the background or kept here.
    AsyncFunction("readCalls") { since: Double, until: Double, limit: Int ->
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.READ_CALL_LOG) != PackageManager.PERMISSION_GRANTED) {
        throw PhoneError("FamilyAI may not read your calls.")
      }
      val earliest = System.currentTimeMillis() - 93L * 24 * 3600 * 1000
      val from = maxOf(since.toLong(), earliest)
      val cols = arrayOf(CallLog.Calls.CACHED_NAME, CallLog.Calls.NUMBER, CallLog.Calls.TYPE, CallLog.Calls.DATE,
        CallLog.Calls.DURATION)
      val out = mutableListOf<Map<String, Any>>()
      context.contentResolver.query(CallLog.Calls.CONTENT_URI, cols, "${CallLog.Calls.DATE} >= ? AND ${CallLog.Calls.DATE} <= ?",
        arrayOf(from.toString(), until.toLong().toString()), "${CallLog.Calls.DATE} DESC")?.use { c ->
        while (c.moveToNext() && out.size < limit.coerceIn(1, 2000)) {
          val kind = when (c.getInt(2)) {
            CallLog.Calls.INCOMING_TYPE, CallLog.Calls.ANSWERED_EXTERNALLY_TYPE -> "incoming"
            CallLog.Calls.OUTGOING_TYPE -> "outgoing"
            CallLog.Calls.MISSED_TYPE -> "missed"
            CallLog.Calls.REJECTED_TYPE, CallLog.Calls.BLOCKED_TYPE -> "rejected"
            else -> "other"
          }
          out.add(mapOf("name" to (c.getString(0) ?: ""), "number" to (c.getString(1) ?: ""), "kind" to kind,
            "at" to c.getLong(3).toDouble(), "seconds" to c.getLong(4).toDouble()))
        }
      }
      out
    }
  }
}
