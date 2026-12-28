"""Records deleted with approval are hidden from every list, total, search and picker by their default manager.
`all_objects` still reaches them, for "Recently deleted", restoring and the 30-day clean-up (changes.py)."""

from django.db import models


class NotArchivedManager(models.Manager):
    """Books and accounts: a deleted one is archived."""

    def get_queryset(self):
        return super().get_queryset().filter(is_archived=False)


class NotDeletedManager(models.Manager):
    """Investments, budgets and contribution plans: a deleted one has a deleted_at."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)
