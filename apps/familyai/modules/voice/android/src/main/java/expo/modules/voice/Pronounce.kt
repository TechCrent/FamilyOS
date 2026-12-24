package expo.modules.voice

import java.io.File
import java.text.Normalizer
import java.util.Locale

/**
 * Words the voice's English dictionary doesn't have are dropped without a sound, and that includes most family
 * names (Esi, Kwame, Adwoa). So before speaking, every unknown word gets a pronunciation guessed from its spelling
 * and kept in a small second dictionary on the phone ("words.txt"), loaded next to the main one.
 *
 * The guess reads letters the way Akan and most non-English names are written: one sound per letter, vowels as in
 * "Ama", "Esi", "Kofi". It won't always match how a person says their name, but it's never silent.
 */
internal class Pronounce(private val mainLexicon: File, private val extraLexicon: File) {
  private var known: HashSet<String>? = null
  private val extra = LinkedHashMap<String, String>()
  private var extraLoaded = false

  /** Adds a guess for each unknown word in [text]; true if the second dictionary changed (the voice must reload). */
  @Synchronized
  fun learn(text: String): Boolean {
    val dictionary = known ?: loadKnown().also { known = it }
    if (!extraLoaded) loadExtra()
    var changed = false
    for (word in words(text)) {
      val whole = word.lowercase(Locale.ROOT).replace('’', '\'')
      if (whole in dictionary || whole in extra) continue
      // The engine reads the parts of a hyphenated word it doesn't know, so each part is checked on its own.
      for (key in whole.split('-').filter { it.isNotEmpty() }) {
        if (key in dictionary || key in extra) continue
        val base = key.removeSuffix("'s")
        val phones = if (base != key && base in dictionary) {
          // A possessive of a known word: the dictionary's own sounds, plus "z".
          dictionarySounds(base)?.let { "$it ${if (it.endsWith("s") || it.endsWith("z")) "ɪ z" else "z"}" }
        } else {
          guess(key)
        } ?: continue
        extra[key] = phones
        changed = true
      }
    }
    if (changed) save()
    return changed
  }

  /** Makes sure the second dictionary exists with the built-in words, before the voice first loads. */
  @Synchronized
  fun ensureFile() {
    if (!extraLoaded) loadExtra()
    if (!extraLexicon.exists()) save()
  }

  /** The main dictionary's sounds for one word (a rare look-up, so the file is read again rather than kept). */
  private fun dictionarySounds(word: String): String? {
    val prefix = "$word || "
    mainLexicon.bufferedReader().useLines { lines ->
      for (line in lines) if (line.length > prefix.length && line.regionMatches(0, prefix, 0, prefix.length, true)) {
        return line.substring(prefix.length)
      }
    }
    return null
  }

  private fun loadKnown(): HashSet<String> {
    val set = HashSet<String>(200_000)
    mainLexicon.bufferedReader().useLines { lines ->
      for (line in lines) {
        val cut = line.indexOf(" ||")
        if (cut > 0 && !line.startsWith("#")) set.add(line.substring(0, cut).lowercase(Locale.ROOT))
      }
    }
    return set
  }

  private fun loadExtra() {
    extra.clear()
    extra.putAll(BUILT_IN)
    if (extraLexicon.exists()) {
      extraLexicon.readLines().forEach { line ->
        val cut = line.indexOf(" || ")
        if (cut > 0 && !line.startsWith("#")) extra.putIfAbsent(line.substring(0, cut), line.substring(cut + 4))
      }
    }
    extraLoaded = true
  }

  private fun save() {
    // Kept small: the oldest guesses go first.
    while (extra.size > MAX_WORDS) {
      val oldest = extra.keys.firstOrNull { it !in BUILT_IN } ?: break
      extra.remove(oldest)
    }
    val tmp = File(extraLexicon.path + ".part")
    tmp.writeText(buildString {
      append("# FamilyAI: words the main dictionary lacks, with guessed sounds\n")
      for ((w, p) in extra) append(w).append(" || ").append(p).append('\n')
    })
    if (!tmp.renameTo(extraLexicon)) {
      extraLexicon.delete()
      tmp.renameTo(extraLexicon)
    }
  }

