package expo.modules.phoneactions

/** Which apps FamilyAI never opens or works in, whatever the person chooses (ADR 0005 C26, C63). Plain Kotlin, so it
 * has unit tests. The server has the same words and packages (use_apps.py). */
object AppRules {
  private val MONEY_WORDS = listOf(
    "bank", "momo", "mtn", "telecel", "vodafone", "airtel", "tigo", "hubtel", "ecobank", "absa", "stanbic", "calbank",
    "fidelity", "zenith", "gcb", "chipper", "ghipss", "wallet", "pay", "cash", "money", "finance", "fintech", "loan",
    "credit", "crypto", "binance", "bitcoin", "coinbase", "forex", "invest", "trading", "remit", "revolut", "transferwise")
  // Money apps whose package name doesn't say so.
  private val MONEY_APPS = setOf(
    "africa.ic.wealthmobile", "app.phantom", "com.achieve.app", "com.affinityafrica.app", "com.app.ecobank",
    "com.binance.dev", "com.bitget.exchange", "com.bybit.app", "com.chippercash", "com.coinbase.android",
    "com.coinmarketcap.android", "com.eversendapp", "com.exness.android.pa", "com.fidelity.mobile",
    "com.hubtel.hcb", "com.invest.bamboo", "com.kraken.invest.app", "com.kubi.kucoin", "com.mexcpro.client",
    "com.mobile.omnibsic", "com.modefin.gcbui", "com.mtngh.mymtn", "com.myvodafone.app", "com.okinc.okex.gp",
    "com.paypal.android.p2pmobile", "com.revolut.revolut", "com.rise.mobile", "com.stash.mobile",
    "com.tradingview.tradingviewapp", "com.transferwise.android", "com.xnett.fasyl.adb.mobilebanking",
    "io.metamask", "ma.bits.ghipss_wallet_customer", "net.metaquotes.metatrader5",
  )
  private val MONEY_NAME = Regex(
    "\\b(banks?|banking|momo|mobile money|wallet|\\w*pay|cash|loans?|finance|invest(ing|ments?)?|crypto|bitcoin|money|" +
      "forex|credit|trading)\\b", RegexOption.IGNORE_CASE)
  private val SECRET_WORDS = listOf("password", "passwd", "authenticator", "authy", "1password", "onepassword", "bitwarden",
    "lastpass", "keepass", "dashlane", "nordpass", "enpass", "samsungpass", "vault")
  private val SYSTEM_WORDS = listOf("permissioncontroller", "packageinstaller", "com.android.settings",
    "com.samsung.android.settings", "com.android.vending", "familyos", "com.google.android.gms")

  /** "money", "secret" or "system" for an app that is always off; "" for one the person may turn on or off. */
  fun never(pkg: String, name: String = ""): String {
    val p = pkg.lowercase()
    return when {
      SYSTEM_WORDS.any { p.contains(it) } -> "system"
      SECRET_WORDS.any { p.contains(it) } -> "secret"
      pkg in MONEY_APPS || MONEY_WORDS.any { p.contains(it) } || MONEY_NAME.containsMatchIn(name) -> "money"
      else -> ""
    }
  }

  /** Turned off by the person: a whole package name, or a word typed in before apps had their own switches. */
  fun off(pkg: String, chosen: List<String>): Boolean {
    val p = pkg.lowercase()
    return chosen.any { it.isNotBlank() && (p == it.lowercase() || (!it.contains('.') && p.contains(it.lowercase()))) }
  }
}
