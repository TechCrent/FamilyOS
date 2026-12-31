package expo.modules.phoneactions

import java.io.File
import java.nio.file.Files
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PanelLinkTest {
  private val key = "0123456789abcdef0123456789abcdef"

  /** The same words as the voice module's PanelKeyTest: the two make one kind of link. */
  @Test fun theLinkIsTheOneTheVoiceModuleKnows() {
    assertEquals("familyai://assist?t=5&k=5-$key", PanelLink.link("5", key))
    assertEquals("familyai://assist?t=5&show=5&k=5-$key", PanelLink.link("5", key, show = true))
    assertEquals("familyai://assist?t=5", PanelLink.link("5", null))
  }

  @Test fun onlyAWholeKeyIsRead() {
    val d = Files.createTempDirectory("panel").toFile().apply { deleteOnExit() }
    assertNull(PanelLink.key(d))
    File(d, "panel-key").writeText("abc")
    assertNull(PanelLink.key(d))
    File(d, "panel-key").writeText(key)
    assertEquals(key, PanelLink.key(d))
  }
}
