package expo.modules.phoneactions

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.GestureDescription
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.graphics.Color
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Rect
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.Gravity
import android.view.KeyEvent
import android.net.Uri
import android.view.View
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/**
 * FamilyAI stage 7c (ADR 0005 C23-C29): FamilyAI's own accessibility service. Written for FamilyAI; the
 * Mobilerun Portal (AGPL-3.0) was studied for ideas only, none of its code is used.
 *
 * It does nothing unless a task the person confirmed is running (start .. end). While one runs:
 * - a banner "FamilyAI is using your phone" with Stop shows on top; Stop, Home or the screen going off ends it;
 * - it reads only the app in front, as a numbered text outline, and never a blocked app;
 * - it never types into password fields or sensitive keyboard types;
 * - it refuses a tap on a final-looking button ("Send", "Pay"...) unless the person said "Do it" for that step.
 * The same checks run on the server (backend use_apps.py).
 */
class FamilyAgentService : AccessibilityService() {

  companion object {
    @Volatile var instance: FamilyAgentService? = null
    /** "stop", "yes" or "no", sent to the app (PhoneActionsModule's onAgent event). */
    @Volatile var listener: ((String, String) -> Unit)? = null

    private const val MAX_ELEMENTS = 150
    private const val BACK_SETTLES_MS = 2_000L
    private val FINAL = Regex(
      "\\b(send|post|publish|share|delete|remove|erase|clear all|buy|pay|purchase|order|checkout|check out|submit|" +
        "confirm|transfer|withdraw|call|book|subscribe|install|uninstall|accept|sign|forward|report|block|unfriend|" +
        "leave group|exit group|log ?out|sign ?out|reset|save changes|upload|go live)\\b",
      RegexOption.IGNORE_CASE)
    fun looksFinal(label: String) = FINAL.containsMatchIn(label)
  }

  private val main = Handler(Looper.getMainLooper())
  @Volatile private var running = false
  @Volatile private var extraBlocked: List<String> = emptyList()
  private val nodes = HashMap<Int, AccessibilityNodeInfo>()
  private var banner: View? = null
  private var title: TextView? = null
  private var question: TextView? = null
  private var yes: Button? = null
  private var home: String? = null
  @Volatile private var backAt = 0L
  private var countdown: Runnable? = null

  private val screenOff = object : BroadcastReceiver() {
    override fun onReceive(context: Context?, intent: Intent?) = stopFromPhone("Stopped: the screen went off.")
  }

  override fun onServiceConnected() {
    instance = this
  }

  override fun onDestroy() {
    end()
    if (instance === this) instance = null
    super.onDestroy()
  }

  override fun onInterrupt() {}

  // Volume up or down pressed 3 times within a moment opens FamilyAI's panel. The presses
  // still change the volume as usual: nothing is held back.
  private val presses = ArrayDeque<Long>()
  private var lastKey = 0

  override fun onKeyEvent(event: KeyEvent?): Boolean {
    val e = event ?: return false
    if (e.action != KeyEvent.ACTION_DOWN || e.repeatCount != 0) return false
    if (e.keyCode != KeyEvent.KEYCODE_VOLUME_UP && e.keyCode != KeyEvent.KEYCODE_VOLUME_DOWN) return false
    if (java.io.File(filesDir, "voice/wake/buttons-off").exists()) return false
    if (e.keyCode != lastKey) presses.clear()
    lastKey = e.keyCode
    val now = e.eventTime
    presses.addLast(now)
    while (presses.isNotEmpty() && now - presses.first() > 1_200) presses.removeFirst()
    if (presses.size >= 3) {
      presses.clear()
      // Completely off while the phone is locked.
      if ((getSystemService(KEYGUARD_SERVICE) as android.app.KeyguardManager).isKeyguardLocked) return false
      runCatching {
        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("familyai://assist?t=${System.currentTimeMillis()}"))
          .setPackage(packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
      }
    }
    return false
  }

  // Apps that check the microphone is free before recording (Samsung's Voice Recorder refuses otherwise): while
  // one is in front, the wake word lets go of the microphone. Apps that just start recording
  // are handled by the wake word itself.
  private val micApps = listOf("com.sec.android.app.voicenote", "com.sec.android.app.camera",
    "com.google.android.apps.recorder", "com.google.android.GoogleCamera", "com.android.camera", "com.android.soundrecorder")
  private var yielding = false

  private fun yieldMic(on: Boolean) {
    if (on == yielding) return
    yielding = on
    runCatching {
      startService(Intent().setClassName(packageName, "expo.modules.voice.WakeService")
        .setAction("expo.modules.voice.WAKE_YIELD").putExtra("on", on))
    }
  }

