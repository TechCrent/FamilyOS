package expo.modules.appupdater

import android.content.Context
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Downloads one new version of this app into the app's own cache. A dropped download carries on where it stopped.
 * Nothing is offered to Android's installer unless it is exactly the file the server named, for this same app, newer
 * than the one installed, and signed with the same key.
 */
object Updates {
  class Want(val url: String, val headers: Map<String, String>, val size: Long, val sha256: String, val title: String, val link: String)

  private class Stop(val why: String) : Exception()

  private const val TIMEOUT_MS = 30_000
  private const val TELL_EVERY_MS = 250L
  private const val OLD_PART_MS = 7L * 24 * 3600 * 1000

  var listener: ((Map<String, Any>) -> Unit)? = null
  private val main = Handler(Looper.getMainLooper())
  @Volatile private var phase = "idle"
  @Volatile private var done = 0L
  @Volatile private var want: Want? = null
  @Volatile private var why = ""
  @Volatile private var run = 0
  @Volatile private var line: HttpURLConnection? = null
  private var app: Context? = null

  fun state(): Map<String, Any> = mapOf("phase" to phase, "done" to done.toDouble(), "total" to (want?.size ?: 0L).toDouble(),
    "sha256" to (want?.sha256 ?: ""), "why" to why)

  private fun say() {
    val now = state()
    main.post { listener?.invoke(now) }
  }

  private fun folder(ctx: Context) = File(ctx.cacheDir, "updates").apply { mkdirs() }
  private fun finished(ctx: Context, w: Want) = File(folder(ctx), "${w.sha256}.apk")

  fun readyFile(ctx: Context): File? = want?.takeIf { phase == "ready" }?.let { finished(ctx, it) }?.takeIf { it.isFile }

  /** Files for a version already installed, and downloads given up on a week ago. */
  fun tidy(ctx: Context) {
    if (phase != "idle") return
    val installed = codeOf(ctx.packageManager.getPackageInfo(ctx.packageName, 0))
    for (f in folder(ctx).listFiles().orEmpty()) {
      val finished = f.name.endsWith(".apk")
      val code = if (finished) ctx.packageManager.getPackageArchiveInfo(f.path, 0)?.let { codeOf(it) } ?: 0L else 0L
      if (if (finished) code <= installed else System.currentTimeMillis() - f.lastModified() > OLD_PART_MS) f.delete()
    }
  }

  @Synchronized
  fun start(ctx: Context, w: Want) {
    if (phase == "downloading") return
    require(w.sha256.matches(Regex("[0-9a-f]{64}"))) { "That update can't be checked." }
    val mine = ++run
    app = ctx
    want = w
    phase = "downloading"
    done = 0
    why = ""
    say()
    UpdateService.begin(ctx, w)
    Thread({ work(ctx, w, mine) }, "app-update").start()
  }

  @Synchronized
  fun cancel() {
    if (phase != "downloading") return
    run++
    phase = "idle"
    done = 0
    say()
    app?.let { UpdateService.end(it, null) }
    line?.let { open -> Thread { runCatching { open.disconnect() } }.start() } // a slow network would hold it for a while
  }

  @Synchronized
  private fun finish(ctx: Context, mine: Int, now: String, reason: String) {
    if (mine != run) return // cancelled, and already said so
    phase = now
    why = reason
    say()
    UpdateService.end(ctx, now)
  }

  private fun work(ctx: Context, w: Want, mine: Int) {
    val target = finished(ctx, w)
    try {
      if (!target.isFile || target.length() != w.size) {
        folder(ctx).listFiles().orEmpty().filter { !it.name.startsWith(w.sha256) }.forEach { it.delete() } // an older one
        download(ctx, w, mine, target)
      }
      if (mine != run) return finish(ctx, mine, "idle", "")
      if (!isRight(ctx, target, w)) {
        target.delete()
        throw Stop("wrong")
      }
      done = w.size
      finish(ctx, mine, "ready", "")
    } catch (e: Stop) {
      finish(ctx, mine, "failed", e.why)
    } catch (e: IOException) {
      finish(ctx, mine, "failed", if (folder(ctx).usableSpace < w.size - done) "space" else "network")
    } catch (e: Exception) {
      finish(ctx, mine, "failed", "network")
    }
  }

