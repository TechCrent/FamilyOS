package expo.modules.phoneactions

import android.content.Context
import android.os.Handler
import android.os.HandlerThread
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * The last 24 hours of the chosen apps' notifications, on this phone only: one file encrypted with a key that never
 * leaves Android's keystore, outside backups. Turning the switch off, or unlinking, deletes it.
 */
object NotificationStore {
  private const val PREFS = "familyai.notifications"
  private const val KEY = "familyai.notifications"
  private const val SAVE_AFTER_MS = 5000L

  private var items: List<NotificationRules.Item>? = null
  private val saver by lazy { Handler(HandlerThread("notifications").apply { start() }.looper) }

  private fun prefs(c: Context) = c.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
  private fun file(c: Context) = File(c.noBackupFilesDir, "notifications.bin")

  fun enabled(c: Context) = prefs(c).getBoolean("on", false)
  fun chosen(c: Context): Set<String> = prefs(c).getStringSet("apps", null)?.toSet() ?: emptySet()
  /** False until the person (or the suggestions) first chose apps. */
  fun hasChosen(c: Context) = prefs(c).contains("apps")

  @Synchronized fun setPrefs(c: Context, on: Boolean, apps: List<String>) {
    prefs(c).edit().putBoolean("on", on).putStringSet("apps", apps.filterNot { NotificationRules.neverRead(it) }.toSet()).commit()
    if (on) add(c, emptyList()) else wipe(c)  // an app taken off the list is forgotten at once
  }

  @Synchronized fun clear(c: Context) {
    prefs(c).edit().clear().commit()
    wipe(c)
  }

  private fun wipe(c: Context) {
    saver.removeCallbacksAndMessages(null)
    items = emptyList()
    file(c).delete()
  }

  @Synchronized fun add(c: Context, fresh: List<NotificationRules.Item>) {
    if (!enabled(c)) return
    items = NotificationRules.merge(fresh + load(c), chosen(c), System.currentTimeMillis())
    val app = c.applicationContext
    // Busy chats post many at once: written together a few seconds later.
    saver.removeCallbacksAndMessages(null)
    saver.postDelayed({ save(app) }, SAVE_AFTER_MS)
  }

  @Synchronized fun read(c: Context): List<NotificationRules.Item> =
    if (enabled(c)) NotificationRules.merge(load(c), chosen(c), System.currentTimeMillis()) else emptyList()

  private fun key(): SecretKey {
    val ks = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    (ks.getKey(KEY, null) as? SecretKey)?.let { return it }
    return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
      init(KeyGenParameterSpec.Builder(KEY, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
        .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
    }.generateKey()
  }

  private fun load(c: Context): List<NotificationRules.Item> {
    items?.let { return it }
    val f = file(c)
    val found = try {
      if (!f.exists()) emptyList() else {
        val raw = f.readBytes()
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, raw, 0, 12))
        val all = JSONArray(String(cipher.doFinal(raw, 12, raw.size - 12)))
        (0 until all.length()).map { i ->
          val o = all.getJSONObject(i)
          NotificationRules.Item(o.getString("p"), o.getString("a"), o.getString("w"), o.getString("t"), o.getLong("at"))
        }
      }
    } catch (e: Exception) {
      f.delete()  // unreadable (the key is gone): start again
      emptyList()
    }
    items = found
    return found
  }

  @Synchronized private fun save(c: Context) {
    if (!enabled(c)) return
    try {
      // Also drops what has passed 24 hours.
      val now = NotificationRules.merge(load(c), chosen(c), System.currentTimeMillis()).also { items = it }
      val all = JSONArray()
      now.forEach { all.put(JSONObject().put("p", it.pkg).put("a", it.app).put("w", it.who).put("t", it.text).put("at", it.at)) }
      val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
      val tmp = File(c.noBackupFilesDir, "notifications.tmp")
      tmp.writeBytes(cipher.iv + cipher.doFinal(all.toString().toByteArray()))
      tmp.renameTo(file(c))
    } catch (e: Exception) {
      // Kept in memory only, then.
    }
  }
}
