/**
 * Kinds of vault item and their fields.
 *
 * An item's fields are split in two, both encrypted on the phone:
 * - "list" fields go in the item's details (meta, vault key), so the list can show them;
 * - everything else goes in its contents (payload, the item's own key), shown only on Show.
 * The server sees only the broad category, as before.
 *
 * Pure TypeScript (no React Native), so it runs under node for tests.
 */
import type { SecretMeta, SecretPayload } from "./core";

export type FieldKind = "text" | "secret" | "multiline" | "secretLines" | "date" | "choice" | "totp";

export type Field = {
  key: string;
  label: string;
  kind: FieldKind;
  /** Stored in the details, so the list can show it. Never used for anything sensitive. */
  list?: boolean;
  choices?: string[];
  /** Offer the password generator. */
  generate?: boolean;
  keyboard?: "default" | "email-address" | "url" | "number-pad";
  placeholder?: string;
};

export type ItemType = {
  id: string;
  label: string;
  /** The broad category the server keeps (D12 §4). */
  category: string;
  fields: Field[];
  /** Where an item saved before types existed kept its main value ("password"). */
  primary?: string;
};

const notes: Field = { key: "notes", label: "Notes", kind: "multiline" };

export const ID_KINDS = ["Passport", "National ID card", "Driver's licence", "Voter ID", "Birth certificate", "Other"];

export const ITEM_TYPES: ItemType[] = [
  {
    id: "login",
    label: "Login",
    category: "login",
    primary: "password",
    fields: [
      { key: "username", label: "Username or email", kind: "text", list: true, keyboard: "email-address" },
      { key: "password", label: "Password", kind: "secret", generate: true },
      { key: "url", label: "Website or app", kind: "text", list: true, keyboard: "url", placeholder: "example.com" },
      { key: "totp", label: "Authenticator key", kind: "totp", placeholder: "Setup key or otpauth:// link" },
      notes,
    ],
  },
  {
    id: "card",
    label: "Bank card",
    category: "card",
    primary: "number",
    fields: [
      { key: "cardholder", label: "Name on card", kind: "text" },
      { key: "number", label: "Card number", kind: "secret", keyboard: "number-pad" },
      { key: "expiry", label: "Expiry", kind: "text", keyboard: "number-pad", placeholder: "MM/YY" },
      { key: "cvv", label: "Security code (CVV)", kind: "secret", keyboard: "number-pad" },
      { key: "pin", label: "PIN", kind: "secret", keyboard: "number-pad" },
      notes,
    ],
  },
  {
    id: "bank_account",
    label: "Bank or mobile money",
    category: "bank_account",
    primary: "account_number",
    fields: [
      { key: "provider", label: "Bank or provider", kind: "text", list: true, placeholder: "e.g. City Bank" },
      { key: "account_name", label: "Account name", kind: "text" },
      { key: "account_number", label: "Account or wallet number", kind: "secret", keyboard: "number-pad" },
      { key: "branch", label: "Branch", kind: "text" },
      { key: "pin", label: "PIN", kind: "secret", keyboard: "number-pad" },
      notes,
    ],
  },
  {
    id: "identity",
    label: "ID document",
    category: "identity",
    primary: "number",
    fields: [
      { key: "id_kind", label: "Kind", kind: "choice", list: true, choices: ID_KINDS },
      { key: "full_name", label: "Name on it", kind: "text" },
      { key: "number", label: "Number", kind: "secret" },
      { key: "issued", label: "Issued", kind: "date" },
      { key: "expires", label: "Expires", kind: "date" },
      notes,
    ],
  },
  {
    id: "note",
    label: "Secure note",
    category: "note",
    primary: "text",
    fields: [{ key: "text", label: "Note", kind: "multiline" }],
  },
  {
    id: "wifi",
    label: "Wi-Fi",
    category: "wifi",
    primary: "password",
    fields: [
      { key: "ssid", label: "Network name", kind: "text", list: true },
      { key: "password", label: "Password", kind: "secret", generate: true },
      notes,
    ],
  },
  {
    id: "recovery_codes",
    label: "Recovery codes",
    category: "recovery_codes",
    primary: "codes",
    fields: [{ key: "service", label: "For", kind: "text", list: true }, { key: "codes", label: "Codes", kind: "secretLines" }, notes],
  },
  {
    id: "api_key",
    label: "API key",
    category: "api_key",
    primary: "key",
    fields: [{ key: "service", label: "For", kind: "text", list: true }, { key: "key", label: "Key", kind: "secret" }, notes],
  },
  {
    id: "digital_asset",
    label: "Seed phrase or private key",
    category: "digital_asset",
    primary: "phrase",
    fields: [
      { key: "wallet", label: "Wallet", kind: "text", list: true },
      { key: "phrase", label: "Seed phrase or private key", kind: "secretLines" },
      notes,
    ],
  },
  {
    // The files themselves are added once the item is saved, from the item.
    id: "file",
    label: "Files and pictures",
    category: "file",
    fields: [notes],
  },
  {
    id: "other",
    label: "Other",
    category: "other",
    primary: "value",
    fields: [{ key: "value", label: "Secret", kind: "secret", generate: true }, notes],
  },
];

