package expo.modules.phoneactions

import org.junit.Assert.*
import org.junit.Test

class AppRulesTest {
  @Test fun moneyAppsAreAlwaysOff() {
    for (p in listOf("com.app.ecobank", "com.samsung.android.spay", "com.mtngh.mymtn", "com.achieve.app", "com.binance.dev",
      "gh.com.mycreditscore.app", "com.google.android.apps.walletnfcrel", "io.metamask"))
      assertEquals(p, "money", AppRules.never(p))
    assertEquals("money", AppRules.never("com.xyz.app", "Zeepay"))
    assertEquals("money", AppRules.never("com.xyz.app", "My Savings Bank"))
  }

  @Test fun passwordAndSystemAppsToo() {
    assertEquals("secret", AppRules.never("com.azure.authenticator", "Authenticator"))
    assertEquals("system", AppRules.never("com.android.vending", "Play Store"))
    assertEquals("system", AppRules.never("com.familyos.app", "Sample Family"))
  }

  @Test fun ordinaryAppsAreThePersonsChoice() {
    for ((p, n) in listOf("com.whatsapp" to "WhatsApp", "com.spotify.music" to "Spotify", "com.sec.android.gallery3d" to "Gallery",
      "com.snapchat.android" to "Snapchat", "com.samsung.android.calendar" to "Calendar",
      "com.sec.android.app.popupcalculator" to "Calculator", "com.google.android.youtube" to "YouTube",
      "org.telegram.messenger" to "Telegram", "com.android.chrome" to "Chrome"))
      assertEquals(p, "", AppRules.never(p, n))
  }

  @Test fun turnedOffByThePerson() {
    assertTrue(AppRules.off("com.whatsapp", listOf("com.whatsapp")))
    assertFalse(AppRules.off("com.whatsapp.w4b", listOf("com.whatsapp")))
    assertTrue(AppRules.off("org.telegram.messenger", listOf("telegram")))
    assertFalse(AppRules.off("com.whatsapp", listOf("")))
  }
}