  override fun onAccessibilityEvent(event: AccessibilityEvent?) {
    if (event == null) return
    // Which app is really in front (an event can come from a window behind, or a dialog closing).
    val front = runCatching { rootInActiveWindow?.packageName?.toString() }.getOrNull()
    if (front != null && front != "com.android.systemui") yieldMic(micApps.any { front.startsWith(it) })
    if (event.eventType != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return
    val pkg = event.packageName?.toString() ?: return
    if (!running) return
    // Back can land on the home screen too; only the person going there ends the task.
    if (home != null && pkg == home && android.os.SystemClock.uptimeMillis() - backAt > BACK_SETTLES_MS) stopFromPhone("Stopped: you went to the home screen.")
  }

  fun blocked(pkg: String?): Boolean {
    if (pkg.isNullOrBlank()) return false
    return AppRules.never(pkg, names.getOrPut(pkg) { nameOf(pkg) }).isNotEmpty() || AppRules.off(pkg, extraBlocked)
  }

  private val names = java.util.concurrent.ConcurrentHashMap<String, String>()
  private fun nameOf(pkg: String) = runCatching {
    packageManager.getApplicationLabel(packageManager.getApplicationInfo(pkg, 0)).toString()
  }.getOrDefault("")

  private fun stopFromPhone(why: String) {
    if (!running) return
    end()
    listener?.invoke("stop", why)
  }

  // --- task ----------------------------------------------------------------------------------------------------

  fun start(blockedByPerson: List<String>) {
    extraBlocked = blockedByPerson
    home = packageManager.resolveActivity(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME), 0)
      ?.activityInfo?.packageName
    running = true
    registerReceiver(screenOff, IntentFilter(Intent.ACTION_SCREEN_OFF))
    main.post { showBanner() }
  }

  fun end() {
    val was = running
    running = false
    synchronized(nodes) { nodes.clear() }
    if (was) runCatching { unregisterReceiver(screenOff) }
    main.post { hideBanner() }
  }

  fun isRunning() = running

  // --- reading -------------------------------------------------------------------------------------------------

  private fun labelOf(n: AccessibilityNodeInfo): String {
    if (n.isPassword) return ""
    val text = n.text?.toString().orEmpty()
    val desc = n.contentDescription?.toString().orEmpty()
    val hint = if (Build.VERSION.SDK_INT >= 26) n.hintText?.toString().orEmpty() else ""
    return listOf(text, desc, hint).firstOrNull { it.isNotBlank() }?.replace(Regex("\\s+"), " ")?.take(200) ?: ""
  }

  private fun roleOf(n: AccessibilityNodeInfo): String {
    val c = n.className?.toString()?.substringAfterLast('.') ?: ""
    return when {
      n.isPassword -> "password field"
      n.isEditable -> "text field"
      c.contains("Switch") -> "switch"
      c.contains("CheckBox") -> "checkbox"
      c.contains("RadioButton") -> "radio button"
      c.contains("Button") -> "button"
      c.contains("Image") -> if (n.isClickable) "image button" else "image"
      n.isScrollable -> "list"
      n.isClickable -> "button"
      else -> "text"
    }
  }

  /** The app in front, as numbered items. A blocked app gives its name only, nothing from its screen. */
  fun read(): Map<String, Any> {
    if (!running) throw PhoneError("No FamilyAI task is running.")
    val root = rootInActiveWindow ?: return mapOf("package" to "", "elements" to emptyList<Any>())
    val pkg = root.packageName?.toString() ?: ""
    if (pkg == packageName || pkg == home) return mapOf("package" to pkg, "elements" to emptyList<Any>(), "left" to true)
    if (blocked(pkg)) return mapOf("package" to pkg, "elements" to emptyList<Any>())
    val out = mutableListOf<Map<String, Any?>>()
    synchronized(nodes) {
      nodes.clear()
      walk(root, out, 0)
    }
    return mapOf("package" to pkg, "elements" to out)
  }

  private fun walk(n: AccessibilityNodeInfo, out: MutableList<Map<String, Any?>>, depth: Int) {
    if (out.size >= MAX_ELEMENTS || depth > 40) return
    if (n.isVisibleToUser) {
      val label = labelOf(n)
      if (label.isNotBlank() || n.isClickable || n.isEditable || n.isScrollable || n.isCheckable || n.isPassword) {
        val number = out.size + 1
        @Suppress("DEPRECATION")
        nodes[number] = if (Build.VERSION.SDK_INT >= 30) AccessibilityNodeInfo(n) else AccessibilityNodeInfo.obtain(n)
        out.add(mapOf("n" to number, "role" to roleOf(n), "label" to label, "editable" to n.isEditable,
          "password" to n.isPassword, "checked" to (if (n.isCheckable) n.isChecked else null)))
      }
    }
    for (i in 0 until n.childCount) {
      val child = runCatching { n.getChild(i) }.getOrNull() ?: continue
      walk(child, out, depth + 1)
    }
  }

