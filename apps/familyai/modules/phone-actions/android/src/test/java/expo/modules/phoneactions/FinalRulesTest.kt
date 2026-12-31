package expo.modules.phoneactions

import org.junit.Assert.*
import org.junit.Test

class FinalRulesTest {
  @Test fun buttonsThatCantBeUndone() {
    for (l in listOf("Send", "SEND", "Reply", "Pay now", "Log out", "Check-out", "Envoyer", "Payer", "Répondre", "S\u2019abonner",
      "Enviar", "Cerrar sesión", "Löschen", "Bestätigen", "Tuma", "Lipa sasa", "Donate", "Top up"))
      assertTrue(l, FinalRules.looksFinal(l))
  }

  @Test fun ordinaryButtons() {
    for (l in listOf("", "Search", "Next", "Library", "Sender", "Postcards", "Payton", "Rechercher", "Buscar", "Suivant", "7", "Отмена"))
      assertFalse(l, FinalRules.looksFinal(l))
  }
}
