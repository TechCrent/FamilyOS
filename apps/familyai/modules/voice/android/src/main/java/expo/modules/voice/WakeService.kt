package expo.modules.voice

import android.Manifest
import android.app.Activity
import android.app.ActivityManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecordingConfiguration
import android.media.AudioRecord
import android.media.MediaRecorder
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.os.PowerManager
import android.provider.Settings
import androidx.core.content.ContextCompat
import com.k2fsa.sherpa.onnx.KeywordSpotter
import com.k2fsa.sherpa.onnx.KeywordSpotterConfig
import com.k2fsa.sherpa.onnx.OnlineModelConfig
import com.k2fsa.sherpa.onnx.OnlineTransducerModelConfig
import com.k2fsa.sherpa.onnx.SpeakerEmbeddingExtractor
import com.k2fsa.sherpa.onnx.SpeakerEmbeddingExtractorConfig
import java.io.File
import kotlin.math.sqrt

/**
 * FamilyAI stage 7d (ADR 0005 C30-C41): listens for "FamilyAI" on the phone, with sherpa-onnx keyword spotting.
 * A foreground service, so Android shows its ongoing notification (with Pause) the whole time it runs.
 * - Runs in its own small process (":wake"), so closing FamilyAI doesn't stop it; Android restarts it if it is
 *   killed, and it starts again after the phone restarts or FamilyAI is updated. It stays
 *   off only when turned off in Settings or paused from its notification.
 * - Off while the phone is locked or its screen is off: the microphone is let go and nothing is heard until it is
 *   unlocked. The service itself stays, because Android won't start one from the background.
 * - Nothing is recorded, kept or sent: sound goes only into the keyword spotter (and, when it hears the name, the
 *   voice check), held in memory for at most the last 2.5 seconds.
 * - Battery: sound is checked for loudness first; the keyword model runs only while someone may be speaking.
 * - Listens with the screen off too. Pauses while FamilyAI itself listens or speaks, and for 20 seconds after it
 *   hears the name.
 * - Learns the person: each voice sample adds the way the model hears them say the name; with 5 or more samples,
 *   the name counts only if the voice matches.
 */
class WakeService : Service() {