  companion object {
    private const val MAX_WORDS = 2000

    /** Common words missing from the main dictionary, and a few local ones. */
    private val BUILT_IN = linkedMapOf(
      "or" to "ˈ ɔː ɹ",
      "her" to "h ˈ ɜː ɹ",
      "cedi" to "s ˈ iː d i",
      "cedis" to "s ˈ iː d i z",
      "pesewa" to "p ə s ˈ eɪ w ə",
      "pesewas" to "p ə s ˈ eɪ w ə z",
      "momo" to "m ˈ oʊ m oʊ",
    )

    /** At most this many letters go to the voice at once: well under the model's limit of about 500 sounds. */
    const val MAX_PIECE = 200

    /** A reply cut into sentences, and long sentences cut at a comma (or a space), for the voice to say in turn. */
    fun pieces(text: String): List<String> {
      val out = ArrayList<String>()
      for (sentence in text.split(Regex("(?<=[.!?;:])\\s+"))) {
        var rest = sentence.trim()
        while (rest.length > MAX_PIECE) {
          val comma = listOf(", ", "; ", ": ").maxOf { rest.lastIndexOf(it, MAX_PIECE) }
          val cut = if (comma > 40) comma + 1 else rest.lastIndexOf(' ', MAX_PIECE).takeIf { it > 40 } ?: MAX_PIECE
          out += rest.substring(0, cut).trim()
          rest = rest.substring(cut).trim()
        }
        if (rest.any { it.isLetterOrDigit() }) out += rest
      }
      return out
    }

    /** Milliseconds of silence after a piece, by how it ends: a sentence, a ; or :, or a cut at a comma. */
    fun pauseAfter(piece: String): Int = when (piece.trimEnd().lastOrNull()) {
      '.', '!', '?' -> 380
      ';', ':' -> 260
      ',' -> 160
      else -> 0
    }

    /** The engine splits on spaces and , . ! ? ; : only; anything else stays inside the word. */
    fun words(text: String): List<String> =
      text.split(Regex("[\\s,.!?;:]+")).filter { it.isNotEmpty() }

    private val VOWEL_LETTERS = setOf('a', 'e', 'i', 'o', 'u', 'ɛ', 'ɔ')

    // Longest spellings first.
    private val GROUPS = listOf(
      "tch" to "tʃ", "sch" to "ʃ",
      "sh" to "ʃ", "ch" to "tʃ", "th" to "θ", "ph" to "f", "gh" to "ɡ", "ck" to "k", "ng" to "ŋ", "qu" to "k w",
      "kw" to "k w", "gy" to "dʒ", "ky" to "tʃ", "hy" to "ʃ", "ny" to "n j", "dw" to "dʒ w", "tw" to "tʃ w",
      "ee" to "iː", "oo" to "uː", "ou" to "uː", "ai" to "aɪ", "ay" to "eɪ", "ei" to "eɪ",
      "ey" to "eɪ", "au" to "ɔː", "aw" to "ɔː", "ow" to "oʊ", "oi" to "ɔɪ", "oy" to "ɔɪ", "ie" to "iː",
    )
    private val VOWEL_SOUNDS = setOf("iː", "uː", "aɪ", "eɪ", "ɔː", "oʊ", "ɔɪ", "ɑː", "ɛ", "ə")

    private val LETTERS = mapOf(
      'b' to "b", 'd' to "d", 'f' to "f", 'g' to "ɡ", 'h' to "h", 'j' to "dʒ", 'k' to "k", 'l' to "l", 'm' to "m",
      'n' to "n", 'p' to "p", 'q' to "k", 'r' to "ɹ", 's' to "s", 't' to "t", 'v' to "v", 'w' to "w", 'x' to "k s",
      'z' to "z", 'ɛ' to "ɛ", 'ɔ' to "ɔː",
    )

    /** A pronunciation from the spelling, in the dictionary's symbols, or null for something that isn't a word. */
    fun guess(raw: String): String? {
      var w = Normalizer.normalize(raw, Normalizer.Form.NFD).replace(Regex("\\p{Mn}+"), "").lowercase(Locale.ROOT)
      w = w.replace('’', '\'')
      val possessive = w.endsWith("'s")
      if (possessive) w = w.dropLast(2)
      w = w.filter { it.isLetter() && (it in 'a'..'z' || it == 'ɛ' || it == 'ɔ') }
      if (w.isEmpty() || w.length > 30) return null
      val sounds = ArrayList<String>()
      var i = 0
      while (i < w.length) {
        val c = w[i]
        // A doubled letter is said once ("Yaa", "Nii", "Akuffo").
        if (i > 0 && c == w[i - 1] && GROUPS.none { w.startsWith(it.first, i - 1) }) { i++; continue }
        // "aw" and "ow" before a vowel are two sounds: "Owusu" is o-wu-su.
        val group = GROUPS.firstOrNull {
          w.startsWith(it.first, i) &&
            !(it.first.length == 2 && it.first[0] in VOWEL_LETTERS && it.first[1] == 'w' && w.getOrNull(i + 2) in VOWEL_LETTERS)
        }
        if (group != null) {
          sounds += group.second.split(' ')
          i += group.first.length
          continue
        }
        val last = i == w.length - 1
        val next = w.getOrNull(i + 1)
        val sound = when (c) {
          'a' -> if (last && w.length > 2) "ə" else "ɑː"
          'e' -> if (last && sounds.lastOrNull() in VOWEL_SOUNDS) null else if (last) "eɪ" else "ɛ"
          'i' -> "iː"
          'o' -> "oʊ"
          'u' -> "uː"
          'y' -> if (next != null && next in VOWEL_LETTERS) "j" else "i"
          'c' -> if (next == 'e' || next == 'i' || next == 'y') "s" else "k"
          'h' -> if (last && i > 0 && w[i - 1] in VOWEL_LETTERS) null else "h" // "Mensah"
          else -> LETTERS[c]
        }
        if (sound != null) sounds += sound.split(' ')
        i++
      }
      if (sounds.isEmpty()) return null
      if (possessive) sounds += if (sounds.last() in setOf("s", "z", "ʃ", "tʃ", "dʒ")) listOf("ɪ", "z") else listOf("z")
      // Stress on the first vowel, as English speakers say most names.
      val first = sounds.indexOfFirst { it in VOWEL_SOUNDS || it == "i" }
      if (first >= 0) sounds.add(first, "ˈ")
      return sounds.joinToString(" ")
    }
  }
}
