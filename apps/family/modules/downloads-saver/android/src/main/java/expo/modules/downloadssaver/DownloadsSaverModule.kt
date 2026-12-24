package expo.modules.downloadssaver

import android.content.ContentValues
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.File

/**
 * Saves a file the app has downloaded into the phone's Downloads, in a folder of the app's own
 * (Downloads/FamilyOS), creating the folder the first time. Android 10 and newer: through
 * the system's Downloads collection, which needs no permission and no folder picker. Older Android:
 * straight to the folder, with the storage permission the app asks for first.
 */
class DownloadsSaverModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("DownloadsSaver")

    // True when saving needs the old storage permission (Android 9 and older).
    Function("needsStoragePermission") { Build.VERSION.SDK_INT < Build.VERSION_CODES.Q }

    AsyncFunction("save") { sourceUri: String, fileName: String, mimeType: String, folder: String ->
      val context = appContext.reactContext ?: throw CodedException("ERR_NO_CONTEXT", "The app isn't ready yet.", null)
      val source = Uri.parse(sourceUri)
      val resolver = context.contentResolver
      val type = mimeType.ifBlank { "application/octet-stream" }

      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
        val values = ContentValues().apply {
          put(MediaStore.Downloads.DISPLAY_NAME, fileName)
          put(MediaStore.Downloads.MIME_TYPE, type)
          put(MediaStore.Downloads.RELATIVE_PATH, "${Environment.DIRECTORY_DOWNLOADS}/$folder")
          put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val item = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
          ?: throw CodedException("ERR_SAVE", "The phone wouldn't make the file.", null)
        try {
          val output = resolver.openOutputStream(item) ?: throw CodedException("ERR_SAVE", "The phone wouldn't open the file.", null)
          output.use { out ->
            val input = resolver.openInputStream(source) ?: throw CodedException("ERR_SAVE", "The downloaded file is missing.", null)
            input.use { it.copyTo(out) }
          }
          values.clear()
          values.put(MediaStore.Downloads.IS_PENDING, 0)
          resolver.update(item, values, null, null)
        } catch (e: Exception) {
          resolver.delete(item, null, null) // no half-written file left behind
          throw e
        }
        // The name the phone gave it (it adds " (1)" when the name is taken).
        resolver.query(item, arrayOf(MediaStore.Downloads.DISPLAY_NAME), null, null, null)?.use { c ->
          if (c.moveToFirst()) return@AsyncFunction "${Environment.DIRECTORY_DOWNLOADS}/$folder/${c.getString(0)}"
        }
        return@AsyncFunction "${Environment.DIRECTORY_DOWNLOADS}/$folder/$fileName"
      }

      @Suppress("DEPRECATION")
      val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), folder)
      if (!dir.exists() && !dir.mkdirs()) throw CodedException("ERR_SAVE", "The folder couldn't be made.", null)
      val dot = fileName.lastIndexOf('.')
      val stem = if (dot > 0) fileName.substring(0, dot) else fileName
      val ext = if (dot > 0) fileName.substring(dot) else ""
      var target = File(dir, fileName)
      var n = 1
      while (target.exists()) target = File(dir, "$stem ($n)$ext").also { n++ }
      val input = resolver.openInputStream(source) ?: throw CodedException("ERR_SAVE", "The downloaded file is missing.", null)
      input.use { inp -> target.outputStream().use { inp.copyTo(it) } }
      MediaScannerConnection.scanFile(context, arrayOf(target.absolutePath), arrayOf(type), null)
      "${Environment.DIRECTORY_DOWNLOADS}/$folder/${target.name}"
    }
  }
}