const BY_ID = Object.fromEntries(ITEM_TYPES.map((t) => [t.id, t]));

/** An item's type: from its details, or, for items saved before types existed, from its category. */
export function typeOf(meta: Pick<SecretMeta, "type">, category: string): ItemType {
  return BY_ID[meta.type || ""] || BY_ID[category] || BY_ID.other;
}

export type ItemValues = Record<string, string>;

/** Every field's value, for showing or editing. Old items keep their value under "password". */
export function readValues(type: ItemType, meta: SecretMeta, payload: SecretPayload | null): ItemValues {
  const out: ItemValues = {};
  for (const f of type.fields) {
    const v = f.list ? (meta as Record<string, unknown>)[f.key] : payload?.[f.key];
    if (typeof v === "string" && v) out[f.key] = v;
  }
  // Saved before types existed: one secret value ("password"), notes, and a username in the details.
  if (payload && type.primary && !out[type.primary] && payload.password) out[type.primary] = payload.password;
  if (payload && !type.fields.some((f) => f.key === "notes") && payload.notes) {
    out[type.primary || "text"] = [out[type.primary || "text"], payload.notes].filter(Boolean).join("\n\n");
  }
  return out;
}

const last4 = (v?: string) => {
  const digits = (v || "").replace(/\D/g, "");
  return digits.length >= 4 ? `•••• ${digits.slice(-4)}` : "";
};

/** A safe reminder for the list: never a password, PIN or full number. */
export function hintFor(type: ItemType, values: ItemValues): string {
  switch (type.id) {
    case "login":
      return values.username || values.url || "";
    case "card":
      return last4(values.number);
    case "bank_account":
      return [values.provider, last4(values.account_number)].filter(Boolean).join(" · ");
    case "identity":
      return values.id_kind || "";
    case "wifi":
      return values.ssid || "";
    default:
      return values.service || values.wallet || "";
  }
}

/** The details and contents to encrypt, plus the server's category. Empty fields are left out. */
export function buildItem(type: ItemType, title: string, values: ItemValues, tags: string[]) {
  const meta: SecretMeta = { title: title.trim(), type: type.id };
  const payload: SecretPayload = {};
  for (const f of type.fields) {
    const v = (values[f.key] || "").trim() === "" ? "" : f.kind === "multiline" || f.kind === "secretLines" ? values[f.key] : values[f.key].trim();
    if (!v) continue;
    if (f.list) (meta as Record<string, unknown>)[f.key] = v;
    else payload[f.key] = v;
  }
  const hint = hintFor(type, values);
  if (hint) meta.hint = hint;
  if (tags.length) meta.tags = tags;
  return { category: type.category, meta, payload };
}

/** The hint to show in the list, including for items saved before hints existed. */
export function listHint(meta: SecretMeta): string {
  return meta.hint || meta.username || "";
}

/** "0929" -> "09/29": a card's expiry as it's printed. */
export function maskExpiry(typed: string): string {
  const digits = typed.replace(/\D/g, "").slice(0, 4);
  return digits.length > 2 ? `${digits.slice(0, 2)}/${digits.slice(2)}` : digits;
}

// ---- search and tags ---------------------------------------------------------------

export type Searchable = { title: string; hint?: string; tags?: string[]; typeId: string; typeLabel: string };

const fold = (s: string) => s.toLocaleLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "");

/** Words typed match the title, the hint, a tag or the type; a chosen tag and type must match exactly. */
export function matches(item: Searchable, query: string, tag: string, typeId: string): boolean {
  if (typeId && item.typeId !== typeId) return false;
  if (tag && !(item.tags || []).some((t) => fold(t) === fold(tag))) return false;
  const words = fold(query).split(/\s+/).filter(Boolean);
  const hay = fold([item.title, item.hint || "", item.typeLabel, ...(item.tags || [])].join(" "));
  return words.every((w) => hay.includes(w));
}

/** Every tag in use, once each (ignoring case), in alphabetical order. */
export function tagsInUse(lists: (string[] | undefined)[]): string[] {
  const seen = new Map<string, string>();
  for (const list of lists) for (const t of list || []) if (!seen.has(fold(t))) seen.set(fold(t), t);
  return [...seen.values()].sort((a, b) => a.localeCompare(b));
}

/** "bank, family , Bank" -> ["bank", "family"]: commas separate tags. */
export function parseTags(text: string): string[] {
  return text.split(",").map((t) => t.trim()).filter(Boolean);
}

// ---- authenticator codes (TOTP, RFC 6238) --------------------------------------------

export type TotpKey = { secret: Uint8Array; digits: number; period: number };

