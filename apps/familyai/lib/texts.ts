/**
 * Stage 7a: texts (SMS) from this phone, sent with a question only for the dates the AI asked for, with "Read my
 * texts" on and Android's permission given. Codes, PINs and blocked senders never leave the phone.
 * Money alerts (mobile money, banks, fintech apps) may be read; FamilyAI never connects to those
 * services. The server drops codes again and keeps nothing of the texts (backend phone_texts.py, same rules).
 */

import { CURRENCY_CODES } from "./currencies.ts";

export type PhoneText = { from: string; at: number; text: string };
export type TextPrefs = { enabled: boolean; blocked: string[] };

export const MAX_DAYS = 93;
export const MAX_TEXTS = 400;
const MAX_CHARS = 400;
/** Money questions (C71): every text in the dates is gone through here, and only the money ones leave, cut shorter. */
export const MAX_MONEY = 700;
const MONEY_CHARS = 220;
/** The most texts gone through on the phone for one question. */
export const LOOK_THROUGH = 5000;

/** Any currency. Codes count only in capitals ("ALL 5" is money in Albania, "all 5" isn't); signs, short forms and
 * names in any case. */
const CODES = CURRENCY_CODES.join("|");
const BY_CODE = new RegExp(String.raw`\b(?:${CODES}|CFA|K[Ss][Hh]|T[Ss][Hh]|U[Ss][Hh]|RM|Rp)[\s.]{0,2}\d|\bR\s?\d{2,}|\d\s?(?:${CODES})\b`);
const NAMES = "cedis?|naira|shillings?|rand|dollars?|pounds?|euros?|rupees?|francs?|pesos?|dirhams?|yen|yuan|kwacha|birr";
const BY_SIGN = new RegExp(String.raw`(?:\p{Sc}|\b(?:gh[sc]?|rs|usd|eur|gbp|ngn))[\s.]{0,2}\d|\d\s?(?:\p{Sc}|(?:ghs|ghc|usd|eur|gbp|ngn|${NAMES})\b)`, "iu");
const hasAmount = (text: string) => BY_CODE.test(text) || BY_SIGN.test(text);
/** Something that happened to the person's money. With one of these a text is kept even if it also advertises. */
const HAPPENED = /\b(you (have |\u2019ve |'ve )?(sent|paid|purchased|bought|transferred|withdrawn|been (charged|debited|credited))|(have|has) (received|been)|received (from|for)|payment (made|received|of|to|for)|cash ?(out|in)\b|debit(ed)?|credit(ed)?|withdraw(al|n)|deposit(ed)?|transaction|trans(action)? ?id|(current|available|new|your) balance|balance( is)?:?|successful(ly)?|confirmed|refund(ed)?|revers(al|ed)|charged?|fee|invoice|receipt|salary|bill)\b/i;
const ADVERT = /\b(dial|enjoy|offers?|promo(tion)?|as low as|don.?t miss|hurry|win|bonus|free|t&cs|click|tap this|subscribe|sign up|for (only|just)|deal|get \d)/i;

/** A text about money that moved, not an advert. Unsure ones are kept: a missed payment is worse than an extra text. */
export function isMoney(text: string): boolean {
  return hasAmount(text) && (HAPPENED.test(text) || !ADVERT.test(text));
}

/** A code or secret, in any of these shapes. WORDS: what people and services call one. DIGITS: 4-8 of them, also in groups
 * ("123-456"). MIXED: letters and digits ("K7QF2M"), only where the text says it is the code. OTHER_KINDS: codes that aren't secret.
 * The server's phone_texts.py and NotificationRules.kt have the same text; a test there keeps them equal. */
const SECRET_WORDS = String.raw`(otp|one[\s-]?time|verification|verify|passcode|pass\s?code|password|pin|security\s+code|auth\w*\s+code|code|token)`;
const DIGITS = String.raw`\d(?:[ \u00a0\u202f\u2010-\u2015-]?\d){3,7}`;
const MIXED = String.raw`(?=[a-z-]*\d)[a-z0-9](?:-?[a-z0-9]){3,9}`;
const OTHER_KINDS = String.raw`(?<!transaction )(?<!trans )(?<!reference )(?<!ref )(?<!promo )(?<!referral )(?<!merchant )(?<!agent )(?<!branch )(?<!swift )(?<!sort )`;
const SHAPES = [
  String.raw`\bWORDS\b[^\n]{0,40}?\bDIGITS\b`,
  String.raw`\bDIGITS\b[^\n]{0,25}?\b(is\s+your|is\s+the|to\s+(?:log|sign)[\s-]?(?:in|on)|WORDS)\b`,
  String.raw`\b(?:use|enter|type)\s+(?:the\s+)?DIGITS\s+(?:to|for|as)\b`,
  String.raw`OTHER_KINDS\b(?:otp|passcode|password|pin|code|token)\s*(?:is\s*:?|:)\s*MIXED\b`,
  String.raw`\bMIXED\s+is\s+your\b[^\n]{0,25}?\bWORDS\b`,
].join("|");
const CODE_NEAR = new RegExp(SHAPES.replaceAll("WORDS", SECRET_WORDS).replaceAll("DIGITS", DIGITS).replaceAll("MIXED", MIXED)
  .replaceAll("OTHER_KINDS", OTHER_KINDS), "i");
const PIN_SHARED = /\b(your|new|default|temporary)\s+(momo\s+)?(pin|password)\s*(is|:)/i;

/** A one-time code, PIN or password: never sent. */
export function isSecret(text: string): boolean {
  return CODE_NEAR.test(text) || PIN_SHARED.test(text);
}

function blockedSender(from: string, blocked: string[]): boolean {
  const f = from.trim().toLowerCase();
  return blocked.some((b) => b.trim() && f === b.trim().toLowerCase());
}

export type Picked = { texts: PhoneText[]; dropped: number; codes: number; leftOut: number };

/** What may leave the phone: newest first, no codes, no blocked senders, at most 400, each cut to 400 characters.
 * With `money`, only texts about money, and more of them. `leftOut`: the older ones that didn't fit. */
export function textsToSend(raw: PhoneText[], blocked: string[], money = false): Picked {
  const most = money ? MAX_MONEY : MAX_TEXTS;
  let dropped = 0, codes = 0, leftOut = 0;
  const texts: PhoneText[] = [];
  for (const t of [...raw].sort((a, b) => b.at - a.at)) {
    const text = (t.text || "").trim();
    if (!text || (money && !isMoney(text))) continue;
    if (isSecret(text) || blockedSender(t.from || "", blocked)) {
      dropped += 1;
      if (isSecret(text)) codes += 1;
      continue;
    }
    if (texts.length >= most) {
      leftOut += 1;
      continue;
    }
    texts.push({ from: (t.from || "").slice(0, 60), at: t.at, text: text.slice(0, money ? MONEY_CHARS : MAX_CHARS) });
  }
  return { texts, dropped, codes, leftOut };
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Where a cited text is on the phone: its sender and time. Answers from before the time was kept have it only in
 * their title, to the minute. */
export function placeOf(s: { title: string; at?: number; from?: string }): { from: string; at: number; within: number } | null {
  if (s.at) return { from: s.from || "", at: s.at, within: 0 };
  const m = /^(.*), \w{3} (\d{2}) (\w{3}) (\d{4}) (\d{2}):(\d{2})$/.exec(s.title);
  const month = m ? MONTHS.indexOf(m[3]) : -1;
  if (!m || month < 0) return null;
  return { from: m[1], at: new Date(+m[4], month, +m[2], +m[5], +m[6]).getTime(), within: 59_999 };
}
