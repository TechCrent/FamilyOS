package expo.modules.voice

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RadialGradient
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.TextPaint
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.view.accessibility.AccessibilityNodeInfo
import android.view.animation.DecelerateInterpolator
import android.view.animation.LinearInterpolator
import kotlin.math.PI
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/**
 * Background mode (stage 9; ADR 0005 C69): the question the server is working on, as a small black and green pill over
 * whatever is open, with Live's light drifting in it. Tap it: the conversation opens. Drag it: it settles at the
 * nearer side. Only its X ends the work, after one "Cancel this?". When the answer is there it glows once and says
 * so. Everything here runs on the main thread; [onEvent] tells the app "cancel".
 */
object Pill {
  var onEvent: ((String) -> Unit)? = null

  private val main = Handler(Looper.getMainLooper())
  private var wm: WindowManager? = null
  private var app: Context? = null
  private var view: PillView? = null
  private var lp: WindowManager.LayoutParams? = null
  private var glide: ValueAnimator? = null
  private var chat = ""
  private var dp = 3f
  private var screenW = 1080
  private var screenH = 2340

  private const val W = 216f
  private const val H = 52f
  private const val PAD = 10f // room for the shadow
  private const val SIDE = 14f

  val showing get() = view != null

  fun show(ctx: Context, conversation: String, text: String) = main.post {
    chat = conversation
    view?.let { it.say(text, working = true); return@post }
    if (!Bubble.canShow(ctx)) return@post
    val c = ctx.applicationContext
    app = c
    wm = c.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    dp = c.resources.displayMetrics.density
    measureScreen()
    val w = ((W + PAD * 2) * dp).toInt()
    val h = ((H + PAD * 2) * dp).toInt()
    val params = WindowManager.LayoutParams(
      w, h,
      if (Build.VERSION.SDK_INT >= 26) WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
      else @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE,
      WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
        WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
      PixelFormat.TRANSLUCENT,
    ).apply {
      gravity = Gravity.TOP or Gravity.START
      // it starts where Live's pill was, at the bottom, and glides up to the side
      x = (screenW - w) / 2
      y = (screenH - 120 * dp - h / 2f).toInt()
    }
    val v = PillView(c)
    v.say(text, working = true)
    runCatching { wm?.addView(v, params) }.onFailure { return@post }
    view = v
    lp = params
    v.alpha = 0f
    v.scaleX = 0.7f
    v.scaleY = 0.7f
    v.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(260).setInterpolator(DecelerateInterpolator()).start()
    glideTo(restX(right = true), (screenH * 0.2f).toInt(), 460)
  }

  fun say(text: String) = main.post { view?.say(text, working = true) }

  /** The work is over: one glow, and the words stay until it's tapped or closed. */
  fun finished(text: String) = main.post { view?.let { it.say(text, working = false); it.glowOnce() } }

  fun hide() = main.post {
    glide?.cancel()
    val v = view ?: return@post
    view = null
    lp = null
    v.animate().alpha(0f).scaleX(0.8f).scaleY(0.8f).setDuration(160).withEndAction {
      v.stop()
      runCatching { wm?.removeView(v) }
    }.start()
  }

