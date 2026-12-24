/**
 * Vault items on the phone: the form for each kind of item, what's shown when an item is opened,
 * and search and filters. Everything here works on
 * decrypted values in memory only; encrypting and saving stays in app/vault.tsx.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { CreditCard, IdCard, Images, KeyRound, KeySquare, Landmark, ListChecks, Lock, StickyNote, Wallet, Wifi, X } from "lucide-react-native";
import { Chips, LinkButton, Meta, PrimaryButton, TextField, ToggleRow } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useTheme } from "@/design/theme";
import { maskDate } from "@/lib/dates";
import { ITEM_TYPES, maskExpiry, parseTags, parseTotp, totpCode, type ItemType, type ItemValues } from "@/lib/vault/items";
import { cleanTags, MAX_TAGS } from "@/lib/vault/core";

const ICONS: Record<string, typeof Lock> = {
  login: KeyRound,
  card: CreditCard,
  bank_account: Landmark,
  identity: IdCard,
  note: StickyNote,
  wifi: Wifi,
  recovery_codes: ListChecks,
  api_key: KeySquare,
  digital_asset: Wallet,
  file: Images,
  other: Lock,
};

export function TypeIcon({ typeId, size = 20 }: { typeId: string; size?: number }) {
  const { colors } = useTheme();
  const I = ICONS[typeId] || Lock;
  return <I size={size} color={colors["text-secondary"]} strokeWidth={1.75} />;
}

// ---- tags ------------------------------------------------------------------------------

/** The tags chosen so far (tap one to remove it), a box to add more, and tags already in use. */
export function TagsField({ tags, onChange, suggestions, onTyping }: { tags: string[]; onChange: (tags: string[]) => void; suggestions: string[]; onTyping?: () => void }) {
  const { colors } = useTheme();
  const [typed, setTyped] = useState("");
  const add = (more: string[]) => {
    onChange(cleanTags([...tags, ...more]));
    setTyped("");
  };
  const offered = suggestions.filter((s) => !tags.some((t) => t.toLowerCase() === s.toLowerCase())).slice(0, 8);
  const pill = (label: string, onPress: () => void, on: boolean) => (
    <Pressable
      key={label}
      accessibilityRole="button"
      accessibilityLabel={on ? `Remove tag ${label}` : `Add tag ${label}`}
      onPress={onPress}
      style={{ flexDirection: "row", alignItems: "center", gap: 6, minHeight: 36, paddingHorizontal: 12, borderRadius: 18, borderWidth: 1, borderColor: on ? colors.text : colors.border }}
    >
      <Text style={{ color: on ? colors.text : colors["text-secondary"], fontFamily: FONT.strong, fontSize: 13 }}>{label}</Text>
      {on ? <X size={14} color={colors.text} /> : null}
    </Pressable>
  );
  return (
    <View style={{ marginBottom: 8 }}>
      <TextField
        label="Tags"
        hint={tags.length >= MAX_TAGS ? `Up to ${MAX_TAGS} tags.` : "Separate tags with commas."}
        autoCapitalize="none"
        value={typed}
        editable={tags.length < MAX_TAGS}
        onChangeText={(text) => {
          // A tag still being typed isn't in the draft yet, so report it as activity for the vault's idle lock.
          onTyping?.();
          // Only the words before the last comma are finished tags; what follows is still being typed,
          // so a box that hasn't cleared yet never adds "t", "te", "tes".
          const cut = text.lastIndexOf(",");
          if (cut < 0) return setTyped(text);
          const done = parseTags(text.slice(0, cut));
          if (done.length) onChange(cleanTags([...tags, ...done]));
          setTyped(text.slice(cut + 1).replace(/^\s+/, ""));
        }}
        onSubmitEditing={() => add(parseTags(typed))}
        onBlur={() => typed.trim() && add(parseTags(typed))}
        returnKeyType="done"
      />
      {tags.length ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: -8, marginBottom: 12 }}>{tags.map((t) => pill(t, () => onChange(tags.filter((x) => x !== t)), true))}</View> : null}
      {offered.length && tags.length < MAX_TAGS ? (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8, marginBottom: 12 }}>{offered.map((t) => pill(t, () => add([t]), false))}</View>
      ) : null}
    </View>
  );
}

/** Small tag labels under an item or vault. */
export function TagLine({ tags }: { tags?: string[] }) {
  const { colors } = useTheme();
  if (!tags?.length) return null;
  return <Text style={{ color: colors["text-secondary"], fontFamily: FONT.strong, fontSize: 12, marginTop: 4 }}>{tags.map((t) => `#${t}`).join("  ")}</Text>;
}

