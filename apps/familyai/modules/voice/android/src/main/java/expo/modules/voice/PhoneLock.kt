package expo.modules.voice

import android.app.KeyguardManager
import android.content.Context
import android.os.PowerManager

/** FamilyAI is completely off while the phone is locked or its screen is off: it doesn't hear
 * its name, listen, speak or open. */
object PhoneLock {
  fun locked(ctx: Context): Boolean = (ctx.getSystemService(Context.KEYGUARD_SERVICE) as KeyguardManager).isKeyguardLocked

  fun away(ctx: Context): Boolean = !(ctx.getSystemService(Context.POWER_SERVICE) as PowerManager).isInteractive || locked(ctx)
}