  /** Opens FamilyAI at the conversation it belongs to. */
  fun openIntent(ctx: Context, conversation: String): Intent =
    Intent(Intent.ACTION_VIEW, Uri.parse("familyai:///?chat=$conversation")).setPackage(ctx.packageName)
      .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)

  private fun measureScreen() {
    val w = wm ?: return
    if (Build.VERSION.SDK_INT >= 30) {
      val b = w.maximumWindowMetrics.bounds
      screenW = b.width(); screenH = b.height()
    } else {
      val m = android.util.DisplayMetrics()
      @Suppress("DEPRECATION") w.defaultDisplay.getRealMetrics(m)
      screenW = m.widthPixels; screenH = m.heightPixels
    }
  }

  private fun restX(right: Boolean): Int =
    if (right) (screenW - (SIDE + W + PAD) * dp).toInt() else ((SIDE - PAD) * dp).toInt()

  private fun moveTo(x: Int, y: Int) {
    val p = lp ?: return
    p.x = x
    p.y = y
    runCatching { wm?.updateViewLayout(view, p) }
  }

  private fun glideTo(x: Int, y: Int, ms: Long) {
    val p = lp ?: return
    val fromX = p.x
    val fromY = p.y
    glide?.cancel()
    glide = ValueAnimator.ofFloat(0f, 1f).apply {
      duration = ms
      interpolator = DecelerateInterpolator()
      addUpdateListener { a ->
        val t = a.animatedValue as Float
        moveTo((fromX + (x - fromX) * t).toInt(), (fromY + (y - fromY) * t).toInt())
      }
      start()
    }
  }

  private fun settle() {
    val p = lp ?: return
    val right = p.x + (W / 2 + PAD) * dp > screenW / 2f
    val y = max(36 * dp, min(p.y.toFloat(), screenH - (H + PAD * 2 + 48) * dp))
    glideTo(restX(right), y.toInt(), 220)
  }

  @SuppressLint("ViewConstructor")
  private class PillView(context: Context) : View(context) {
    private val d = context.resources.displayMetrics.density
    private val body = RectF()
    private val clip = Path()
    private val base = Paint(Paint.ANTI_ALIAS_FLAG).apply {
      color = Color.parseColor("#100E0A")
      setShadowLayer(7 * d, 0f, 2 * d, Color.argb(110, 0, 0, 0))
    }
    private val rim = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE }
    private val light = Paint(Paint.ANTI_ALIAS_FLAG)
    private val words = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
      color = Color.parseColor("#F3EBDD")
      textSize = min(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, 15f, resources.displayMetrics), 19 * d)
      typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
    }
    private val mark = Paint(Paint.ANTI_ALIAS_FLAG).apply {
      style = Paint.Style.STROKE
      strokeWidth = 1.8f * d
      strokeCap = Paint.Cap.ROUND
      color = Color.parseColor("#D8BC86")
    }
    private var text = ""
    private var working = true
    private var asking = false // "Cancel this?"
    private var glow = 0f // the one glow when it's finished
    private var clock = 0f
    private var last = 0L
    private val ticker = ValueAnimator.ofFloat(0f, 1f).apply {
      duration = 1000
      repeatCount = ValueAnimator.INFINITE
      interpolator = LinearInterpolator()
      addUpdateListener {
        val now = System.nanoTime() / 1_000_000L
        if (last != 0L) clock += min(now - last, 64L) / 1000f
        last = now
        invalidate()
      }
    }

    // where a touch began, for dragging
    private var downX = 0f
    private var downY = 0f
    private var startX = 0
    private var startY = 0
    private var dragging = false
    private val slop = ViewConfiguration.get(context).scaledTouchSlop

    init {
      setLayerType(LAYER_TYPE_SOFTWARE, null) // the shadow needs it
      isClickable = true
      importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_YES
      ticker.start()
    }

    fun say(next: String, working: Boolean) {
      if (next == text && working == this.working) return
      text = next
      this.working = working
      if (!working) asking = false
      contentDescription = "FamilyAI: $next"
      invalidate()
    }

    fun glowOnce() {
      performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
      ValueAnimator.ofFloat(0f, 1f, 0.3f).apply {
        duration = 1800
        addUpdateListener { glow = it.animatedValue as Float }
        start()
      }
    }

    fun stop() = ticker.cancel()

    override fun onConfigurationChanged(newConfig: Configuration?) {
      super.onConfigurationChanged(newConfig)
      measureScreen() // turned on its side: back to the nearer edge
      settle()
    }

    override fun onDraw(canvas: Canvas) {
      val p = PAD * d
      body.set(p, p, width - p, height - p)
      val r = body.height() / 2
      canvas.drawRoundRect(body, r, r, base)
      canvas.save()
      clip.reset()
      clip.addRoundRect(body, r, r, Path.Direction.CW)
      canvas.clipPath(clip)
      // Live's light, rising from the bottom edge and drifting from side to side while it works
      for (i in 0..1) {
        val drift = sin((clock * (0.7f + i * 0.35f) + i * 2.4f).toDouble()).toFloat()
        val breathe = ((sin(clock * 2 * PI / 2.6 + i) + 1) / 2).toFloat()
        val cx = body.centerX() + drift * body.width() * 0.34f
        val size = body.height() * (if (working) 1.15f + 0.25f * breathe else 1f + glow * 1.1f)
        val strength = if (working) 0.55f + 0.25f * breathe else 0.35f + glow * 0.65f
        light.shader = RadialGradient(cx, body.bottom + body.height() * 0.45f, size,
          intArrayOf(Color.parseColor("#FBE3A1"), Color.parseColor("#E0A94A"), Color.argb(90, 0xB9, 0x78, 0x2A), Color.argb(0, 0xB9, 0x78, 0x2A)),
          floatArrayOf(0f, 0.35f, 0.7f, 1f), Shader.TileMode.CLAMP)
        light.alpha = (255 * min(1f, strength)).toInt()
        canvas.drawRect(body, light)
      }
      canvas.restore()
      rim.strokeWidth = (1f + glow * 1.2f) * d
      rim.color = Color.argb((70 + 185 * glow).toInt().coerceAtMost(255), 0xD8, 0xBC, 0x86)
      body.inset(rim.strokeWidth / 2, rim.strokeWidth / 2)
      canvas.drawRoundRect(body, r, r, rim)

      val line = height / 2f - (words.descent() + words.ascent()) / 2
      val left = p + 20 * d
      if (asking) {
        canvas.drawText("Cancel this?", left, line, words)
        canvas.drawText("No", noAt() - words.measureText("No") / 2, line, words)
        canvas.drawText("Yes", yesAt() - words.measureText("Yes") / 2, line, words)
        return
      }
      val room = closeAt() - 18 * d - left
      canvas.drawText(TextUtils.ellipsize(text, words, room, TextUtils.TruncateAt.END).toString(), left, line, words)
      val s = 5.5f * d
      val x = closeAt()
      val y = height / 2f
      canvas.drawLine(x - s, y - s, x + s, y + s, mark)
      canvas.drawLine(x + s, y - s, x - s, y + s, mark)
    }

    private fun closeAt() = width - (PAD + 25) * d
    private fun yesAt() = width - (PAD + 28) * d
    private fun noAt() = width - (PAD + 72) * d

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
      when (e.actionMasked) {
        MotionEvent.ACTION_DOWN -> {
          glide?.cancel()
          downX = e.rawX; downY = e.rawY
          startX = lp?.x ?: 0; startY = lp?.y ?: 0
          dragging = false
          animate().scaleX(0.96f).scaleY(0.96f).setDuration(90).start()
        }
        MotionEvent.ACTION_MOVE -> {
          val dx = e.rawX - downX
          val dy = e.rawY - downY
          if (!dragging && hypot(dx, dy) > slop) dragging = true
          if (dragging) moveTo((startX + dx).toInt(), (startY + dy).toInt())
        }
        MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
          animate().scaleX(1f).scaleY(1f).setDuration(120).start()
          if (dragging || e.actionMasked == MotionEvent.ACTION_CANCEL) settle()
          else {
            performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
            tapped(e.x)
          }
          dragging = false
        }
      }
      return true
    }

    private fun tapped(x: Float) {
      when {
        asking && x > (yesAt() + noAt()) / 2 -> cancel()
        asking -> { if (x > noAt() - 26 * d) { asking = false; invalidate() } }
        x > closeAt() - 24 * d -> if (working) { asking = true; invalidate() } else hide()
        else -> open()
      }
    }

    private fun cancel() {
      asking = false
      say("Cancelling", working = true)
      onEvent?.invoke("cancel")
    }

    private fun open() {
      val c = app ?: return
      runCatching { c.startActivity(openIntent(c, chat)) }
      if (!working) hide()
    }

    // TalkBack: a double tap opens it, and Cancel is one of its actions.
    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
      super.onInitializeAccessibilityNodeInfo(info)
      info.className = "android.widget.Button"
      info.addAction(AccessibilityNodeInfo.AccessibilityAction(AccessibilityNodeInfo.ACTION_DISMISS, if (working) "Cancel" else "Close"))
    }

    override fun performAccessibilityAction(action: Int, arguments: Bundle?): Boolean {
      if (action == AccessibilityNodeInfo.ACTION_CLICK) { open(); return true }
      if (action == AccessibilityNodeInfo.ACTION_DISMISS) { if (working) cancel() else hide(); return true }
      return super.performAccessibilityAction(action, arguments)
    }
  }
}