// ---- the form ----------------------------------------------------------------------------

export type ItemDraft = { typeId: string; title: string; values: ItemValues; tags: string[]; highRisk: boolean };

export function ItemEditor({
  busy,
  initial,
  knownTags,
  generate,
  onSave,
  onCancel,
  onActivity,
}: {
  busy: boolean;
  /** Editing an item; a new item when absent. Its kind can't change once saved. */
  initial?: ItemDraft;
  knownTags: string[];
  generate: () => Promise<string>;
  onSave: (draft: ItemDraft) => void;
  onCancel: () => void;
  /** Told on every change, so typing keeps the vault open like a tap does. */
  onActivity?: () => void;
}) {
  const [d, setD] = useState<ItemDraft>(initial || { typeId: "login", title: "", values: {}, tags: [], highRisk: false });
  const activity = useRef(onActivity);
  activity.current = onActivity;
  useEffect(() => {
    activity.current?.();
  }, [d]);
  const type = ITEM_TYPES.find((t) => t.id === d.typeId) || ITEM_TYPES[0];
  const set = (key: string, value: string) => setD({ ...d, values: { ...d.values, [key]: value } });
  const totpError = d.values.totp?.trim() ? ("error" in parseTotp(d.values.totp) ? (parseTotp(d.values.totp) as { error: string }).error : null) : null;
  const digitalAsset = type.id === "digital_asset";
  return (
    <View>
      {initial ? null : (
        <View style={{ marginBottom: 16 }}>
          <Chips sections label="Kind" value={d.typeId} options={ITEM_TYPES.map((t) => ({ id: t.id, label: t.label }))} onChange={(typeId) => setD({ ...d, typeId })} />
        </View>
      )}
      <TextField label="Title" value={d.title} onChangeText={(title) => setD({ ...d, title })} placeholder={titleExample(type)} />
      {type.fields.map((f) => {
        const value = d.values[f.key] || "";
        if (f.kind === "choice") {
          return (
            <View key={f.key} style={{ marginBottom: 16 }}>
              <Meta style={{ marginBottom: 6 }}>{f.label}</Meta>
              <Chips sections label={f.label} value={value} options={(f.choices || []).map((c) => ({ id: c, label: c }))} onChange={(v) => set(f.key, v)} />
            </View>
          );
        }
        const lines = f.kind === "multiline" || f.kind === "secretLines";
        const secretish = f.kind === "secret" || f.kind === "secretLines" || f.kind === "totp";
        return (
          <View key={f.key}>
            <TextField
              label={f.label}
              value={value}
              placeholder={f.kind === "date" ? "DD/MM/YYYY" : f.placeholder}
              keyboardType={f.kind === "date" ? "number-pad" : f.keyboard || "default"}
              autoCapitalize={secretish || f.keyboard === "email-address" || f.keyboard === "url" ? "none" : "sentences"}
              autoCorrect={!secretish}
              multiline={lines}
              error={f.kind === "totp" ? totpError : null}
              style={lines ? { minHeight: 72, textAlignVertical: "top" } : undefined}
              onChangeText={(v) => set(f.key, f.kind === "date" ? maskDate(v) : f.key === "expiry" ? maskExpiry(v) : v)}
            />
            {f.generate ? (
              <View style={{ marginTop: -8, marginBottom: 8, alignItems: "flex-start" }}>
                <LinkButton label="Generate a password" onPress={async () => set(f.key, await generate())} />
              </View>
            ) : null}
          </View>
        );
      })}
      <TagsField tags={d.tags} onChange={(tags) => setD({ ...d, tags })} suggestions={knownTags} onTyping={() => activity.current?.()} />
      {digitalAsset ? (
        <Meta style={{ marginBottom: 16 }}>Always high-risk: shown only in this app, after confirming it’s you.</Meta>
      ) : (
        <ToggleRow label="High-risk: confirm it’s me every time" value={d.highRisk} onChange={(highRisk) => setD({ ...d, highRisk })} style={{ marginBottom: 12 }} />
      )}
      {!d.title.trim() ? <Meta style={{ marginBottom: 8 }}>Give it a title to save it.</Meta> : null}
      <PrimaryButton label="Save" disabled={!d.title.trim() || !!totpError} busy={busy} onPress={() => onSave(d)} />
      <View style={{ marginTop: 8, alignItems: "center" }}>
        <LinkButton label="Cancel" onPress={onCancel} />
      </View>
    </View>
  );
}

