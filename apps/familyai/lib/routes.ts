/**
 * The way to do a kind of task in an app, remembered on this phone only (never sent anywhere), so the next
 * time it is done without the AI. What is kept is which control to use at each step: its kind and name, never what
 * was typed (those stay blanks, filled from the new task) and never a name that came from the task. A route stops
 * before the first step that can't be undone (send, pay, delete...), so replaying it can never carry past one.
 * Pure logic, with the phone and the storage passed in elsewhere, so it runs in tests.
 */
export type ScreenItem = { n: number; role: string; label: string; editable: boolean; password: boolean; checked: boolean | null };

export type RouteStep =
  | { do: "tap"; role: string; label: string }
  | { do: "type"; role: string; label: string; slot: number }
  | { do: "scroll"; direction: "up" | "down" }
  | { do: "back" };

export type Route = { key: string; steps: RouteStep[]; savedAt: number };

export const MAX_ROUTE_STEPS = 20;
export const MIN_ROUTE_STEPS = 2;
export const MAX_ROUTES = 24;
const MAX_LABEL = 30;
const MAX_LABEL_WORDS = 3;

/** Words on a button that mean the step can't be undone, in several languages, as `folded` leaves them. The server
 * (use_apps.py) and FinalRules.kt have the same list; a server test keeps the three equal. */
const FINAL_WORDS = [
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
];
const FINAL = new RegExp(` (?:${FINAL_WORDS.join("|")}) `);
const folded = (label: string) => ` ${label.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim()} `;
export const looksFinal = (label: string) => FINAL.test(folded(label || ""));

/** Ordinary names of controls. */
const CONTROL_WORDS = new Set(("search play pause next previous back menu more new add attach photo photos gallery camera video videos " +
  "voice chat chats calls status settings home library open close skip done ok cancel edit all recent recents files " +
  "documents music songs song playlist playlists download downloads favourites favorites contacts messages inbox mail " +
  "compose write start stop find map maps directions explore trending shorts subscriptions you your profile " +
  "select take picture image images record mic microphone emoji gif sticker clip paperclip plus for to in and the a type message text here box bar tab button up down left right on off").split(" "));

const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
export const sameLabel = (a: string, b: string) => plain(a) === plain(b);

/** The name of a control that may be kept: short, and made only of ordinary control words, so a person, a chat or
 * anything else private in a list is never kept. */
export function keepableLabel(label: string): boolean {
  const p = plain(label);
  if (!p || label.length > MAX_LABEL || /\d|@|https?:|www\./i.test(label)) return false;
  const words = p.split(" ");
  return words.length <= MAX_LABEL_WORDS && words.every((w) => CONTROL_WORDS.has(w));
}

export const routeKey = (pkg: string, version: string, kind: string) => `${pkg}|${version}|${kind}`;

/** What to keep of one step the phone just did on `screen`, or null when this step (and so everything after it)
 * can't be kept. `fill`: the words the task said to type. */
export function recordStep(
  screen: ScreenItem[],
  did: { kind: string; n: number; text: string; direction: string },
  task: { fill: string[] },
): RouteStep | null {
  if (did.kind === "back") return { do: "back" };
  if (did.kind === "scroll") return { do: "scroll", direction: did.direction === "up" ? "up" : "down" };
  const item = screen.find((e) => e.n === did.n);
  if (!item || item.password || !keepableLabel(item.label)) return null;
  if (did.kind === "tap") return looksFinal(item.label) ? null : { do: "tap", role: item.role, label: item.label };
  if (did.kind === "type" && item.editable) {
    const slot = task.fill.findIndex((w) => w === did.text);
    return slot >= 0 ? { do: "type", role: item.role, label: item.label, slot } : null;
  }
  return null;
}

/** The screen item a remembered step means: "none" when it isn't there, "many" when it could be several. */
export function findTarget(screen: ScreenItem[], step: RouteStep): number | "none" | "many" {
  if (step.do === "back" || step.do === "scroll") return 0;
  const hits = screen.filter((e) => !e.password && e.role === step.role && sameLabel(e.label, step.label)
    && (step.do === "type" ? e.editable : true));
  return hits.length === 1 ? hits[0].n : hits.length ? "many" : "none";
}

/** A route is worth keeping only if it has a few steps; the newest routes win when there are too many. */
export const worthKeeping = (steps: RouteStep[]) => steps.length >= MIN_ROUTE_STEPS && steps.length <= MAX_ROUTE_STEPS;

export function trim(routes: Route[]): Route[] {
  return [...routes].sort((a, b) => b.savedAt - a.savedAt).slice(0, MAX_ROUTES);
}

/** What the phone says to the server about steps it replayed, in words for the AI. */
export const describe = (step: RouteStep): string =>
  step.do === "tap" ? `tap ${JSON.stringify(step.label)}` : step.do === "type" ? `type into ${JSON.stringify(step.label)}`
    : step.do === "scroll" ? `scroll ${step.direction}` : "back";
