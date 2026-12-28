# D12 Vault: security architecture

**Status:** Built. The decisions in §10 are recorded in ADR 0002. The review is `docs/security/d12-vault-review-2026-11-29.md`; no outside auditor has reviewed it yet.
**Covers D12 Phase 1:** threat model, encryption architecture, key-management design, vault ownership and access model, authentication integration, security review.
**Builds on:** ADR 0001 (access through `apps.platform.authz`), `specs/platform-delegated-authority-and-emergency-access.md` (`DelegatedAuthority`, `EmergencyAccessGrant`), D13 Phase 2 (devices, MFA, sessions).

---

## 1. The decision in one paragraph

**Recommended:** secret values are encrypted and decrypted **only on members' devices** (end-to-end encryption). The server stores ciphertext and wrapped keys it cannot open. It still enforces who may *fetch* what, as a second, independent barrier. This is the only design that satisfies, with no exceptions:
- D12's rule that database and technical administrators get no decryption authority (§24 rules 16-17);
- the rule that family administrators get no vault access by default (§24 rule 2);
- the rule that recovery must not silently weaken encryption (§24 rule 18).

The cost: recovery, emergency access and succession can work only because owners prepared for them in advance. If every recovery route is lost, the secrets are gone for good. §10 asks you to accept that explicitly.

The platform's *own* secrets are a separate, second tier. These are values the server itself must use, such as authenticator seeds and integration API keys. They are protected with server-side envelope encryption under a key kept outside the database (§6).

## 2. What is being protected

| Asset | Examples | Who must never get it by default |
|---|---|---|
| Secret values | Passwords, recovery codes, API keys, seed phrases, private notes | Server operators, database administrators, family administrators, other vault members without item access |
| Secret metadata | Titles ("Barclays login"), URLs, usernames, notes | Same as above; titles alone can reveal a lot |
| Keys | Users' private keys, vault keys, item keys | Everyone except the holder's own devices |
| Access history | Who revealed what and when | Not secret, but must be tamper-evident and contain no values |
| Platform secrets | MFA seeds (D13), future integration credentials | Anyone with only a database copy |

## 3. Threat model

| # | Threat | Example | Main defence | Remaining risk |
|---|---|---|---|---|
| T1 | Stolen database or backup | Backup copied off a laptop | Values, metadata and keys stored only as ciphertext; no decryption key in the database | Vault structure visible: how many vaults and items, who is a member, timestamps |
| T2 | Curious or malicious server operator | Someone with shell access to the server | End-to-end encryption: the server never holds a key that opens vault content | **Web only:** the server delivers the web app's code, so a malicious operator could ship altered code that captures secrets as they are decrypted (§8). The mobile app doesn't have this weakness: its code comes from the app store build, not the server. |
| T3 | Family administrator overreach | An admin grants themselves a role | Vault access needs a wrapped key addressed to you, which only an existing member's device can create. Server-side permissions alone cannot give access. | None for content; an admin can see that vaults exist |
| T4 | Stolen or lost device | Phone left in a taxi | Keys on the device are locked behind OS secure storage and biometrics or a passphrase; auto-lock; device revocation (D13) stops new downloads | Anything already downloaded and unlocked before the lock |
| T5 | Session hijack or phishing | Stolen session token | A session token alone opens nothing: unlocking needs the vault passphrase or a device-bound key; high-risk actions need step-up re-authentication | A user tricked into typing their passphrase on a fake page |
| T6 | Removed member keeps access | Ex-member with an old copy | Revocation removes their wrapped keys and rotates the vault key for new items; rotation is flagged for secrets they could see (§24 rule 9) | Values they had already seen; only changing those passwords fixes that |
| T7 | Rogue custodian or emergency contact | Contact triggers emergency access early | Waiting period the owner can cancel; scope limited in advance; notifications; mandatory review (§7) | An owner who is unreachable during the whole waiting period |
| T8 | Owner loses every way in | Forgotten passphrase and lost recovery kit | Mandatory recovery kit at setup; optional custodian shares (§7) | **Permanent loss** if every route is gone (accepted trade-off, §10 D3) |
| T9 | Weak cryptography or misuse | Home-made crypto, reused nonces | Only libsodium's reviewed constructions (§5.1); no custom primitives; known-answer tests | Library vulnerabilities; tracked like any dependency |
| T10 | Secrets leaking sideways | Value written to a log, an error or search | Server never receives plaintext; values excluded from logs, audit, search, analytics and notifications (D12 §6.3) | Clipboard and screenshots on the device (D12 §9.3 accepts this) |

