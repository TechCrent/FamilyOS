package expo.modules.vaultpdf

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.pdf.PdfRenderer
import android.net.Uri
import android.os.ParcelFileDescriptor
import expo.modules.kotlin.exception.CodedException
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.io.File
import java.io.FileOutputStream

/**
 * Reads a PDF the vault has decrypted into the app's private cache: counts its pages and draws one
 * page at a time to a PNG there. Nothing leaves the app; the caller deletes the files when done.
 */
class VaultPdfModule : Module() {
  private fun localFile(uri: String): File {
    val path = Uri.parse(uri).path ?: throw CodedException("ERR_PDF", "That file isn't on this phone.", null)
    return File(path)
  }

  private fun <T> withRenderer(uri: String, block: (PdfRenderer) -> T): T {
    val fd = ParcelFileDescriptor.open(localFile(uri), ParcelFileDescriptor.MODE_READ_ONLY)
    try {
      val renderer = try {
        PdfRenderer(fd)
      } catch (e: SecurityException) {
        throw CodedException("ERR_PDF_LOCKED", "This PDF has its own password, so it can't be shown here. Save it to open it elsewhere.", e)
      } catch (e: Exception) {
        throw CodedException("ERR_PDF", "This PDF couldn't be read.", e)
      }
      return renderer.use(block)
    } finally {
      fd.close()
    }
  }

  override fun definition() = ModuleDefinition {
    Name("VaultPdf")

    AsyncFunction("pageCount") { uri: String -> withRenderer(uri) { it.pageCount } }

    AsyncFunction("renderPage") { uri: String, index: Int, width: Int, outUri: String ->
      withRenderer(uri) { renderer ->
        if (index < 0 || index >= renderer.pageCount) throw CodedException("ERR_PDF", "That page doesn't exist.", null)
        renderer.openPage(index).use { page ->
          val w = width.coerceIn(200, 2400)
          val h = (w.toDouble() * page.height / page.width).toInt().coerceAtLeast(1)
          val bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
          try {
            bitmap.eraseColor(Color.WHITE)
            page.render(bitmap, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY)
            FileOutputStream(localFile(outUri)).use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
          } finally {
            bitmap.recycle()
          }
          mapOf("width" to w, "height" to h)
        }
      }
    }
  }
}