  // --- acting --------------------------------------------------------------------------------------------------

  private fun sensitiveInput(n: AccessibilityNodeInfo): Boolean {
    if (n.isPassword) return true
    val t = n.inputType
    val variation = t and InputType.TYPE_MASK_VARIATION
    val klass = t and InputType.TYPE_MASK_CLASS
    return (klass == InputType.TYPE_CLASS_TEXT && variation in setOf(InputType.TYPE_TEXT_VARIATION_PASSWORD,
      InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD, InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD)) ||
      (klass == InputType.TYPE_CLASS_NUMBER && variation == InputType.TYPE_NUMBER_VARIATION_PASSWORD)
  }

  /** Does one step; returns what happened in a few words, or throws with a plain reason. */
  fun act(kind: String, number: Int, text: String, direction: String, final: Boolean): String {
    if (!running) throw PhoneError("The task was stopped.")
    if (blocked(rootInActiveWindow?.packageName?.toString())) throw PhoneError("FamilyAI never uses that app.")
    if (kind == "back") backAt = android.os.SystemClock.uptimeMillis()
    if (kind == "back") return if (performGlobalAction(GLOBAL_ACTION_BACK)) "Went back" else "Back didn't work"
    if (kind == "wait") return "Waited"
    val n = synchronized(nodes) { nodes[number] } ?: throw PhoneError("That item isn't on the screen any more.")
    // Gone since the screen was read: never tap where it used to be.
    if (!n.refresh()) throw PhoneError("That item isn't on the screen any more.")
    when (kind) {
      "tap" -> {
        val label = labelOf(n)
        if (looksFinal(label) && !final) throw PhoneError("FamilyAI asks you before tapping \u201c$label\u201d.")
        var target: AccessibilityNodeInfo? = n
        while (target != null && !target.isClickable) target = target.parent
        if (target != null && target.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return "Tapped"
        return if (tapAt(n)) "Tapped" else throw PhoneError("The tap didn't work.")
      }
      "type" -> {
        if (sensitiveInput(n)) throw PhoneError("FamilyAI never types into password fields.")
        if (!n.isEditable) throw PhoneError("That isn't a text field.")
        val args = android.os.Bundle().apply {
          putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE, text)
        }
        return if (n.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT, args)) "Typed" else throw PhoneError("Typing didn't work.")
      }
      "scroll" -> {
        var target: AccessibilityNodeInfo? = n
        while (target != null && !target.isScrollable) target = target.parent
        val action = if (direction == "up") AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD else AccessibilityNodeInfo.ACTION_SCROLL_FORWARD
        return if (target?.performAction(action) == true) "Scrolled" else "Nothing more to scroll"
      }
    }
    throw PhoneError("FamilyAI can't do that.")
  }

  /**
   * Easy mode: presses "Send" or "Save" once, in the app that has just opened for a message, email or
   * contact. It needs no running task and shows no banner, and it does only this: one visible button whose whole label
   * is that word, only in `inApps` (the app just opened) and only once `proof`, words of what was asked for, is on the
   * screen, so another app or another draft in front is never sent. Several such buttons, or none within a few seconds,
   * and nothing is pressed.
   */
  fun pressOnce(button: String, inApps: Set<String>, proof: String, off: List<String>): String {
    if (inApps.isEmpty() || proof.isBlank()) throw PhoneError("FamilyAI can't press that.")
    val word = when (button) { "send" -> "send"; "save" -> "save"; else -> throw PhoneError("FamilyAI can't press that.") }
    extraBlocked = off
    val deadline = android.os.SystemClock.uptimeMillis() + 7_000
    while (android.os.SystemClock.uptimeMillis() < deadline) {
      val root = rootInActiveWindow
      val pkg = root?.packageName?.toString()
      if (root != null && pkg != null && pkg in inApps && pkg != packageName) {
        if (blocked(pkg)) throw PhoneError("FamilyAI never uses that app.")
        val hits = mutableListOf<AccessibilityNodeInfo>()
        if (shows(root, proof, 0)) collect(root, word, hits, 0)
        if (hits.size > 1) throw PhoneError("There is more than one $word button here.")
        val hit = hits.firstOrNull()
        if (hit != null) {
          var target: AccessibilityNodeInfo? = hit
          while (target != null && !target.isClickable) target = target.parent
          if (target != null && target.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return if (word == "send") "Sent" else "Saved"
          throw PhoneError("The $word button didn't work.")
        }
      }
      Thread.sleep(400)
    }
    throw PhoneError("The $word button wasn't found.")
  }

  private fun shows(n: AccessibilityNodeInfo, words: String, depth: Int): Boolean {
    if (depth > 40) return false
    if (!n.isPassword && n.text?.toString()?.contains(words) == true) return true
    return (0 until n.childCount).any { i -> runCatching { n.getChild(i) }.getOrNull()?.let { shows(it, words, depth + 1) } == true }
  }

  private fun collect(n: AccessibilityNodeInfo, word: String, out: MutableList<AccessibilityNodeInfo>, depth: Int) {
    if (depth > 40 || out.size > 1) return
    if (n.isVisibleToUser && !n.isPassword && !n.isEditable) {
      val label = (n.text?.toString()?.takeIf { it.isNotBlank() } ?: n.contentDescription?.toString().orEmpty()).trim()
      if (label.equals(word, ignoreCase = true)) out.add(n)
    }
    for (i in 0 until n.childCount) {
      val child = runCatching { n.getChild(i) }.getOrNull() ?: continue
      collect(child, word, out, depth + 1)
    }
  }

  private fun tapAt(n: AccessibilityNodeInfo): Boolean {
    val r = Rect()
    n.getBoundsInScreen(r)
    val bannerBottom = banner?.let { it.height } ?: 0
    if (r.isEmpty || r.centerY() <= bannerBottom) return false  // never tap through to the banner
    val path = Path().apply { moveTo(r.exactCenterX(), r.exactCenterY()) }
    return dispatchGesture(GestureDescription.Builder().addStroke(GestureDescription.StrokeDescription(path, 0, 60)).build(), null, null)
  }

  // --- banner --------------------------------------------------------------------------------------------------

  /** The floating panel over the app in front, with the chat's newest answer (C74). */
  fun showPanel() {
    val now = System.currentTimeMillis()
    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("familyai://assist?t=$now&show=$now"))
      .setPackage(packageName).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP))
  }

  /** Shows the question with "Do it" and Stop; the answer comes back as a "yes" or "no" event. With `seconds` (Easy
   * mode, a message) it counts down and then goes by itself, as "waited" (C75). */
  fun ask(text: String, seconds: Int) {
    main.post {
      if (seconds > 0) countDown(seconds)
      question?.text = text
      question?.visibility = View.VISIBLE
      yes?.visibility = View.VISIBLE
      if (seconds <= 0) title?.text = "FamilyAI is waiting for you"
    }
  }

  private fun countDown(left: Int) {
    if (!running) return
    if (left <= 0) return answered("waited")
    title?.text = if (left == 1) "Sending in 1 second" else "Sending in $left seconds"
    countdown = Runnable { countDown(left - 1) }.also { main.postDelayed(it, 1_000) }
  }

  private fun stopCountdown() {
    countdown?.let { main.removeCallbacks(it) }
    countdown = null
  }

  private fun answered(kind: String) {
    stopCountdown()
    question?.visibility = View.GONE
    yes?.visibility = View.GONE
    title?.text = "FamilyAI is using your phone"
    if (kind == "no") stopFromPhone("Stopped by you.") else listener?.invoke(kind, "")
  }

  private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

  private fun showBanner() {
    if (banner != null) return
    val box = LinearLayout(this).apply {
      orientation = LinearLayout.VERTICAL
      setBackgroundColor(Color.parseColor("#E6141414"))
      setPadding(dp(16), dp(10), dp(16), dp(10))
    }
    val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
    title = TextView(this).apply {
      text = "FamilyAI is using your phone"
      setTextColor(Color.WHITE)
      textSize = 15f
      layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
    }
    yes = Button(this).apply {
      text = "Do it"
      visibility = View.GONE
      setOnClickListener { answered("yes") }
    }
    val stop = Button(this).apply {
      text = "Stop"
      setOnClickListener { answered("no") }
    }
    row.addView(title)
    row.addView(yes)
    row.addView(stop)
    question = TextView(this).apply {
      setTextColor(Color.WHITE)
      textSize = 16f
      visibility = View.GONE
      setPadding(0, dp(6), 0, dp(4))
    }
    box.addView(row)
    box.addView(question)
    val params = WindowManager.LayoutParams(
      WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.WRAP_CONTENT,
      WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
      WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
      PixelFormat.TRANSLUCENT).apply { gravity = Gravity.TOP }
    (getSystemService(WINDOW_SERVICE) as WindowManager).addView(box, params)
    banner = box
  }

  private fun hideBanner() {
    stopCountdown()
    banner?.let { runCatching { (getSystemService(WINDOW_SERVICE) as WindowManager).removeView(it) } }
    banner = null
    title = null
    question = null
    yes = null
  }
}
