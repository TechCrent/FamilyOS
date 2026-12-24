# D12 Vault security review, 29 November 2026

> **Read this first.** This review was done by Claude, an AI assistant that also helped build the vault. It is not an
> independent audit, and no outside auditor has reviewed the vault. Commit ids refer to the private repository the
> project was developed in before it was published.

**Scope:** the vault's design and code on the server, in the console and in the family app, including succession.
**Method:** the design's §11 checklist and an adversarial pass. The adversarial pass assumes a curious or malicious server operator, a stolen phone, a stolen session, and a rogue family member.

**Result (first pass): not signed off.**
- One **High** finding was open: H1, succession trusted the server's list of successors' keys.
- Three **Medium** findings needed fixing or your written acceptance.
- `VAULT_REVIEW_SIGNED_OFF` stays `false`, and the "Test data only" banner stays, until H1 is resolved and the Mediums are dealt with.

**Re-check, 29 November 2026 (later the same day): see "Re-check" at the end.**
- H1, M1 and M3 are fixed.
- M2 is measured on the emulator only, and needs one timing on a real phone, or your written acceptance.

## Findings

### H1 (High). Succession seals vaults to keys the server chooses. **Fixed** (key check)

- **Where:**
  - `backend/apps/departments/vault/succession.py:117` (`_targets`) and `:287` (`needed_seals`);
  - `apps/family/design/VaultSuccession.tsx:342` (`sealForSuccessors`);
  - `apps/family/lib/vault/core.ts:309` (`sealForSuccessor`).
- **What:**
  - The owner's phone asks the server which public keys each successor has (their phones' quiet keys and their vault key).
  - It then seals the vault key to every key on that list.
  - It cannot tell a successor's real key from one the server made up.
- **Why it matters:**
  - Someone who controls the server can add a key of their own as a "quiet key" for a successor.
  - The owner's phone then seals the vault to it at the next unlock, and the server can open the vault at any time. No death, vote or release is needed.
  - Before succession, the server never got to choose a key that a phone would encrypt to. Your own vault is sealed only to your own key, which comes from your passphrase on the phone.
  - So this is the one place where mobile loses its protection against a malicious operator (threat T2).
  - The server-side checks in `upload_packages` don't help, because the attacker is the server.
- **Fix options:**
  1. *Key check (recommended).* Every member's app shows a short code for its phone's key under Me → Security, the same for everyone, so it reveals nothing. When choosing successors, the owner's app shows each successor's code with a "Checked" toggle. Unchecked successors are marked "Not checked". When a checked successor's keys change, the owner's phone warns before sealing, which is trust on first use. Comparing codes is optional, as with Signal's safety numbers, and doesn't tell anyone they're a successor, because people can compare codes with anyone.
  2. *Accept the risk in writing.* This is reasonable only if you yourself (or someone you fully trust) will always run the server. It would mean amending the sign-off rule, which allows no open Highs. It's the same kind of trust the web client already needs (design §8).

### M1 (Medium). Vault keys are never rotated. **Fixed**

- **Where:** `succession.py:371` (`_end`) and `:466` (`_previous_owner_reads_only`). The design's §5.3 rotation isn't built.
- **What:** there is no way to change a vault's key, but people can lose access while still holding it:
  - a successor whose read-only access ends when the owner recovers;
  - a previous owner who keeps a read-only copy;
  - a revoked phone that had already unlocked.
  The owner is only told to "consider changing passwords".
- **Why it matters:** anyone who once held the key and later gets the ciphertext (with server help, or from a backup) can read secrets added after their access ended.
- **Fix:** add "Rotate vault key", or rotate automatically when access ends. A new key version is generated, every secret is re-encrypted on the owner's phone, and every remaining holder's copy and succession package is resealed. The design already plans for this (§5.3).

### M2 (Medium). Argon2id hasn't been measured on a slow phone. **Measured on the emulator; one real-phone timing still needed**

- **Where:** `core.ts` (`KDF_OPSLIMIT = 3`, `KDF_MEMLIMIT = 64 MiB`). Checklist item: "measured on the slowest supported phone: under 1 second".
- **What:** the timing has only been seen on a desktop and the emulator.
- **Fix:** time setup and unlock on the oldest phone the family uses. If it's well over a second, lower `opslimit` to 2, never below 64 MiB, and record the result.

