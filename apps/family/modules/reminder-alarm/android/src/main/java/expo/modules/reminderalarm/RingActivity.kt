package expo.modules.reminderalarm

import android.animation.ObjectAnimator
import android.animation.PropertyValuesHolder
import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.widget.Button
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextClock
import android.widget.TextView
import java.lang.ref.WeakReference

/** A ringing reminder over the whole screen, also on a locked phone, until the person answers it. */
class RingActivity : Activity() {
  private var key = ""

  override fun onCreate(state: Bundle?) {
    super.onCreate(state)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
      setShowWhenLocked(true)
      setTurnScreenOn(true)
    } else {
      @Suppress("DEPRECATION")
      window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
    }
    window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    window.statusBarColor = GROUND
    window.navigationBarColor = GROUND
    draw(intent)
  }

  override fun onNewIntent(next: Intent) {
    super.onNewIntent(next)
    // Another one rang meanwhile: it takes the screen, and the first stays among the notices.
    setIntent(next)
    draw(next)
  }

  override fun onDestroy() {
    if (shown?.get() === this) shown = null
    super.onDestroy()
  }

  @Deprecated("Answered with its buttons, not with Back.")
  override fun onBackPressed() = Unit

  private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()

  private fun draw(from: Intent) {
    key = from.data?.schemeSpecificPart.orEmpty()
    shown = WeakReference(this)
    val place = from.getStringExtra("place").orEmpty()
    val link = from.getStringExtra("link").orEmpty()

    val words = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER; clipChildren = false }
    words.addView(ringing(), LinearLayout.LayoutParams(dp(168), dp(168)))
    words.addView(TextClock(this).apply { textSize = 56f; gravity = Gravity.CENTER; setTextColor(Color.WHITE) }, gap(16))
    words.addView(line(from.getStringExtra("text").orEmpty().ifBlank { "Reminder" }, 28f, Color.WHITE, Typeface.BOLD), gap(16))
    if (place.isNotBlank()) words.addView(line(place, 18f, SOFT, Typeface.NORMAL), gap(10))

    val page = LinearLayout(this).apply {
      orientation = LinearLayout.VERTICAL
      setBackgroundColor(GROUND)
      fitsSystemWindows = true
      setPadding(dp(24), dp(32), dp(24), dp(32))
    }
    page.addView(ScrollView(this).apply { isFillViewport = true; addView(words) }, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
    val also = LinearLayout(this)
    if (place.isNotBlank()) also.addView(button("Directions", false) { go(directions(place)) }, beside(also))
    if (link.isNotBlank()) also.addView(button("Open", false) { go(Intent(Intent.ACTION_VIEW, Uri.parse(link)).setPackage(packageName)) }, beside(also))
    if (also.childCount > 0) page.addView(also, gap(12))
    page.addView(button("In 10 minutes", false) { Rings.snooze(this, key); finishAndRemoveTask() }, gap(12))
    page.addView(button("Stop", true) { Rings.stop(this, key); finishAndRemoveTask() }, gap(12))
    setContentView(page)
    (0 until words.childCount).map(words::getChildAt).plus((1 until page.childCount).map(page::getChildAt)).forEachIndexed(::easeIn)
  }

  /** Each part rises into place just after the one above. The phone's own "remove animations" setting stops all of this. */
  private fun easeIn(place: Int, part: View) {
    part.alpha = 0f
    part.translationY = dp(16).toFloat()
    part.animate().alpha(1f).translationY(0f).setStartDelay(place * 40L).setDuration(220).setInterpolator(DecelerateInterpolator()).start()
  }

  /** The app's own icon, with a green ring spreading out from it for as long as this is on the screen. */
  private fun ringing(): View {
    val ring = View(this).apply {
      background = GradientDrawable().apply { shape = GradientDrawable.OVAL; setStroke(dp(3), BRAND) }
    }
    val icon = ImageView(this).apply { setImageDrawable(applicationInfo.loadIcon(packageManager)) }
    val spread = ObjectAnimator.ofPropertyValuesHolder(ring, PropertyValuesHolder.ofFloat(View.SCALE_X, 1f, 1.7f),
      PropertyValuesHolder.ofFloat(View.SCALE_Y, 1f, 1.7f), PropertyValuesHolder.ofFloat(View.ALPHA, 0.9f, 0f))
    spread.duration = 1400
    spread.repeatCount = ValueAnimator.INFINITE
    spread.interpolator = DecelerateInterpolator()
    ring.addOnAttachStateChangeListener(object : View.OnAttachStateChangeListener {
      override fun onViewAttachedToWindow(v: View) { if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || ValueAnimator.areAnimatorsEnabled()) spread.start() }
      override fun onViewDetachedFromWindow(v: View) = spread.cancel()
    })
    return FrameLayout(this).apply {
      clipChildren = false
      addView(ring, FrameLayout.LayoutParams(dp(96), dp(96), Gravity.CENTER))
      addView(icon, FrameLayout.LayoutParams(dp(80), dp(80), Gravity.CENTER))
    }
  }

  private fun directions(place: String) =
    Intent(Intent.ACTION_VIEW, Uri.parse("geo:0,0?q=" + Uri.encode(place)))

  /** Going somewhere answers it. A locked phone asks to be unlocked first. */
  private fun go(to: Intent) {
    val open = {
      Rings.stop(this, key)
      runCatching { startActivity(to.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
      finishAndRemoveTask()
    }
    val lock = getSystemService(Context.KEYGUARD_SERVICE) as android.app.KeyguardManager
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O || !lock.isKeyguardLocked) return open()
    lock.requestDismissKeyguard(this, object : android.app.KeyguardManager.KeyguardDismissCallback() {
      override fun onDismissSucceeded() = open()
    })
  }

  private fun beside(row: LinearLayout) = LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { if (row.childCount > 0) marginStart = dp(12) }

  private fun gap(top: Int) = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(top) }

  private fun line(words: String, size: Float, color: Int, style: Int) = TextView(this).apply {
    text = words
    textSize = size
    gravity = Gravity.CENTER
    setTextColor(color)
    setTypeface(typeface, style)
  }

  @SuppressLint("ClickableViewAccessibility") // the touch only moves it; the click still does the work
  private fun button(label: String, main: Boolean, press: () -> Unit): View = Button(this).apply {
    text = label
    isAllCaps = false
    textSize = 18f
    minHeight = dp(60)
    stateListAnimator = null
    setTextColor(if (main) GROUND else Color.WHITE)
    background = RippleDrawable(ColorStateList.valueOf(0x33888888), GradientDrawable().apply {
      cornerRadius = dp(16).toFloat()
      setColor(if (main) BRAND else RAISED)
    }, null)
    setOnClickListener { press() }
    setOnTouchListener { v, touch ->
      val down = touch.action == MotionEvent.ACTION_DOWN
      if (down) v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
      if (down || touch.action == MotionEvent.ACTION_UP || touch.action == MotionEvent.ACTION_CANCEL)
        v.animate().scaleX(if (down) 0.97f else 1f).scaleY(if (down) 0.97f else 1f).setStartDelay(0).setDuration(120).start()
      false
    }
  }

  companion object {
    private val GROUND = Color.parseColor("#0A0A0A")
    private val RAISED = Color.parseColor("#262626")
    private val SOFT = Color.parseColor("#B8B8B8")
    private val BRAND = Color.parseColor("#52B788")
    private var shown: WeakReference<RingActivity>? = null

    /** Answered from the notice, so the screen goes too. */
    fun close(key: String) {
      shown?.get()?.let { if (it.key == key) it.finishAndRemoveTask() }
    }
  }
}
