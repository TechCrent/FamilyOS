/**
 * Vault succession on the phone.
 *
 * - SuccessionPanel: the owner chooses a 1st, 2nd and 3rd successor for all their vaults,
 *   or a separate line for one vault, and sees whether each successor is covered.
 * - InheritanceOffers: a vault left to you appears here, in your Vault tab, to accept.
 * - OwnerReleaseBanner: if you've been recorded as deceased or incapacitated, cancel it.
 */
import { useCallback, useEffect, useState } from "react";
import { View } from "react-native";
import { Body, Card, Chips, ErrorNote, Facts, LinkButton, Meta, PrimaryButton, SecondaryButton, SectionHead, StatusDot, TextField, Title } from "./ui";
import { ChoiceSheet } from "./ChoiceSheet";
import { errorText } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/format";
import { getQuietKey } from "@/lib/vault/quiet";
import * as vc from "@/lib/vault/sodium";
import { clearCheck, loadChecks, markChecked, maySeal, saveChecks, stateOf, type KeyCheck } from "@/lib/vault/keychecks";

export type VaultCall = <T>(path: string, method?: string, body?: unknown) => Promise<T>;

type Person = { position: number; person_id: string; name: string };
type Coverage = { position: number; name: string; state: "ready" | "needs_phone" };
type Release = {
  id: string; status: string; status_label: string; kind: "deceased" | "incapacitated"; owner: string;
  waiting_until: string; offered_at: string | null; offer_expires_at: string | null; ownership_at: string | null;
  can_accept: boolean; can_decline: boolean; can_open: boolean; can_cancel: boolean;
};
type Plans = {
  line: Person[]; waiting_hours: number; releases: Release[];
  vaults: { vault_id: string; own_line: boolean; successors: Person[] | null; coverage: Coverage[] }[];
  /** Who may be chosen, as the server decides (living adult members with the app, not you). */
  candidates: { person_id: string; name: string }[];
  /** Each successor's keys; the phone computes their check codes itself. */
  successors: { successor_id: string; name: string; keys: { target: string; label: string; public_key: string }[] }[];
};

const WAITS = [
  { id: "72", label: "3 days" },
  { id: "168", label: "7 days" },
  { id: "336", label: "14 days" },
  { id: "720", label: "30 days" },
];

// ---------------------------------------------------------------- the owner's line

