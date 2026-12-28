package expo.modules.reminderalarm

import android.app.Activity
import android.content.Intent
import android.media.RingtoneManager
import android.net.Uri
import android.provider.Settings
import expo.modules.kotlin.Promise
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

private const val PICK_SOUND = 7341

/** Reminders that ring on the phone at their time, like an alarm. The family app and FamilyAI have the same module. */
class ReminderAlarmModule : Module() {
  private val context get() = appContext.reactContext ?: throw CodedException("ERR_NO_CONTEXT", "The app isn't ready yet.", null)
  private var picking: Promise? = null

  private fun settings() = mapOf("on" to Rings.isOn(context), "sound" to Rings.soundName(context), "covers" to Rings.covers(context))

  override fun definition() = ModuleDefinition {
    Name("ReminderAlarm")
    Function("set") { rings: String -> Rings.replace(context, rings) }
    Function("clear") { Rings.clear(context) }
    Function("settings") { settings() }
    Function("turn") { on: Boolean ->
      Rings.turn(context, on)
      settings()
    }

    /** The phone's own list of alarm sounds, which plays each one. */
    AsyncFunction("chooseSound") { promise: Promise ->
      val activity = appContext.currentActivity ?: throw CodedException("ERR_NO_ACTIVITY", "Open the app and try again.", null)
      picking?.resolve(settings())
      picking = promise
      activity.startActivityForResult(Intent(RingtoneManager.ACTION_RINGTONE_PICKER)
        .putExtra(RingtoneManager.EXTRA_RINGTONE_TYPE, RingtoneManager.TYPE_ALARM)
        .putExtra(RingtoneManager.EXTRA_RINGTONE_SHOW_SILENT, false)
        .putExtra(RingtoneManager.EXTRA_RINGTONE_SHOW_DEFAULT, true)
        .putExtra(RingtoneManager.EXTRA_RINGTONE_TITLE, "Alarm sound")
        .putExtra(RingtoneManager.EXTRA_RINGTONE_EXISTING_URI, Rings.sound(context)), PICK_SOUND)
    }

    OnActivityResult { _, result ->
      if (result.requestCode != PICK_SOUND) return@OnActivityResult
      @Suppress("DEPRECATION")
      val sound = result.data?.getParcelableExtra<Uri>(RingtoneManager.EXTRA_RINGTONE_PICKED_URI)
      if (result.resultCode == Activity.RESULT_OK && sound != null) Rings.choose(context, sound)
      picking?.resolve(settings())
      picking = null
    }

    /** Android's page where this app is allowed to cover the screen while the phone is in use. */
    Function("allowCover") {
      context.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${context.packageName}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
  }
}