Out of scope: a user being coerced into unlocking; malware with full control of an unlocked device.

## 4. Two tiers of secrets

| | Tier A — vault secrets (D12 content) | Tier B — platform secrets |
|---|---|---|
| Examples | Everything users put in a vault | Authenticator (TOTP) seeds, future integration and API credentials |
| Who must use the value | People, on their devices | The server itself |
| Encryption | End-to-end, client-side (§5) | Server-side envelope encryption (§6) |
| Can the server decrypt? | **No** | Yes, by design. Its key lives outside the database. |

## 5. Tier A: end-to-end vault encryption

### 5.1 Building blocks

One established, independently reviewed library is used on every client: **libsodium** (`libsodium-wrappers-sumo` on web; a maintained React Native binding on mobile, chosen during Phase 2 with its own review). There are no hand-written cryptographic primitives.

| Purpose | Construction |
|---|---|
| Deriving a key from a passphrase | Argon2id (`crypto_pwhash`), at least 64 MiB of memory and 3 passes, random 16-byte salt per user, parameters stored with the result so they can be raised later |
| Encrypting data (symmetric) | XChaCha20-Poly1305 AEAD with a random 24-byte nonce. The associated data binds each ciphertext to its record id, key version and purpose, so a ciphertext can't be moved to another record. |
| Giving a key to a person (asymmetric) | X25519 sealed boxes (`crypto_box_seal`) to the recipient's public key |
| Signing (later) | Ed25519 keys created at the same time, to sign key-rotation and membership records |
| Randomness | libsodium's operating-system random source only; this also generates passwords (D12 §10.1) |

### 5.2 Key hierarchy

```
vault passphrase ──Argon2id──► passphrase key ──wraps──┐
recovery key (printed kit) ───────────────────wraps──┤
device key (OS keystore, biometric-gated) ────wraps──┤
                                                       ▼
                                          user private key (X25519)
                                                       │ opens sealed boxes addressed to the user
                                                       ▼
                                       vault key (random 256-bit, per vault, versioned)
                                                       │ wraps
                                                       ▼
                                       item key (random 256-bit, per secret)
                                                       │ encrypts
                                                       ▼
                                       secret value + metadata (title, URL, username, notes)
```

- **User key pair.** Generated on the user's first device. The server stores the public key and three *wrapped* copies of the private key:
  - wrapped by the passphrase key;
  - wrapped by the recovery key;
  - one wrapped by each enrolled device's key.
  
  The server cannot unwrap any of them.
- **Vault key.** Each member gets their own copy, sealed to their public key. Joining a vault means an existing member's device seals the vault key to you. That is why server-side permissions alone can never grant access (T3).
- **Item key.** Each secret has its own key. Normally it is wrapped by the vault key. A **restricted** secret (one stricter than its vault, D12 §8.4) instead has its item key sealed directly to each person allowed to open it. A vault member without that sealed copy cannot decrypt it, so the rule holds cryptographically, not only by server check.
- **Metadata is encrypted too.** Titles, URLs, usernames and notes are encrypted with the item key. The server sees only ids, category, type, risk level, the vault id, timestamps and key versions. Searching vault contents happens on the device after unlocking. The shared platform search index never receives vault content.

### 5.3 Rotation and revocation

- **Removing a member, or an emergency grant ending:**
  1. Delete their sealed vault-key copy and their sealed copies of restricted items.
  2. Create vault key version *n+1* and seal it to the remaining members.
  3. Encrypt new and edited items under *n+1*. Existing items are re-wrapped in the background by the next member's device that unlocks the vault.
  4. Flag every secret the removed person could open for **"change this password"** (§24 rule 9). Re-encrypting doesn't help when they may already have seen the value.
- **Device revoked (D13):**
  1. Delete the device's wrapped private key.
  2. Refuse the device any further key or ciphertext downloads.
  3. The app wipes its local keys the next time it contacts the server.
  
  A device that never reconnects keeps what it already had; T4 covers that.
- **User key pair rotation:** re-seal every vault-key and item-key copy addressed to the user. This is offered after a suspected compromise.
- **Key versions** are stored with every wrapped key and ciphertext, so rotation is gradual and no data is stranded.

### 5.4 Unlocking and locking (D12 §7, D13 integration)