function base32(text: string): Uint8Array | null {
  const clean = text.replace(/[\s-]/g, "").replace(/=+$/, "").toUpperCase();
  if (!clean || /[^A-Z2-7]/.test(clean)) return null;
  const out: number[] = [];
  let bits = 0;
  let value = 0;
  for (const ch of clean) {
    value = (value << 5) | "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(ch);
    bits += 5;
    if (bits >= 8) {
      out.push((value >>> (bits - 8)) & 0xff);
      bits -= 8;
    }
  }
  return new Uint8Array(out);
}

/** A setup key ("JBSW Y3DP ...") or an otpauth:// link. Only SHA-1, the kind nearly every service uses. */
export function parseTotp(text: string): TotpKey | { error: string } {
  const t = text.trim();
  if (t.toLowerCase().startsWith("otpauth://")) {
    const q = t.includes("?") ? t.slice(t.indexOf("?") + 1) : "";
    const params = Object.fromEntries(q.split("&").map((kv) => kv.split("=").map((x) => decodeURIComponent(x || ""))));
    if (params.algorithm && params.algorithm.toUpperCase() !== "SHA1") return { error: "This authenticator link uses a kind of code the vault can't make yet." };
    const secret = base32(params.secret || "");
    if (!secret || secret.length < 10) return { error: "That authenticator link has no valid key." };
    const digits = Number(params.digits || 6);
    const period = Number(params.period || 30);
    if (![6, 7, 8].includes(digits) || !(period >= 15 && period <= 120)) return { error: "That authenticator link isn't supported." };
    return { secret, digits, period };
  }
  const secret = base32(t);
  if (!secret || secret.length < 10) return { error: "That doesn't look like an authenticator setup key." };
  return { secret, digits: 6, period: 30 };
}

function rotl(x: number, n: number) {
  return (x << n) | (x >>> (32 - n));
}

export function sha1(msg: Uint8Array): Uint8Array {
  const len = msg.length;
  const padded = new Uint8Array(((len + 9 + 63) >> 6) << 6);
  padded.set(msg);
  padded[len] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 4, len * 8);
  view.setUint32(padded.length - 8, Math.floor((len * 8) / 2 ** 32));
  let [a0, b0, c0, d0, e0] = [0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476, 0xc3d2e1f0];
  const w = new Uint32Array(80);
  for (let off = 0; off < padded.length; off += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4);
    for (let i = 16; i < 80; i++) w[i] = rotl(w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16], 1);
    let [a, b, c, d, e] = [a0, b0, c0, d0, e0];
    for (let i = 0; i < 80; i++) {
      const [f, k] =
        i < 20 ? [(b & c) | (~b & d), 0x5a827999] : i < 40 ? [b ^ c ^ d, 0x6ed9eba1] : i < 60 ? [(b & c) | (b & d) | (c & d), 0x8f1bbcdc] : [b ^ c ^ d, 0xca62c1d6];
      const temp = (rotl(a, 5) + f + e + k + w[i]) >>> 0;
      e = d;
      d = c;
      c = rotl(b, 30) >>> 0;
      b = a;
      a = temp;
    }
    a0 = (a0 + a) >>> 0;
    b0 = (b0 + b) >>> 0;
    c0 = (c0 + c) >>> 0;
    d0 = (d0 + d) >>> 0;
    e0 = (e0 + e) >>> 0;
  }
  const out = new Uint8Array(20);
  const ov = new DataView(out.buffer);
  [a0, b0, c0, d0, e0].forEach((h, i) => ov.setUint32(i * 4, h));
  return out;
}

export function hmacSha1(key: Uint8Array, msg: Uint8Array): Uint8Array {
  const k = new Uint8Array(64);
  k.set(key.length > 64 ? sha1(key) : key);
  const inner = new Uint8Array(64 + msg.length);
  const outer = new Uint8Array(64 + 20);
  for (let i = 0; i < 64; i++) {
    inner[i] = k[i] ^ 0x36;
    outer[i] = k[i] ^ 0x5c;
  }
  inner.set(msg, 64);
  outer.set(sha1(inner), 64);
  return sha1(outer);
}

/** The current code and how many seconds it has left. */
export function totpCode(key: TotpKey, nowMs: number): { code: string; secondsLeft: number } {
  const step = Math.floor(nowMs / 1000 / key.period);
  const counter = new Uint8Array(8);
  const cv = new DataView(counter.buffer);
  cv.setUint32(0, Math.floor(step / 2 ** 32));
  cv.setUint32(4, step >>> 0);
  const mac = hmacSha1(key.secret, counter);
  const off = mac[19] & 0x0f;
  const bin = ((mac[off] & 0x7f) << 24) | (mac[off + 1] << 16) | (mac[off + 2] << 8) | mac[off + 3];
  const code = String(bin % 10 ** key.digits).padStart(key.digits, "0");
  return { code, secondsLeft: key.period - (Math.floor(nowMs / 1000) % key.period) };
}
