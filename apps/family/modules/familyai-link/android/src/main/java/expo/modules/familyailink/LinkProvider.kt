package expo.modules.familyailink

import android.content.ContentProvider
import android.content.ContentValues
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.os.Binder
import android.os.Bundle
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/**
 * The link service the FamilyAI app asks (ADR 0005, C2). Two questions only:
 *   "status": is the family app signed in on this phone (an auto-lock counts as signed in)?
 *   "code":   a one-time, 60-second link code for this family session, with this phone's device id.
 * Android doesn't apply a provider's permissions to call(), so each call checks the caller itself: it must hold
 * the signature permission and be signed with the same key as the family app.
 */
class LinkProvider : ContentProvider() {
  override fun onCreate() = true

  override fun call(method: String, arg: String?, extras: Bundle?): Bundle {
    val context = context ?: return error("not_ready")
    if (!callerIsOurs()) return error("not_allowed")
    val prefs = LinkStore.prefs(context)
    val apiBase = prefs.getString(LinkStore.API_BASE, null)
    val secret = prefs.getString(LinkStore.SECRET, null)
    val deviceId = prefs.getString(LinkStore.DEVICE_ID, null)
    val signedIn = !apiBase.isNullOrEmpty() && !secret.isNullOrEmpty() && !deviceId.isNullOrEmpty()
    return when (method) {
      "status" -> Bundle().apply { putBoolean("signed_in", signedIn) }
      "code" -> if (!signedIn) Bundle().apply { putBoolean("signed_in", false) } else requestCode(apiBase!!, secret!!, deviceId!!)
      else -> error("unknown")
    }
  }

  private fun callerIsOurs(): Boolean {
    val context = context ?: return false
    val uid = Binder.getCallingUid()
    if (context.checkCallingPermission(PERMISSION) != PackageManager.PERMISSION_GRANTED) return false
    val pm = context.packageManager
    val packages = pm.getPackagesForUid(uid) ?: return false
    return packages.any { pm.checkSignatures(it, context.packageName) == PackageManager.SIGNATURE_MATCH }
  }

  private fun requestCode(apiBase: String, secret: String, deviceId: String): Bundle {
    val conn = (URL("$apiBase/auth/familyai/link-code/").openConnection() as HttpURLConnection)
    return try {
      conn.requestMethod = "POST"
      conn.connectTimeout = 10_000
      conn.readTimeout = 10_000
      conn.doOutput = true
      conn.setRequestProperty("Content-Type", "application/json")
      conn.setRequestProperty("X-FamilyAI-Link-Secret", secret)
      conn.outputStream.use { it.write("{}".toByteArray()) }
      val status = conn.responseCode
      if (status == 401 || status == 403) {
        // The family session has ended (signed out elsewhere, phone removed): forget the secret.
        LinkStore.forgetRefused(context!!, secret)
        return Bundle().apply { putBoolean("signed_in", false) }
      }
      if (status !in 200..299) return error("server_$status")
      val body = conn.inputStream.bufferedReader().use { it.readText() }
      val code = JSONObject(body).getString("code")
      Bundle().apply {
        putBoolean("signed_in", true)
        putString("code", code)
        putString("device_id", deviceId)
        putString("api_base", apiBase)
      }
    } catch (e: Exception) {
      error("network")
    } finally {
      conn.disconnect()
    }
  }

  private fun error(reason: String) = Bundle().apply { putString("error", reason) }

  // Not a data provider: everything goes through call().
  override fun query(uri: Uri, p: Array<out String>?, s: String?, a: Array<out String>?, o: String?): Cursor? = null
  override fun getType(uri: Uri): String? = null
  override fun insert(uri: Uri, values: ContentValues?): Uri? = null
  override fun delete(uri: Uri, s: String?, a: Array<out String>?) = 0
  override fun update(uri: Uri, v: ContentValues?, s: String?, a: Array<out String>?) = 0

  companion object {
    const val PERMISSION = "com.familyos.permission.FAMILYAI_LINK"
  }
}