### M3 (Medium). The backup and restore drill hasn't been done. **Done, passed**

- **Where:** checklist item, "a restored database plus the recovery kit opens a test vault; a restored database alone opens nothing".
- **What:** by design the database holds only ciphertext and wrapped keys. The code bears this out: there are no key fields that aren't wrapped, and `crypto.py` keeps platform keys outside the database. But nobody has restored a real backup.
- **Fix:** restore a backup of the dev database into a scratch database. Check that a test vault opens with its recovery kit, and that nothing in the database opens without it.

### L1 (Low). A dishonest server could show an older version of a secret

- **Where:** `core.ts:116-123`. The associated data binds the vault, the secret and the key version, but not the secret's revision.
- **What:** the server could return the previous version of a secret (its old item key and values), and the phone would accept it.
- **Why it's low:** no secret is disclosed. The worst case is that a stale password is shown.
- **Fix:** later, bind the revision into the associated data in a v2 format.

### L2 (Low). Quiet keys sit in secure storage without biometrics

- **Where:** `apps/family/lib/vault/quiet.ts:31`.
- **What:** the quiet private key is stored without `requireAuthentication`, so it can be used silently.
- **Why it's low:** it opens nothing until a vault has been released to that person and they've accepted with their password. Opening a phone's secure storage also needs control of the unlocked phone.
- **Fix:** accept. Once someone accepts an inheritance and sets up their vault, the vault is resealed to their passphrase-protected key.

### L3 (Low). There's no delay after wrong unlock attempts

- **Where:** `apps/family/app/vault.tsx`. Failed unlocks are reported to the server, and there's no client-side delay after repeated failures.
- **Why it's low:** someone holding an unlocked phone could guess passphrases at Argon2id speed, but the server-held wrap is equally exposed to an operator, and Argon2id is the real protection.
- **Fix:** add a growing delay after 5 failed unlocks.

### I1 (Informational). Mostly settled since the design

- **Web client:** the Vault has been removed from the console, and the surface lock (on since 29 Nov) keeps family accounts off the web. So the web-delivery weakness (design §8) no longer applies to family vaults.
- **Platform keys:** the `SECRET_KEY` fallback in `crypto.py` is development-only, and settings refuse to start without platform keys when debug is off.
- **Known-answer tests:** there is still only one external vector, for XChaCha20-Poly1305.

## The checklist (design §11)

| Item | Status |
| --- | --- |
| Decisions recorded | Done (ADR 0002) |
| Threat model reviewed | Done. New threat added: the server choosing keys for succession (H1) |
| Only libsodium constructions, no custom crypto | Done. One external vector (I1) |
| Random nonces; associated data binds record, version, purpose | Done, except the revision (L1) |
| Argon2id measured on the slowest phone | **Emulator only** (M2): 191 to 348 ms. One real-phone timing still needed |
| API can't accept plaintext | Done. `services.strict` plus exact or maximum sizes on every blob |
| No secret in logs, errors, URLs, audit, search, analytics, notifications | Done. The action recorder never keeps vault request bodies, and notifications carry no values |
| Revocation removes keys, bumps version, flags rotation | Done (M1). Wraps and quiet keys are removed; ended access flags the vault and the owner rotates it. A revoked phone's key pair: L4 |
| Step-up enforced server-side | Done. High-risk reveal and update, passphrase and kit changes, successor changes |
| Succession releases only pre-sealed packages, with waiting period, owner cancel and review | Done. Packages are sealed only to keys the owner checked, or trusted on first use (H1) |
| Platform secrets (Tier B) | Done (I1) |
| Web CSP and SRI | Not applicable now (I1) |
| Backup and restore tested | Done (M3), on the dev database |
| Multi-family isolation | Done. Every vault lookup is scoped to the family and the key holder, with tests |

## Answers to the review questions

