package expo.modules.voice

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import expo.modules.core.interfaces.Package
import expo.modules.core.interfaces.ReactActivityLifecycleListener
import java.lang.ref.WeakReference

/** Hooks FamilyAI's window as it opens, so the panel can appear without the full app flashing first. */
class VoicePackage : Package {
  override fun createReactActivityLifecycleListeners(activityContext: Context?): List<ReactActivityLifecycleListener> =
    listOf(PanelLaunch)
}

/**
 * The floating panel's window ("it's just supposed to gracefully appear on my screen").
 * Opened for the panel (familyai://assist, from the wake word or a button press), the window turns see-through and
 * stays invisible at once, before React Native draws the last screen it showed (the full app); the panel reveals it
 * when it has drawn itself. A safety reveal follows after a moment in case the panel never says so.
 */
object PanelWindow {
  private var savedBars: Pair<Int, Int>? = null // the bar colours before the panel made them see-through
  private val main = Handler(Looper.getMainLooper())
  @Volatile var seeThrough = false
    private set
  private var hidden = false
  private var leaving = false
  @Volatile var resumed = false
  private var safety: Runnable? = null

  fun isPanel(intent: Intent?): Boolean {
    val data = intent?.data ?: return false
    return data.scheme == "familyai" && data.host == "assist"
  }

  private var pendingSolid = false

  fun set(activity: Activity, on: Boolean) {
    val win = activity.window
    seeThrough = on
    if (on) pendingSolid = false
    // Turning solid while Android is still taking the window off the screen showed a black or full-app frame:
    // wait until it's gone (onStop), or until it's opened again.
    if (!on && (!resumed || leaving)) {
      pendingSolid = true
      return
    }
    solid(activity, on)
  }

  /** The panel has really left the screen. A pause isn't enough: calling it again while it's open pauses it too. */
  var onGone: (() -> Unit)? = null

  fun stopped(activity: Activity) {
    if (seeThrough) onGone?.invoke()
    if (pendingSolid && !seeThrough) solid(activity, false)
    pendingSolid = false
  }

  private fun solid(activity: Activity, on: Boolean) {
    val win = activity.window
    if (on) {
      win.setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
      if (Build.VERSION.SDK_INT >= 30) {
        activity.setTranslucent(true)
        // Draw behind the status and navigation bars too, so the edge glow reaches the real screen corners.
        if (savedBars == null) savedBars = win.statusBarColor to win.navigationBarColor
        win.setDecorFitsSystemWindows(false)
        win.statusBarColor = Color.TRANSPARENT
        win.navigationBarColor = Color.TRANSPARENT
        win.isNavigationBarContrastEnforced = false // no grey band over the glow
      }
    } else {
      // Solid again for the full app. If the panel was leaving, the window stays invisible until FamilyAI is
      // really opened again (onResume), so the full app never shows for an instant as the panel goes.
      if (resumed && !leaving) reveal(activity)
      if (Build.VERSION.SDK_INT >= 30) {
        activity.setTranslucent(false)
        win.setDecorFitsSystemWindows(true)
        win.isNavigationBarContrastEnforced = true
        // the full app is dark: black bars with light icons (restoring saved colours could bring back the theme's white)
        win.statusBarColor = Color.BLACK
        win.navigationBarColor = Color.BLACK
        win.insetsController?.setSystemBarsAppearance(0, android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS)
        savedBars = null
      }
      win.setBackgroundDrawable(ColorDrawable(Color.BLACK))
    }
  }

  /** See-through and invisible until the panel has drawn. */
  fun hideFor(activity: Activity) {
    if (seeThrough) return // the panel is already showing: a new wake just listens again
    set(activity, true)
    // and no opening animation (Android's grows a plain window in first)
    if (Build.VERSION.SDK_INT >= 34) activity.overrideActivityTransition(Activity.OVERRIDE_TRANSITION_OPEN, 0, 0)
    else @Suppress("DEPRECATION") activity.overridePendingTransition(0, 0)
    activity.window.decorView.alpha = 0f
    hidden = true
    val ref = WeakReference(activity)
    safety?.let { main.removeCallbacks(it) }
    safety = Runnable { ref.get()?.let { reveal(it) } }.also { main.postDelayed(it, 1500) }
  }

