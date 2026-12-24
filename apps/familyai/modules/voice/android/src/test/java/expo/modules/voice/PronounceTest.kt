package expo.modules.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

class PronounceTest {
  @get:Rule val tmp = TemporaryFolder()

  @Test fun guessesAkanNames() {
    assertEquals("ˈ ɛ s iː", Pronounce.guess("esi"))
    assertEquals("k w ˈ ɑː m eɪ", Pronounce.guess("Kwame"))
    assertEquals("k ˈ oʊ f iː", Pronounce.guess("Kofi"))
    assertEquals("ˈ ɑː k uː ə", Pronounce.guess("akua"))
    assertEquals("ˈ ɑː dʒ w oʊ ə", Pronounce.guess("Adwoa"))
    assertEquals("k w ˈ ɑː b ɛ n ə", Pronounce.guess("Kwabena"))
    assertEquals("ˈ ɛ f uː ə", Pronounce.guess("Efua"))
    assertEquals("ˈ ɑː k uː f oʊ", Pronounce.guess("Akuffo"))
    assertEquals("m ˈ ɛ n s ɑː", Pronounce.guess("Mensah"))
    assertEquals("j ˈ ɑː", Pronounce.guess("Yaa"))
    assertEquals("n ˈ iː", Pronounce.guess("Nii"))
    assertEquals("k w ˈ eɪ", Pronounce.guess("Quaye"))
    assertEquals("ˈ oʊ w uː s uː", Pronounce.guess("Owusu"))
    assertEquals("ˈ ɑː tʃ ɛ ɑː m p oʊ ŋ", Pronounce.guess("Acheampong"))
  }

  @Test fun handlesPossessivesAccentsAndJunk() {
    assertEquals("ˈ ɛ s iː z", Pronounce.guess("esi's"))
    assertEquals("ˈ ɛ s iː z", Pronounce.guess("Esi’s"))
    assertEquals("ˈ oʊ n eɪ l z", Pronounce.guess("o'neil's"))
    assertEquals("ˈ ɑː b ɛ n ə", Pronounce.guess("Abéna"))
    assertNull(Pronounce.guess("123"))
    assertNull(Pronounce.guess("—"))
  }

  @Test fun learnsOnlyUnknownWordsAndKeepsThem() {
    val main = tmp.newFile("lexicon.txt").apply {
      writeText("# test\nthe || ð ə\nfamily || f ˈ æ m ə l i\ntwenty || t wˈ ɛ n t i\nsix || s ˈ ɪ k s\nis || ˈ ɪ z\n")
    }
    val extra = File(tmp.root, "words.txt")
    val p = Pronounce(main, extra)
    p.ensureFile()
    assertTrue(extra.readText().contains("cedis || "))

    assertTrue(p.learn("The family's Esi, twenty-six."))
    val text = extra.readText()
    assertTrue(text.contains("esi || ˈ ɛ s iː\n"))
    assertTrue("possessive of a known word reuses its sounds", text.contains("family's || f ˈ æ m ə l i z\n"))
    assertFalse("known parts of a hyphenated word aren't guessed", text.contains("twenty-six"))
    assertFalse(text.contains("\nthe || "))

    // Nothing new the second time; a fresh instance reads the saved words.
    assertFalse(p.learn("Esi is the family's."))
    assertFalse(Pronounce(main, extra).learn("Esi"))
  }

  @Test fun cutsRepliesIntoPiecesTheVoiceCanTake() {
    val reply = "Nothing is due. There's one event this week: Audit check gathering on Sunday. It's marked Accepted!"
    assertEquals(listOf("Nothing is due.", "There's one event this week:", "Audit check gathering on Sunday.", "It's marked Accepted!"),
      Pronounce.pieces(reply))
    val long = (1..40).joinToString(", ") { "item number $it" } + "."
    val pieces = Pronounce.pieces(long)
    assertTrue(pieces.size > 1)
    assertTrue(pieces.all { it.length <= Pronounce.MAX_PIECE })
    assertEquals(long.replace(" ", ""), pieces.joinToString("").replace(" ", ""))
    val noCommas = "word ".repeat(120).trim()
    assertTrue(Pronounce.pieces(noCommas).all { it.length <= Pronounce.MAX_PIECE })
    assertEquals(emptyList<String>(), Pronounce.pieces(" . ! "))
  }

  /** Writes the guesses for common Ghanaian names, to play them through the real voice on a phone. */
  @Test fun writesSampleWords() {
    val names = listOf("esi", "kwame", "kofi", "akua", "abena", "kwabena", "adwoa", "efua", "ama", "yaw", "kwaku",
      "afia", "akosua", "yaa", "kojo", "kwesi", "ekow", "nana", "akwasi", "araba", "mensah", "owusu", "boateng",
      "asante", "osei", "agyeman", "ofori", "acheampong", "darko", "quaye", "nii", "kumasi", "tema", "takoradi")
    val out = File("build/pronounce-sample.txt").apply { parentFile?.mkdirs() }
    out.writeText(names.joinToString("") { "$it || ${Pronounce.guess(it)}\n" })
  }
}