1. **Key hierarchy:** sound. The private key is wrapped three ways (Argon2id passphrase key, recovery key, device key), each vault key is sealed per holder, and each secret has its own item key.
2. **Associated data:** stops swapping and replay across records. It doesn't stop rollback to an older revision (L1).
3. **Argon2id parameters:** reasonable, but they must be measured on a slow phone (M2).
4. **Step-up gating:** no path found that returns a high-risk item key or values without a recent step-up. List, update and archive responses all withhold them. No path found to another person's vault material.
5. **Plaintext acceptance:** no path found.
6. **Kit and passphrase changes:** both need a recent step-up. Confirming a kit doesn't, but that can't lock anyone out.
7. **Platform-secret encryption:** sound (I1).
8. **Mobile:** sound. The biometric device key uses `requireAuthentication`. Screenshots are blocked while a value shows, the vault locks in the background, and the clipboard is cleared after 30 seconds. Quiet keys: see L2.
9. **Threat model:** H1 is the new threat.
10. **Succession:** packages are only returned to the successor after a release they have accepted. Releases need a confirmed report (two people or a vote) and are stopped by the owner's correction. Read-only copies are enforced on the server, and recovery removes them. The open issue is where the keys come from (H1).

## Re-check (29 November 2026)

### H1: fixed by the key check

Commit `d196153`.
- **Key codes:** every member's Me screen shows key codes for their phone's quiet key and their vault key. Each code is 20 digits, computed on the phone with BLAKE2b, so the server never supplies them.
- **Owner's view:** the owner's succession panel shows each successor's codes, with "These match what X reads me".
- **Sealing rules:** once a successor is checked, the owner's phone seals nothing to a key whose code wasn't compared. That successor is marked "a key changed, check again".
- **Unchecked successors:** they're still sealed to, on trust on first use, and marked "Not checked".
- **Where checks live:** only on the owner's phone, in secure storage.
- **Tested on the emulator:**
  - The server swapped Kwame's quiet key for a random one. Efua's phone sealed nothing to it, and flagged Kwame.
  - With the real key restored, Kwame showed as checked again.
  - Kwame's Me screen showed exactly the codes Efua's phone had shown.
- **What remains:** a successor never compared stays exposed to H1 until compared. This is shown plainly in the panel, and it's the same trade-off Signal makes.

### M1: fixed by vault key rotation

**How it works:**
- The owner chooses "Change this vault's key". It needs a recent step-up, and a vault holding digital assets can only be rotated in the mobile app.
- The phone fetches every secret, including withheld item keys. It makes a new vault key, re-encrypts every secret's labels and item key under the new key version, and seals the new key to the owner, plus any read-only holder the owner keeps.
- Readers kept go through the same key check as H1.
- The server accepts it only if every secret in the vault is re-encrypted, the version is exactly one higher, the readers already read the vault, and no plaintext field is present.
- All old copies and succession packages are deleted, and the phone reseals the packages straight after.
- Rotation waits while a succession is under way.

**The prompt:** when a successor's read access ends (the owner recovered), the vault is flagged. The owner sees "Change this vault's key", with the reason, until they rotate it.

**Tests:**
- 4 new server tests;
- a crypto test showing the old key opens nothing in the rotated vault, while values survive;
- on the emulator, Efua's flagged vault was rotated, the secret revealed correctly under key version 2, packages were resealed at version 2, and lock and unlock still worked.

### M2: measured on the emulator

- **Unlock timing:** 191, 191, 205 and 348 ms on the Android emulator, at 3 passes and 64 MiB. Development builds now log `[vault-timing]` for every unlock and setup.
- **Why opslimit stays at 3:** Argon2id here runs on one core, so a budget phone is the real question. Phones with Cortex-A53 or A55 cores are commonly several times slower per core than this desktop, which suggests roughly 0.8 to 1.5 s. That's acceptable for an unlock, but not measured.
- `opslimit` stays at 3. The server's minimum is 3 passes and 64 MiB, so lowering it would also mean lowering that minimum.
- **To close M2:** unlock once on the oldest phone the family uses, with a development build, and read the `[vault-timing]` line. Or accept the estimate in writing.

### M3: the drill passed

The method and the scripts are in `docs/security/drills/vault-restore/`.
1. A drill vault was built with the real crypto core, with a known secret and a recovery kit.
2. It was added to the dev database, which was backed up with SQLite's online backup API. The drill rows were then removed from the live database, and the backup restored into a scratch file.
3. **The restored file:**
   - integrity check `ok`;
   - all 11 vault tables present;
   - none of the drill's plaintext anywhere in the file: vault name, secret title, password, passphrase and recovery key all checked.
