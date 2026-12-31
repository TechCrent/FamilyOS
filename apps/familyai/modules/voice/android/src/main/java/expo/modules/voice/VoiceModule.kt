package expo.modules.voice

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.os.Build
import android.os.PowerManager
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.view.HapticFeedbackConstants
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import com.k2fsa.sherpa.onnx.EndpointConfig
import com.k2fsa.sherpa.onnx.EndpointRule
import com.k2fsa.sherpa.onnx.OfflineTts
import com.k2fsa.sherpa.onnx.OfflineTtsConfig
import com.k2fsa.sherpa.onnx.OfflineTtsKittenModelConfig
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig
import com.k2fsa.sherpa.onnx.OnlineModelConfig
import com.k2fsa.sherpa.onnx.OnlineRecognizer
import com.k2fsa.sherpa.onnx.OnlineRecognizerConfig
import com.k2fsa.sherpa.onnx.OnlineStream
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig
import expo.modules.kotlin.Promise
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import org.apache.commons.compress.archivers.tar.TarArchiveInputStream
import org.apache.commons.compress.compressors.bzip2.BZip2CompressorInputStream
import java.io.BufferedInputStream
import java.io.File
import java.io.FileInputStream
import java.io.FilterInputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * FamilyAI's voice, on the phone (stage 3E). Nothing is sent anywhere: speech becomes text here, and replies are
 * spoken here.
 * - Speech to text: the kroko streaming model; words arrive while the person speaks.
 * - Spoken replies: Kitten nano v0.8 (Apache 2.0), sentence by sentence.
 * - Voice files: downloaded once from fixed addresses, checked against fixed checksums, kept in the app's private
 *   storage.
 */
class VoiceModule : Module() {
  private data class Pack(val url: String, val sha256: String, val bytes: Long, val into: String, val keep: Map<String, String>)

  // keep: path inside the archive -> file name kept. A plain file (not an archive) has one entry keyed "".
  private val packs = listOf(
    Pack(
      "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06.tar.bz2",
      "c8676e5ff9ac2a85296e53ee0fd4d5fb1db6770e7a7647166eeafe349ade6834", 57267600L, "stt",
      mapOf(
        "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06/encoder.onnx" to "encoder.onnx",
        "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06/decoder.onnx" to "decoder.onnx",
        "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06/joiner.onnx" to "joiner.onnx",
        "sherpa-onnx-streaming-zipformer-en-kroko-2025-08-06/tokens.txt" to "tokens.txt",
      ),
    ),
    Pack(
      "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kitten-nano-en-v0_8-fp32.tar.bz2",
      "16092117bfe591ddcd58d078e1454603b8e1caea46f85653b2c2efae76bd883e", 63815222L, "tts",
      mapOf(
        "kitten-nano-en-v0_8-fp32/model.fp32.onnx" to "model.onnx",
        "kitten-nano-en-v0_8-fp32/voices.bin" to "voices.bin",
        "kitten-nano-en-v0_8-fp32/tokens.txt" to "tokens.txt",
      ),
    ),
    Pack(
      "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/lexicon-en-us.txt",
      "8b67ae549a465eee78f92ecb74644ad90c3c58ce65f19c68baf85878a10ef73a", 6305773L, "tts",
      mapOf("" to "lexicon.txt"),
    ),
  )
  // Stage 7d: the wake word model (Apache 2.0), downloaded only when the wake word is turned on.
  private val wakePack = Pack(
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2",
    "f170013b4716e41b62b9bfd809687c207cef798ef9bc6534d524e17af9b6561a", 17626723L, "wake",
    mapOf(
      "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01/encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx" to "encoder.onnx",
      "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01/decoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx" to "decoder.onnx",
      "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01/joiner-epoch-12-avg-2-chunk-16-left-64.int8.onnx" to "joiner.onnx",
      "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01/tokens.txt" to "tokens.txt",
    ),
  )
  private val wakeMarker get() = File(dir, "wake/ready-1")
  // "Only my voice": CAM++ speaker embeddings (3D-Speaker, Apache 2.0), downloaded only when it's turned on.
  private val speakerPack = Pack(
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
    "98daf9bcf1c8abf3db374fec4c27a5eda7c58705bb3f180d057b085a72a88bb5", 29596979L, "wake",
    mapOf("" to "speaker.onnx"),
  )
  private val wakeDir get() = File(dir, "wake")
  private val samplesFile get() = File(wakeDir, "voice-samples.txt")
  private val VOICE_SAMPLES = 5 // the voice check starts at 5; more samples (up to 12) make it surer
  private val MAX_SAMPLES = 12
  private val totalBytes = packs.sumOf { it.bytes }
  private val version = "1" // bump when the packs change: older files are then fetched again

  private val worker = Executors.newSingleThreadExecutor() // downloads
  private val ears = Executors.newSingleThreadExecutor() // listening
  private val mouth = Executors.newSingleThreadExecutor() // speaking

  private val cancelDownload = AtomicBoolean(false)
  @Volatile private var line: HttpURLConnection? = null
  private val stopListening = AtomicBoolean(false)
  private val cancelListening = AtomicBoolean(false)
  private val stopSpeaking = AtomicBoolean(false)
  @Volatile private var listening = false
  @Volatile private var lastVoice = ""
  // C81: a spoken question, not the wake word itself, so a little under the wake word's 0.40 (to be tuned on a test phone).
  private val QUESTION_MATCH = 0.35f
  @Volatile private var track: AudioTrack? = null

