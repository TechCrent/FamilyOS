package expo.modules.phoneactions

import org.junit.Assert.*
import org.junit.Test

class NotificationRulesTest {
  @Test fun codesAreNeverKept() {
    for (t in listOf("Your OTP is 482913. Do not share it.", "482913 is your verification code for Hubtel",
      "Login code: 48291. Do not give it to anyone.", "Your new MoMo PIN is 1234", "Your password: 99887766"))
      assertNull(t, NotificationRules.clean("com.whatsapp", "WhatsApp", "x", t, 1))
    // The code in the text, the words in the title.
    assertNull(NotificationRules.clean("com.bank", "Bank", "Your verification code", "739104", 1))
  }

  @Test fun ordinaryMessagesAndMoneyAlertsAreKept() {
    for (t in listOf("Bring the blue cooler on Saturday", "Payment received for GHS 150.00 from KOFI MENSAH 0244000000.",
      "Never share your PIN with anyone."))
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