  companion object {
    const val ACTION_PAUSE = "expo.modules.voice.WAKE_PAUSE"
    const val ACTION_HOLD = "expo.modules.voice.WAKE_HOLD"
    const val ACTION_RELEASE = "expo.modules.voice.WAKE_RELEASE"
    const val ACTION_YIELD = "expo.modules.voice.WAKE_YIELD"
    private const val HOTWORD_SOURCE = 1999 // MediaRecorder.AudioSource.HOTWORD (hidden)
    const val EXTRA_THRESHOLD = "threshold"
    const val EXTRA_FROM_STARTER = "from_starter"
    private const val ONGOING = 7001
    private const val HEARD = 7002
    private const val RESTART = 7003
    const val RATE = 16000
    private const val QUIET_AFTER_MS = 20_000L
    /** How long after another recorder stops before listening again (it may only be pausing). */
    private const val GRACE_MS = 400L
    private const val HOLD_MAX_MS = 5 * 60_000L // a hold that was never released stops counting after this
    const val VOICE_MATCH = 0.40f // cosine; PC test: same voice 0.91+, another voice 0.29 at most

    // Each line: the word pieces of one way the model hears "FamilyAI". Tried on this model with computer voices at the
    // middle sensitivity: 70 of 90 clips woke it (64 with background noise); of 120 other clips only "Family eye
    // clinic" did. More spellings didn't help. Lines the model doesn't know are skipped (see [vocab]), and the person's
    // own voice samples add theirs (my-keywords.txt), which makes waking surer.
    private val FAMILY = listOf("\u2581FA M I LY", "\u2581FA M IL Y", "\u2581FA M I L Y",
      "\u2581F A M I LY", "\u2581F A M IL Y", "\u2581F A M I L Y")
    private val AI = listOf("\u2581A \u2581I", "\u2581A I")

    val KEYWORDS = FAMILY.flatMap { word -> AI.map { "$word $it" } }

    fun wakeDir(filesDir: File) = File(File(filesDir, "voice"), "wake")
    private fun wantedFile(filesDir: File) = File(wakeDir(filesDir), "on")
    fun personalFile(filesDir: File) = File(wakeDir(filesDir), "my-keywords.txt")

    /** The word pieces the wake model knows (first column of its tokens.txt). */
    fun vocab(wakeDir: File): Set<String> = runCatching {
      File(wakeDir, "tokens.txt").readLines().mapNotNull { it.trim().substringBeforeLast(" ").takeIf { t -> t.isNotEmpty() } }.toSet()
    }.getOrDefault(emptySet())
    fun samplesFile(filesDir: File) = File(wakeDir(filesDir), "voice-samples.txt")
    private fun eventsFile(filesDir: File) = File(wakeDir(filesDir), "events.txt")

    /** Turned on in Settings (with its threshold), or null when off or paused. */
    fun wanted(filesDir: File): Float? =
      runCatching { wantedFile(filesDir).takeIf { it.exists() }?.readText()?.trim()?.toFloat() }.getOrNull()

    fun setWanted(filesDir: File, threshold: Float?) {
      val f = wantedFile(filesDir)
      if (threshold == null) f.delete() else f.apply { parentFile?.mkdirs() }.writeText(threshold.toString())
    }

    /** Is the wake word listening? Works from any of FamilyAI's processes. */
    @Suppress("DEPRECATION")
    fun running(ctx: Context): Boolean {
      val am = ctx.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
      return runCatching {
        am.getRunningServices(50).any { it.service.className == WakeService::class.java.name && it.foreground }
      }.getOrDefault(false)
    }

    /** Starts it (when FamilyAI is on screen, or from the restart paths below). */
    fun start(ctx: Context, threshold: Float, fromStarter: Boolean = false) {
      ContextCompat.startForegroundService(ctx, Intent(ctx, WakeService::class.java)
        .putExtra(EXTRA_THRESHOLD, threshold).putExtra(EXTRA_FROM_STARTER, fromStarter))
    }

    /** FamilyAI is using the microphone or speaker itself: don't listen for the word meanwhile. */
    fun hold(ctx: Context) = send(ctx, ACTION_HOLD)
    fun release(ctx: Context) = send(ctx, ACTION_RELEASE)
    private fun send(ctx: Context, action: String) {
      if (!running(ctx)) return
      runCatching { ctx.startService(Intent(ctx, WakeService::class.java).setAction(action)) }
    }

    /** The last few times it heard the name, newest first: "<ms> heard" or "<ms> nomatch <score>". */
    fun events(filesDir: File): List<String> =
      runCatching { eventsFile(filesDir).readLines().filter { it.isNotBlank() }.takeLast(5).reversed() }.getOrDefault(emptyList())

    fun logEvent(filesDir: File, line: String) {
      runCatching {
        val f = eventsFile(filesDir)
        val kept = (if (f.exists()) f.readLines().filter { it.isNotBlank() } else emptyList()).takeLast(19)
        f.writeText((kept + "${System.currentTimeMillis()} $line").joinToString("\n") + "\n")
      }
    }

    /** The saved voice: its mean and each sample (unit vectors), or null. */
    fun savedVoice(filesDir: File): List<FloatArray>? {
      val f = File(wakeDir(filesDir), "voice.emb")
      if (!f.exists()) return null
      val mean = runCatching { f.readText().trim().split(",").map { it.toFloat() }.toFloatArray() }.getOrNull() ?: return null
      val each = runCatching {
        samplesFile(filesDir).readLines().filter { it.isNotBlank() }.map { l -> unit(l.split(",").map { it.toFloat() }.toFloatArray()) }
      }.getOrDefault(emptyList())
      return listOf(unit(mean)) + each
    }

    fun unit(v: FloatArray): FloatArray {
      val n = sqrt(v.fold(0f) { a, x -> a + x * x }).coerceAtLeast(1e-6f)
      return FloatArray(v.size) { v[it] / n }
    }

    fun cosine(a: FloatArray, b: FloatArray): Float {
      if (a.size != b.size) return 0f
      val ua = unit(a)
      val ub = unit(b)
      var s = 0f
      for (i in ua.indices) s += ua[i] * ub[i]
      return s
    }

    fun embed(extractor: SpeakerEmbeddingExtractor, samples: FloatArray): FloatArray {
      val s = extractor.createStream()
      try {
        s.acceptWaveform(samples, RATE)
        s.inputFinished()
        return extractor.compute(s)
      } finally {
        s.release()
      }
    }

    fun extractor(filesDir: File): SpeakerEmbeddingExtractor? {
      val model = File(wakeDir(filesDir), "speaker.onnx")
      if (!model.exists()) return null
      return SpeakerEmbeddingExtractor(null, SpeakerEmbeddingExtractorConfig(model = model.path, numThreads = 1))
    }

    /** Couldn't start in the background: pop up for a moment to start it, or ask with a notification. */
    fun startSomehow(ctx: Context) {
      if (Settings.canDrawOverlays(ctx)) {
        val ok = runCatching {
          ctx.startActivity(Intent(ctx, WakeStarter::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION))
        }.isSuccess
        if (ok) return
      }
      askToRestart(ctx)
    }

    fun askToRestart(ctx: Context) {
      val nm = ctx.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
      QuietChannels.make(nm, "familyai-listening", "Wake word", NotificationManager.IMPORTANCE_LOW)
      val open = PendingIntent.getActivity(ctx, 4, Intent(ctx, WakeStarter::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
      nm.notify(RESTART, Notices.builder(ctx, "familyai-listening")
        .setContentTitle("Tap to listen for \u201cFamilyAI\u201d again")
        .setContentText("Android stopped it.")
        .setAutoCancel(true)
        .setContentIntent(open)
        .build())
    }
  }

  @Volatile private var stop = false
  @Volatile var heardAt = 0L
  @Volatile private var holds = 0
  @Volatile private var heldSince = 0L
  private var thread: Thread? = null
  private var threshold = 0.25f

  override fun onBind(intent: Intent?): IBinder? = null

  // The power button pressed 3 times quickly opens the panel. Apps can't see the power button
  // itself, so this counts the screen going off and on: 3 changes within a moment.
  // Nothing happens when that leaves the phone locked.
  private val toggles = ArrayDeque<Long>()
  private val screen = object : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
      lookAtLock()
      if (i.action == Intent.ACTION_USER_PRESENT) return
      if (PhoneLock.locked(c)) return toggles.clear()
      if (File(wakeDir(filesDir), "buttons-off").exists()) return
      val now = android.os.SystemClock.elapsedRealtime()
      toggles.addLast(now)
      while (toggles.isNotEmpty() && now - toggles.first() > 1_800) toggles.removeFirst()
      if (toggles.size >= 3) {
        toggles.clear()
        summon()
      }
    }
  }