export function SuccessionPanel({
  call,
  vaultNames,
  withStepUp,
  username,
  onChanged,
  onClose,
}: {
  call: VaultCall;
  /** After the line changes: seal for the new successors now, while the vault is open. */
  onChanged: () => Promise<void>;
  /** Names of the vaults this person owns, decrypted on the phone. */
  vaultNames: Record<string, string>;
  /** Runs the action after the person confirms it's them (the vault's step-up). */
  withStepUp: (action: () => Promise<void>) => void;
  /** The signed-in username: key checks are kept on this phone, per person. */
  username: string;
  onClose: () => void;
}) {
  const [plans, setPlans] = useState<Plans | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ vaultId: string | null; current: Person[] } | null>(null);
  const [checks, setChecks] = useState<Record<string, KeyCheck>>({});
  const [codes, setCodes] = useState<Record<string, { label: string; code: string }[]>>({});

  // Check codes, computed on this phone from the keys the server lists.
  useEffect(() => {
    if (!plans) return;
    void (async () => {
      const s = await vc.loadSodium();
      setCodes(Object.fromEntries(plans.successors.map((x) => [x.successor_id, x.keys.map((k) => ({ label: k.label, code: vc.keyCode(s, k.public_key) }))])));
      setChecks(await loadChecks(username));
    })().catch(() => undefined);
  }, [plans, username]);

  const load = useCallback(() => {
    call<Plans>("/succession/").then(setPlans).catch((e) => setError(errorText(e)));
  }, [call]);
  useEffect(load, [load]);

  const options = [{ id: "", label: "Nobody" }, ...(plans?.candidates || []).map((c) => ({ id: c.person_id, label: c.name }))];

  function save(vaultId: string | null, ids: string[], waitingHours?: number) {
    withStepUp(async () => {
      const body: Record<string, unknown> = { successors: ids.filter(Boolean) };
      if (vaultId) body.vault_id = vaultId;
      if (waitingHours) body.waiting_hours = waitingHours;
      await call<Plans>("/succession/", "PUT", body);
      await onChanged().catch(() => undefined);
      setPlans(await call<Plans>("/succession/"));
    });
  }

  if (!plans) return error ? <ErrorNote message={error} onRetry={load} /> : <Meta>Loading…</Meta>;

  const names = (list: Person[]) => (list.length ? list.map((p) => `${p.position}. ${p.name}`).join("   ") : "Nobody chosen");

  return (
    <View style={{ marginTop: 8 }}>
      <SectionHead title="Who inherits your vaults" action={{ label: "Done", onPress: onClose }} />
      <Meta>
        If you die or become incapacitated, and two family members (or a family vote) confirm it, your vaults pass to your
        successors after a waiting period you can cancel. They aren&apos;t told until then.
      </Meta>
      {error ? <ErrorNote message={error} /> : null}

      <Card style={{ marginTop: 12 }}>
        <View style={{ padding: 16, gap: 10 }}>
          <Title size={17}>All your vaults</Title>
          <Body>{names(plans.line)}</Body>
          <SecondaryButton label={plans.line.length ? "Change successors" : "Choose successors"} onPress={() => setEditing({ vaultId: null, current: plans.line })} />
          <Meta>Waiting period after it&apos;s confirmed</Meta>
          <Chips
            label="Waiting period"
            value={String(plans.waiting_hours)}
            options={WAITS}
            onChange={(id) => save(null, plans.line.map((p) => p.person_id), Number(id))}
          />
        </View>
      </Card>

      {plans.successors.length ? (
        <Card style={{ marginTop: 12 }}>
          <View style={{ padding: 16, gap: 10 }}>
            <Title size={16}>Check their keys</Title>
            <Meta>
              Ask each successor to open Me and read you their key codes, in person or on a call you trust. If they match,
              mark them checked. After that, this phone seals nothing to a key you haven&apos;t compared. Everyone has key codes,
              so comparing them doesn&apos;t tell anyone they&apos;re a successor.
            </Meta>
            {plans.successors.map((x) => {
              const mine = codes[x.successor_id] || [];
              const state = stateOf(checks[x.successor_id], mine.map((c) => c.code));
              return (
                <View key={x.successor_id} style={{ gap: 6, paddingTop: 6 }}>
                  <StatusDot
                    label={`${x.name}: ${state === "checked" ? "checked" : state === "changed" ? "a key changed, check again" : "not checked"}`}
                    tone={state === "checked" ? "success" : state === "changed" ? "danger" : "warning"}
                  />
                  {mine.map((c) => (
                    <Meta key={c.code}>{c.label}: {c.code}</Meta>
                  ))}
                  {state !== "checked" ? (
                    <LinkButton
                      label={`These match what ${x.name.split(" ")[0]} reads me`}
                      onPress={() => void (async () => {
                        await markChecked(username, x.successor_id, mine.map((c) => c.code));
                        await onChanged().catch(() => undefined);
                        setChecks(await loadChecks(username));
                        load();
                      })()}
                    />
                  ) : (
                    <LinkButton label="Forget this check" onPress={() => void clearCheck(username, x.successor_id).then(() => loadChecks(username)).then(setChecks)} />
                  )}
                </View>
              );
            })}
          </View>
        </Card>
      ) : null}

      {plans.vaults.map((v) => (
        <Card key={v.vault_id} style={{ marginTop: 12 }}>
          <View style={{ padding: 16, gap: 8 }}>
            <Title size={16}>{vaultNames[v.vault_id] || "Vault"}</Title>
            <Body>{v.own_line ? names(v.successors || []) : "Uses the line for all your vaults"}</Body>
            {v.coverage.map((c) => {
              // Not sealed because a checked successor's key changed: say so, rather than "needs your phone".
              const who = plans.successors.find((x) => x.name === c.name);
              const held = c.state !== "ready" && who
                && stateOf(checks[who.successor_id], (codes[who.successor_id] || []).map((k) => k.code)) === "changed";
              return (
                <StatusDot
                  key={c.position}
                  label={`${c.name}: ${c.state === "ready" ? "ready" : held ? "held back until you check their keys" : "needs your phone to finish"}`}
                  tone={c.state === "ready" ? "success" : held ? "danger" : "warning"}
                />
              );
            })}
            <View style={{ flexDirection: "row", gap: 20 }}>
              <LinkButton
                label={v.own_line ? "Change this vault's line" : "Give this vault its own line"}
                onPress={() => setEditing({ vaultId: v.vault_id, current: v.successors || plans.line })}
              />
              {v.own_line ? (
                <LinkButton
                  label="Use the main line"
                  onPress={() => withStepUp(async () => {
                    await call(`/succession/vaults/${v.vault_id}/`, "DELETE");
                    await onChanged().catch(() => undefined);
                    setPlans(await call<Plans>("/succession/"));
                  })}
                />
              ) : null}
            </View>
          </View>
        </Card>
      ))}
      <Meta style={{ marginTop: 12 }}>
        &quot;Needs your phone&quot; clears by itself the next time you unlock your vault on this phone.
      </Meta>

      <ChoiceSheet
        open={editing !== null}
        title={editing?.vaultId ? `Successors for ${vaultNames[editing.vaultId] || "this vault"}` : "Successors for all your vaults"}
        intro="Chosen from the family. If the 1st declines, isn't available or has died, the 2nd is offered it, then the 3rd."
        fields={["1st successor", "2nd successor", "3rd successor"].map((label, i) => ({
          name: `p${i}`,
          label,
          kind: "choice" as const,
          options,
          initial: editing?.current[i]?.person_id || "",
        }))}
        submitLabel="Save"
        onClose={() => setEditing(null)}
        onSubmit={async (values) => {
          const target = editing;
          setEditing(null);
          save(target?.vaultId ?? null, [values.p0, values.p1, values.p2]);
        }}
      />
    </View>
  );
}