4. **Restored data plus the recovery kit:** the vault opened, and the name, title and password all matched.
5. **Restored data without the kit:**
   - a wrong kit and a wrong passphrase both failed;
   - every 32-byte value in the vault tables was tried as a recovery key for every key set (28 tries) and as a private key on every vault key copy (196 tries), and none opened;
   - a control run showed the same loop does open with the real kit.

### New, Low

**L4. A revoked phone that had unlocked could keep the private key.**
- Revoking removes that phone's device wrap and quiet key. But a phone that was unlocked when it was taken may hold the person's private key in memory, and rotating a vault doesn't help, because the new copy is sealed to the same key pair.
- **Fix later:** "Replace my vault keys", meaning a new key pair, resealing every copy and rewrapping the passphrase and kit.
- **Why it's low:** it needs a stolen, unlocked phone, plus access to the server's ciphertext.

## Sign-off

**After the re-check:** there are no unresolved Critical or High findings in the reviewed scope at commit `d2284d1`. M1 and M3 are fixed; M2 is open as described above.

So once M2 is closed (one real-phone timing, or your written acceptance), every Medium is dealt with. You can then set `VAULT_REVIEW_SIGNED_OFF=true`, and the banner goes.

**First pass:** not given. Once H1 is fixed (or the rule is amended and H1 accepted in writing) and M1 to M3 are fixed or accepted in writing, the reviewer re-checks and states: "No unresolved Critical or High findings in the reviewed scope at commit `<hash>`." The owner then sets `VAULT_REVIEW_SIGNED_OFF=true`, and the banner goes.

## Final pass, 12 December 2026

**Scope:**
- everything changed since `d2284d1` that touches the vault: the vault screens, key rotation and succession UI, the new "who can see" list, sign-in (session proof keys, sign-in alerts, password reset) and the step-up gate;
- the vault as it will be hosted: containers, Caddy, backups, keys and logs.

**Method:** the same as the first pass. It assumes a curious or malicious server operator, a stolen phone, a stolen session and a rogue family member.

### What changed since the re-check, and the verdict

- **Vault server code:** unchanged except the new "who can see" list (`vault/audience.py`). It lists only current key holders, and only the vault's owner may ask for it.
- **Phone vault screens:**
  - the step-up prompt moved into a sheet;
  - switches became toggle rows;
  - key rotation now fetches the readers again just before sealing, so a key re-checked a moment ago is the one that's checked.
  
  No change to what is encrypted, sealed or sent.
- **Session proof** (new since the re-check): every phone request is signed with an Ed25519 key kept in the phone's secure storage, and each signature is accepted once within 60 seconds. A copied session token is now useless on another device. That narrows the stolen-session threat that the step-up gate defends.
- **Step-up:** still granted only by the sign-in password plus the authenticator code (when set up). Five wrong tries end the session and tell the owner. Nothing else sets `step_up_at`.
- **Password reset:** a reset link still asks for the authenticator code and ends every session.
  - Assisted recovery (two officers) can remove the authenticator, so it can pass the server's gate.
  - It still can't open a vault: the vault passphrase and keys never reach the server (D1, D2).

### New findings

**M4 (Medium). Request signatures could be replayed, and phones would have failed, on the hosted server. Fixed.**
- **Where:** `config/settings.py` `CACHES`, and `deploy/compose.prod.yml`.
- **What:**
  - The one-time check on request signatures uses Django's cache. Without `CACHE_USE_REDIS`, that cache is a folder inside the app, which the production image (running as an ordinary user) can't write. Every signed phone request would have failed.
  - Even if the folder were writable, a file cache's "add once" isn't atomic across gunicorn's worker processes. A captured signed request could then be replayed within its 60 seconds.
- **Fix:**
  - The production stack now uses the shared Redis cache, whose "add once" is atomic.
  - The start-up safety check (D20) now refuses to start staging or production without it. This is tested.

**L3 (Low, from the first pass). Fixed.** After 5 wrong tries in a row, the phone now waits 30 seconds, doubling with each further miss, up to 15 minutes (`apps/family/lib/vault/cooldown.ts`).
- It covers the passphrase and the recovery kit.
- The count lives in the phone's secure storage, so closing the app doesn't reset it.
- A right answer clears it.

**L5 (Low). The "who can see" list leaves out successors.**
- The owner's list shows the people holding the vault's current key. It doesn't show successors whose sealed packages wait on the server; the succession panel shows those.
- No access is hidden from the owner, but the two lists have to be read together.
- **Fix later:** add a "would receive it on succession" line to the list.