  // Locked, or the screen off. Android tells of each change; the listening loop also looks for itself every second.
  private val lockChanged = Object()
  @Volatile private var away = false

  private fun lookAtLock(): Boolean {
    val now = PhoneLock.away(this)
    synchronized(lockChanged) {
      if (now == away) return now
      away = now
      lockChanged.notifyAll()
    }
    if (thread != null) (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).notify(ONGOING, ongoing())
    return now
  }

  // Another app wants the microphone (a recorder, a call, a voice note): let go of it completely until that app
  // is done, then listen again.
  @Volatile private var mySession = 0
  @Volatile private var othersUntil = 0L
  @Volatile private var yieldToApp = false
  private var lastLog = 0L
  private val audioManager by lazy { getSystemService(AUDIO_SERVICE) as AudioManager }

  /** Someone else is recording: not us, and not another assistant's always-on wake word (Google's "Hey Google"
   * shows up as a HOTWORD recording; it isn't a reason to stop). An app Android has silenced counts too: it is
   * usually silenced because we hold the microphone, and it would otherwise record nothing. */
  private fun otherRecorderNow(configs: List<AudioRecordingConfiguration>) = configs.any {
    it.clientAudioSessionId != mySession && it.clientAudioSource != HOTWORD_SOURCE
  }