function titleExample(type: ItemType): string {
  return (
    { login: "e.g. Gmail", card: "e.g. Visa debit", bank_account: "e.g. Savings account", identity: "e.g. My passport", note: "e.g. Safe combination", wifi: "e.g. Home Wi-Fi" } as Record<string, string>
  )[type.id] || "";
}

// ---- an opened item ------------------------------------------------------------------------

/** Every filled-in field, with Copy on the ones people copy. Authenticator codes refresh on their own. */
export function ItemContents({ type, values, onCopy }: { type: ItemType; values: ItemValues; onCopy: (value: string) => void }) {
  const { colors } = useTheme();
  return (
    <View style={{ marginTop: 6 }}>
      {type.fields.map((f) => {
        const value = values[f.key];
        if (!value) return null;
        if (f.kind === "totp") return <TotpCode key={f.key} setupKey={value} onCopy={onCopy} />;
        const secretish = f.kind === "secret" || f.kind === "secretLines";
        return (
          <View key={f.key} style={{ marginTop: 10 }}>
            <Meta>{f.label}</Meta>
            <Text
              selectable={false}
              style={
                secretish
                  ? { color: colors.text, fontFamily: "monospace", fontSize: 15, marginTop: 4, padding: 12, borderRadius: 8, backgroundColor: colors["surface-2"] }
                  : { color: colors.text, fontFamily: FONT.body, fontSize: 15, marginTop: 2 }
              }
            >
              {value}
            </Text>
            {f.kind === "multiline" && !secretish ? null : (
              <View style={{ alignItems: "flex-start" }}>
                <LinkButton label={`Copy ${inSentence(f.label)}`} onPress={() => onCopy(value)} />
              </View>
            )}
          </View>
        );
      })}
    </View>
  );
}

/** "Card number" -> "card number", but "PIN" and "CVV" stay in capitals. */
function inSentence(label: string): string {
  const [first, ...rest] = label.split(" ");
  return [first === first.toUpperCase() ? first : first[0].toLowerCase() + first.slice(1), ...rest].join(" ");
}

function TotpCode({ setupKey, onCopy }: { setupKey: string; onCopy: (value: string) => void }) {
  const { colors } = useTheme();
  const key = useMemo(() => parseTotp(setupKey), [setupKey]);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  if ("error" in key) return <Meta style={{ marginTop: 10 }}>{key.error}</Meta>;
  const { code, secondsLeft } = totpCode(key, now);
  const spaced = code.length === 6 ? `${code.slice(0, 3)} ${code.slice(3)}` : code;
  return (
    <View style={{ marginTop: 10 }}>
      <Meta>Authenticator code</Meta>
      <Text accessibilityLabel={`Code ${code.split("").join(" ")}, ${secondsLeft} seconds left`} style={{ color: colors.text, fontFamily: "monospace", fontSize: 21, marginTop: 4, letterSpacing: 2 }}>
        {spaced} <Text style={{ color: colors["text-secondary"], fontSize: 13, letterSpacing: 0 }}>{secondsLeft}s</Text>
      </Text>
      <View style={{ alignItems: "flex-start" }}>
        <LinkButton label="Copy code" onPress={() => onCopy(code)} />
      </View>
    </View>
  );
}

// ---- search and filters ----------------------------------------------------------------------

export function ItemFilters({
  query,
  onQuery,
  typeId,
  onType,
  tag,
  onTag,
  typeIds,
  tags,
}: {
  query: string;
  onQuery: (q: string) => void;
  typeId: string;
  onType: (id: string) => void;
  tag: string;
  onTag: (t: string) => void;
  /** Only the kinds this vault has. */
  typeIds: string[];
  tags: string[];
}) {
  return (
    <View style={{ marginTop: 16 }}>
      <TextField label="Search this vault" value={query} onChangeText={onQuery} autoCapitalize="none" autoCorrect={false} placeholder="Title, username, tag…" />
      {typeIds.length > 1 ? (
        <View style={{ marginTop: -4, marginBottom: 8 }}>
          <Chips
            sections
            label="Kind"
            value={typeId}
            options={[{ id: "", label: "All kinds" }, ...ITEM_TYPES.filter((t) => typeIds.includes(t.id)).map((t) => ({ id: t.id, label: t.label }))]}
            onChange={onType}
          />
        </View>
      ) : null}
      {tags.length ? (
        <View style={{ marginBottom: 8 }}>
          <Chips sections label="Tag" value={tag} options={[{ id: "", label: "All tags" }, ...tags.map((t) => ({ id: t, label: `#${t}` }))]} onChange={onTag} />
        </View>
      ) : null}
    </View>
  );
}