  // The phone was locked or its screen went off: stop listening and speaking at once, and end Live in the orb.
  private val screenOff = object : android.content.BroadcastReceiver() {
    override fun onReceive(c: android.content.Context, i: Intent) {
      cancelListening.set(true)
      stopListening.set(true)
      hush()
      if (Bubble.showing) Bubble.onEvent?.invoke("close")
    }
  }

  private fun hush() {
    stopSpeaking.set(true)
    track?.let { runCatching { it.pause(); it.flush() } }
  }

  private var recognizer: OnlineRecognizer? = null
  private var tts: OfflineTts? = null

  private val context get() = appContext.reactContext ?: throw CodedException("ERR_CONTEXT", "The app isn't ready.", null)
  private val dir get() = File(context.filesDir, "voice")
  private val marker get() = File(dir, "ready-$version")
  // Guessed sounds for words the dictionary lacks (names), in a second dictionary beside it.
  private var pronounce: Pronounce? = null
  private fun pronounce(): Pronounce = synchronized(this) {
    pronounce ?: Pronounce(File(dir, "tts/lexicon.txt"), File(dir, "tts/words.txt")).also { pronounce = it }
  }

  override fun definition() = ModuleDefinition {
    Name("Voice")
    Events("onProgress", "onPartial", "onLevel", "onReady", "onBubble", "onBargeIn", "onPanelGone", "onPill", "onPillTick")

    // Touch feedback for the app's buttons. The phone leaves it out when its touch feedback is off.
    Function("tick") { kind: String ->
      appContext.currentActivity?.let { a ->
        a.runOnUiThread {
          val done = kind == "done" && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
          a.window.decorView.performHapticFeedback(if (done) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.KEYBOARD_TAP)
        }
      }
      Unit
    }

    // Live: let the owner's voice interrupt a reply.
    Function("bargeIn") { on: Boolean -> BargeIn.enabled = on }

    OnCreate {
      appContext.reactContext?.let {
        ContextCompat.registerReceiver(it, screenOff, android.content.IntentFilter(Intent.ACTION_SCREEN_OFF), ContextCompat.RECEIVER_NOT_EXPORTED)
      }
      Pill.onEvent = { action -> sendEvent("onPill", mapOf("action" to action)) }
      JobService.onTick = { sendEvent("onPillTick", emptyMap<String, Any>()) }
      PanelWindow.onGone = { sendEvent("onPanelGone", emptyMap<String, Any>()) }
      Bubble.onEvent = { action ->
        if (action == "close") LiveService.stop(context)
        // Tapped: Live shows in full again. The window was faded out when it shrank to the orb; show it now.
        if (action == "open") appContext.currentActivity?.let { a -> a.runOnUiThread { PanelWindow.reveal(a) } }
        sendEvent("onBubble", mapOf("action" to action))
      }
    }

    // Always in the notification bar while it's on.
    Function("statusKeep") { on: Boolean -> Status.keep(context, on) }

    // ---- Live minimised to a floating orb (like Gemini Live) ----

    Function("bubbleCanShow") { Bubble.canShow(context) }

    // Shows the orb over other apps and keeps the microphone allowed; false without "display over other apps".
    Function("bubbleShow") {
      if (!Bubble.canShow(context)) return@Function false
      LiveService.start(context)
      Bubble.show(context)
      true
    }

    Function("bubbleHide") {
      Bubble.hide()
      LiveService.stop(context)
    }

    Function("bubbleState") { level: Double, speaking: Boolean, thinking: Boolean -> Bubble.state(level.toFloat(), speaking, thinking) }

    Function("bubbleCaption") { text: String, italic: Boolean, revealMs: Int, elapsedMs: Double ->
      Bubble.caption(text, italic, revealMs, elapsedMs.coerceIn(0.0, 3_600_000.0).toInt())
    }

    // ---- Background mode: the pill over other apps (stage 9) ----

    Function("pillShow") { conversation: String, text: String, working: Boolean ->
      if (working) JobService.start(context, conversation)
      Pill.show(context, conversation, text)
    }

    Function("pillSay") { text: String -> Pill.say(text) }

    // The answer is there (or it stopped). True when the person was told: by the pill, or by a notification.
    Function("pillFinished") { conversation: String, text: String, notify: Boolean ->
      JobService.stop(context)
      Pill.finished(text)
      val title = when (text) { "Ready" -> "Your answer is ready"; "Needs your OK" -> "FamilyAI needs your OK"; else -> "FamilyAI stopped" }
      val sent = notify && JobService.ready(context, conversation, title)
      sent || Pill.showing
    }

    Function("pillHide") {
      JobService.stop(context)
      Pill.hide()
    }

    // {ready, bytes_on_phone, download_bytes}
    Function("status") {
      mapOf("ready" to marker.exists(), "bytes_on_phone" to sizeOf(dir), "download_bytes" to totalBytes)
    }

    // ---- Wake word (stage 7d) ----

    // {ready, running, can_open, unrestricted, download_bytes, voice_ready, voice_samples, voice_set, voice_bytes}
    Function("wakeStatus") {
      val power = context.getSystemService(android.content.Context.POWER_SERVICE) as PowerManager
      mapOf("ready" to wakeMarker.exists(), "running" to WakeService.running(context),
        "can_open" to Settings.canDrawOverlays(context), "download_bytes" to wakePack.bytes,
        "unrestricted" to power.isIgnoringBatteryOptimizations(context.packageName),
        "voice_ready" to File(wakeDir, "speaker.onnx").exists(), "voice_bytes" to speakerPack.bytes,
        "voice_samples" to (if (samplesFile.exists()) samplesFile.readLines().count { it.isNotBlank() } else 0),
        "voice_set" to File(wakeDir, "voice.emb").exists(),
        "personal" to (runCatching { WakeService.personalFile(context.filesDir).readLines().count { it.isNotBlank() } }.getOrDefault(0)),
        "events" to WakeService.events(context.filesDir),
        "buttons" to !File(wakeDir, "buttons-off").exists(),
        // What it learned, readable: "FAMILY AI" for "▁FA M I LY ▁A I".
        "learned" to (runCatching {
          WakeService.personalFile(context.filesDir).readLines().filter { it.isNotBlank() }
            .map { l -> l.split(" ").joinToString("") { it.replace("\u2581", " ") }.trim() }
        }.getOrDefault(emptyList())))
    }

    AsyncFunction("downloadVoiceCheck") { promise: Promise ->
      inBackground("the voice check", "The voice check file didn't download. Check your connection and try again.", promise) {
        fetch(speakerPack, 0L, speakerPack.bytes)
      }
    }

    // Records one ~2.5 s sample of the person saying "FamilyAI" and keeps only its voice print (numbers, not
    // sound) and how the wake model heard the name in their voice (word pieces, added to what it listens for).
    // Resolves with how many samples are kept; at 5 the voice is saved and the check starts working.
    AsyncFunction("addVoiceSample") { promise: Promise ->
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
        throw CodedException("ERR_MIC", "FamilyAI needs the microphone for this.", null)
      }
      if (listening) throw CodedException("ERR_BUSY", "Already listening.", null)
      listening = true
      WakeService.hold(context)
      ears.execute {
        try {
          if (!File(wakeDir, "speaker.onnx").exists()) throw CodedException("ERR_NO_FILES", "Download the voice check file first.", null)
          // Record first (the phone buzzes: say it now), then load the voice check: no waiting before you speak.
          val sound = recordName()
          if (sound.isEmpty()) throw CodedException("ERR_QUIET", "Didn't catch it. Wait for the buzz, then say \u201cFamilyAI\u201d.", null)
          val extractor = WakeService.extractor(context.filesDir)
            ?: throw CodedException("ERR_NO_FILES", "Download the voice check file first.", null)
          try {
            learnSpelling(sound)
            val print = WakeService.embed(extractor, sound)
            val before = if (samplesFile.exists()) samplesFile.readLines().filter { it.isNotBlank() } else emptyList()
            samplesFile.writeText((before + print.joinToString(",")).takeLast(MAX_SAMPLES).joinToString("\n") + "\n")
            val all = samplesFile.readLines().filter { it.isNotBlank() }.map { l -> WakeService.unit(l.split(",").map { it.toFloat() }.toFloatArray()) }
            if (all.size >= VOICE_SAMPLES) {
              val mean = FloatArray(all[0].size) { i -> all.sumOf { it[i].toDouble() }.toFloat() / all.size }
              File(wakeDir, "voice.emb").writeText(WakeService.unit(mean).joinToString(","))
            }
            promise.resolve(all.size)
          } finally {
            extractor.release()
          }
        } catch (e: CodedException) {
          promise.reject(e)
        } catch (e: Exception) {
          promise.reject("ERR_LISTEN", "That didn't work. Try again.", e)
        } finally {
          listening = false
          WakeService.release(context)
        }
      }
    }