**I2 (Informational). Hosting.**
- The platform keys file is kept off the database and out of the backups (`docs/hosting.md`).
- Backups are encrypted with a passphrase the app's containers never see, and are copied off the server.
- The restore test loads a backup into a throwaway database.
- The server's access logs hold request paths only: ids, and 60-second single-path file tickets. They hold no vault content, which never reaches the server unencrypted.
- The API's endpoint map isn't served in production, and neither is the Django admin.

**I3 (Informational). Old platform-key format.**
- `crypto.py` can still read values in the pre-16-November format, whose key comes from `SECRET_KEY`.
- A fresh server has none of these. On the dev database, running `rotate_platform_keys` once and then removing that reader would finish the job.

### Still open from before

- **M2: closed.** Measured on a budget phone (MediaTek Helio G99 with Cortex-A55 cores): **392, 401 and 393 ms** per unlock at 3 passes and 64 MiB. That's well under the 1-second target, so the parameters stay as they are.
  - The readings came from wrong-passphrase attempts. Argon2id costs the same either way, because the key is derived in full before it can be checked.
  - Development builds now log `[vault-timing]` for both outcomes.
- **L1, L2, L4:** unchanged and accepted as Low.
- **I1:** still one external known-answer vector.

### Named vaults, rename and archive (added 12 December 2026)

This pass reviews a change to how vaults start.
- **No vault exists before activation.** The phone no longer creates a "Personal" vault by itself.
  - Activating sets up the passphrase and the recovery kit first.
  - Then the person names their first vault.
  - "New vault" makes more, up to 20 active vaults per person. The limit bounds how much sealing work and data one person can cause.
- **Names stay encrypted.**
  - A name is encrypted on the phone with the vault's own key.
  - Its associated data binds it to that vault (`fos-vault|v1|vault-name|<vaultId>`), so a name can't be moved onto another vault. A new crypto test checks this.
  - The rename endpoint accepts only `name_nonce` and `name_ct`, and refuses a plaintext `name` field.
  - It also checks sizes: at least the tag plus one byte, at most the tag plus 256 bytes.
  - Checked on a test phone: after a rename, the stored rows contain only ciphertext.
- **Rename, archive and restore are owner-only and need step-up** (password, plus the code where TOTP is set up), like the other sensitive vault actions.
  - Each is audited (`vault.renamed`, `vault.archived`, `vault.restored`) and recorded as a vault event.
  - Another member gets "not found", and never sees someone else's archived list.
- **Archiving and succession.**
  - An archived vault keeps its secrets and keys, and its owner can still list and restore it.
  - It's taken out of succession: its successor packages are deleted when it's archived, and a release passes on only vaults that aren't archived.
  - Archiving or restoring is refused while a succession release is under way, so the outcome can't be changed mid-release.
  - A restored vault is sealed to the current successors again as soon as it reopens, in the same step.
  - The last active vault can't be archived.
- **Fixed during the phone test: a sheet stayed open after locking.** A rename sheet open when the vault locked came back after the next unlock, pointing at the first vault.
  - Locking now closes the vault menus and sheets.
  - Touches inside those sheets now count as activity for the 5-minute idle lock.
- **I4 (Informational). The server knows how many vaults a person has**, and when each is renamed or archived, but not their names or contents. This is accepted as metadata the server needs.

No new Critical, High or Medium findings.

### Item types and tags (V1, added 12 December 2026)

**Where each piece is kept:**
- **An item's fields** are split two ways:
  - safe "list" fields (username, website, provider, ID kind, network name) go in the details, under the vault key;
  - everything else (passwords, card and account numbers, CVV, PIN, authenticator keys) goes in the contents,
    under the item's own key, as before.
  - Card and account numbers appear in the list only as their last 4 digits.
- **Vault tags** sit inside the vault's encrypted label (name plus tags), under the same associated data, so they
  pass through rotation and succession with the name.
  - A vault without tags keeps the bare-name format.
  - The server's limit on the label is now 1 KB plus the tag.
- **Item tags** sit in the details.
- **The server** sees only the broad category, as before, now including two new categories: bank or mobile-money
  account, and Wi-Fi.

