package expo.modules.voice

import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RadialGradient
import android.graphics.Shader
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.TypedValue
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.view.animation.LinearInterpolator
import android.widget.TextView
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

/**
 * Live, minimised (like Gemini Live): tapping an empty part of the screen during Live turns it
 * into a green orb that floats over other apps while FamilyAI keeps listening. The orb can be dragged anywhere and
 * settles against the nearer side. Tap it: Live opens again. Drag it: a close target appears near the bottom of the
 * screen; let go over it and Live ends. With captions on, the latest words float in a card next to the orb.
 * Everything here runs on the main thread; [onEvent] tells the panel "open" or "close".
 */
object Bubble {
  var onEvent: ((String) -> Unit)? = null

  private val main = Handler(Looper.getMainLooper())
  private var wm: WindowManager? = null
  private var app: Context? = null
  private var orb: Orb? = null
  private var orbLp: WindowManager.LayoutParams? = null
  private var target: Target? = null
  private var targetLp: WindowManager.LayoutParams? = null
  private var card: android.widget.ScrollView? = null
  private var cardText: TextView? = null
  private var cardLp: WindowManager.LayoutParams? = null
  private var caption = ""
  private var italic = false
  private var shown = 0 // characters revealed so far
  private var reveal: ValueAnimator? = null
  private var userScrolledAt = 0L // a scroll by hand pauses following the newest words for a few seconds
  private var dp = 3f
  private var screenW = 1080
  private var screenH = 2340

  // Sizes from Gemini Live on a test phone (dp).
  private const val ORB = 64f
  private const val PAD = 10f // room around the orb for its shadow
  private const val SIDE = 20f // the orb rests this far from the screen's side
  private const val TARGET = 95f
  private const val TARGET_FROM_BOTTOM = 157f // the close target's centre
  private const val CARD_GAP = 18f

  fun canShow(ctx: Context) = Build.VERSION.SDK_INT < 23 || Settings.canDrawOverlays(ctx)

  val showing get() = orb != null

  fun show(ctx: Context) = main.post {
    if (orb != null || !canShow(ctx)) return@post
    val c = ctx.applicationContext
    app = c
    wm = c.getSystemService(Context.WINDOW_SERVICE) as WindowManager
    dp = c.resources.displayMetrics.density
    measureScreen()
    val size = ((ORB + PAD * 2) * dp).toInt()
    val lp = overlay(size, size, touchable = true).apply {
      // where Gemini's orb appears: on the right, at the Live buttons' height
      x = (screenW - (SIDE + ORB / 2) * dp - size / 2f).toInt()
      y = (screenH - 96 * dp - size / 2f).toInt()
      // Live ends when the phone locks, so its screen doesn't time out in the middle of a talk.
      flags = flags or WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON
    }
    addTarget(c) // first, so it always sits below the orb (re-adding the orb mid-drag would cancel the drag)
    val view = Orb(c)
    orb = view
    orbLp = lp
    runCatching { wm?.addView(view, lp) }.onFailure { orb = null; orbLp = null; return@post }
    view.alpha = 0f
    view.scaleX = 0.6f
    view.scaleY = 0.6f
    view.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(220).setInterpolator(DecelerateInterpolator()).start()
    placeCard()
  }

  fun hide() = main.post {
    orb?.let { it.stop(); runCatching { wm?.removeView(it) } }
    target?.let { runCatching { wm?.removeView(it) } }
    card?.let { runCatching { wm?.removeView(it) } }
    reveal?.cancel(); reveal = null
    orb = null; orbLp = null; target = null; targetLp = null; card = null; cardText = null; cardLp = null
    caption = ""; shown = 0
  }

  /** The voice level (0..1, speech only) and whether FamilyAI is talking, for the orb's light. */
  fun state(level: Float, speaking: Boolean, thinking: Boolean = false) = main.post { orb?.set(level, speaking, thinking) }

  /** The words for the floating card; empty hides it. `italic` for the person's own words, like Gemini. With
   * `revealMs` the words appear over that time, as FamilyAI says them, the card following the newest line. */
  fun caption(text: String, italic: Boolean, revealMs: Int = 0, elapsedMs: Int = 0) = main.post {
    caption = text
    this.italic = italic
    reveal?.cancel(); reveal = null
    // timed from when it began to be spoken, so it carries on from the same word
    val from = if (revealMs > 0) min(text.length, (text.length.toLong() * max(0, elapsedMs) / revealMs).toInt()) else text.length
    if (revealMs <= 0 || text.length - from < 2) {
      shown = text.length
      placeCard()
      return@post
    }
    shown = from
    placeCard()
    reveal = ValueAnimator.ofInt(from, text.length).apply {
      duration = max(1, revealMs - elapsedMs).toLong()
      interpolator = LinearInterpolator()
      addUpdateListener { a -> shown = a.animatedValue as Int; placeCard() }
      start()
    }
  }

