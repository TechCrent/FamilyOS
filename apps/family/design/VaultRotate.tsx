/**
 * Change a vault's key (vault security review M1; design §5.3).
 *
 * After someone's access ends, they may still hold the old key. The owner's phone makes a new
 * key, re-encrypts every secret's labels and item key under it, and seals it only to the owner
 * and to any read-only holder the owner keeps. Anything added or changed afterwards is out of
 * the old key's reach. Successors' packages are resealed by the usual seal-on-unlock step.
 */
import { useState } from "react";
import { View } from "react-native";
import { Card, ErrorNote, LinkButton, Meta, PrimaryButton, SecondaryButton, Title, ToggleRow } from "./ui";
import { useTheme } from "./theme";
import { errorText } from "@/lib/api";
import * as vc from "@/lib/vault/sodium";
import { loadChecks, maySeal, saveChecks } from "@/lib/vault/keychecks";
import type { VaultCall } from "./VaultSuccession";

type Reader = { account_id: string; name: string; public_key: string };
type Material = { key_version: number; readers: Reader[]; secrets: vc.StoredSecret[]; files?: vc.StoredFile[] };

export function RotateVaultKey({
  call,
  vault,
  keys,
  username,
  due,
  withStepUp,
  onDone,
}: {
  call: VaultCall;
  vault: { id: string; name: string; tags?: string[]; vaultKey: Uint8Array };
  keys: vc.KeyPair;
  username: string;
  /** The server flagged it: someone's access ended (e.g. a successor after the owner recovered). */
  due: boolean;
  withStepUp: (action: () => Promise<void>) => void;
  onDone: () => Promise<void>;
}) {
  const { colors } = useTheme();
  const [material, setMaterial] = useState<Material | null>(null);
  const [keep, setKeep] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const start = () =>
    withStepUp(async () => {
      setError(null);
      const m = await call<Material>(`/vaults/${vault.id}/rotate/`);
      setKeep(Object.fromEntries(m.readers.map((r) => [r.account_id, true])));
      setMaterial(m);
    });

  async function rotate() {
    if (!material) return;
    setBusy(true);
    setError(null);
    try {
      // Fresh each time: keys or secrets may have changed since the card opened (e.g. after re-checking a key).
      const fresh = await call<Material>(`/vaults/${vault.id}/rotate/`);
      setMaterial(fresh);
      const s = await vc.loadSodium();
      // Kept readers' keys come from the server: the same key check as succession applies (review H1).
      const store = await loadChecks(username);
      const readers: Reader[] = [];
      for (const r of fresh.readers.filter((x) => keep[x.account_id])) {
        if (!(await maySeal(username, r.account_id, vc.keyCode(s, r.public_key), store))) {
          throw new Error(`${r.name}'s key changed since you checked it. Check it again, or stop keeping their copy.`);
        }
        readers.push(r);
      }
      await saveChecks(username, store);
      const out = vc.rotateVault(s, keys, { id: vault.id, name: vault.name, tags: vault.tags }, vault.vaultKey, fresh.key_version + 1, fresh.secrets, readers, fresh.files || []);
      try {
        await call(`/vaults/${vault.id}/rotate/`, "POST", out.body);
      } finally {
        vc.wipe(s, out.vaultKey);
      }
      setMaterial(null);
      await onDone();
    } catch (e) {
      setError(errorText(e, "The key wasn't changed. Nothing in the vault was lost."));
    } finally {
      setBusy(false);
    }
  }

  if (!material) {
    return due ? (
      <Card style={{ marginBottom: 12, borderColor: colors.warning, borderWidth: 1 }}>
        <View style={{ padding: 16, gap: 8 }}>
          <Title size={16}>Change this vault&apos;s key</Title>
          <Meta>
            Someone who could read this vault no longer should. Change its key so nothing you add or change from now on
            can be read with the old one. Also consider changing the passwords that were in it.
          </Meta>
          <PrimaryButton label="Change the key" onPress={start} />
          {error ? <ErrorNote message={error} /> : null}
        </View>
      </Card>
    ) : (
      <View style={{ marginBottom: 12, alignItems: "flex-start" }}>
        <LinkButton label="Change this vault's key" onPress={start} />
      </View>
    );
  }

  return (
    <Card style={{ marginBottom: 12 }}>
      <View style={{ padding: 16, gap: 10 }}>
        <Title size={16}>Change this vault&apos;s key</Title>
        <Meta>
          {material.secrets.length} {material.secrets.length === 1 ? "secret is" : "secrets are"} re-encrypted on this phone. Your
          successors&apos; copies are resealed straight after.
        </Meta>
        {material.readers.map((r) => (
          <ToggleRow
            key={r.account_id}
            label={`Keep ${r.name}'s read-only access`}
            value={!!keep[r.account_id]}
            disabled={busy}
            onChange={(v) => setKeep((k) => ({ ...k, [r.account_id]: v }))}
          />
        ))}
        {material.readers.some((r) => !keep[r.account_id]) ? (
          <Meta>Anyone you don&apos;t keep can&apos;t open this vault afterwards, including what&apos;s in it now.</Meta>
        ) : null}
        <PrimaryButton label={busy ? "Changing the key…" : "Change the key"} disabled={busy} onPress={() => void rotate()} />
        <SecondaryButton label="Not now" disabled={busy} onPress={() => setMaterial(null)} />
        {error ? <ErrorNote message={error} /> : null}
      </View>
    </Card>
  );
}
