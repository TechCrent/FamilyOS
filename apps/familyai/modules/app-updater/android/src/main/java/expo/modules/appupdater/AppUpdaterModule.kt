package expo.modules.appupdater

import android.content.Context
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class UpdateFiles : FileProvider()

/** Updating the app from the family's own server: check, download, then Android installs. */
class AppUpdaterModule : Module() {
  private val context: Context
    get() = appContext.reactContext ?: throw CodedException("ERR_NO_CONTEXT", "The app isn't ready yet.", null)

  override fun definition() = ModuleDefinition {
    Name("AppUpdater")
    Events("change")

    OnCreate {
      Updates.listener = { sendEvent("change", it) }
      appContext.reactContext?.let { Updates.tidy(it) }
    }
    OnDestroy { Updates.listener = null }

    Function("installed") {
      val me = context.packageManager.getPackageInfo(context.packageName, 0)
      mapOf("code" to Updates.codeOf(me).toDouble(), "name" to (me.versionName ?: ""))
    }
    // Which kind of phone this is, so the server gives the file made for it. Empty when it is neither of ours.
    Function("abi") { Build.SUPPORTED_ABIS.firstOrNull { it == "arm64-v8a" || it == "armeabi-v7a" } ?: "" }
    Function("state") { Updates.state() }
    Function("start") { url: String, headers: Map<String, String>, size: Double, sha256: String, title: String, link: String ->
      Updates.start(context.applicationContext, Updates.Want(url, headers, size.toLong(), sha256, title, link))
    }
    Function("cancel") { Updates.cancel() }
    Function("canInstall") { Build.VERSION.SDK_INT < 26 || context.packageManager.canRequestPackageInstalls() }
    Function("allowInstalls") {
      if (Build.VERSION.SDK_INT >= 26) {
        open(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}")))
      }
    }
    Function("install") {
      val file = Updates.readyFile(context)
      if (file == null) false
      else {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.app-updates", file)
        // Android's own installer. "View" would ask "Open with" when another app on the phone opens app files too.
        @Suppress("DEPRECATION")
        val toInstaller = Intent(Intent.ACTION_INSTALL_PACKAGE).setData(uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        try {
          open(toInstaller)
        } catch (e: ActivityNotFoundException) {
          open(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        }
        true
      }
    }
    Function("tell") { title: String, text: String, link: String -> UpdateNotices.tell(context, title, text, link) }
  }

  private fun open(intent: Intent) {
    val from = appContext.currentActivity
    if (from != null) from.startActivity(intent) else context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
  }
}