    // Power or volume pressed 3 times opens the panel; on unless turned off.
    Function("setButtons") { on: Boolean ->
      val f = File(wakeDir, "buttons-off")
      if (on) f.delete() else f.apply { parentFile?.mkdirs() }.writeText("")
    }

    Function("forgetVoice") {
      samplesFile.delete()
      WakeService.personalFile(context.filesDir).delete()
      File(wakeDir, "voice.emb").delete()
    }

    // Android's "let it run in the background" question, so the wake word isn't stopped overnight.
    Function("askUnrestricted") {
      context.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${context.packageName}"))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    // ---- The floating panel ----

    // The keyboard's height in dp, or 0. Drawing behind the bars (see-through), Android no longer shrinks the window
    // for the keyboard nor tells React Native, so the panel asks while its box has focus and lifts itself.
    Function("keyboardHeight") {
      val activity = appContext.currentActivity ?: return@Function 0.0
      val insets = ViewCompat.getRootWindowInsets(activity.window.decorView) ?: return@Function 0.0
      insets.getInsets(WindowInsetsCompat.Type.ime()).bottom / activity.resources.displayMetrics.density.toDouble()
    }

    // See-through window, so the panel floats over the app that was open.
    Function("seeThrough") { on: Boolean ->
      val activity = appContext.currentActivity ?: return@Function false
      activity.runOnUiThread { PanelWindow.set(activity, on) }
      true
    }

    // The panel has drawn itself: show the window (kept invisible since the wake opened it, so the full app never
    // flashes first).
    Function("panelReady") {
      val activity = appContext.currentActivity ?: return@Function null
      activity.runOnUiThread { PanelWindow.reveal(activity) }
      null
    }

    // The screen's own corner radius in dp, so the edge glow follows this phone's corners (0 when unknown).
    Function("screenCorner") {
      val activity = appContext.currentActivity ?: return@Function 0.0
      if (Build.VERSION.SDK_INT < 31) return@Function 0.0
      val insets = activity.window.decorView.rootWindowInsets ?: return@Function 0.0
      val px = listOf(android.view.RoundedCorner.POSITION_BOTTOM_LEFT, android.view.RoundedCorner.POSITION_TOP_LEFT)
        .mapNotNull { insets.getRoundedCorner(it)?.radius }.maxOrNull() ?: 0
      px / activity.resources.displayMetrics.density.toDouble()
    }

    // Back to whatever was open, keeping FamilyAI as it was.
    Function("panelGone") {
      val activity = appContext.currentActivity ?: return@Function null
      activity.runOnUiThread { PanelWindow.gone(activity) }
      null
    }

    Function("toBack") {
      val activity = appContext.currentActivity ?: return@Function null
      activity.runOnUiThread { PanelWindow.leave(activity) }
      null
    }

    // Whether the link that opened the panel is FamilyAI's own, so it may listen.
    Function("panelMine") { time: String, given: String -> PanelKey.mine(PanelKey.get(context.filesDir), time, given) }

    // The panel never opens over the lock screen. True once the phone is unlocked; Talk on a
    // notice asks for the unlock itself, so the lock may still be on its way out for a moment. False: it stays locked.
    AsyncFunction("phoneUnlocked") { promise: Promise ->
      val main = android.os.Handler(android.os.Looper.getMainLooper())
      val until = android.os.SystemClock.elapsedRealtime() + 1_500
      val look = object : Runnable {
        override fun run() {
          if (!PhoneLock.locked(context)) return promise.resolve(true)
          if (android.os.SystemClock.elapsedRealtime() > until) return promise.resolve(false)
          main.postDelayed(this, 100)
        }
      }
      main.post(look)
    }

    AsyncFunction("downloadWake") { promise: Promise ->
      inBackground("the wake word", "The wake word file didn't download. Check your connection and try again.", promise) {
        wakeMarker.delete()
        fetch(wakePack, 0L, wakePack.bytes)
        wakeMarker.writeText("ok")
      }
    }

    // sensitivity: 0 lower, 1 normal, 2 higher. Call while FamilyAI is on screen (Android requires it).
    Function("wakeStart") { sensitivity: Int ->
      if (!wakeMarker.exists()) throw CodedException("ERR_NO_FILES", "Download the wake word file first.", null)
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
        throw CodedException("ERR_MIC", "FamilyAI needs the microphone for this.", null)
      }
      val threshold = when (sensitivity) { 0 -> 0.35f; 2 -> 0.15f; else -> 0.25f }
      WakeService.setWanted(context.filesDir, threshold) // so it comes back after a restart or being closed
      WakeService.start(context, threshold)
    }