  private fun download(ctx: Context, w: Want, mine: Int, target: File) {
    val part = File(folder(ctx), "${w.sha256}.part")
    if (part.length() > w.size) part.delete()
    if (folder(ctx).usableSpace < w.size - part.length()) throw Stop("space")
    if (part.length() < w.size) {
      val from = part.length()
      val http = URL(w.url).openConnection() as HttpURLConnection
      line = http
      try {
        http.connectTimeout = TIMEOUT_MS
        http.readTimeout = TIMEOUT_MS
        http.instanceFollowRedirects = false // the sign-in goes to our own server only
        w.headers.forEach { (k, v) -> http.setRequestProperty(k, v) }
        http.setRequestProperty("Accept-Encoding", "identity")
        if (from > 0) http.setRequestProperty("Range", "bytes=$from-")
        val carryOn = when (http.responseCode) {
          206 -> http.getHeaderField("Content-Range")?.startsWith("bytes $from-") == true
          200 -> false
          401, 403 -> throw Stop("refused")
          404, 416 -> { if (mine == run) part.delete(); throw Stop("gone") }
          503 -> throw Stop("paused")
          else -> throw Stop("network")
        }
        if (mine != run) return // cancelled while it waited: the file may already be another download's
        if (http.responseCode == 206 && !carryOn) { part.delete(); throw Stop("network") }
        done = if (carryOn) from else 0
        FileOutputStream(part, carryOn).use { out ->
          http.inputStream.use { copy(ctx, w, mine, it, out) }
        }
      } finally {
        if (line === http) line = null
        http.disconnect()
      }
    }
    if (mine != run) return
    if (part.length() != w.size) throw Stop("network")
    if (sha256(part) != w.sha256) { part.delete(); throw Stop("gone") } // a newer version came out meanwhile
    if (!part.renameTo(target)) throw Stop("space")
  }

  private fun copy(ctx: Context, w: Want, mine: Int, from: java.io.InputStream, out: FileOutputStream) {
    val buffer = ByteArray(64 * 1024)
    var told = 0L
    while (mine == run) {
      val n = from.read(buffer)
      if (n < 0 || mine != run) return
      if (done + n > w.size) throw Stop("gone")
      out.write(buffer, 0, n)
      done += n
      val now = System.currentTimeMillis()
      if (now - told >= TELL_EVERY_MS) {
        told = now
        say()
        UpdateService.progress(ctx, done, w.size)
      }
    }
  }

  private fun sha256(file: File): String {
    val digest = MessageDigest.getInstance("SHA-256")
    file.inputStream().use { input ->
      val buffer = ByteArray(64 * 1024)
      while (true) {
        val n = input.read(buffer)
        if (n < 0) break
        digest.update(buffer, 0, n)
      }
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
  }

  // ---------------------------------------------------------------- is it really this app's next version

  @Suppress("DEPRECATION")
  fun codeOf(p: PackageInfo): Long = if (Build.VERSION.SDK_INT >= 28) p.longVersionCode else p.versionCode.toLong()

  @Suppress("DEPRECATION")
  private fun isRight(ctx: Context, file: File, w: Want): Boolean {
    if (file.length() != w.size || sha256(file) != w.sha256) return false
    val pm = ctx.packageManager
    val flag = signingFlag()
    val me = pm.getPackageInfo(ctx.packageName, flag)
    val next = pm.getPackageArchiveInfo(file.path, flag) ?: return false
    val mine = signers(me)
    var theirs = signers(next)
    if (theirs.isEmpty()) theirs = oldSigners(pm.getPackageArchiveInfo(file.path, PackageManager.GET_SIGNATURES)) // some Android 9 phones
    return next.packageName == ctx.packageName && codeOf(next) > codeOf(me) && mine.isNotEmpty() && theirs == mine
  }

  @Suppress("DEPRECATION")
  private fun signingFlag() = if (Build.VERSION.SDK_INT >= 28) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES

  private fun signers(p: PackageInfo): Set<String> =
    if (Build.VERSION.SDK_INT >= 28) p.signingInfo?.apkContentsSigners.orEmpty().map { it.toCharsString() }.toSet() else oldSigners(p)

  @Suppress("DEPRECATION")
  private fun oldSigners(p: PackageInfo?): Set<String> = p?.signatures.orEmpty().map { it.toCharsString() }.toSet()
}
