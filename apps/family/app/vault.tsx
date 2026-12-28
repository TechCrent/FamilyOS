/**
 * D12 personal vault on the phone (Phase 2). Everything is encrypted and
 * decrypted on this device (ADR 0002 D1). Unlock with the vault passphrase,
 * or with fingerprint/face using a device key kept in the phone's secure
 * storage (design §5.4). Locks as soon as the app leaves the foreground.
 * Seed phrases and private keys can be revealed here, and only here (D5).
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { AppState, StyleSheet, Text, View } from "react-native";
import { ShieldAlert } from "lucide-react-native";
import { ActionSheet, Body, Card, Chips, ErrorNote, LinkButton, Meta, PrimaryButton, Screen, SecondaryButton, SectionHead, Sheet, Skeleton, TextField, Title, ToggleRow } from "@/design/ui";
import { FONT } from "@/design/fonts";
import { useSession } from "@/lib/session";
import * as Clipboard from "expo-clipboard";
import * as ScreenCapture from "expo-screen-capture";
import { apiFetch } from "@/lib/api";
import { useTheme } from "@/design/theme";
import * as vc from "@/lib/vault/sodium";
import { forgetDeviceKey, lockKind, readDeviceKey, saveDeviceKey, savedKind, type LockKind } from "@/lib/vault/lock";
import { lockProblem } from "@/lib/vault/lockWords";
import { plainError } from "@/lib/plainError";
import { checkCooldown, unlockFailed, unlockSucceeded } from "@/lib/vault/cooldown";
import { InheritanceOffers, OwnerReleaseBanner, SuccessionPanel, sealForSuccessors, type VaultCall } from "@/design/VaultSuccession";
import { RotateVaultKey } from "@/design/VaultRotate";
import { WhoCanSee } from "@/design/WhoCanSee";
import { ItemContents, ItemEditor, ItemFilters, TagLine, TagsField, TypeIcon, type ItemDraft } from "@/design/VaultItems";
import { FileViewer, ItemFiles, type Described } from "@/design/VaultFiles";
import { clearVaultTemp, formatBytes, shareCopy, type Usage } from "@/lib/vault/files";
import { openOrShare, saveToPhone } from "@/lib/fileSave";
import { buildItem, listHint, matches, readValues, tagsInUse, typeOf, type ItemType } from "@/lib/vault/items";

/** Android gives apps a face unlock only when the phone's own face check is strong enough; the PIN always works. */
const LOCK_WAYS = "Fingerprint, PIN, pattern or password. Face too, if your phone allows it for apps.";

type ServerKeyset = vc.Keyset & {
  exists: true;
  recovery_confirmed: boolean;
  test_data_only: boolean;
  device_wrap: vc.DeviceWrap | null;
};
type ServerVault = {
  id: string;
  name_nonce: string;
  name_ct: string;
  sealed_key: string;
  key_version: number;
  /** "reader": inherited after an incapacity, read-only. */
  role: "owner" | "reader";
  inherited_from: string | null;
  /** Someone's access ended: the owner is asked to change the key (review M1). */
  rotation_due?: boolean;
};
type ServerSecret = vc.StoredSecret & {
  category: string;
  risk: "normal" | "high" | "digital_asset";
  revision: number;
  withheld?: boolean;
  is_archived?: boolean;
};
type Row = { secret: ServerSecret; meta: vc.SecretMeta; type: ItemType };
type Opened = { vault: ServerVault; vaultKey: Uint8Array; name: string; tags: string[] };
type Stage =
  | { name: "loading" }
  | { name: "unavailable"; message: string }
  | { name: "setup" }
  | { name: "kit"; recoveryKey: string; keys: vc.KeyPair }
  | { name: "locked"; keyset: ServerKeyset }
  | { name: "recover"; keyset: ServerKeyset }
  | { name: "new-passphrase"; keys: vc.KeyPair }
  | { name: "first-vault"; keys: vc.KeyPair }
  | { name: "open"; keyset: ServerKeyset };

const AUTO_LOCK_MS = 5 * 60 * 1000;
const CLIPBOARD_CLEAR_MS = 30 * 1000;
const MIN_PASSPHRASE = 12;
const MAX_VAULT_NAME = 60;
/** The server accepts a password confirmation for 5 minutes; the phone asks again a little before that runs out. */
const STEP_UP_FRESH_MS = 4.5 * 60 * 1000;
const NAME_IDEAS = ["Personal", "Bank and money", "Work", "Family documents"];