  private val others = object : AudioManager.AudioRecordingCallback() {
    override fun onRecordingConfigChanged(configs: MutableList<AudioRecordingConfiguration>) {
      if (otherRecorderNow(configs)) othersUntil = System.currentTimeMillis() + GRACE_MS
    }
  }

  /** Checked again each time, so it can never get stuck waiting: true while another app records, and for a
   * moment after it stops. */
  private fun othersRecording(): Boolean {
    if (yieldToApp) return true
    val now = System.currentTimeMillis()
    val active = runCatching { audioManager.activeRecordingConfigurations }.getOrDefault(emptyList())
    if (otherRecorderNow(active)) {
      if (now - lastLog > 10_000) {
        lastLog = now
        android.util.Log.i("FamilyWake", "others: " + active.joinToString { "s${it.clientAudioSessionId} src${it.clientAudioSource} sil${it.isClientSilenced}" } + " mine s$mySession")
      }
      othersUntil = now + GRACE_MS
      return true
    }
    return now < othersUntil
  }

  override fun onCreate() {
    super.onCreate()
    audioManager.registerAudioRecordingCallback(others, null)
    val f = android.content.IntentFilter().apply {
      addAction(Intent.ACTION_SCREEN_OFF)
      addAction(Intent.ACTION_SCREEN_ON)
      addAction(Intent.ACTION_USER_PRESENT)
    }
    ContextCompat.registerReceiver(this, screen, f, ContextCompat.RECEIVER_NOT_EXPORTED)
  }

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    when (intent?.action) {
      ACTION_PAUSE -> {
        setWanted(filesDir, null) // stays off until FamilyAI is opened again
        stop = true
        stopSelf()
        return START_NOT_STICKY
      }
      ACTION_HOLD -> {
        if (holds == 0) heldSince = System.currentTimeMillis()
        holds += 1
        return START_STICKY
      }
      ACTION_YIELD -> {
        // Only from FamilyAI's own accessibility service: a recording app is in front (or no longer).
        yieldToApp = intent.getBooleanExtra("on", false)
        if (thread == null) {
          stopSelf() // not listening anyway: don't start it just for this
          return START_NOT_STICKY
        }
        return START_STICKY
      }
      ACTION_RELEASE -> {
        holds = (holds - 1).coerceAtLeast(0)
        heardAt = 0L
        return START_STICKY
      }
    }
    // A fresh start, or Android restarting it after it was killed (no intent): only if it's still wanted.
    val saved = wanted(filesDir)
    if (intent == null && saved == null) {
      stopSelf()
      return START_NOT_STICKY
    }
    threshold = intent?.getFloatExtra(EXTRA_THRESHOLD, saved ?: 0.25f) ?: saved ?: 0.25f
    away = PhoneLock.away(this)
    val fromStarter = intent?.getBooleanExtra(EXTRA_FROM_STARTER, false) ?: false
    try {
      val n = ongoing()
      if (Build.VERSION.SDK_INT >= 30) startForeground(ONGOING, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
      else startForeground(ONGOING, n)
    } catch (e: Exception) {
      // Android may refuse the microphone to a service started in the background.
      stopSelf()
      if (fromStarter) askToRestart(this) else startSomehow(this)
      return START_NOT_STICKY
    }
    (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).cancel(RESTART)
    Status.refresh(this, listening = true)
    if (thread == null) {
      stop = false
      thread = Thread({ keepListening() }, "familyai-listening").also { it.start() }
    }
    return START_STICKY
  }

