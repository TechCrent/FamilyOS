package expo.modules.voice

import java.io.File
import java.nio.file.Files
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class PanelKeyTest {
  private val key = "0123456789abcdef0123456789abcdef"
  private fun dir(): File = Files.createTempDirectory("panel").toFile()

  @Test fun theKeyIsMadeOnceAndKept() {
    val d = dir()
    val made = PanelKey.get(d)!!
    assertTrue(Regex("[0-9a-f]{32}").matches(made))
    assertEquals(made, PanelKey.get(d))
    assertNotEquals(made, PanelKey.get(dir()))
  }

  @Test fun aSpoiltKeyIsMadeAgain() {
    for (bad in listOf("", "abc", key + "00", "x".repeat(500))) {
      val d = dir()
      File(d, "panel-key").writeText(bad)
      val made = PanelKey.get(d)!!
      assertEquals(32, made.length)
      assertEquals(made, File(d, "panel-key").readText())
    }
  }

  @Test fun onlyItsOwnLinkCounts() {
    assertEquals("familyai://assist?t=5&k=5-$key", PanelKey.link("5", key))
    assertEquals("familyai://assist?t=5", PanelKey.link("5", null))
    assertTrue(PanelKey.mine(key, "5", "5-$key"))
    assertFalse(PanelKey.mine(key, "5", ""))
    assertFalse(PanelKey.mine(key, "5", key))
    assertFalse(PanelKey.mine(key, "6", "5-$key")) // an older link's key with a new time
    assertFalse(PanelKey.mine(key, "", "-$key"))
    assertFalse(PanelKey.mine(null, "5", "5-null"))
  }
}