- **Signing in to the app** (password + MFA, D13) opens a session. It does **not** unlock vaults.
- **Unlocking** happens on the device, using either:
  - the vault passphrase (Argon2id unwraps the private key); or
  - a device key held in the operating system's secure storage behind biometrics or the device PIN (Keychain on iOS, Keystore on Android, §11a; on the web, a non-exportable WebCrypto key in IndexedDB).
  
  No biometric data is ever stored by D12 (§7.1).
- **Locking:** the unlocked private key and vault keys are kept only in memory.
  - Auto-lock defaults to 5 minutes, configurable up to the platform's idle limit (15 minutes by default).
  - The vault also locks when the app closes, when the platform session ends, when the device is revoked, and on any D13 security event.
  - Five wrong passphrases in a row trigger a cooling-off delay.
- **The vault passphrase is separate from the login password.** The login password is sent to the server; if it also unlocked the vault, the server would be able to open the vault (§10 D2).

### 5.5 Sensitive operations: step-up and approvals (D12 §7.3, §8.3)

Decryption happens on the device, so the server enforces sensitive operations by controlling **what it releases and when**:
- **High-risk and restricted secrets** (digital-asset seeds, recovery codes, anything marked high-risk):
  - The ciphertext is **not** included in the vault download.
  - It is fetched separately each time it is revealed.
  - The fetch requires a fresh **step-up re-authentication**: password + MFA within the last 5 minutes, recorded on the session.
  
  This makes the reveal audit record reliable, because the server sees each fetch.
- **Multi-person approval** (optional per secret or vault): the server withholds the high-risk ciphertext until the required approvals are recorded through `apps.platform.approvals`. Nobody may approve their own request.
- **Step-up re-authentication is also required for:** export, adding custodians or administrators, changing recovery or emergency arrangements, starting emergency access, and permanent deletion.
- **Ordinary secrets** come with the vault download. Their "revealed" and "copied" audit events are reported by the client. This is useful history but not proof, and the design document and the user interface say so.

## 6. Tier B: platform secrets (server-side envelope encryption)

This replaces today's `apps/platform/common/crypto.py`, which is still the single place to switch over.

- **Each record gets its own random data key** (AES-256-GCM or XChaCha20-Poly1305). The data key is wrapped by a **key-encryption key (KEK)**, and the record stores `{key_id, key_version, wrapped_data_key, nonce, ciphertext}`.
- **The KEK comes from a pluggable key provider**, never from the database:
  1. **Now:** an environment variable or mounted secret file, holding one or more versioned keys.
  2. **Later:** a cloud KMS or an HSM-backed provider, chosen by the D20 hosting decision.
- **Fail closed:** outside development, the server **refuses to start** without a configured KEK. Today's fallback to a key derived from `SECRET_KEY` is removed, because it ties authenticator seeds to the Django secret and gives anyone holding the settings the means to decrypt.
- **Rotation:** a management command re-wraps data keys under a new KEK version without touching ciphertext. Old versions stay readable until the rotation finishes, then are retired.
- **Migration:** existing authenticator seeds are re-encrypted under the new scheme in a one-off migration that runs with both the old and new keys present.

## 7. Recovery, emergency access and succession without a backdoor (D12 §12-13)

The rule: **only keys someone sealed in advance can ever be released.** The server holds sealed packages and decides *when* to release them. It can never make new ones.

| Route | Set up in advance by | How it works | Protections |
|---|---|---|---|
| **Recovery kit** (mandatory) | The owner, at vault setup | A random 256-bit recovery key, printed or saved as a file; it wraps the private key | Setup isn't finished until the kit is confirmed. Using it is audited, and the owner is notified on every device. |
| **Custodian recovery** (optional) | The owner chooses custodians, e.g. 2 of 3 | The recovery key is split with Shamir secret sharing; each share is sealed to one custodian's public key | Needs the threshold number of custodians plus an `EmergencyAccessGrant`-style record. Waiting period, notifications, review. |
| **Emergency contact** (optional) | The owner picks a contact and a scope (whole vault or chosen secrets) | The owner's device seals the in-scope keys to the contact now; the server holds the package unreleased | The contact requests access, creating an `EmergencyAccessGrant` with a justification. The owner is notified and can **deny during a waiting period** (default 72 hours). The package is released only after that, for the grant's limited time. Mandatory review by another person (D13 rule). |
| **Shared-vault continuity** | Vault owners name at least two custodians | Every custodian holds the vault key, so continuity is just another custodian adding a member | Membership changes need step-up; for vaults that require it, also a second approval |
| **Succession** (D14) | The owner, per vault or category | Same as an emergency contact, with the condition set to "verified succession event" | Release needs the D14 authority check: being next of kin is not enough (§13.3). Waiting period, notifications, review. |