  override fun onDestroy() {
    stop = true
    synchronized(lockChanged) { lockChanged.notifyAll() }
    runCatching { unregisterReceiver(screen) }
    runCatching { audioManager.unregisterAudioRecordingCallback(others) }
    thread?.join(1500)
    thread = null
    Status.refresh(this, listening = false)
    super.onDestroy()
  }

  // --- notifications -------------------------------------------------------------------------------------------

  private fun channel(id: String, name: String, importance: Int) {
    val nm = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
    QuietChannels.make(nm, id, name, importance)
  }

  private fun openIntent(): Intent = Notices.talk(this)

  private fun ongoing(): Notification {
    channel("familyai-listening", "Wake word", NotificationManager.IMPORTANCE_LOW)
    val flags = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    val pause = PendingIntent.getService(this, 1, Intent(this, WakeService::class.java).setAction(ACTION_PAUSE), flags)
    val open = PendingIntent.getActivity(this, 2, openIntent(), flags)
    return Notices.builder(this, "familyai-listening")
      .setContentTitle(if (away) "Not listening while your phone is locked" else "Listening for \u201cFamilyAI\u201d")
      .setContentText("Only on this phone. Nothing is kept or sent until you say it.")
      .setOngoing(true)
      .setContentIntent(open)
      .addAction(Notices.talkAction(this, 5))
      .addAction(Notification.Action.Builder(null, "Pause", pause).build())
      .build()
  }

  private fun heard() {
    logEvent(filesDir, "heard")
    summon()
  }

  /** Opens the panel (or, without "Display over other apps", a Tap to talk notification). */
  @Suppress("DEPRECATION")
  private fun summon() {
    if (PhoneLock.locked(this)) return
    heardAt = System.currentTimeMillis()
    val power = getSystemService(POWER_SERVICE) as PowerManager
    if (!power.isInteractive) {
      // Three quick presses can end with the screen off on a phone that doesn't lock at once: light it again.
      runCatching {
        power.newWakeLock(PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP, "familyai:wake")
          .acquire(5_000)
      }
    }
    if (Settings.canDrawOverlays(this)) {
      if (runCatching { startActivity(openIntent()) }.isSuccess) return
    }
    channel("familyai-heard-quiet", "FamilyAI heard you", NotificationManager.IMPORTANCE_HIGH)
    val flags = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    val n = Notices.builder(this, "familyai-heard-quiet")
      .setContentTitle("Tap to talk to FamilyAI")
      .setAutoCancel(true)
      .setTimeoutAfter(QUIET_AFTER_MS)
      .setContentIntent(PendingIntent.getActivity(this, 3, openIntent(), flags))
      .build()
    (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).notify(HEARD, n)
  }

  // --- listening -----------------------------------------------------------------------------------------------

  private fun spotter(): KeywordSpotter {
    val wake = wakeDir(filesDir)
    // One line with a piece the model doesn't know makes it refuse the whole list and end this process, so every
    // learned line is checked first. Older learned lines lost their word-start marks; put them back where only the
    // marked piece exists, and drop a line that still doesn't fit.
    val vocab = vocab(wake)
    val mine = runCatching { personalFile(filesDir).readLines().map { it.trim() }.filter { it.isNotBlank() } }
      .getOrDefault(emptyList())
      .mapNotNull { line ->
        if (vocab.isEmpty()) return@mapNotNull line
        val fixed = line.split(" ").filter { it.isNotEmpty() }.map { p ->
          if (p in vocab) p else if ("\u2581$p" in vocab) "\u2581$p" else return@mapNotNull null
        }
        fixed.joinToString(" ").takeIf { fixed.size in 3..16 }
      }
    if (vocab.isNotEmpty()) runCatching { personalFile(filesDir).writeText(mine.joinToString("") { "$it\n" }) }
    // The person's own ways of saying it count for more and trigger more easily than the general spellings.
    val own = (threshold - 0.1f).coerceAtLeast(0.08f)
    val lines0 = KEYWORDS.filter { k -> vocab.isEmpty() || k.split(" ").all { it in vocab } }.map { "$it @NAME" } +
      mine.filter { it !in KEYWORDS }.distinct().map { "$it :2.0 #%.2f @MINE".format(java.util.Locale.ROOT, own) }
    val words = File(wake, "keywords.txt").apply { writeText(lines0.joinToString("\n") + "\n") }
    val config = KeywordSpotterConfig(
      modelConfig = OnlineModelConfig(
        transducer = OnlineTransducerModelConfig(
          encoder = File(wake, "encoder.onnx").path,
          decoder = File(wake, "decoder.onnx").path,
          joiner = File(wake, "joiner.onnx").path,
        ),
        tokens = File(wake, "tokens.txt").path,
        numThreads = 1,
      ),
      keywordsFile = words.path,
      keywordsThreshold = threshold,
    )
    return KeywordSpotter(null, config)
  }