  private fun measureScreen() {
    val w = wm ?: return
    if (Build.VERSION.SDK_INT >= 30) {
      val b = w.currentWindowMetrics.bounds
      screenW = b.width(); screenH = b.height()
    } else {
      val m = android.util.DisplayMetrics()
      @Suppress("DEPRECATION") w.defaultDisplay.getRealMetrics(m)
      screenW = m.widthPixels; screenH = m.heightPixels
    }
  }

  private fun overlay(w: Int, h: Int, touchable: Boolean) = WindowManager.LayoutParams(
    w, h,
    if (Build.VERSION.SDK_INT >= 26) WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
    else @Suppress("DEPRECATION") WindowManager.LayoutParams.TYPE_PHONE,
    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
      WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS or
      (if (touchable) 0 else WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE),
    PixelFormat.TRANSLUCENT,
  ).apply {
    gravity = Gravity.TOP or Gravity.START
    if (Build.VERSION.SDK_INT >= 28) layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
  }

  private fun orbCentre(): Pair<Float, Float> {
    val lp = orbLp ?: return 0f to 0f
    val half = (ORB / 2 + PAD) * dp
    return lp.x + half to lp.y + half
  }

  private fun moveOrb(cx: Float, cy: Float) {
    val lp = orbLp ?: return
    val half = (ORB / 2 + PAD) * dp
    lp.x = (cx - half).toInt()
    lp.y = (cy - half).toInt()
    runCatching { wm?.updateViewLayout(orb, lp) }
    placeCard()
  }

  // ---- the close target ----

  private fun addTarget(c: Context) {
    val box = ((TARGET * 1.3f) * dp).toInt()
    val lp = overlay(box, box, touchable = false).apply {
      x = (screenW - box) / 2
      y = (screenH - TARGET_FROM_BOTTOM * dp - box / 2f).toInt()
    }
    val t = Target(c)
    t.alpha = 0f
    target = t
    targetLp = lp
    runCatching { wm?.addView(t, lp) }.onFailure { target = null }
  }

  private fun showTarget() {
    val t = target ?: return
    t.animate().cancel()
    t.scaleX = 0.5f; t.scaleY = 0.5f
    t.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(180).setInterpolator(DecelerateInterpolator()).start()
  }

  private fun hideTarget() {
    val t = target ?: return
    t.animate().cancel()
    t.animate().alpha(0f).scaleX(0.5f).scaleY(0.5f).setDuration(150).start()
  }

  private fun overTarget(cx: Float, cy: Float): Boolean {
    val tx = screenW / 2f
    val ty = screenH - TARGET_FROM_BOTTOM * dp
    return hypot(cx - tx, cy - ty) < (TARGET / 2 + 16) * dp
  }

  // ---- the captions card ----

