Put the platform keys file here on the server as `platform_keys` (see docs/hosting.md and
docs/adr/0002-d12-vault-encryption-and-recovery.md). It is never committed: everything in this
folder except this README is ignored by git. Keep a copy offline. Without it, encrypted data
such as authenticator secrets can't be read, even from a backup.
