package expo.modules.phoneactions

/** Stage 7a, part 2: what may be kept from another app's notification (ADR 0005 C45-C49). Plain Kotlin, so it has
 * unit tests. The secret rules are the same as lib/texts.ts and the server's phone_texts.py. */
object NotificationRules {
  const val KEEP_MS = 24L * 3600 * 1000
  const val MAX_KEPT = 500
  const val MAX_CHARS = 400

  // A code or secret, in any of these shapes. WORDS: what people and services call one. DIGITS: 4-8 of them, also in groups
  // ("123-456"). MIXED: letters and digits ("K7QF2M"), only where the text says it is the code. OTHER_KINDS: codes that aren't secret.
  private const val WORDS = """(otp|one[\s-]?time|verification|verify|passcode|pass\s?code|password|pin|security\s+code|auth\w*\s+code|code|token)"""
  private const val DIGITS = """\d(?:[ \u00a0\u202f\u2010-\u2015-]?\d){3,7}"""
  private const val MIXED = """(?=[a-z-]*\d)[a-z0-9](?:-?[a-z0-9]){3,9}"""
  private const val OTHER_KINDS = """(?<!transaction )(?<!trans )(?<!reference )(?<!ref )(?<!promo )(?<!referral )(?<!merchant )(?<!agent )(?<!branch )(?<!swift )(?<!sort )"""
  private val shapes = listOf(
    """\bWORDS\b[^\n]{0,40}?\bDIGITS\b""",
    """\bDIGITS\b[^\n]{0,25}?\b(is\s+your|is\s+the|to\s+(?:log|sign)[\s-]?(?:in|on)|WORDS)\b""",
    """\b(?:use|enter|type)\s+(?:the\s+)?DIGITS\s+(?:to|for|as)\b""",
    """OTHER_KINDS\b(?:otp|passcode|password|pin|code|token)\s*(?:is\s*:?|:)\s*MIXED\b""",
    """\bMIXED\s+is\s+your\b[^\n]{0,25}?\bWORDS\b""",
  ).joinToString("|")
  private val codeNear = Regex(shapes.replace("WORDS", WORDS).replace("DIGITS", DIGITS).replace("MIXED", MIXED)
    .replace("OTHER_KINDS", OTHER_KINDS), RegexOption.IGNORE_CASE)
  private val pinShared = Regex("""\b(your|new|default|temporary)\s+(momo\s+)?(pin|password)\s*(is|:)""", RegexOption.IGNORE_CASE)

  fun isSecret(text: String) = codeNear.containsMatchIn(text) || pinShared.containsMatchIn(text)

  // Apps whose notifications are codes, passwords or the phone's own workings: never offered and never read.
  private val never = Regex(
    "authenticator|authy|duosecurity|okta|\\botp\\b|password|passkeeper|keepass|bitwarden|lastpass|dashlane|" +
      "onepassword|agilebits|nordpass|roboform|enpass|callpod|proton\\.android\\.pass|samsungpass|" +
      "com\\.familyos|com\\.android\\.(settings|stk|systemui|vending)|^android$", RegexOption.IGNORE_CASE)

  fun neverRead(pkg: String) = never.containsMatchIn(pkg)

  data class Item(val pkg: String, val app: String, val who: String, val text: String, val at: Long) {
    val key get() = "$pkg|$who|$at|${text.hashCode()}"
  }

  /** Tidied, or null when it must not be kept: nothing said, or a code, PIN or password. */
  fun clean(pkg: String, app: String, who: String, text: String, at: Long): Item? {
    val w = who.replace(Regex("\\s+"), " ").trim().take(80)
    val t = text.trim()
    if (t.isEmpty() || neverRead(pkg) || isSecret("$w $t")) return null
    return Item(pkg, app.take(60), w, t.take(MAX_CHARS), at)
  }

  /** One list, newest first, without repeats, older than a day, or apps no longer chosen. */
  fun merge(items: Collection<Item>, chosen: Set<String>, now: Long): List<Item> =
    items.asSequence().filter { it.pkg in chosen && now - it.at in -60_000..KEEP_MS }
      .distinctBy { it.key }.sortedByDescending { it.at }.take(MAX_KEPT).toList()
}