  private fun placeCard() {
    val c = app ?: return
    if (orb == null || caption.isBlank()) {
      card?.let { runCatching { wm?.removeView(it) } }
      card = null; cardLp = null
      return
    }
    val width = (screenW - 32 * dp).toInt()
    val tv = cardText ?: TextView(c).apply {
      setTextColor(Color.parseColor("#F3EBDD"))
      setTextSize(TypedValue.COMPLEX_UNIT_SP, 17f)
      if (Build.VERSION.SDK_INT >= 28) lineHeight = (24 * dp).toInt()
      setPadding((21 * dp).toInt(), (19 * dp).toInt(), (21 * dp).toInt(), (19 * dp).toInt())
    }
    val sv = card ?: android.widget.ScrollView(c).apply {
      isVerticalScrollBarEnabled = false
      overScrollMode = View.OVER_SCROLL_NEVER
      clipToOutline = true
      background = GradientDrawable().apply {
        cornerRadius = 24 * dp
        setColor(Color.argb(232, 20, 18, 15))
      }
      outlineProvider = android.view.ViewOutlineProvider.BACKGROUND
      addView(tv)
      setOnTouchListener { _, e -> if (e.actionMasked == MotionEvent.ACTION_MOVE) userScrolledAt = System.currentTimeMillis(); false }
    }
    tv.text = caption.substring(0, min(shown, caption.length))
    tv.setTypeface(null, if (italic) android.graphics.Typeface.ITALIC else android.graphics.Typeface.NORMAL)
    tv.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED))
    // up to four lines; longer answers scroll inside the card
    val h = min(tv.measuredHeight, ((24 * 4 + 38) * dp).toInt())
    val (_, cy) = orbCentre()
    val orbTop = cy - ORB / 2 * dp
    val orbBottom = cy + ORB / 2 * dp
    val above = orbTop - CARD_GAP * dp - h
    val y = if (above > 48 * dp) above else orbBottom + CARD_GAP * dp
    val lp = cardLp ?: overlay(width, h, touchable = true) // touchable so it can be scrolled
    lp.x = (16 * dp).toInt()
    lp.y = y.toInt()
    lp.height = h
    if (card == null) {
      card = sv
      cardText = tv
      cardLp = lp
      runCatching { wm?.addView(sv, lp) }.onFailure { card = null; cardText = null; cardLp = null }
    } else {
      runCatching { wm?.updateViewLayout(sv, lp) }
    }
    // follow the newest words, unless they scrolled back by hand a moment ago
    if (System.currentTimeMillis() - userScrolledAt > 4000) sv.post { sv.scrollTo(0, tv.height) }
  }

  // ---- the orb ----

  @SuppressLint("ViewConstructor")
  private class Orb(context: Context) : View(context) {
    private val d = context.resources.displayMetrics.density
    private val base = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#100E0A") }
    private val shadow = Paint(Paint.ANTI_ALIAS_FLAG).apply {
      color = Color.parseColor("#100E0A")
      setShadowLayer(7 * d, 0f, 2 * d, Color.argb(110, 0, 0, 0))
    }
    private val rim = Paint(Paint.ANTI_ALIAS_FLAG).apply {
      style = Paint.Style.STROKE
      strokeWidth = 1 * d
      color = Color.argb(70, 0xD8, 0xBC, 0x86)
    }
    private val glow = Paint(Paint.ANTI_ALIAS_FLAG)
    private val clip = Path()
    private var goal = 0f
    private var level = 0f
    private var speaking = false
    private var thinking = false
    private var think = 0f // 0..1, eased in and out
    private var clock = 0f // seconds, for the liquid motion
    private val blob = Paint(Paint.ANTI_ALIAS_FLAG)
    private var phase = 0f
    private var last = 0L
    private val ticker = ValueAnimator.ofFloat(0f, 1f).apply {
      duration = 1000
      repeatCount = ValueAnimator.INFINITE
      interpolator = LinearInterpolator()
      addUpdateListener { tick() }
    }

    // drag state
    private var downX = 0f
    private var downY = 0f
    private var startCx = 0f
    private var startCy = 0f
    private var dragging = false
    private var over = false
    private val slop = ViewConfiguration.get(context).scaledTouchSlop

    init {
      setLayerType(LAYER_TYPE_SOFTWARE, null) // the shadow layer needs it
      ticker.start()
    }

    fun set(level: Float, speaking: Boolean, thinking: Boolean) {
      goal = level.coerceIn(0f, 1f)
      this.speaking = speaking
      this.thinking = thinking
    }

    fun stop() = ticker.cancel()

    private fun tick() {
      val now = System.nanoTime() / 1_000_000L
      val dt = if (last == 0L) 16f else min((now - last).toFloat(), 64f)
      last = now
      level += (goal - level) * min(1f, dt / 120f) // the light glides instead of jumping
      phase = (phase + dt / (if (speaking) 1200f else 2600f)) % 1f
      think += ((if (thinking) 1f else 0f) - think) * min(1f, dt / 250f)
      clock += dt / 1000f
      invalidate()
    }

    override fun onDraw(canvas: Canvas) {
      val cx = width / 2f
      val cy = height / 2f
      val r = ORB / 2 * d
      canvas.drawCircle(cx, cy, r, shadow)
      canvas.save()
      clip.reset()
      clip.addCircle(cx, cy, r, Path.Direction.CW)
      canvas.clipPath(clip)
      canvas.drawCircle(cx, cy, r, base)
      // the light rises from the bottom: with the voice, and gently with the breathing (like the Live pill)
      val wave = ((sin(phase * Math.PI * 2 - Math.PI / 2) + 1) / 2).toFloat() * (if (speaking) 1f else 0.5f)
      val lift = level * r * 0.75f + wave * r * 0.2f
      val radius = r * 1.7f * (1f + level * 0.25f + wave * 0.08f)
      glow.shader = RadialGradient(
        cx, cy + r * 1.08f - lift, radius,
        intArrayOf(Color.parseColor("#FBE3A1"), Color.parseColor("#E0A94A"), Color.argb(102, 0xB9, 0x78, 0x2A), Color.argb(0, 0xB9, 0x78, 0x2A)),
        floatArrayOf(0f, 0.3f, 0.68f, 1f),
        Shader.TileMode.CLAMP,
      )
      canvas.drawCircle(cx, cy, r * (1f - think * 0.6f).coerceAtLeast(0f) / 1f, glow.apply { alpha = (255 * (1f - think * 0.7f)).toInt() })
      glow.alpha = 255
      // Working on an answer: green drops swirl and melt into each other, like liquid
      if (think > 0.01f) {
        val drops = arrayOf(
          floatArrayOf(0.9f, 0f, 0.55f, Color.parseColor("#FBE3A1").toFloat()),
          floatArrayOf(1.3f, 2.1f, 0.5f, Color.parseColor("#E0A94A").toFloat()),
          floatArrayOf(0.7f, 4.2f, 0.6f, Color.parseColor("#B9782A").toFloat()),
        )
        val colours = intArrayOf(Color.parseColor("#FBE3A1"), Color.parseColor("#E0A94A"), Color.parseColor("#C98A35"))
        for ((i, d0) in drops.withIndex()) {
          val speed = d0[0]
          val off = d0[1]
          val a = clock * speed * 2.2f + off
          val x = cx + kotlin.math.cos(a.toDouble()).toFloat() * r * 0.42f
          val y = cy + kotlin.math.sin((a * 1.3f).toDouble()).toFloat() * r * 0.36f + r * 0.12f
          val br = r * d0[2] * (1f + 0.18f * sin((clock * 3f + i).toDouble()).toFloat())
          val c = colours[i]
          blob.shader = RadialGradient(x, y, br, intArrayOf(c, Color.argb(150, Color.red(c), Color.green(c), Color.blue(c)), Color.argb(0, Color.red(c), Color.green(c), Color.blue(c))),
            floatArrayOf(0f, 0.45f, 1f), Shader.TileMode.CLAMP)
          blob.alpha = (255 * think).toInt()
          canvas.drawCircle(x, y, br, blob)
        }
      }
      canvas.restore()
      canvas.drawCircle(cx, cy, r - rim.strokeWidth / 2, rim)
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
      when (e.actionMasked) {
        MotionEvent.ACTION_DOWN -> {
          downX = e.rawX; downY = e.rawY
          val (x, y) = orbCentre(); startCx = x; startCy = y
          dragging = false; over = false
          animate().scaleX(0.92f).scaleY(0.92f).setDuration(90).start()
        }
        MotionEvent.ACTION_MOVE -> {
          val dx = e.rawX - downX
          val dy = e.rawY - downY
          if (!dragging && hypot(dx, dy) > slop) {
            dragging = true
            showTarget()
          }
          if (dragging) {
            val cx = startCx + dx
            val cy = startCy + dy
            moveOrb(cx, cy)
            val now = overTarget(cx, cy)
            if (now != over) {
              over = now
              Bubble.target?.animate()?.scaleX(if (now) 1.15f else 1f)?.scaleY(if (now) 1.15f else 1f)?.setDuration(120)?.start()
              if (now) performHapticFeedback(android.view.HapticFeedbackConstants.VIRTUAL_KEY)
            }
          }
        }
        MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
          animate().scaleX(1f).scaleY(1f).setDuration(120).start()
          if (!dragging) {
            if (e.actionMasked == MotionEvent.ACTION_UP) open()
          } else if (over) {
            hideTarget()
            onEvent?.invoke("close")
            hide()
          } else {
            hideTarget()
            settle()
          }
          dragging = false
        }
      }
      return true
    }

    /** After a drag the orb glides to the nearer side, kept on screen. */
    private fun settle() {
      val (cx, cy) = orbCentre()
      val r = (ORB / 2 + SIDE) * d
      val toX = if (cx < screenW / 2f) r else screenW - r
      val toY = max(r + 24 * d, min(cy, screenH - r - 24 * d))
      ValueAnimator.ofFloat(0f, 1f).apply {
        duration = 220
        interpolator = DecelerateInterpolator()
        addUpdateListener { a ->
          val t = a.animatedValue as Float
          moveOrb(cx + (toX - cx) * t, cy + (toY - cy) * t)
        }
        start()
      }
    }

    private fun open() {
      val c = app ?: return
      onEvent?.invoke("open")
      c.packageManager.getLaunchIntentForPackage(c.packageName)?.let { launch ->
        launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
        runCatching { c.startActivity(launch) }
      }
      hide()
    }
  }

  /** Where to drop the orb to end Live: a green circle with an X. */
  @SuppressLint("ViewConstructor")
  private class Target(context: Context) : View(context) {
    private val d = context.resources.displayMetrics.density
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#E0A84A") }
    private val cross = Paint(Paint.ANTI_ALIAS_FLAG).apply {
      style = Paint.Style.STROKE
      strokeWidth = 2 * d
      strokeCap = Paint.Cap.ROUND
      color = Color.argb(150, 0x0A, 0x09, 0x07)
    }

    override fun onDraw(canvas: Canvas) {
      val cx = width / 2f
      val cy = height / 2f
      canvas.drawCircle(cx, cy, TARGET / 2 * d, fill)
      val s = 9 * d
      canvas.drawLine(cx - s, cy - s, cx + s, cy + s, cross)
      canvas.drawLine(cx + s, cy - s, cx - s, cy + s, cross)
    }
  }
}
