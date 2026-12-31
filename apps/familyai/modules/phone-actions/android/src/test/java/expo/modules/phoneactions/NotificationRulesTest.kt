package expo.modules.phoneactions

import org.junit.Assert.*
import org.junit.Test

class NotificationRulesTest {
  @Test fun codesAreNeverKept() {
    for (t in listOf("Your OTP is 482913. Do not share it.", "482913 is your verification code for Hubtel",
      "Login code: 48291. Do not give it to anyone.", "Your new MoMo PIN is 1234", "Your password: 99887766",
      "Your WhatsApp code: 123-456",
      "Your verification code is 482 913",
      "Use 482913 to log in to your account",
      "Your login code is K7QF2M",
      "<#> 123-456 is your WhatsApp code",
      "K7QF-2M9X is your sign-in code",
      "Enter 4829 to continue",
      "OTP: 7F3K9Q",
      "482913 to sign in to Hubtel"))
      assertNull(t, NotificationRules.clean("com.whatsapp", "WhatsApp", "x", t, 1))
    // The code in the text, the words in the title.
    assertNull(NotificationRules.clean("com.bank", "Bank", "Your verification code", "739104", 1))
  }

  @Test fun ordinaryMessagesAndMoneyAlertsAreKept() {
    for (t in listOf("Bring the blue cooler on Saturday", "Payment received for GHS 150.00 from KOFI MENSAH 0244000000.",
      "Never share your PIN with anyone.",
      "QGH7TR55XY Confirmed. Ksh 1,500.00 sent to JANE 0712345678. New balance is Ksh 2,300.00.",
      "Payment of GHS 120.00 received. Transaction code: QGH7TR55. Balance GHS 90.00.",
      "Your order AB1234 is ready for pickup.",
      "Meet me at 12 30, use the 200 cedis to buy rice",
      "Use 0244123456 to reach me",
      "The code is ready, call me at 5"))
      assertNotNull(t, NotificationRules.clean("com.whatsapp", "WhatsApp", "Mum", t, 1))
  }

  @Test fun codeAndPasswordAppsAreNeverRead() {
    for (p in listOf("com.azure.authenticator", "com.google.android.apps.authenticator2", "authenticator.two.factor.authentication.otp",
      "com.x8bit.bitwarden", "com.samsung.android.samsungpass", "com.familyos.app", "com.familyos.outsider", "android"))
      assertTrue(p, NotificationRules.neverRead(p))
    for (p in listOf("com.whatsapp", "com.blockchainvault", "com.android.chrome", "com.mtngh.mymtn", "com.google.android.gm"))
      assertFalse(p, NotificationRules.neverRead(p))
  }

  @Test fun onlyADayOfChosenAppsOnce() {
    val now = 100L * 24 * 3600 * 1000
    fun i(pkg: String, text: String, ago: Long) = NotificationRules.Item(pkg, pkg, "Mum", text, now - ago)
    val out = NotificationRules.merge(listOf(i("a", "old", NotificationRules.KEEP_MS + 1), i("a", "one", 5000), i("a", "one", 5000),
      i("a", "two", 1000), i("b", "not chosen", 10)), setOf("a"), now)
    assertEquals(listOf("two", "one"), out.map { it.text })
    assertEquals(NotificationRules.MAX_KEPT, NotificationRules.merge((0L..900L).map { i("a", "t$it", it) }, setOf("a"), now).size)
  }
}
