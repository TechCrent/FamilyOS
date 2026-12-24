# ADR 0002: D12 vault encryption, recovery and platform keys

**Status:** Accepted.
**Context:** D12 §6.4 and §26 require the security architecture to be decided before any vault code is written.

## Decisions

| # | Decision |
|---|---|
| D1 | Vault content (secret values and their titles, URLs, usernames and notes) is **encrypted and decrypted only on members' devices**: end-to-end encryption with libsodium. The server stores ciphertext and wrapped keys it cannot open, and separately enforces who may fetch them through `apps.platform.authz`. |
| D2 | Vaults are unlocked with a **vault passphrase separate from the login password**, plus an optional device key behind biometrics or the device PIN for daily use. Signing in to the app never unlocks a vault. |
| D3 | If the passphrase, every enrolled device, the recovery kit and the custodian shares are **all** lost, the vault **cannot be recovered by anyone, including the platform**. There is no master key, administrator key or server-side decryption path for vault content. |
| D4 | Emergency access to a vault waits **72 hours by default** (the owner may choose 24 hours to 30 days), during which the owner can refuse. A holder of `d13.emergency_access.review` must review it afterwards. |
| D5 | Seed phrases and private keys (digital-asset secrets) can be revealed **only in the mobile app**. Other high-risk secrets may be revealed on the web after step-up re-authentication. |
| D6 | The server's own key-encryption key (KEK), which protects platform secrets such as authenticator seeds, lives in a **secret file or environment variable now, and a cloud KMS once hosting is chosen**. It is never stored in the database. Outside development, the server refuses to start without it. |
| D7 | **Independent review.** The vault's design and code were reviewed against the design's §11 checklist and in an adversarial pass by the AI assistant that helped build them (`docs/security/d12-vault-review-2026-11-29.md`). **No outside auditor has reviewed them.** Until whoever runs a server accepts that, `VAULT_REVIEW_SIGNED_OFF=false` keeps a "Test data only" notice on the vault. An independent audit is wanted (SECURITY.md). |

## Consequences

- Recovery, emergency access and succession work only through packages the owner sealed in advance (design §7). The vault setup screens must make the recovery kit mandatory and say plainly that loss is permanent.
- Search over vault contents happens on the device. The shared platform search index never receives vault content.
- The web client is not described as zero-knowledge (design §8).
- `apps.platform.common.crypto` is replaced first: it moves to envelope encryption under an external, versioned KEK, and no longer falls back to a key derived from `SECRET_KEY` outside development.
