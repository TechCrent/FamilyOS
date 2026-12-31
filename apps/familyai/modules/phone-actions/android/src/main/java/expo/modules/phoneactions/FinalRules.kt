package expo.modules.phoneactions

import java.text.Normalizer

/** Words on a button that mean the step can't be undone (ADR 0005 C24), in several languages, as `folded` leaves them.
 * Plain Kotlin, so it has unit tests. The server (use_apps.py) and lib/routes.ts have the same list; a server test
 * keeps the three equal. */
object FinalRules {
  private val FINAL_WORDS = listOf(
    "send|reply|forward|envoyer|envoyez|envoie|repondre|enviar|envia|responder|reenviar|encaminhar|senden|absenden|antworten",
    "weiterleiten|invia|rispondi|inoltra|verzenden|versturen|beantwoorden|doorsturen|tuma|jibu|aika",
    "post|publish|share|delete|remove|erase|clear all|buy|pay|purchase|order|checkout|check out|submit|confirm|transfer|withdraw",
    "call|book|subscribe|install|uninstall|accept|sign|report|block|unfriend|leave group|exit group|log ?out|sign ?out|reset",
    "save changes|upload|go live|donate|tip|top ?up|recharge",
    "publier|partager|supprimer|effacer|retirer|acheter|payer|commander|valider|confirmer|soumettre|transferer|appeler|reserver",
    "abonner|installer|desinstaller|accepter|signer|signaler|bloquer|quitter le groupe|deconnecter|deconnexion|reinitialiser",
    "televerser|donner|recharger",
    "publicar|compartir|eliminar|borrar|quitar|comprar|pagar|pedir|confirmar|transferir|retirar|llamar|reservar|suscribirse",
    "suscribirme|instalar|desinstalar|aceptar|firmar|denunciar|reportar|bloquear|salir del grupo|cerrar sesion|restablecer|subir",
    "guardar cambios|donar|recargar",
    "postar|compartilhar|partilhar|excluir|apagar|remover|encomendar|finalizar|ligar|assinar|inscrever|aceitar|sair do grupo",
    "terminar sessao|sair da conta|redefinir|doar|sacar|levantar",
    "posten|veroffentlichen|teilen|loschen|entfernen|kaufen|zahlen|bezahlen|bestellen|bestatigen|uberweisen|anrufen|buchen",
    "abonnieren|installieren|deinstallieren|akzeptieren|annehmen|unterschreiben|melden|blockieren|gruppe verlassen|abmelden",
    "zurucksetzen|hochladen|spenden|aufladen",
    "pubblica|condividi|elimina|cancella|rimuovi|acquista|compra|paga|ordina|conferma|trasferisci|chiama|prenota|iscriviti|installa",
    "disinstalla|accetta|firma|segnala|blocca|esci dal gruppo|disconnetti|reimposta|carica|dona|ricarica",
    "plaatsen|delen|verwijderen|wissen|kopen|betalen|bevestigen|overmaken|bellen|boeken|abonneren|installeren|accepteren",
    "ondertekenen|rapporteren|blokkeren|groep verlaten|afmelden|uitloggen|doneren|opwaarderen",
    "lipa|futa|ondoa|nunua|agiza|thibitisha|piga simu|shiriki|chapisha|kubali|wasilisha|zuia|ripoti|changia|toa pesa|jisajili",
    "biya|goge|tabbatar|raba|kira",
  )
  private val FINAL = Regex(" (?:" + FINAL_WORDS.joinToString("|") + ") ")
  private val MARKS = Regex("[\\u0300-\\u036f]")
  private val OTHER = Regex("[^a-z0-9]+")

  private fun folded(label: String): String {
    val plain = MARKS.replace(Normalizer.normalize(label, Normalizer.Form.NFKD), "").lowercase()
    return " " + OTHER.replace(plain, " ").trim() + " "
  }

  fun looksFinal(label: String) = FINAL.containsMatchIn(folded(label))
}