What **never** exists: a platform master key, an administrator recovery key, or any server process that can decrypt Tier A content. Break-glass access to a personal vault is only possible where its owner set up a package in advance. Platform `EmergencyAccessGrant`s for D12 release prepared packages; they never create access.

**Recovery testing (§12.5):** "test recovery" checks on the device that the kit or shares can unwrap a test value, without revealing any secrets. Vaults with incomplete recovery arrangements show a warning on the D01 dashboard.

## 8. Web client caveat (must be stated, not hidden)

The web app's JavaScript is served by the platform's server, so a compromised server could serve altered code. **The platform must not describe the web client as zero-knowledge** (D12 §6.5). Mitigations:
- a strict Content-Security-Policy;
- no third-party scripts on vault pages;
- Subresource Integrity on every bundle;
- vault code in its own small bundle.

The mobile app is the higher-assurance client. **Recommended (§10 D5):** high-risk secrets (seed phrases, private keys) can be revealed **only in the mobile app**.

## 9. Ownership and access model (D12 §3, §8; ADR 0001)

- **Two gates, both required:**
  1. **`apps.platform.authz` gate (server):** may this account fetch this vault's or this item's ciphertext and wrapped keys? It covers family scoping, grants with expiry, D12 roles, `DelegatedAuthority` scopes (`D12:Vault`, `D12:Secret`) and `EmergencyAccessGrant`.
  2. **Cryptographic gate (device):** does this account hold a key that opens it?
  
  Neither gate is enough on its own; together they give defence in depth.
- **Vault roles** (separate concepts, D12 §3.5, §8.3):
  - **owner:** accountable for the vault;
  - **custodian:** keeps continuity, may add members;
  - **member:** sees the vault's ordinary items;
  - **viewer of metadata only:** can see that items exist, but holds no vault key.
  
  A custodian is not automatically able to reveal restricted items.
- **Personal vaults:** owner only by default. Family administrators and every permission code give nothing (§24 rule 2).
- **Business vaults:** members come only from that business's workspace; family roles never apply (§3.3).
- **Delegation** (`DelegatedAuthority`, D12 scopes) can let a representative *manage* a vault: membership, settings, rotation reminders. **Reading** a vault's contents additionally requires the owner to seal keys to the representative. Delegation never transfers ownership (§24 rule 8).

## 10. Decisions needed from the owner

| # | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | Encryption model for vault content | (a) End-to-end, client-side, as above; (b) server-side envelope encryption: simpler, and the server can recover data, but whoever runs the server can decrypt everything | **(a)**. Only (a) meets §24 rules 16-18. |
| D2 | What unlocks a vault | (a) A separate vault passphrase, plus a biometric/device key for daily use; (b) reuse the login password: convenient, but the server sees it and could unlock vaults | **(a)** |
| D3 | Permanent loss | Accept that when the passphrase, every enrolled device, the recovery kit and the custodian shares are **all** lost, the vault cannot be recovered by anyone, including the platform | **Accept.** Any alternative is a backdoor. |
| D4 | Emergency-access waiting period, and who reviews | Default length; whether the owner may set it shorter or longer | **72 hours by default**, owner may choose 24 hours to 30 days. Review by a holder of `d13.emergency_access.review`. |
| D5 | High-risk secrets on the web | (a) Allowed with step-up; (b) mobile app only | **(b)** for digital-asset seeds and private keys; (a) for other high-risk items |
| D6 | Platform key (KEK) location | Environment variable or secret file now; cloud KMS or HSM after the D20 hosting decision | **Secret file now, KMS when hosting is chosen.** Production fails closed without it. |
| D7 | Independent review | Who reviews this design and later the code, and when (D12 §23, acceptance) | A security-competent reviewer outside the build, before any real secrets are stored. Interim: storage is test-only until signed off. |

## 11. Security review checklist (sign-off before Phase 2 stores real secrets)