export default function VaultScreen() {
  // The session lives in secure storage now, not in route parameters.
  const { session } = useSession();
  const token = session?.token;
  const familyGroupId = session?.familyGroupId;
  const username = session?.username;
  const { colors } = useTheme();

  const call = useCallback(
    <T,>(path: string, method = "GET", body?: unknown) =>
      apiFetch<T>(`/vault${path}`, {
        method,
        token,
        familyGroupId,
        body: body === undefined ? undefined : JSON.stringify(body),
      }),
    [token, familyGroupId],
  );
  const report = useCallback(
    (action: string, vaultId?: string, secretId?: string) => {
      call("/events/", "POST", { action, vault_id: vaultId, secret_id: secretId }).catch(() => undefined);
    },
    [call],
  );

  const [stage, setStage] = useState<Stage>({ name: "loading" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // How this phone opens the vault, when that is on: its whole lock, or the older way that takes a fingerprint only.
  const [savedLock, setSavedLock] = useState<LockKind | null>(null);
  const [testOnly, setTestOnly] = useState(true);
  const [rows, setRows] = useState<Row[]>([]);
  const [revealed, setRevealed] = useState<Record<string, vc.SecretPayload>>({});
  const [stepUp, setStepUp] = useState<null | (() => Promise<void>)>(null);
  // When "Confirm it's you" last succeeded here. Only a hint: the server still checks every protected action.
  const lastStepUp = useRef(0);
  const [archivedItems, setArchivedItems] = useState<Row[] | null>(null);
  const [confirmArchive, setConfirmArchive] = useState<Row | null>(null);
  const [vaultName, setVaultName] = useState("");
  const keysRef = useRef<vc.KeyPair | null>(null);
  const openedRef = useRef<Opened | null>(null);
  // Every vault this person holds, opened; the one on screen is openedRef.
  const allRef = useRef<Opened[]>([]);
  const [vaultTabs, setVaultTabs] = useState<{ id: string; name: string; tags: string[] }[]>([]);
  // Finding vaults (by name or tag) and items inside the open vault.
  const [vaultQuery, setVaultQuery] = useState("");
  const [vaultTag, setVaultTag] = useState("");
  const [query, setQuery] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [tagFilter, setTagFilter] = useState("");
  // The item form: a new item, or an opened item being changed.
  const [editor, setEditor] = useState<null | { row?: Row; draft?: ItemDraft }>(null);
  // Files: the one open in the viewer, storage used, and a nudge to reload an item's file list.
  const [viewing, setViewing] = useState<Described | null>(null);
  const [fileNote, setFileNote] = useState<string | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [filesKey, setFilesKey] = useState(0);
  // While the camera or a picker is open the app is in the background: don't lock for that.
  const holdLockRef = useRef(false);
  const [showSuccession, setShowSuccession] = useState(false);
  // A vault left to them, opened from its package, waiting to be kept (resealed to their own key).
  // Vaults left to them, opened from their packages, waiting to be kept (resealed to their own key).
  const pendingRef = useRef<{ releaseId: string; vaultKey: Uint8Array; name: string }[]>([]);
  const [pendingName, setPendingName] = useState<string | null>(null);
  const [offersKey, setOffersKey] = useState(0);
  // Managing vaults: the menu, the name sheet (new or rename) and the archived list.
  const [manageOpen, setManageOpen] = useState(false);
  const [nameSheet, setNameSheet] = useState<null | "new" | "rename">(null);
  const [archived, setArchived] = useState<null | { id: string; name: string }[]>(null);
  const idleTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadKeyset = useCallback(async () => {
    const ks = await call<ServerKeyset | { exists: false; test_data_only: boolean }>("/keyset/");
    setTestOnly(ks.test_data_only);
    if (ks.exists && !ks.device_wrap) {
      // The server no longer has this device's wrap (e.g. it was revoked): drop the local key.
      await forgetDeviceKey(username || "");
    }
    setSavedLock(ks.exists && ks.device_wrap ? await savedKind(username || "") : null);
    setStage(ks.exists ? { name: "locked", keyset: ks } : { name: "setup" });
  }, [call, username]);

  const lock = useCallback(async () => {
    try {
      const s = await vc.loadSodium();
      vc.wipe(s, keysRef.current?.privateKey, ...allRef.current.map((o) => o.vaultKey));
    } catch {
      /* nothing was unlocked */
    }
    if (openedRef.current) report("locked", openedRef.current.vault.id);
    keysRef.current = null;
    openedRef.current = null;
    allRef.current = [];
    setVaultTabs([]);
    setShowSuccession(false);
    // Nothing about a locked vault stays on screen: close its menus and sheets too.
    setManageOpen(false);
    setNameSheet(null);
    setArchived(null);
    setArchivedItems(null);
    setConfirmArchive(null);
    // A lock ends the "Confirm it's you" grace period too.
    lastStepUp.current = 0;
    setEditor(null);
    setViewing(null);
    setFileNote(null);
    setUsage(null);
    void clearVaultTemp();
    setQuery("");
    setTypeFilter("");
    setTagFilter("");
    setRows([]);
    setRevealed({});
    setStepUp(null);
    await loadKeyset().catch((err) => setError(plainError(err)));
  }, [loadKeyset, report]);

  useEffect(() => {
    // Only once the session is ready, so the first request carries it.
    // Not while a vault is unlocked: a refreshed token must not flip an open vault back to "locked".
    if (!token || keysRef.current) return;
    setError(null);
    vc.loadSodium()
      .then(() => loadKeyset())
      .catch((err: Error) =>
        err instanceof vc.VaultUnavailableError
          ? setStage({ name: "unavailable", message: err.message })
          : setError(plainError(err)),
      );
  }, [loadKeyset, token]);

  // Lock the moment the app leaves the foreground, and after 5 minutes idle.
  useEffect(() => {
    if (stage.name !== "open" && stage.name !== "first-vault") return;
    const sub = AppState.addEventListener("change", (state) => {
      // Not on "inactive": iOS reports that while showing the Face ID prompt.
      if (state === "background" && !holdLockRef.current) void lock();
    });
    return () => sub.remove();
  }, [stage.name, lock]);
  const touch = useCallback(() => {
    if (idleTimer.current) clearTimeout(idleTimer.current);
    if (openedRef.current) idleTimer.current = setTimeout(() => void lock(), AUTO_LOCK_MS);
  }, [lock]);
  useEffect(() => {
    if (stage.name === "open") touch();
    return () => {
      if (idleTimer.current) clearTimeout(idleTimer.current);
    };
  }, [stage.name, touch]);

  // No screenshots or screen recording while any value is on screen.
  const showing = Object.keys(revealed).length > 0 || viewing !== null;
  useEffect(() => {
    if (!showing) return;
    ScreenCapture.preventScreenCaptureAsync("vault").catch(() => undefined);
    return () => {
      ScreenCapture.allowScreenCaptureAsync("vault").catch(() => undefined);
    };
  }, [showing]);

  async function guarded(fn: () => Promise<void>) {
    setError(null);
    setBusy(true);
    try {
      await fn();
    } catch (err) {
      setError(plainError(err));
    } finally {
      setBusy(false);
    }
  }

  /** The phone's lock didn't work: say so plainly, and stop offering a saved key that is no good any more. */
  async function lockFailed(err: unknown) {
    const { message, forget } = lockProblem(err);
    if (forget) {
      await forgetDeviceKey(username || "");
      setSavedLock(null);
    }
    if (message) throw new Error(message);
  }

  /**
   * A protected action. Within the server's 5-minute window after "Confirm it's you" it runs straight
   * away; otherwise, or if the server says the confirmation has run out, it asks first.
   */
  // Actions must be safe to run again: after a refusal the whole action runs once more after the prompt.
  function needsStepUp(action: () => Promise<void>) {
    if (Date.now() - lastStepUp.current >= STEP_UP_FRESH_MS) {
      setStepUp(() => action);
      return;
    }
    void guarded(async () => {
      try {
        await action();
      } catch (err) {
        if (err instanceof Error && /re-authenticate/i.test(err.message)) {
          lastStepUp.current = 0;
          setStepUp(() => action);
          return;
        }
        throw err;
      }
    });
  }
  const confirmed = (action: () => Promise<void>) => async () => {
    lastStepUp.current = Date.now();
    await action();
  };

  /** Items archived in the open vault, so they can be restored. */
  async function loadArchivedItems() {
    const o = openedRef.current;
    if (!o) return;
    const s = await vc.loadSodium();
    const list = await call<ServerSecret[]>(`/vaults/${o.vault.id}/secrets/?archived=true`);
    setArchivedItems(list.filter((x) => x.is_archived).map((secret) => {
      const meta = vc.decryptMeta(s, o.vault.id, o.vaultKey, secret);
      return { secret, meta, type: typeOf(meta, secret.category) };
    }));
  }

  async function refresh(o: Opened | null = openedRef.current) {
    if (!o) return;
    const s = await vc.loadSodium();
    const list = await call<ServerSecret[]>(`/vaults/${o.vault.id}/secrets/`);
    call<Usage>(`/vaults/${o.vault.id}/usage/`).then(setUsage).catch(() => setUsage(null));
    setRows(
      list.map((secret) => {
        const meta = vc.decryptMeta(s, o.vault.id, o.vaultKey, secret);
        return { secret, meta, type: typeOf(meta, secret.category) };
      }),
    );
  }

  async function openVault(keys: vc.KeyPair, selectId?: string) {
    const s = await vc.loadSodium();
    await clearVaultTemp(true); // anything decrypted or shared before this unlock
    // A vault left to them: keep it by resealing its key to their own vault key.
    for (const pending of pendingRef.current) {
      await call(`/inheritance/${pending.releaseId}/claim/`, "POST", { sealed_key: vc.resealToMe(s, pending.vaultKey, keys) });
      vc.wipe(s, pending.vaultKey);
    }
    pendingRef.current = [];
    setPendingName(null);
    const vaults = await call<ServerVault[]>("/vaults/");
    // No vault of their own yet (just activated, or only inherited ones): they name their first vault.
    if (!vaults.some((v) => v.role === "owner")) {
      keysRef.current = keys;
      setStage({ name: "first-vault", keys });
      return;
    }
    vc.wipe(s, ...allRef.current.map((o) => o.vaultKey));
    allRef.current = vaults.map((vault) => ({ vault, ...vc.openVault(s, keys, vault) }));
    const labels = allRef.current.map((o) =>
      [o.name, o.vault.inherited_from ? `from ${o.vault.inherited_from}` : null, o.vault.role === "reader" ? "read-only" : null]
        .filter(Boolean)
        .join(" · "),
    );
    // Two vaults can share a name (an inherited "Personal" beside your own): number the repeats.
    const seen: Record<string, number> = {};
    setVaultTabs(
      allRef.current.map((o, i) => {
        seen[labels[i]] = (seen[labels[i]] || 0) + 1;
        const repeats = labels.filter((l) => l === labels[i]).length;
        return { id: o.vault.id, name: repeats > 1 ? `${labels[i]} (${seen[labels[i]]})` : labels[i], tags: o.tags };
      }),
    );
    setOffersKey((k) => k + 1); // a kept inheritance is no longer an offer
    const o = allRef.current.find((x) => x.vault.id === selectId) || allRef.current[0];
    keysRef.current = keys;
    openedRef.current = o;
    setVaultName(o.name);
    const ks = await call<ServerKeyset>("/keyset/");
    setStage({ name: "open", keyset: ks });
    report("unlocked", o.vault.id);
    await refresh(o);
    // Seal each vault for its successors' current phones, quietly.
    const owned = allRef.current.filter((x) => x.vault.role === "owner");
    sealForSuccessors(call as VaultCall, Object.fromEntries(owned.map((x) => [x.vault.id, x.vaultKey])), username || "").catch(() => undefined);
  }

  /** A new vault, named on this phone; its name is encrypted with its own key before it's sent. */
  async function createNamedVault(keys: vc.KeyPair, name: string, tags: string[]) {
    const s = await vc.loadSodium();
    const id = uuid(s);
    const created = vc.createVault(s, keys, id, name.trim(), tags);
    vc.wipe(s, created.vaultKey);
    await call("/vaults/", "POST", created.body);
    await openVault(keys, id);
  }

  async function loadArchived() {
    const keys = keysRef.current;
    if (!keys) return;
    const s = await vc.loadSodium();
    const list = await call<ServerVault[]>("/vaults/?archived=true");
    setArchived(
      list.map((v) => {
        const opened = vc.openVault(s, keys, v);
        vc.wipe(s, opened.vaultKey);
        return { id: v.id, name: opened.name };
      }),
    );
  }

  async function switchVault(id: string) {
    setViewing(null);
    setQuery("");
    setTypeFilter("");
    setTagFilter("");
    setEditor(null);
    const o = allRef.current.find((x) => x.vault.id === id);
    if (!o) return;
    openedRef.current = o;
    setVaultName(o.name);
    setRevealed({});
    await guarded(() => refresh(o));
  }

  /** A vault left to them was opened from its package: keep it now, or after unlocking or setting up. */
  function inherited(opened: { releaseId: string; vaultKey: Uint8Array; name: string }) {
    pendingRef.current = [...pendingRef.current.filter((p) => p.releaseId !== opened.releaseId), opened];
    setPendingName(pendingRef.current.map((p) => `“${p.name}”`).join(" and "));
    if (keysRef.current) void guarded(() => openVault(keysRef.current!));
  }

  // Every stage shares the kit's screen: back arrow, title, the test-data warning and any error.
  // No bell here, so nothing pulls you away while the vault is open.
  const shell = (children: ReactNode) => (
    <Screen back bell={false} title="Vault" lead="Passwords and secrets, encrypted and decrypted only on this phone.">
      {testOnly ? <TestOnlyNotice /> : null}
      {error ? (
        <View style={{ marginTop: 12 }}>
          <ErrorNote message={error} />
        </View>
      ) : null}
      <OwnerReleaseBanner call={call as VaultCall} />
      {username ? <InheritanceOffers call={call as VaultCall} username={username} keys={keysRef.current} onOpened={inherited} refreshKey={offersKey} openedIds={pendingRef.current.map((p) => p.releaseId)} /> : null}
      {pendingName ? (
        <Card style={{ marginTop: 12, padding: 16 }}>
          <Body>
            {pendingName} {pendingRef.current.length > 1 ? "are" : "is"} open on this phone.{" "}
            {`To keep ${pendingRef.current.length > 1 ? "them" : "it"}, `}
            {stage.name === "setup"
              ? "create your own vault below: choose a passphrase and save your recovery kit."
              : stage.name === "kit"
                ? "save your recovery kit below."
                : "unlock your vault below."}
          </Body>
        </Card>
      ) : null}
      {children}
    </Screen>
  );

  if (stage.name === "loading") {
    return shell(
      <View style={{ marginTop: 16 }}>
        <Skeleton rows={2} />
      </View>,
    );
  }

  if (stage.name === "unavailable") {
    return shell(<Body style={{ marginTop: 16 }}>{stage.message}</Body>);
  }

  if (stage.name === "setup" || stage.name === "new-passphrase") {
    const isNew = stage.name === "new-passphrase";
    return shell(
      <>
        <PassphraseForm
          busy={busy}
          intro={
            isNew
              ? "Your recovery kit worked. Choose a new vault passphrase; your vault is unchanged."
              : "Activate your vault: choose a vault passphrase. It is different from your sign-in password and never leaves this phone."
          }
          submitLabel={isNew ? "Save new passphrase" : "Activate my vault"}
          onSubmit={(passphrase) => {
            if (stage.name === "new-passphrase") {
              const keys = stage.keys;
              needsStepUp(async () => {
                const s = await vc.loadSodium();
                await call("/keyset/passphrase/", "PUT", vc.newPassphraseWrap(s, passphrase, keys));
                await openVault(keys);
              });
              return;
            }
            void guarded(async () => {
              const s = await vc.loadSodium();
              const t0 = Date.now();
              const { keyset, keys, recoveryKey } = vc.createKeyset(s, passphrase);
              if (__DEV__) console.warn(`[vault-timing] setup ${Date.now() - t0} ms`);
              await call("/keyset/", "POST", keyset);
              setStage({ name: "kit", recoveryKey, keys });
            });
          }}
        />
        {stepUp ? <StepUp call={call} onDone={confirmed(stepUp)} onClose={() => setStepUp(null)} /> : null}
      </>,
    );
  }

  if (stage.name === "kit") {
    return shell(
      <>
        <RecoveryKit
          recoveryKey={stage.recoveryKey}
          busy={busy}
          onConfirmed={() =>
            guarded(async () => {
              await call("/keyset/recovery-confirmed/", "POST", {});
              await openVault(stage.keys);
            })
          }
        />
      </>,
    );
  }

  if (stage.name === "first-vault") {
    const keys = stage.keys;
    return shell(
      <View style={{ marginTop: 8 }}>
        <VaultNameForm
          heading="Name your vault"
          intro="You can make more vaults later, for example one for bank details and one for work."
          submitLabel="Create vault"
          busy={busy}
          onSubmit={(name, tags) => void guarded(() => createNamedVault(keys, name, tags))}
        />
      </View>,
    );
  }

  if (stage.name === "locked" || stage.name === "recover") {
    const keyset = stage.keyset;
    if (stage.name === "recover") {
      return shell(
        <>
          <SingleField
            heading="Use your recovery kit"
            label="Recovery key"
            busy={busy}
            submitLabel="Continue"
            onCancel={() => setStage({ name: "locked", keyset })}
            onSubmit={(text) =>
              guarded(async () => {
                await checkCooldown();
                const s = await vc.loadSodium();
                let keys: vc.KeyPair;
                try {
                  keys = vc.unlockWithRecoveryKey(s, keyset, text);
                } catch (err) {
                  await unlockFailed();
                  throw err;
                }
                await unlockSucceeded();
                setStage({ name: "new-passphrase", keys });
              })
            }
          />
        </>,
      );
    }
    return shell(
      <>
        {keyset.device_wrap && savedLock ? (
          <View style={{ marginTop: 20 }}>
          <PrimaryButton
            label={savedLock === "phone" ? "Unlock with your phone's lock" : "Unlock with fingerprint"}
            disabled={busy}
            onPress={() =>
              guarded(async () => {
                const s = await vc.loadSodium();
                let keys: vc.KeyPair;
                try {
                  const deviceKey = vc.unb64(s, await readDeviceKey(username || ""));
                  try {
                    keys = vc.unlockWithDeviceKey(s, keyset, keyset.device_wrap!, deviceKey);
                  } finally {
                    vc.wipe(s, deviceKey);
                  }
                } catch (err) {
                  return lockFailed(err);
                }
                await openVault(keys);
              })
            }
          />
          {savedLock === "phone" ? <Meta style={{ marginTop: 8 }}>{LOCK_WAYS}</Meta> : null}
          </View>
        ) : null}
        <SingleField
          heading="Unlock with your passphrase"
          label="Vault passphrase"
          secure
          busy={busy}
          submitLabel={busy ? "Unlocking…" : "Unlock"}
          onSubmit={(passphrase) =>
            guarded(async () => {
              await checkCooldown();
              const s = await vc.loadSodium();
              let keys: vc.KeyPair;
              const t0 = Date.now();
              try {
                keys = vc.unlockWithPassphrase(s, keyset, passphrase);
              } catch (err) {
                report("unlock_failed");
                await unlockFailed();
                throw err;
              } finally {
                // Review M2: how long Argon2id takes on this phone (development builds only). A wrong passphrase
                // costs the same, since the key is derived in full before it can be checked.
                if (__DEV__) console.warn(`[vault-timing] unlock ${Date.now() - t0} ms (ops ${keyset.kdf.opslimit}, ${keyset.kdf.memlimit >> 20} MiB)`);
              }
              await unlockSucceeded();
              if (!keyset.recovery_confirmed) {
                // Setup was left before the kit was confirmed: issue a fresh kit.
                const { body, recoveryKey } = vc.newRecoveryWrap(s, keys);
                await call("/keyset/recovery/", "PUT", body);
                setStage({ name: "kit", recoveryKey, keys });
                return;
              }
              await openVault(keys);
            })
          }
        />
        <View style={{ marginTop: 8 }}>
          <LinkButton label="Forgot it? Use your recovery kit" onPress={() => setStage({ name: "recover", keyset })} />
        </View>
      </>,
    );
  }

  // ---- open ----
  // Locking clears the opened vault before the stage changes; show nothing for that moment.
  if (!openedRef.current) {
    return shell(
      <View style={{ marginTop: 16 }}>
        <Skeleton rows={2} />
      </View>,
    );
  }
  const o = openedRef.current;
  const kind = lockKind();
  // Offered when it is off here, and to phones still on the older way, which takes a fingerprint only.
  const offerLock = kind !== null && stage.name === "open" && (!stage.keyset.device_wrap || savedLock === null || (savedLock === "fingerprint" && kind === "phone"));
  const readOnly = o.vault.role !== "owner";

  async function reveal(row: Row) {
    await guarded(async () => {
      const s = await vc.loadSodium();
      if (row.secret.withheld) {
        // High-risk items ask every time, as their setting promises.
        setStepUp(() => async () => {
          const full = await call<ServerSecret>(`/vaults/${o.vault.id}/secrets/${row.secret.id}/reveal/`, "POST", {});
          setRevealed((r) => ({ ...r, [row.secret.id]: vc.decryptPayload(s, o.vault.id, o.vaultKey, full) }));
        });
        return;
      }
      setRevealed((r) => ({ ...r, [row.secret.id]: vc.decryptPayload(s, o.vault.id, o.vaultKey, row.secret) }));
      report("revealed", o.vault.id, row.secret.id);
    });
  }

  async function copy(row: Row, value?: string) {
    if (!value) return;
    await Clipboard.setStringAsync(value);
    report("copied", o.vault.id, row.secret.id);
    setTimeout(async () => {
      try {
        if ((await Clipboard.getStringAsync()) === value) await Clipboard.setStringAsync("");
      } catch {
        /* ignore */
      }
    }, CLIPBOARD_CLEAR_MS);
  }

  const itemTags = tagsInUse(rows.map((r) => r.meta.tags));
  const shownRows = rows.filter((r) => matches({ title: r.meta.title, hint: listHint(r.meta), tags: r.meta.tags, typeId: r.type.id, typeLabel: r.type.label }, query, tagFilter, typeFilter));
  const vaultTagList = tagsInUse(vaultTabs.map((t) => t.tags));
  const findVaults = vaultTabs.length > 1 && (vaultTabs.length > 4 || vaultTagList.length > 0);
  const shownTabs = vaultTabs.filter((t) => t.id === o.vault.id || matches({ title: t.name, tags: t.tags, typeId: "", typeLabel: "" }, vaultQuery, vaultTag, ""));

  function saveItem(d: ItemDraft, row?: Row) {
    return guarded(async () => {
      const s = await vc.loadSodium();
      const type = typeOf({ type: d.typeId }, "other");
      const item = buildItem(type, d.title, d.values, vc.cleanTags(d.tags));
      const risk = type.id === "digital_asset" ? "digital_asset" : d.highRisk ? "high" : "normal";
      const id = row ? row.secret.id : uuid(s);
      const enc = vc.encryptSecret(s, o.vault.id, o.vaultKey, o.vault.key_version, id, item.meta, item.payload);
      if (row) {
        await call(`/vaults/${o.vault.id}/secrets/${id}/`, "PUT", { category: item.category, risk, revision: row.secret.revision, ...enc });
        setRevealed((r) => ({ ...r, [id]: item.payload }));
      } else {
        await call(`/vaults/${o.vault.id}/secrets/`, "POST", { id, category: item.category, risk, ...enc });
      }
      setEditor(null);
      await refresh();
    });
  }

  /** The item form: at the top for a new item, in place for one being changed. */
  function itemEditor() {
    return (
      <ItemEditor
        key={editor?.row?.secret.id || "new"}
        busy={busy}
        initial={editor?.draft}
        knownTags={itemTags}
        generate={async () => vc.generatePassword(await vc.loadSodium(), 20)}
        onCancel={() => setEditor(null)}
        onSave={(d) => void saveItem(d, editor?.row)}
        onActivity={touch}
      />
    );
  }

  if (viewing) {
    const exportThen = (then: () => Promise<void>) =>
      needsStepUp(async () => {
        await call(`/vaults/${o.vault.id}/files/${viewing.file.id}/export/`, "POST", {});
        await then();
      });
    return shell(
      <View onTouchStart={touch}>
        <FileViewer
          key={viewing.file.id}
          vaultId={o.vault.id}
          vaultKey={o.vaultKey}
          item={viewing}
          who={{ token, familyGroupId }}
          readOnly={readOnly}
          busy={busy}
          onClose={() => {
            setViewing(null);
            setFileNote(null);
          }}
          onSave={(uri, meta) =>
            exportThen(async () => {
              const where = await saveToPhone(uri, meta.name, meta.mime, meta.name.replace(/\.[^.]+$/, ""));
              setFileNote(where ? `Saved to ${where}.` : null);
            })
          }
          onShare={(uri, meta) => exportThen(async () => openOrShare(await shareCopy(uri, meta.name), meta.mime, meta.name))}
          onRemove={() =>
            guarded(async () => {
              await call(`/vaults/${o.vault.id}/files/${viewing.file.id}/`, "DELETE");
              setViewing(null);
              setFilesKey((k) => k + 1);
              await refresh();
            })
          }
        />
        {fileNote ? <Meta style={{ marginTop: 12 }}>{fileNote}</Meta> : null}
        {stepUp ? <StepUp call={call} onDone={confirmed(stepUp)} onClose={() => setStepUp(null)} /> : null}
      </View>,
    );
  }

  return shell(
    <View onTouchStart={touch}>
      {findVaults ? (
        <View style={{ marginTop: 16 }}>
          <TextField label="Find a vault" value={vaultQuery} onChangeText={setVaultQuery} autoCapitalize="none" placeholder="Name or tag" />
          {vaultTagList.length ? (
            <View style={{ marginTop: -4 }}>
              <Chips sections label="Vault tag" value={vaultTag} options={[{ id: "", label: "All tags" }, ...vaultTagList.map((t) => ({ id: t, label: `#${t}` }))]} onChange={setVaultTag} />
            </View>
          ) : null}
        </View>
      ) : null}
      {vaultTabs.length > 1 ? (
        <View style={{ marginTop: 16 }}>
          <Chips sections label="Vaults" value={o.vault.id} options={shownTabs.map((t) => ({ id: t.id, label: t.name }))} onChange={(id) => void switchVault(id)} />
        </View>
      ) : null}
      <SectionHead title={vaultName} aside={rows.length || undefined} action={{ label: "Lock", onPress: () => void lock() }} />
      <View style={{ marginTop: -8, marginBottom: 8 }}><TagLine tags={o.tags} /></View>
      {usage && usage.person_bytes > 0 ? (
        <Meta style={{ marginBottom: 8 }}>
          Files: {formatBytes(usage.vault_bytes)} of {formatBytes(usage.vault_limit)} in this vault · {formatBytes(usage.person_bytes)} of {formatBytes(usage.person_limit)} in all your vaults
        </Meta>
      ) : null}
      <Meta style={{ marginTop: -4, marginBottom: 12 }}>
        {o.vault.inherited_from ? `Left to you by ${o.vault.inherited_from}. ` : ""}
        {readOnly ? (o.vault.inherited_from ? "Read-only for now. " : "Read-only: it has passed to its new owner. ") : ""}
        Locks when you leave the app, or after 5 minutes idle.
      </Meta>
      <View style={{ marginBottom: 12 }}><WhoCanSee type="Vault" id={o.vault.id} /></View>
      {showSuccession ? (
        <SuccessionPanel
          call={call as VaultCall}
          vaultNames={Object.fromEntries(allRef.current.filter((x) => x.vault.role === "owner").map((x) => [x.vault.id, x.name]))}
          withStepUp={needsStepUp}
          username={username || ""}
          onChanged={async () => {
            const owned = allRef.current.filter((x) => x.vault.role === "owner");
            await sealForSuccessors(call as VaultCall, Object.fromEntries(owned.map((x) => [x.vault.id, x.vaultKey])), username || "");
          }}
          onClose={() => setShowSuccession(false)}
        />
      ) : null}
      {/* Confirming it's you appears where you acted. */}
      {showSuccession && stepUp ? <StepUp call={call} onDone={confirmed(stepUp)} onClose={() => setStepUp(null)} /> : null}
      {showSuccession ? null : (
        <View style={{ marginBottom: 12, alignItems: "flex-start", gap: 4 }}>
          <LinkButton label="Manage vaults" onPress={() => setManageOpen(true)} />
          <LinkButton label="Who inherits your vaults" onPress={() => setShowSuccession(true)} />
        </View>
      )}
      <ActionSheet
        open={manageOpen}
        title="Vaults"
        onClose={() => setManageOpen(false)}
        actions={[
          { label: "New vault", onPress: () => setNameSheet("new") },
          ...(readOnly ? [] : [{ label: `Rename or tag “${vaultName}”`, onPress: () => setNameSheet("rename") }]),
          { label: "Archived vaults", onPress: () => void guarded(loadArchived) },
          ...(readOnly ? [] : [{ label: `Archived items in “${vaultName}”`, onPress: () => void guarded(loadArchivedItems) }]),
          ...(readOnly
            ? []
            : [{
                label: `Archive “${vaultName}”`,
                destructive: true,
                hint: "Hidden from your vaults and not passed on to your successors. You can restore it later.",
                onPress: () =>
                  needsStepUp(async () => {
                    await call(`/vaults/${o.vault.id}/archive/`, "POST", {});
                    await openVault(keysRef.current!);
                  }),
              }]),
        ]}
      />
      <Sheet open={nameSheet !== null} title={nameSheet === "rename" ? "Rename or tag this vault" : "New vault"} onClose={() => setNameSheet(null)}>
        {/* A sheet is its own window: touches here count as activity for the idle lock too. */}
        <View onTouchStart={touch}>
        <VaultNameForm
          initial={nameSheet === "rename" ? vaultName : ""}
          initialTags={nameSheet === "rename" ? o.tags : []}
          knownTags={vaultTagList}
          submitLabel={nameSheet === "rename" ? "Save" : "Create vault"}
          busy={busy}
          onSubmit={(name, tags) => {
            const mode = nameSheet;
            setNameSheet(null);
            if (mode === "new") {
              void guarded(() => createNamedVault(keysRef.current!, name, tags));
              return;
            }
            needsStepUp(async () => {
              const s = await vc.loadSodium();
              await call(`/vaults/${o.vault.id}/`, "PATCH", vc.renameVault(s, o.vaultKey, o.vault.id, name.trim(), tags));
              await openVault(keysRef.current!, o.vault.id);
            });
          }}
        />
        </View>
      </Sheet>
      <Sheet open={archived !== null} title="Archived vaults" onClose={() => setArchived(null)}>
        <View onTouchStart={touch}>
        {archived && archived.length === 0 ? <Body>No archived vaults.</Body> : null}
        {(archived || []).map((v) => (
          <View key={v.id} style={{ flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 8 }}>
            <Body style={{ flex: 1 }}>{v.name}</Body>
            <SecondaryButton
              label="Restore"
              disabled={busy}
              onPress={() => {
                setArchived(null);
                needsStepUp(async () => {
                  await call(`/vaults/${v.id}/restore/`, "POST", {});
                  await openVault(keysRef.current!, v.id);
                });
              }}
            />
          </View>
        ))}
        </View>
      </Sheet>
      <ActionSheet
        open={Boolean(confirmArchive)}
        title={confirmArchive ? `Archive “${confirmArchive.meta.title}”?` : ""}
        onClose={() => setConfirmArchive(null)}
        actions={confirmArchive ? [{
          label: "Archive it",
          destructive: true,
          hint: "It leaves the list. Restore it from Vaults › Archived items.",
          onPress: () => {
            const row = confirmArchive;
            void guarded(async () => {
              await call(`/vaults/${o.vault.id}/secrets/${row.secret.id}/archive/`, "POST", {});
              await refresh();
            });
          },
        }] : []}
      />
      <Sheet open={archivedItems !== null} title="Archived items" onClose={() => setArchivedItems(null)}>
        <View onTouchStart={touch}>
        {archivedItems && archivedItems.length === 0 ? <Body>No archived items.</Body> : null}
        {(archivedItems || []).map((row) => (
          <View key={row.secret.id} style={{ flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 8 }}>
            <Body style={{ flex: 1 }}>{row.meta.title}</Body>
            <SecondaryButton
              label="Restore"
              disabled={busy}
              onPress={() => void guarded(async () => {
                await call(`/vaults/${o.vault.id}/secrets/${row.secret.id}/restore/`, "POST", {});
                await refresh();
                await loadArchivedItems();
              })}
            />
          </View>
        ))}
        </View>
      </Sheet>
      {readOnly || showSuccession || !keysRef.current ? null : (
        <RotateVaultKey
          key={`${o.vault.id}-${o.vault.key_version}`}
          call={call as VaultCall}
          vault={{ id: o.vault.id, name: o.name, tags: o.tags, vaultKey: o.vaultKey }}
          keys={keysRef.current}
          username={username || ""}
          due={!!o.vault.rotation_due}
          withStepUp={(action) => setStepUp(() => action)}
          onDone={async () => {
            // Reopen with the new key; reopening also reseals successors' packages.
            await openVault(keysRef.current!, o.vault.id);
          }}
        />
      )}
      {offerLock ? (
        <View style={{ marginBottom: 12 }}>
        <PrimaryButton
          label={kind === "phone" ? "Unlock with this phone's lock" : "Unlock with fingerprint or face"}
          disabled={busy}
          onPress={() =>
            guarded(async () => {
              const s = await vc.loadSodium();
              const keys = keysRef.current!;
              const deviceKey = vc.newDeviceKey(s);
              holdLockRef.current = true; // the phone's PIN screen covers the app: don't lock the vault for that
              try {
                try {
                  await saveDeviceKey(username || "", vc.b64(s, deviceKey));
                } catch (err) {
                  return await lockFailed(err);
                }
                try {
                  await call("/keyset/device/", "PUT", vc.newDeviceWrap(s, keys, deviceKey));
                } catch (err) {
                  await forgetDeviceKey(username || ""); // the server hasn't got its half, so this one opens nothing
                  setSavedLock(null);
                  throw err;
                }
              } finally {
                holdLockRef.current = false;
                vc.wipe(s, deviceKey);
              }
              setSavedLock(kind);
              setStage({ name: "open", keyset: await call<ServerKeyset>("/keyset/") });
            })
          }
        />
        {kind === "phone" ? <Meta style={{ marginTop: 8 }}>{LOCK_WAYS}</Meta> : null}
        </View>
      ) : null}
      {readOnly ? null : editor && !editor.row ? (
        <Card style={{ padding: 16 }}>{itemEditor()}</Card>
      ) : (
        <PrimaryButton label="Add an item" onPress={() => setEditor({})} />
      )}
      {stepUp && !showSuccession ? <StepUp call={call} onDone={confirmed(stepUp)} onClose={() => setStepUp(null)} /> : null}
      {rows.length >= 4 || itemTags.length ? (
        <ItemFilters
          query={query}
          onQuery={setQuery}
          typeId={typeFilter}
          onType={setTypeFilter}
          tag={tagFilter}
          onTag={setTagFilter}
          typeIds={[...new Set(rows.map((r) => r.type.id))]}
          tags={itemTags}
        />
      ) : null}
      {shownRows.length ? (
        <Card style={{ marginTop: 16 }}>
          {shownRows.map((row, k) => {
            const payload = revealed[row.secret.id];
            const editing = editor?.row?.secret.id === row.secret.id;
            return (
              <View key={row.secret.id} style={{ paddingHorizontal: 16, paddingTop: 14, paddingBottom: 4, borderBottomWidth: k < shownRows.length - 1 ? StyleSheet.hairlineWidth : 0, borderBottomColor: colors.border }}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                  <TypeIcon typeId={row.type.id} />
                  <Text style={{ flex: 1, color: colors.text, fontFamily: FONT.bold, fontSize: 15 }}>{row.meta.title}</Text>
                </View>
                <Meta style={{ marginTop: 2 }}>
                  {[row.type.label, row.secret.risk !== "normal" ? "high-risk" : null, listHint(row.meta) || null].filter(Boolean).join(" · ")}
                </Meta>
                <TagLine tags={row.meta.tags} />
                {editing ? (
                  <View style={{ marginTop: 12, marginBottom: 12 }}>{itemEditor()}</View>
                ) : payload ? (
                  <>
                    <ItemContents type={row.type} values={readValues(row.type, row.meta, payload)} onCopy={(value) => void copy(row, value)} />
                    <ItemFiles
                      call={call}
                      who={{ token, familyGroupId }}
                      vaultId={o.vault.id}
                      vaultKey={o.vaultKey}
                      keyVersion={o.vault.key_version}
                      secretId={row.secret.id}
                      readOnly={readOnly}
                      fileLimit={usage?.file_limit ?? 50 * 1024 * 1024}
                      newId={async () => uuid(await vc.loadSodium())}
                      onOpen={(d) => {
                        setFileNote(null);
                        setViewing(d);
                      }}
                      onChanged={() => void call<Usage>(`/vaults/${o.vault.id}/usage/`).then(setUsage).catch(() => undefined)}
                      refreshKey={filesKey}
                      holdLock={(on) => {
                        holdLockRef.current = on;
                      }}
                    />
                    <View style={{ flexDirection: "row", gap: 20 }}>
                      {readOnly || editing ? null : (
                        <LinkButton
                          label="Edit"
                          onPress={() =>
                            setEditor({
                              row,
                              draft: {
                                typeId: row.type.id,
                                title: row.meta.title,
                                values: readValues(row.type, row.meta, payload),
                                tags: row.meta.tags || [],
                                highRisk: row.secret.risk !== "normal",
                              },
                            })
                          }
                        />
                      )}
                      <LinkButton
                        label="Hide"
                        onPress={() =>
                          setRevealed((r) => {
                            const next = { ...r };
                            delete next[row.secret.id];
                            return next;
                          })
                        }
                      />
                    </View>
                  </>
                ) : (
                  <View style={{ flexDirection: "row", gap: 20 }}>
                    <LinkButton label="Show" onPress={() => (busy ? undefined : void reveal(row))} />
                    {readOnly ? null : (
                      <LinkButton
                        label="Archive"
                        onPress={() => setConfirmArchive(row)}
                      />
                    )}
                  </View>
                )}
              </View>
            );
          })}
        </Card>
      ) : (
        <Meta style={{ marginTop: 16 }}>{rows.length ? "Nothing matches." : "Nothing here yet."}</Meta>
      )}
    </View>,
  );
}

/** The vault has not had its independent security review yet (ADR 0002). */
function TestOnlyNotice() {
  const { colors } = useTheme();
  return (
    <View style={{ marginTop: 16, flexDirection: "row", gap: 12, padding: 14, borderRadius: 18, borderWidth: 1, borderColor: colors.danger, backgroundColor: colors.surface }}>
      <ShieldAlert size={22} color={colors.danger} />
      <Body style={{ flex: 1, fontSize: 14 }}>
        Test data only. The vault has not had its independent security review yet. Don’t store real passwords, recovery codes or seed phrases.
      </Body>
    </View>
  );
}

/** A labelled switch line, for choices that must not look ticked-off or struck through. */
function SwitchLine({ label, value, onChange }: { label: string; value: boolean; onChange: (v: boolean) => void }) {
  return <ToggleRow label={label} value={value} onChange={onChange} style={{ marginBottom: 12 }} />;
}

/** Random UUID v4 from libsodium's secure random source. */
function uuid(s: vc.VaultSodium): string {
  const b = s.randombytes_buf(16);
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

// ---- pieces --------------------------------------------------------------------------

function PassphraseForm({
  busy,
  intro,
  submitLabel,
  onSubmit,
}: {
  busy: boolean;
  intro: string;
  submitLabel: string;
  onSubmit: (passphrase: string) => void;
}) {
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const ok = a.length >= MIN_PASSPHRASE && a === b;
  return (
    <View style={{ marginTop: 20 }}>
      <Body style={{ marginBottom: 16 }}>{intro}</Body>
      <TextField label="Vault passphrase" hint={`At least ${MIN_PASSPHRASE} characters`} secureTextEntry autoCapitalize="none" value={a} onChangeText={setA} />
      <TextField label="Type it again" secureTextEntry autoCapitalize="none" value={b} onChangeText={setB} error={b && a !== b ? "The two don’t match." : null} />
      <PrimaryButton label={submitLabel} disabled={!ok} busy={busy} onPress={() => onSubmit(a)} />
    </View>
  );
}

function RecoveryKit({ recoveryKey, busy, onConfirmed }: { recoveryKey: string; busy: boolean; onConfirmed: () => void }) {
  const { colors } = useTheme();
  const [stored, setStored] = useState(false);
  const [check, setCheck] = useState("");
  const groups = recoveryKey.split("-");
  const ok = stored && check.trim().toUpperCase() === groups[groups.length - 1];
  // The kit must not end up in screenshots or screen recordings.
  useEffect(() => {
    ScreenCapture.preventScreenCaptureAsync("kit").catch(() => undefined);
    return () => {
      ScreenCapture.allowScreenCaptureAsync("kit").catch(() => undefined);
    };
  }, []);
  return (
    <View style={{ marginTop: 20 }}>
      <Title size={21}>Your recovery kit</Title>
      <Body style={{ marginTop: 8 }}>
        Write this key down on paper and keep it somewhere safe. If you forget your vault passphrase, it is the only way
        back in. If you lose both, your vault is gone for good, nobody can recover it, including the platform.
      </Body>
      <Text
        style={{ color: colors.text, fontFamily: "monospace", fontSize: 17, lineHeight: 28, marginVertical: 16, padding: 16, borderRadius: 18, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface }}
      >
        {groups.join("  ")}
      </Text>
      <SwitchLine label="I have written it down and stored it safely" value={stored} onChange={setStored} />
      <TextField label="To check, type the last group" autoCapitalize="characters" value={check} onChangeText={setCheck} />
      <PrimaryButton label="Finish setup" disabled={!ok} busy={busy} onPress={onConfirmed} />
    </View>
  );
}

/** A vault's name: typed here, encrypted on this phone. A few ideas to start from. */
function VaultNameForm({
  heading,
  intro,
  initial = "",
  initialTags = [],
  knownTags = [],
  submitLabel,
  busy,
  onSubmit,
}: {
  heading?: string;
  intro?: string;
  initial?: string;
  initialTags?: string[];
  knownTags?: string[];
  submitLabel: string;
  busy: boolean;
  onSubmit: (name: string, tags: string[]) => void;
}) {
  const [name, setName] = useState(initial);
  const [tags, setTags] = useState<string[]>(initialTags);
  const clean = name.trim();
  const unchanged = clean === initial.trim() && tags.join("\u0000") === initialTags.join("\u0000");
  return (
    <View>
      {heading ? <SectionHead title={heading} /> : null}
      {intro ? <Meta style={{ marginBottom: 12 }}>{intro}</Meta> : null}
      <TextField label="Vault name" autoCapitalize="sentences" maxLength={MAX_VAULT_NAME} value={name} onChangeText={setName} />
      {initial ? null : (
        <View style={{ marginBottom: 12 }}>
          <Chips label="Ideas" value={NAME_IDEAS.includes(clean) ? clean : ""} options={NAME_IDEAS.map((n) => ({ id: n, label: n }))} onChange={setName} />
        </View>
      )}
      <TagsField tags={tags} onChange={setTags} suggestions={knownTags} />
      <PrimaryButton label={submitLabel} disabled={busy || !clean || unchanged} onPress={() => onSubmit(clean, tags)} />
    </View>
  );
}

function SingleField({
  heading,
  label,
  secure,
  busy,
  submitLabel,
  onSubmit,
  onCancel,
}: {
  heading: string;
  label: string;
  secure?: boolean;
  busy: boolean;
  submitLabel: string;
  onSubmit: (value: string) => void;
  onCancel?: () => void;
}) {
  const [value, setValue] = useState("");
  return (
    <View>
      <SectionHead title={heading} />
      <TextField label={label} secureTextEntry={secure} autoCapitalize={secure ? "none" : "characters"} value={value} onChangeText={setValue} />
      <PrimaryButton
        label={submitLabel}
        disabled={busy || !value}
        onPress={() => {
          onSubmit(value);
          if (secure) setValue("");
        }}
      />
      {onCancel ? (
        <View style={{ marginTop: 8 }}>
          <LinkButton label="Back" onPress={onCancel} />
        </View>
      ) : null}
    </View>
  );
}

function StepUp({
  call,
  onDone,
  onClose,
}: {
  call: (path: string, method?: string, body?: unknown) => Promise<unknown>;
  onDone: () => Promise<void>;
  onClose: () => void;
}) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [working, setWorking] = useState(false);
  // A sheet over the screen, so it's in view wherever you acted (a long vault list, the successor picker).
  return (
    <Sheet open title="Confirm it’s you" onClose={onClose}>
      <Meta style={{ marginBottom: 12 }}>Your sign-in password, and your authenticator code if you use one.</Meta>
      <TextField label="Sign-in password" secureTextEntry autoCapitalize="none" value={password} onChangeText={setPassword} />
      <TextField label="Authenticator code (if set up)" keyboardType="number-pad" value={code} onChangeText={setCode} error={err} />
      <PrimaryButton
        label="Confirm"
        disabled={!password}
        busy={working}
        onPress={async () => {
          setErr(null);
          setWorking(true);
          try {
            await call("/step-up/", "POST", { password, code });
            await onDone();
            onClose();
          } catch (error) {
            setErr(plainError(error, "Could not confirm it’s you"));
          } finally {
            setWorking(false);
          }
        }}
      />
      <View style={{ marginTop: 8, alignItems: "center" }}>
        <LinkButton label="Cancel" onPress={onClose} />
      </View>
    </Sheet>
  );
}