  /** The panel is going (Home, another app): hide its window now, before it turns solid for the full app. */
  fun gone(activity: Activity) {
    if (!seeThrough) return
    safety?.let { main.removeCallbacks(it) }
    safety = null
    hidden = true
    activity.window.decorView.animate().cancel()
    activity.window.decorView.alpha = 0f
  }

  /** FamilyAI is on screen again: show the window if it was left hidden (the panel's own reveal comes later). */
  fun resume(activity: Activity) {
    resumed = true
    if (pendingSolid && !seeThrough) solid(activity, false)
    pendingSolid = false
    if (!seeThrough && hidden && !leaving) {
      hidden = false
      activity.window.decorView.animate().cancel()
      activity.window.decorView.alpha = 1f
    }
  }

  /** Closing the panel ("let it end gracefully"): it fades out, then goes behind the other app
   * while invisible and without Android's closing animation, so nothing flashes. */
  fun leave(activity: Activity) {
    if (!seeThrough) {
      activity.moveTaskToBack(true)
      return
    }
    safety?.let { main.removeCallbacks(it) }
    safety = null
    hidden = true
    leaving = true
    activity.window.decorView.animate().alpha(0f).setDuration(160).withEndAction {
      if (!leaving) return@withEndAction
      leaving = false
      activity.moveTaskToBack(true)
      if (Build.VERSION.SDK_INT >= 34) activity.overrideActivityTransition(Activity.OVERRIDE_TRANSITION_CLOSE, 0, 0)
      else @Suppress("DEPRECATION") activity.overridePendingTransition(0, 0)
    }.start()
  }

  fun reveal(activity: Activity) {
    safety?.let { main.removeCallbacks(it) }
    safety = null
    if (leaving) { // summoned again while fading out: stay
      leaving = false
      activity.window.decorView.animate().cancel()
    }
    if (!hidden) return
    hidden = false
    activity.window.decorView.animate().alpha(1f).setDuration(120).start()
  }
}

private object PanelLaunch : ReactActivityLifecycleListener {
  private var activity: WeakReference<Activity>? = null

  private var watching = false

  override fun onCreate(activity: Activity?, savedInstanceState: Bundle?) {
    activity ?: return
    this.activity = WeakReference(activity)
    if (!watching) {
      watching = true
      activity.application.registerActivityLifecycleCallbacks(object : android.app.Application.ActivityLifecycleCallbacks {
        override fun onActivityStopped(a: Activity) { if (a === this@PanelLaunch.activity?.get()) PanelWindow.stopped(a) }
        override fun onActivityCreated(a: Activity, b: Bundle?) {}
        override fun onActivityStarted(a: Activity) {}
        override fun onActivityResumed(a: Activity) {}
        override fun onActivityPaused(a: Activity) {}
        override fun onActivitySaveInstanceState(a: Activity, b: Bundle) {}
        override fun onActivityDestroyed(a: Activity) {}
      })
    }
    PanelKey.get(activity.filesDir) // made before anything in phone-actions looks for it
    // The theme is see-through (no white placeholder as it opens); the full app turns it solid at once.
    if (PanelWindow.isPanel(activity.intent)) PanelWindow.hideFor(activity) else PanelWindow.set(activity, false)
  }

  override fun onResume(activity: Activity?) {
    activity?.let { PanelWindow.resume(it) }
  }

  override fun onPause(activity: Activity?) {
    PanelWindow.resumed = false
  }

  override fun onNewIntent(intent: Intent?): Boolean {
    val a = activity?.get() ?: return false
    if (PanelWindow.isPanel(intent)) PanelWindow.hideFor(a)
    return false // React Native still handles the link
  }
}
