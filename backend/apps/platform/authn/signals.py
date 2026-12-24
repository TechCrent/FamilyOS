"""Signals other departments listen to (ADR 0001 fan-out)."""

from django.dispatch import Signal

# Sent after a device is revoked: kwargs account, device. D12 deletes the
# device's wrapped vault key so it can't unlock vaults again.
device_revoked = Signal()