// ---------------------------------------------------------------- the successor

export function InheritanceOffers({
  call,
  username,
  keys,
  onOpened,
  refreshKey,
  openedIds = [],
}: {
  call: VaultCall;
  username: string;
  /** Changes when the vault list changes (e.g. an inherited vault was kept), to reload the offers. */
  refreshKey?: number;
  /** Releases whose vaults are already open on this phone, waiting to be kept. */
  openedIds?: string[];
  /** The person's own vault keys, if their vault is unlocked (for packages sealed to them). */
  keys: vc.KeyPair | null;
  onOpened: (opened: { releaseId: string; vaultKey: Uint8Array; name: string }) => void;
}) {
  const [offers, setOffers] = useState<Release[]>([]);
  // One password per offer: two cards must not share a field.
  const [passwords, setPasswords] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDecline, setConfirmDecline] = useState<string | null>(null);

  const load = useCallback(() => {
    call<Release[]>("/inheritance/").then(setOffers).catch(() => setOffers([]));
  }, [call]);
  useEffect(load, [load, refreshKey]);

  async function act(id: string, fn: () => Promise<void>) {
    setBusy(id);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
      // Reloaded even when a later step fails, so an accepted offer shows as accepted.
      load();
    }
  }

  async function open(r: Release) {
    const pkg = await call<{ vault_id: string; name_nonce: string; name_ct: string; packages: { target: string; sealed_key: string }[] }>(
      `/inheritance/${r.id}/package/`,
    );
    const s = await vc.loadSodium();
    const vault = { id: pkg.vault_id, name_nonce: pkg.name_nonce, name_ct: pkg.name_ct };
    const quiet = await getQuietKey(username);
    for (const p of pkg.packages) {
      const k = p.target === "quiet" ? quiet : keys;
      if (!k) continue;
      try {
        const opened = vc.openInheritedVault(s, k, vault, p.sealed_key);
        onOpened({ releaseId: r.id, ...opened });
        return;
      } catch {
        /* try the next package */
      }
    }
    throw new Error(keys ? "This phone can't open it." : "Unlock your vault first, then open it.");
  }

  if (!offers.length) return null;
  return (
    <View style={{ marginTop: 16 }}>
      {offers.map((r) => {
        // Several vaults from one person look alike until opened (their names are encrypted): number them.
        const same = offers.filter((x) => x.owner === r.owner);
        const nth = same.length > 1 ? ` (${same.indexOf(r) + 1} of ${same.length})` : "";
        const password = passwords[r.id] || "";
        return (
        <Card key={r.id} style={{ marginBottom: 12 }}>
          <View style={{ padding: 16, gap: 10 }}>
            <Title size={17}>A vault left to you by {r.owner}{nth}</Title>
            <Facts
              items={[
                ["Because", r.kind === "deceased" ? `${r.owner} has died` : `${r.owner} is incapacitated`],
                ["What you get", r.kind === "deceased" ? "The vault becomes yours" : "Read-only for now; yours after 6 months unless they recover"],
                ["Answer by", r.offer_expires_at ? formatDate(r.offer_expires_at) : null],
              ]}
            />
            {r.can_accept ? (
              <>
                <TextField label="Your sign-in password" secureTextEntry autoCapitalize="none" value={password}
                  onChangeText={(v) => setPasswords((p) => ({ ...p, [r.id]: v }))} />
                <PrimaryButton label="Accept" busy={busy === r.id} disabled={!password}
                  onPress={() => void act(r.id, async () => {
                    await call(`/inheritance/${r.id}/accept/`, "POST", { password });
                    setPasswords((p) => ({ ...p, [r.id]: "" }));
                    await open({ ...r, can_open: true });
                  })} />
              </>
            ) : null}
            {r.status === "accepted" && !openedIds.includes(r.id) ? (
              <Meta>{`Accepted. ${keys ? "Open it to keep it in your vault." : "Unlock your vault, then open it to keep it."}`}</Meta>
            ) : null}
            {r.can_open && openedIds.includes(r.id) ? <Meta>Accepted and open on this phone. Keep it below.</Meta> : null}
            {r.can_open && !openedIds.includes(r.id) ? <PrimaryButton label="Open it" busy={busy === r.id} onPress={() => void act(r.id, () => open(r))} /> : null}
            {r.can_decline && confirmDecline !== r.id ? (
              <SecondaryButton label="Decline (it passes to the next person)" danger onPress={() => setConfirmDecline(r.id)} />
            ) : null}
            {confirmDecline === r.id ? (
              <View style={{ gap: 8 }}>
                <Body>Decline for good? It passes to the next person in line, and you can&apos;t take it back.</Body>
                <SecondaryButton
                  label="Yes, decline"
                  danger
                  onPress={() => void act(r.id, () => call(`/inheritance/${r.id}/decline/`, "POST", {}).then(() => setConfirmDecline(null)))}
                />
                <LinkButton label="Keep the offer" onPress={() => setConfirmDecline(null)} />
              </View>
            ) : null}
          </View>
        </Card>
        );
      })}
      {error ? <ErrorNote message={error} /> : null}
    </View>
  );
}