  /** Listens until stopped; if something goes wrong (the microphone is taken away, a Bluetooth switch), it starts
   * again after a moment instead of going quiet. */
  private fun keepListening() {
    try {
      while (!stop) {
        if (lookAtLock()) {
          runCatching { synchronized(lockChanged) { if (away) lockChanged.wait(5_000) } }
          continue
        }
        if (othersRecording()) {
          runCatching { Thread.sleep(150) }
          continue
        }
        // After handing the microphone over (the panel, a recorder), pick it up again at once; wait a moment only
        // after a real failure.
        val handedOver = runCatching { loop() }.getOrDefault(false)
        if (!stop && !handedOver) runCatching { Thread.sleep(2_000) }
      }
    } finally {
      kwsCache?.release(); kwsCache = null
      checkerCache?.release(); checkerCache = null
    }
  }

  // The models stay loaded between handovers, so listening resumes the moment the microphone is free; they are
  // loaded again only when what they use changes (new spellings, a new sensitivity, a new voice).
  private var kwsCache: KeywordSpotter? = null
  private var kwsKey = ""
  private var checkerCache: SpeakerEmbeddingExtractor? = null
  private var checkerKey = ""

  private fun cachedSpotter(): KeywordSpotter {
    val key = "$threshold|" + runCatching { personalFile(filesDir).readText().hashCode() }.getOrDefault(0)
    kwsCache?.let { if (key == kwsKey) return it }
    kwsCache?.release()
    val k = spotter()
    kwsCache = k
    kwsKey = "$threshold|" + runCatching { personalFile(filesDir).readText().hashCode() }.getOrDefault(0)
    return k
  }

  private fun cachedChecker(): SpeakerEmbeddingExtractor? {
    val f = File(wakeDir(filesDir), "voice.emb")
    val key = if (f.exists()) "${f.lastModified()}|${f.length()}" else ""
    if (key == checkerKey) return checkerCache
    checkerCache?.release(); checkerCache = null
    checkerKey = key
    if (key.isNotEmpty()) checkerCache = extractor(filesDir)
    return checkerCache
  }

  private fun held(): Boolean {
    if (holds > 0 && System.currentTimeMillis() - heldSince > HOLD_MAX_MS) holds = 0
    return holds > 0
  }