- [ ] Every §10 decision recorded in an ADR.
- [ ] Threat model (§3) reviewed; anything newly identified added with an owner.
- [ ] Only libsodium constructions from §5.1; no custom crypto; known-answer tests pass on web and mobile.
- [ ] Nonces random and never reused under one key; associated data binds record id, version and purpose.
- [ ] Argon2id parameters measured on the slowest supported phone: under 1 second, at least 64 MiB.
- [ ] The server's API cannot accept a plaintext secret: no plaintext fields exist; ciphertext size and shape are validated.
- [ ] No secret, key or decrypted metadata appears in logs, errors, URLs, audit, search, analytics, notifications or crash reports. Automated test sweeps cover this.
- [ ] Revoking a member or device removes their wrapped keys, bumps the vault key version and flags exposed secrets for rotation.
- [ ] Step-up and approval gates enforced server-side for every high-risk fetch and sensitive operation (§5.5).
- [ ] Emergency, recovery and succession release only pre-sealed packages; the waiting period and owner denial work; review is mandatory.
- [ ] Tier B: server refuses to start without a KEK outside development; the `SECRET_KEY` fallback is removed; rotation command tested; MFA seeds migrated.
- [ ] Web: CSP, Subresource Integrity, no third-party scripts on vault pages; high-risk reveal is mobile-only if D5(b) is chosen.
- [ ] Backup and restore tested: a restored database plus the recovery kit opens a test vault; a restored database alone opens nothing.
- [ ] Multi-family and business isolation tests pass for every vault endpoint.

## 11a. Phase 2 as built: points for the reviewer

- **Web and mobile share one cryptography core.** `apps/console/src/lib/vault/core.ts` and `apps/family/lib/vault/core.ts` are identical, and a test checks that. Each app supplies its own libsodium: `libsodium-wrappers-sumo` 0.8.4 on the web, `react-native-libsodium` 1.7.0 on phones. The phone binding has no `memzero`, so the core overwrites key bytes itself there, best effort.
- **"Mobile only" is enforced against the device's recorded platform.** That platform is a header the app sends at sign-in (`X-Device-Platform`, from React Native's `Platform.OS`). It is stored when the device is registered, or once for older devices, and never changed after that. It is a claim, not proof: a modified client could claim to be a phone. The protection that holds is that the official web app never offers the reveal.
- **Unlocking with the phone's own lock is mobile-only** (0.60.0): fingerprint, a strong face unlock, PIN, pattern or password. The phone makes an AES-256 key in its secure hardware that can't be taken out and works only after the lock is passed, each time. A key that would be kept in software is refused. It seals a random device key (`apps/family/modules/vault-lock`). Before Android 11 a key can't be tied to a PIN, so only a fingerprint or face works there. Phones that turned this on before 0.60.0 keep their fingerprint-only key (`expo-secure-store`) until they turn on the new one. The device key wraps the private key, and the server stores that wrap per device and deletes it on revocation. The app deletes its local key when the server no longer has the wrap. Web unlock stays passphrase-only.
- **Mobile protections:** the vault locks when the app goes to the background, screen capture is blocked while a value or the recovery kit is shown, and the clipboard is cleared after 30 seconds.
- **Unlock attempts are counted on the client.** Unlocking happens on the device, so the server can't count failed attempts itself. Failed unlocks are reported as client events, and the cooling-off delay is not yet implemented.
- **Recovery-kit confirmation proves the kit was seen, not stored.** The user ticks a box and retypes the last group of the key. The server cannot verify that the kit was kept.
- **One known-answer vector.** XChaCha20-Poly1305 is checked against the published IETF vector. Argon2id and sealed boxes are checked by round trips and tamper tests only; adding external vectors for them is a review item.

## 12. What Phase 2 then builds (for planning only)

- **Backend `apps.departments.vault`.** Models:
  - user key sets: public key plus wrapped private-key copies;
  - vaults and vault members, holding the sealed vault-key copies and versions;
  - secrets, stored as ciphertext;
  - restricted-item key copies;
  - emergency packages;
  - access events.
  
  It also needs the authz rules and the step-up session flag. Everything the server stores is ciphertext.
- **Shared client library** (one TypeScript package used by web and mobile): key generation, wrap and unwrap, encrypt and decrypt, recovery kit, test vectors.
- **Tier B change** to `apps.platform.common.crypto`, done first because it fixes a weakness that exists today (§6).
- **Screens:**
  - vault setup with the mandatory recovery kit;
  - unlock and lock;
  - a personal vault with basic categories;
  - reveal and copy, with clipboard clearing.
