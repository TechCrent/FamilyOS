/**
 * A reply sent through a message notice's own reply box (WhatsApp, texts...), instead of opening the app.
 * The phone lists only who each waiting notice is from; what they say is never read here, kept, or sent anywhere.
 * The chat must match exactly: one clear match is replied to; none means the app opens as before; several with no
 * number to tell them apart is asked about.
 */
export type NoticeChat = { key: string; title: string; group: boolean };
export type Wanted = { name: string; lookup: string; number: string };
export type Match = { kind: "one"; key: string } | { kind: "none" } | { kind: "many"; titles: string[] };

const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const digits = (s: string) => s.replace(/\D/g, "");
/** The end of a number, so 024 123 4567 and +233 24 123 4567 are the same person. */
const tail = (s: string) => (digits(s).length >= 9 ? digits(s).slice(-9) : "");

export function matchNotice(chats: NoticeChat[], who: Wanted): Match {
  const names = [who.name, who.lookup].map(plain).filter(Boolean);
  const mine = tail(who.number);
  const hits = chats.filter((c) => !c.group && c.title && (
    names.includes(plain(c.title)) || (mine !== "" && tail(c.title) === mine)));
  if (hits.length === 1) return { kind: "one", key: hits[0].key };
  if (!hits.length) return { kind: "none" };
  // Several chats of that name: a number tells them apart, else the person must say which.
  const byNumber = mine ? hits.filter((c) => tail(c.title) === mine) : [];
  if (byNumber.length === 1) return { kind: "one", key: byNumber[0].key };
  return { kind: "many", titles: [...new Set(hits.map((h) => h.title))].slice(0, 4) };
}

/** What the phone does for a message step before opening any app; `null` means nothing was waiting to reply to. */
export type NoticePhone = {
  access(): boolean;
  chats(app: string): Promise<NoticeChat[]>;
  reply(key: string, text: string): Promise<string>;
};

export async function replyFromNotice(phone: NoticePhone, app: "sms" | "whatsapp", who: Wanted, text: string): Promise<string | null> {
  if (!phone.access()) return null;
  const match = matchNotice(await phone.chats(app), who);
  if (match.kind === "none") return null;
  if (match.kind === "many") {
    // With a number the composer opens at exactly that person; without one it has to be asked.
    if (who.number) return null;
    throw new Error(`More than one chat is waiting from ${who.name || who.lookup}: ${match.titles.join(", ")}. Say which one.`);
  }
  return phone.reply(match.key, text);
}
