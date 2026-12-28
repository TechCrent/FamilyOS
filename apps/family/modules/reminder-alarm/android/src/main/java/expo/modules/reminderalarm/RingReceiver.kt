package expo.modules.reminderalarm

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

class RingReceiver : BroadcastReceiver() {
  override fun onReceive(context: Context, intent: Intent) {
    val key = intent.data?.schemeSpecificPart.orEmpty()
    when (intent.action) {
      Rings.RING -> Rings.ring(context, key)
      Rings.HUSH -> Rings.hush(context, key)
      Rings.STOP -> Rings.stop(context, key)
      Rings.SNOOZE -> Rings.snooze(context, key)
      else -> Rings.again(context)
    }
  }
}