  @android.annotation.SuppressLint("MissingPermission")
  /** True when it stopped to hand the microphone to someone else, or because the phone was locked. */
  private fun loop(): Boolean {
    if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
      stop = true
      stopSelf()
      return false
    }
    val kws = cachedSpotter()
    val voice = savedVoice(filesDir)
    val checker = if (voice != null) cachedChecker() else null
    var stream = kws.createStream()
    val min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
    val audio = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
      AudioFormat.ENCODING_PCM_16BIT, maxOf(min, RATE))
    val chunk = ShortArray(RATE / 5) // 200 ms: fewer wake-ups for the processor
    val ring = Ring(RATE * 5 / 2) // the last 2.5 s, for the voice check
    val pre = Ring(RATE * 3 / 5) // 0.6 s before sound starts, so the start of the name isn't lost
    var floor = 0.002f // background loudness, learned as it goes
    var openUntil = 0L
    var recording = false
    var failures = 0
    try {
      if (audio.state != AudioRecord.STATE_INITIALIZED) return false
      mySession = audio.audioSessionId
      var checked = 0L
      while (!stop) {
        val t = System.currentTimeMillis()
        if (away) return true
        if (yieldToApp || t < othersUntil || t - checked > 1_000) {
          checked = t
          if (lookAtLock()) return true
          if (othersRecording()) return true // hand the microphone over: released below, picked up again afterwards
        }
        if (heardAt > 0 && System.currentTimeMillis() - heardAt > QUIET_AFTER_MS) heardAt = 0
        if (held() || heardAt > 0) {
          if (recording) {
            audio.stop()
            recording = false
            stream.release()
            stream = kws.createStream()
            ring.clear()
            pre.clear()
          }
          Thread.sleep(150)
          continue
        }
        if (!recording) {
          audio.startRecording()
          recording = true
        }
        val n = audio.read(chunk, 0, chunk.size)
        if (n <= 0) {
          // The microphone went away (an error, a Bluetooth switch): start over with a new one.
          if (++failures >= 5) return false
          Thread.sleep(200)
          continue
        }
        failures = 0
        val samples = FloatArray(n) { chunk[it] / 32768.0f }
        val loud = rms(samples)
        val now = System.currentTimeMillis()
        // Loudness gate: the keyword model runs only around sound clearly above the room's background.
        if (loud > maxOf(floor * 2f, 0.004f)) { // 2x the room: in a noisy room the name is often only a little louder
          if (now > openUntil) stream.acceptWaveform(pre.all(), RATE) // just opened: the moment before, too
          openUntil = now + 1200
        } else {
          floor = floor * 0.95f + loud * 0.05f
        }
        ring.add(samples)
        if (now > openUntil) {
          pre.add(samples)
          continue
        }
        stream.acceptWaveform(samples, RATE)
        while (kws.isReady(stream)) {
          kws.decode(stream)
          val word = kws.getResult(stream).keyword
          if (word.isNotBlank()) {
            kws.reset(stream)
            if (voice == null || checker == null) {
              heard()
            } else {
              val print = embed(checker, ring.all())
              val score = voice.maxOf { cosine(print, it) }
              if (score >= VOICE_MATCH) heard() else logEvent(filesDir, "nomatch %.2f".format(score))
            }
            ring.clear()
            break
          }
        }
      }
    } finally {
      if (recording) runCatching { audio.stop() }
      audio.release()
      stream.release()
    }
    return false
  }

  private fun rms(x: FloatArray): Float {
    var s = 0f
    for (v in x) s += v * v
    return sqrt(s / x.size.coerceAtLeast(1))
  }

  /** A fixed-size window of the most recent sound, in memory only. */
  private class Ring(private val size: Int) {
    private val buf = FloatArray(size)
    private var end = 0
    private var filled = 0
    fun add(x: FloatArray) {
      for (v in x) {
        buf[end] = v
        end = (end + 1) % size
      }
      filled = minOf(size, filled + x.size)
    }
    fun all(): FloatArray = FloatArray(filled) { buf[(end - filled + it + size) % size] }
    fun clear() {
      filled = 0
      buf.fill(0f)
    }
  }
}

/** Starts the wake word after the phone restarts or FamilyAI is updated, if it was on. */
class WakeBoot : BroadcastReceiver() {
  override fun onReceive(ctx: Context, intent: Intent) {
    Status.reset(ctx)
    val threshold = WakeService.wanted(ctx.filesDir) ?: return
    if (WakeService.running(ctx)) return
    runCatching { WakeService.start(ctx, threshold) }.onFailure { WakeService.startSomehow(ctx) }
  }
}

/** An invisible screen that shows for a moment only to start the wake word, as Android allows that only while
 * FamilyAI is on screen. */
class WakeStarter : Activity() {
  override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    WakeService.wanted(filesDir)?.let { t -> runCatching { WakeService.start(this, t, fromStarter = true) } }
    finish()
    @Suppress("DEPRECATION") overridePendingTransition(0, 0)
  }
}