    Function("wakeStop") {
      WakeService.setWanted(context.filesDir, null)
      context.stopService(Intent(context, WakeService::class.java))
    }

    Function("openOverlaySettings") {
      context.startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${context.packageName}"))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    AsyncFunction("download") { promise: Promise ->
      inBackground("the voice", "The voice files didn't download. Check your connection and try again.", promise) {
        download()
      }
    }

    Function("cancelDownload") { stopDownload() }

    AsyncFunction("deleteFiles") { promise: Promise ->
      worker.execute {
        WakeService.setWanted(context.filesDir, null)
        context.stopService(Intent(context, WakeService::class.java))
        synchronized(this@VoiceModule) {
          recognizer?.release(); recognizer = null
          tts?.release(); tts = null
          pronounce = null
        }
        dir.deleteRecursively()
        promise.resolve(null)
      }
    }

    // Resolves with the final text when the person lets go (stopListening), pauses, or after 30 seconds.
    AsyncFunction("listen") { promise: Promise ->
      if (!marker.exists()) throw CodedException("ERR_NO_FILES", "Download the voice files first.", null)
      if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
        throw CodedException("ERR_MIC", "FamilyAI needs the microphone for this.", null)
      }
      if (PhoneLock.away(context)) throw CodedException("ERR_LOCKED", "Unlock your phone first.", null)
      if (listening) throw CodedException("ERR_BUSY", "Already listening.", null)
      listening = true
      stopListening.set(false)
      cancelListening.set(false)
      WakeService.hold(context)
      ears.execute {
        try {
          promise.resolve(listenNow())
        } catch (e: Exception) {
          promise.reject("ERR_LISTEN", "Listening didn't work. Try again.", e)
        } finally {
          listening = false
          WakeService.release(context)
        }
      }
    }

    // C81: was the last spoken question in the owner's voice? "mine", "other" or "" (no voice print, too short).
    Function("lastVoice") { lastVoice }

    Function("stopListening") { stopListening.set(true) }
    Function("cancelListening") { cancelListening.set(true); stopListening.set(true) }

    // Resolves when the reply has been spoken, or stopped.
    AsyncFunction("speak") { text: String, voice: Int, speed: Double, promise: Promise ->
      if (!marker.exists()) throw CodedException("ERR_NO_FILES", "Download the voice files first.", null)
      hush() // stop anything already speaking
      mouth.execute {
        if (PhoneLock.away(context)) return@execute promise.resolve(true) // locked: the answer waits in the chat, unread
        stopSpeaking.set(false)
        WakeService.hold(context) // so it doesn't hear its own name in a reply
        // In Live, the owner talking over the reply stops it.
        val barge = if (BargeIn.enabled) BargeIn(context.filesDir) {
          hush()
          sendEvent("onBargeIn", emptyMap<String, Any>())
        }.also { it.start() } else null
        try {
          speakNow(text, voice.coerceIn(0, 7), speed.toFloat().coerceIn(0.7f, 1.4f))
          promise.resolve(stopSpeaking.get()) // true: cut off (stop, the speaker button, talking over it)
        } catch (e: Exception) {
          promise.reject("ERR_SPEAK", "The reply couldn't be spoken.", e)
        } finally {
          barge?.stop()
          WakeService.release(context)
        }
      }
    }

    Function("stopSpeaking") { hush() }

    OnDestroy {
      PanelWindow.onGone = null
      appContext.reactContext?.let { c -> runCatching { c.unregisterReceiver(screenOff) } }
      cancelDownload.set(true); cancelListening.set(true); stopListening.set(true); stopSpeaking.set(true)
      worker.shutdownNow(); ears.shutdownNow(); mouth.shutdownNow()
      synchronized(this@VoiceModule) {
        recognizer?.release(); recognizer = null
        tts?.release(); tts = null
      }
    }
  }

  // ---- Voice files ----

  /** At once, even while the connection is stalled. */
  private fun stopDownload() {
    cancelDownload.set(true)
    line?.let { open -> Thread { runCatching { open.disconnect() } }.start() }
  }

  private fun checkCancelled() {
    if (cancelDownload.get()) throw CodedException("ERR_CANCELLED", "Download cancelled.", null)
  }

  /** Runs a download, shown in the notification bar so it carries on and can be cancelled from other apps. */
  private fun inBackground(what: String, failed: String, promise: Promise, work: () -> Unit) {
    val ctx = context
    cancelDownload.set(false)
    DownloadService.onCancel = { stopDownload() }
    DownloadService.begin(ctx, what)
    worker.execute {
      try {
        work()
        DownloadService.end(ctx, "Downloaded $what")
        promise.resolve(null)
      } catch (e: CodedException) {
        DownloadService.end(ctx, if (e.code == "ERR_CANCELLED") null else "Couldn't download $what")
        promise.reject(e)
      } catch (e: Exception) {
        val stopped = cancelDownload.get() // cutting the connection shows up as an error too
        DownloadService.end(ctx, if (stopped) null else "Couldn't download $what")
        promise.reject(if (stopped) "ERR_CANCELLED" else "ERR_DOWNLOAD", failed, e)
      }
    }
  }

  private fun download() {
    dir.mkdirs()
    dir.listFiles()?.filter { it.name.startsWith("ready-") }?.forEach { it.delete() }
    var done = 0L
    for (pack in packs) done = fetch(pack, done, totalBytes)
    marker.writeText("ok")
    sendEvent("onProgress", mapOf("done" to totalBytes, "total" to totalBytes))
  }

  /** Downloads one pack, checks it and keeps only its named files. Returns the bytes done so far. */
  private fun fetch(pack: Pack, doneBefore: Long, total: Long): Long {
    dir.mkdirs()
    var done = doneBefore
    val part = File(context.cacheDir, "voice-download.part")
    part.delete()
    val digest = MessageDigest.getInstance("SHA-256")
    checkCancelled()
    val conn = URL(pack.url).openConnection() as HttpURLConnection
    line = conn
    conn.connectTimeout = 15000
    conn.readTimeout = 30000
    conn.instanceFollowRedirects = true
    try {
      if (conn.responseCode != 200) throw CodedException("ERR_DOWNLOAD", "The voice files didn't download. Try again later.", null)
      conn.inputStream.use { input ->
        part.outputStream().use { out ->
          val buf = ByteArray(1 shl 16)
          var lastSent = 0L
          while (true) {
            checkCancelled()
            val n = input.read(buf)
            if (n < 0) break
            out.write(buf, 0, n)
            digest.update(buf, 0, n)
            done += n
            if (done - lastSent > 512 * 1024) {
              lastSent = done
              sendEvent("onProgress", mapOf("done" to done, "total" to total))
              DownloadService.progress(context, done, total)
            }
          }
        }
      }
    } finally {
      line = null
      conn.disconnect()
    }
    val got = digest.digest().joinToString("") { "%02x".format(it) }
    if (got != pack.sha256) {
      part.delete()
      throw CodedException("ERR_CHECKSUM", "A voice file didn't match what was expected, so it wasn't used. Try again.", null)
    }
    val into = File(dir, pack.into).apply { mkdirs() }
    if (pack.keep.containsKey("")) {
      val target = File(into, pack.keep.getValue(""))
      target.delete()
      if (!part.renameTo(target)) { part.copyTo(target, overwrite = true); part.delete() }
    } else {
      extract(part, into, pack.keep)
      part.delete()
    }
    return done
  }

  /** Runs the wake model as plain speech-to-text on a voice sample and keeps the word pieces it heard, so it
   * listens for the name the way this person says it. Skips anything too short to be the name. */
  private fun learnSpelling(sound: FloatArray) {
    val wake = wakeDir
    val rec = OnlineRecognizer(null, OnlineRecognizerConfig(
      modelConfig = OnlineModelConfig(
        transducer = OnlineTransducerModelConfig(
          encoder = File(wake, "encoder.onnx").path,
          decoder = File(wake, "decoder.onnx").path,
          joiner = File(wake, "joiner.onnx").path,
        ),
        tokens = File(wake, "tokens.txt").path,
        numThreads = 1,
      ),
    ))
    try {
      val stream = rec.createStream()
      try {
        stream.acceptWaveform(sound, WakeService.RATE)
        stream.acceptWaveform(FloatArray(WakeService.RATE / 2), WakeService.RATE) // a little quiet after the name
        stream.inputFinished()
        while (rec.isReady(stream)) rec.decode(stream)
        // A piece that starts a word comes back with a leading space (or ▁): keep that mark, or the wake model
        // can't use the line. Anything not in its vocabulary is dropped.
        val vocab = WakeService.vocab(wake)
        val pieces = rec.getResult(stream).tokens.mapNotNull { t ->
          val bare = t.trim().removePrefix("\u2581")
          if (bare.isEmpty()) null else if (t.startsWith(" ") || t.startsWith("\u2581")) "\u2581$bare" else bare
        }
        if (pieces.size !in 3..16 || pieces.any { it !in vocab }) return
        val line = pieces.joinToString(" ")
        val file = WakeService.personalFile(context.filesDir)
        val known = (if (file.exists()) file.readLines().map { it.trim() } else emptyList()) + WakeService.KEYWORDS
        if (line !in known) file.appendText(line + "\n")
      } finally {
        stream.release()
      }
    } finally {
      rec.release()
    }
  }

  @android.annotation.SuppressLint("MissingPermission") // checked by the caller
  /** Records the name: the microphone starts at once (onReady and a buzz say "now"), stops shortly after the
   * voice ends, and keeps only the part that stands out from the room's own sound, so a noisy room is fine. Empty
   * when nothing stood out. */
  private fun recordName(maxMs: Int = 4000): FloatArray {
    val rate = WakeService.RATE
    val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    val audio = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, rate, AudioFormat.CHANNEL_IN_MONO,
      AudioFormat.ENCODING_PCM_16BIT, maxOf(min, rate))
    val frame = rate / 50 // 20 ms
    val total = rate * maxMs / 1000
    val out = ShortArray(total)
    var got = 0
    try {
      audio.startRecording()
      var spokeAt = -1
      var lastLoud = -1
      var quietFrames = 0
      while (got < total) {
        val n = audio.read(out, got, minOf(frame * 5, total - got))
        if (n <= 0) break
        if (got == 0) {
          sendEvent("onReady", mapOf<String, Any>())
          buzz()
        }
        got += n
        // Stop 0.8 s after the voice ends (judged against the first 0.3 s, the room before you speak).
        if (got > rate * 3 / 10) {
          val floor = rmsOf(out, 0, rate * 3 / 10).coerceAtLeast(0.002)
          val now = rmsOf(out, got - n, got)
          if (now > floor * 2.5 && now > 0.006) { if (spokeAt < 0) spokeAt = got; lastLoud = got; quietFrames = 0 }
          else if (spokeAt >= 0) quietFrames += n
          if (spokeAt >= 0 && got - spokeAt > rate / 4 && quietFrames > rate * 8 / 10) break
        }
      }
    } finally {
      runCatching { audio.stop() }
      audio.release()
    }
    if (got < frame * 10) return FloatArray(0)
    // Frame loudness; the quietest fifth is the room. Keep from just before the first voiced frame to just after the last.
    val levels = (0 until got / frame).map { rmsOf(out, it * frame, (it + 1) * frame) }
    val floor = levels.sorted()[levels.size / 5].coerceAtLeast(0.002)
    val voiced = levels.indices.filter { levels[it] > floor * 2.5 && levels[it] > 0.006 }
    if (voiced.size < 8) return FloatArray(0) // under 0.16 s standing out: not a word
    val from = maxOf(0, (voiced.first() - 10) * frame)
    val to = minOf(got, (voiced.last() + 12) * frame)
    return FloatArray(to - from) { out[from + it] / 32768.0f }
  }

  private fun rmsOf(a: ShortArray, from: Int, to: Int): Double {
    if (to <= from) return 0.0
    var sum = 0.0
    for (i in from until to) { val v = a[i] / 32768.0; sum += v * v }
    return kotlin.math.sqrt(sum / (to - from))
  }

  /** Unpacks only the named files, by exact path: nothing else in the archive is written. */
  private fun extract(archive: File, into: File, keep: Map<String, String>) {
    val found = mutableSetOf<String>()
    // Unpacking takes a while on a small phone: Cancel is looked for as the file is read.
    val source = object : FilterInputStream(FileInputStream(archive)) {
      override fun read(b: ByteArray, off: Int, len: Int): Int {
        checkCancelled()
        return super.read(b, off, len)
      }
    }
    TarArchiveInputStream(BZip2CompressorInputStream(BufferedInputStream(source))).use { tar ->
      while (true) {
        val entry = tar.nextEntry ?: break
        val name = keep[entry.name] ?: continue
        if (!entry.isFile) continue
        val tmp = File(into, "$name.part")
        tmp.outputStream().use { out -> tar.copyTo(out) }
        val target = File(into, name)
        target.delete()
        tmp.renameTo(target)
        found.add(entry.name)
      }
    }
    if (found.size != keep.size) throw CodedException("ERR_DOWNLOAD", "A voice file was incomplete. Try again.", null)
  }

  private fun sizeOf(f: File): Long = if (!f.exists()) 0L else f.walkBottomUp().filter { it.isFile }.sumOf { it.length() }

  // ---- Listening ----

  @Synchronized
  private fun recognizer(): OnlineRecognizer {
    recognizer?.let { return it }
    val stt = File(dir, "stt")
    val config = OnlineRecognizerConfig(
      modelConfig = OnlineModelConfig(
        transducer = OnlineTransducerModelConfig(
          encoder = File(stt, "encoder.onnx").path,
          decoder = File(stt, "decoder.onnx").path,
          joiner = File(stt, "joiner.onnx").path,
        ),
        tokens = File(stt, "tokens.txt").path,
        numThreads = 2,
      ),
      // Stop after a pause: 3 s of quiet once something was said, or 4 s if nothing was.
      endpointConfig = EndpointConfig(
        rule1 = EndpointRule(false, 4.0f, 0.0f),
        rule2 = EndpointRule(true, 3.0f, 0.0f), // 3 seconds of quiet after speech: done, and it's sent
        rule3 = EndpointRule(false, 0.0f, 30.0f),
      ),
      enableEndpoint = true,
    )
    return OnlineRecognizer(null, config).also { recognizer = it }
  }

  @android.annotation.SuppressLint("MissingPermission") // checked in listen()
  /** Listens until a pause. The microphone starts first and what's said is kept while the speech model loads, so
   * nothing is lost and "Listening" shows (onReady, with a short buzz) only once sound is really coming in. */
  private fun listenNow(): String {
    val rate = 16000
    val loading = java.util.concurrent.FutureTask { recognizer() }
    if (recognizer == null) Thread(loading, "familyai-stt-load").start() else loading.run()
    val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    val audio = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, rate, AudioFormat.CHANNEL_IN_MONO,
      AudioFormat.ENCODING_PCM_16BIT, maxOf(min, rate / 5 * 2))
    var rec: OnlineRecognizer? = null
    var stream: OnlineStream? = null
    val backlog = ArrayList<FloatArray>()
    val heard = ArrayList<FloatArray>() // C81: kept only to check the voice, then dropped
    val checkVoice = File(wakeDir, "voice.emb").exists() && File(wakeDir, "speaker.onnx").exists()
    lastVoice = ""
    var text = ""
    var ready = false
    fun feed(samples: FloatArray) {
      val r = rec ?: return
      val s = stream ?: return
      s.acceptWaveform(samples, rate)
      while (r.isReady(s)) r.decode(s)
    }
    fun attach() {
      rec = loading.get()
      stream = rec!!.createStream()
      backlog.forEach { feed(it) }
      backlog.clear()
    }
    try {
      audio.startRecording()
      val chunk = ShortArray(rate / 20) // 50 ms: often enough for the sound bars to follow the voice
      val started = System.currentTimeMillis()
      while (!stopListening.get() && System.currentTimeMillis() - started < 30000) {
        val n = audio.read(chunk, 0, chunk.size)
        if (n <= 0) continue
        if (!ready) {
          ready = true
          sendEvent("onReady", mapOf<String, Any>())
          buzz()
        }
        val samples = FloatArray(n) { chunk[it] / 32768.0f }
        if (checkVoice) heard.add(samples)
        sendEvent("onLevel", mapOf("level" to level(samples)))
        if (rec == null && loading.isDone) attach()
        if (rec == null) {
          backlog.add(samples)
          continue
        }
        feed(samples)
        val now = rec!!.getResult(stream!!).text.trim()
        if (now != text) {
          text = now
          sendEvent("onPartial", mapOf("text" to text))
        }
        if (rec!!.isEndpoint(stream!!)) break
      }
      audio.stop()
      if (cancelListening.get()) return ""
      if (rec == null) attach()
      // Let the model finish the last words: a short tail of silence, then the end of input.
      stream!!.acceptWaveform(FloatArray(rate * 3 / 10), rate)
      stream!!.inputFinished()
      while (rec!!.isReady(stream!!)) rec!!.decode(stream!!)
      text = rec!!.getResult(stream!!).text.trim()
      sendEvent("onPartial", mapOf("text" to text))
      if (checkVoice && text.isNotEmpty()) lastVoice = runCatching { whoseVoice(heard) }.getOrDefault("")
      return text
    } finally {
      runCatching { audio.release() }
      stream?.release()
    }
  }

  /** C81: compares a spoken question with the saved voice print. The sound is never kept. */
  private fun whoseVoice(parts: List<FloatArray>): String {
    val all = FloatArray(parts.sumOf { it.size })
    var at = 0
    for (p in parts) { p.copyInto(all, at); at += p.size }
    if (all.size < WakeService.RATE * 6 / 5) return "" // under 1.2 seconds: too short to tell
    val print = File(wakeDir, "voice.emb").readText().split(",").map { it.toFloat() }.toFloatArray()
    val extractor = WakeService.extractor(context.filesDir) ?: return ""
    try {
      val score = WakeService.cosine(WakeService.embed(extractor, all), print)
      WakeService.logEvent(context.filesDir, "question voice %.2f".format(score))
      return if (score >= QUESTION_MATCH) "mine" else "other"
    } finally {
      extractor.release()
    }
  }

  /** A short buzz: "speak now". */
  private fun buzz() {
    runCatching {
      val v = if (Build.VERSION.SDK_INT >= 31) {
        (context.getSystemService(android.content.Context.VIBRATOR_MANAGER_SERVICE) as android.os.VibratorManager).defaultVibrator
      } else {
        @Suppress("DEPRECATION") context.getSystemService(android.content.Context.VIBRATOR_SERVICE) as android.os.Vibrator
      }
      v.vibrate(android.os.VibrationEffect.createOneShot(40, android.os.VibrationEffect.DEFAULT_AMPLITUDE))
    }
  }

  /** Loudness of a chunk from 0 (silence, about -55 dB) to 1 (loud speech, about -12 dB). */
  private fun level(samples: FloatArray): Double {
    var sum = 0.0
    for (x in samples) sum += x * x
    val rms = kotlin.math.sqrt(sum / samples.size.coerceAtLeast(1))
    val db = 20 * kotlin.math.log10(rms.coerceAtLeast(1e-6))
    return ((db + 55) / 43).coerceIn(0.0, 1.0)
  }

  // ---- Speaking ----

  @Synchronized
  private fun tts(): OfflineTts {
    tts?.let { return it }
    val t = File(dir, "tts")
    pronounce().ensureFile()
    val config = OfflineTtsConfig(
      model = OfflineTtsModelConfig(
        kitten = OfflineTtsKittenModelConfig(
          model = File(t, "model.onnx").path,
          voices = File(t, "voices.bin").path,
          tokens = File(t, "tokens.txt").path,
          lexicon = "${File(t, "lexicon.txt").path},${File(t, "words.txt").path}",
        ),
        numThreads = 2,
      ),
      maxNumSentences = 1, // one sentence at a time, so speaking starts after the first
    )
    return OfflineTts(null, config).also { tts = it }
  }

  private fun speakNow(text: String, voice: Int, speed: Float) {
    // New unknown words: guess their sounds, then reload the voice with them (about 2 s, once per new word).
    if (pronounce().learn(text)) synchronized(this) { tts?.release(); tts = null }
    val engine = tts()
    val rate = engine.sampleRate()
    val min = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_FLOAT)
    val out = AudioTrack.Builder()
      .setAudioAttributes(AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_ASSISTANT)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
      .setAudioFormat(AudioFormat.Builder()
        .setEncoding(AudioFormat.ENCODING_PCM_FLOAT)
        .setSampleRate(rate)
        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
      .setBufferSizeInBytes(maxOf(min, rate * 4))
      .setTransferMode(AudioTrack.MODE_STREAM)
      .build()
    track = out
    var frames = 0L
    // Kitten turns everything it's given into one input for the model, which fails past about 500 sounds and
    // would make a long reply wait until all of it was made. So the reply goes in one sentence at a time: the next
    // sentence is made while the one before it plays.
    val queue = LinkedBlockingQueue<FloatArray>(8)
    val end = FloatArray(0)
    val maker = Thread {
      try {
        for (piece in Pronounce.pieces(text)) {
          if (stopSpeaking.get()) break
          engine.generateWithCallback(piece, voice, speed) { samples ->
            if (!stopSpeaking.get()) queue.put(samples.copyOf())
            if (stopSpeaking.get()) 0 else 1
          }
          // A short silence after each piece, longer at a full stop than at a comma.
          val pause = Pronounce.pauseAfter(piece)
          if (pause > 0 && !stopSpeaking.get()) queue.put(FloatArray(rate * pause / 1000))
        }
      } finally {
        queue.put(end)
      }
    }
    try {
      out.play()
      maker.start()
      while (true) {
        val samples = queue.poll(200, TimeUnit.MILLISECONDS) ?: if (stopSpeaking.get()) break else continue
        if (samples === end) break
        if (stopSpeaking.get()) continue // drain until the maker stops
        out.write(samples, 0, samples.size, AudioTrack.WRITE_BLOCKING)
        frames += samples.size
      }
      // Wait for what's queued to finish playing.
      val deadline = System.currentTimeMillis() + 2000 + frames * 1000 / rate
      while (!stopSpeaking.get() && out.playbackHeadPosition < frames && System.currentTimeMillis() < deadline) {
        Thread.sleep(50)
      }
    } finally {
      maker.join(10_000)
      track = null
      runCatching { out.stop() }
      out.release()
    }
  }
}