**Authenticator codes (TOTP):**
- Made on the phone from the key in the contents.
- SHA-1 is used only inside HMAC, as RFC 6238 requires. The code is tested against the RFC 6238 and RFC 2202
  vectors.
- The key never goes in the details.

**Editing:**
- An edit is sent with the item's revision, and a stale copy is refused.
- A high-risk item can be edited only after it has been shown with step-up, as before.
- Every save uses a new item key.

**I5 (Informational). The details are readable without step-up.** Anyone who holds the vault key can read a
high-risk item's details without step-up: its title, username or provider, tags and last 4 digits, but not its
secret fields. This matches the original design, where titles were always shown.

No new Critical, High or Medium findings.

### Files and pictures (V2, added 12 December 2026)

**How a file is encrypted:**
- Each file has its own random key, wrapped by the vault key (associated data: file, vault, file id, key
  version).
  - This differs from the plan, which said "sealed with the item's key". Wrapping by the vault key means that
    editing an item (every save makes a new item key) never touches its files.
  - Rotation re-wraps every file key. The server refuses a rotation that leaves any file out, the same rule as for
    items.
- **The contents** are cut into 256 KB pieces, each sealed with XChaCha20-Poly1305 under its own random nonce. Each
  piece's associated data holds the file id, its position, and whether it is the last piece.
  - So pieces can't be reordered, dropped, cut short or moved to another file without the phone refusing.
  - This is our own construction, because the phone's libsodium has no secretstream. It is tested for each of
    those cases in `apps/console/tests/vault-crypto.test.mjs`.
- **The name, type, size and thumbnail** are sealed with the file key. The server sees only the encrypted size,
  which item the file belongs to, and when it was added.

**On the server:**
- Files are stored as `vault/<vault id>/<file id>.bin` under private storage that's never served directly.
- They are downloaded only through an authorised, signed request, with `no-store`.
- **Limits:** the server checks the encrypted size before saving: 50 MB of file, 1 GB per vault, and 10 GB per
  person across every vault they own, archived ones included.
  - The owner's row is locked while checking, so two uploads at once can't both slip under a limit.
- **Who can use files:**
  - only the vault's owner can add or remove a file;
  - the files of a withheld item (high risk, or a digital asset) are listed without their keys and can't be
    downloaded without step-up, the same rule as the item itself.
- **Recorded:** adding, opening, removing and saving out a file are all recorded in the vault's access log;
  adding, removing and saving out also go in the audit log.
- Removing a file deletes the stored ciphertext too.
- The nightly backup already includes the media folder.

**On the phone:**
- Files are encrypted from the picked file into the app's private cache, piece by piece, and decrypted the same
  way, so no file is ever held whole in memory.
- A decrypted copy exists only while the file is open in the viewer.
  - It is deleted on Close and on lock.
  - The whole vault temp folder is also emptied at every unlock, which catches anything left by a crash.
- **The viewer** draws pictures, and PDFs through the app's own PdfRenderer module, inside the vault page, so the
  screenshot block covers it.
- **Saving to the phone or sharing** needs step-up and is recorded first.
  - A shared copy has to outlive the vault locking, because the other app reads it after ours goes to the
    background. So it is kept in its own cache folder and deleted at the next unlock.
- The camera and pickers don't lock the vault while they're open. Every other trip to the background still
  does.

**I6 (Informational). The server knows file sizes.** It sees each file's encrypted size (to within one piece's
overhead), how many files an item has, and when they were added. It never sees names, types or contents. Hiding
sizes would mean padding every file, which would eat into the storage limits.

**I7 (Low, accepted). Shared copies stay on the phone until the next unlock.** A file shared to another app stays
in the app's private cache until the vault is next unlocked. The cache is readable only by this app. Once a file
has been handed to another app, that app can keep its own copy whatever we do, which is why sharing asks for step-up
and warns first.

No new Critical, High or Medium findings.

### Sign-off

**No unresolved Critical, High or Medium findings in the reviewed scope, including named vaults, rename, archive, item types, tags, and files and pictures.** M1 to M4 are fixed or closed, and L1, L2, L4, L5, I1, I3, I4, I5, I6 and I7 are accepted as Low or Informational.

## Sign-off

The notice "Test data only" stays on the vault while `VAULT_REVIEW_SIGNED_OFF=false`. Whoever runs a server decides
whether this review is enough for them, then sets it to `true` (ADR 0002 D7).