// ---------------------------------------------------------------- the owner, if wrongly recorded

export function OwnerReleaseBanner({ call }: { call: VaultCall }) {
  const [releases, setReleases] = useState<Release[]>([]);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    // Account-scoped, so it still works after being (wrongly) recorded as deceased.
    call<Release[]>("/succession/releases/").then((rows) => setReleases(rows.filter((r) => r.can_cancel))).catch(() => setReleases([]));
  }, [call]);

  if (done) return <Meta style={{ marginTop: 12 }}>Cancelled. Your vaults stay yours, and the family&apos;s records have been corrected.</Meta>;
  if (!releases.length) return null;
  const first = releases[0];
  return (
    <Card style={{ marginTop: 16 }}>
      <View style={{ padding: 16, gap: 10 }}>
        <Title size={17}>Your vaults are set to pass on</Title>
        <Body>
          You were recorded as {first.kind === "deceased" ? "having died" : "incapacitated"}.{" "}
          {new Date(first.waiting_until) > new Date()
            ? `Your vaults go to your successors after ${formatDateTime(first.waiting_until)}.`
            : "Your vaults are being offered to your successors now."}{" "}
          If that&apos;s wrong, cancel now.
        </Body>
        <TextField label="Your sign-in password" secureTextEntry autoCapitalize="none" value={password} onChangeText={setPassword} />
        {error ? <ErrorNote message={error} /> : null}
        <PrimaryButton
          label="It's wrong: cancel"
          busy={busy}
          disabled={!password}
          onPress={async () => {
            setBusy(true);
            setError(null);
            try {
              await call(`/succession/releases/${first.id}/cancel/`, "POST", { password });
              setDone(true);
            } catch (e) {
              setError(errorText(e));
            } finally {
              setBusy(false);
            }
          }}
        />
      </View>
    </Card>
  );
}

/** On the owner's phone, after unlocking: seal every vault for every successor key that needs it. */
export async function sealForSuccessors(call: VaultCall, vaultKeys: Record<string, Uint8Array>, username: string): Promise<number> {
  const needed = await call<{ vault_id: string; successor_id: string; target: string; quiet_key_id: string | null; public_key: string; key_version: number }[]>(
    "/succession/seal/",
  );
  if (!needed.length) return 0;
  const s = await vc.loadSodium();
  // Never seal to a key the owner hasn't compared, once they have checked that successor (review H1).
  const store = await loadChecks(username);
  const allowed: typeof needed = [];
  for (const n of needed) {
    if (await maySeal(username, n.successor_id, vc.keyCode(s, n.public_key), store)) allowed.push(n);
  }
  await saveChecks(username, store);
  const packages = allowed
    .filter((n) => vaultKeys[n.vault_id])
    // Only the fields the server accepts (it refuses anything else).
    .map((n) => ({
      vault_id: n.vault_id,
      successor_id: n.successor_id,
      target: n.target,
      quiet_key_id: n.quiet_key_id,
      public_key: n.public_key,
      key_version: n.key_version,
      sealed_key: vc.sealForSuccessor(s, vaultKeys[n.vault_id], n.public_key),
    }));
  if (packages.length) await call("/succession/seal/", "POST", { packages });
  return packages.length;
}
