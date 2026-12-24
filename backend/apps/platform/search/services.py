"""Permission-aware search over the derived index.

Restricted entries must not leak via titles, snippets, counts, or identifiers.

Typo tolerance (Batch 15, G6): when a search finds little, each word is compared with the words in records
this person may already see (title and searchable text, which an exact search would already match), and the search runs again with the closest ones. The words come only
from visible records, so a correction can never hint at a restricted title. Semantic search stays deferred.
"""

from __future__ import annotations

import difflib
import re
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.platform.authz.record_visibility import filter_visible
from apps.platform.authz.services import has_permission, user_permission_codes
from apps.platform.search.models import SearchHistoryEntry, SearchIndexEntry


def upsert_index_entry(
    *,
    family_group,
    department: str,
    object_type: str,
    object_id: str,
    title: str,
    body: str = "",
    indexed_text: str = "",
    required_permissions: list[str] | None = None,
    is_restricted: bool = False,
    metadata: dict | None = None,
) -> SearchIndexEntry:
    entry, _ = SearchIndexEntry.objects.update_or_create(
        family_group=family_group,
        department=department,
        object_type=object_type,
        object_id=str(object_id),
        defaults={
            "title": title,
            "body": body,
            "indexed_text": indexed_text or f"{title}\n{body}",
            "required_permissions": required_permissions or [],
            "is_restricted": is_restricted,
            "metadata": metadata or {},
        },
    )
    return entry


def _visible_to_user(*, entry: SearchIndexEntry, account, permission_codes: set[str]) -> bool:
    required = entry.required_permissions or []
    if not required:
        # A restricted entry with no permission attached has no defined audience,
        # so it is hidden from everyone (fail closed).
        if entry.is_restricted:
            return False
        # Membership-gated only; caller must already scope by family membership.
        return True
    return all(code in permission_codes for code in required)


CHANGED_WINDOWS = {"week": 7, "month": 31, "year": 366}
# Below this many results a search also tries correcting typos.
FEW_RESULTS = 3
# How alike two words must be (difflib ratio): "kwmae" and "kwame" score 0.8; "fund" and "find" 0.75, so a short
# real word isn't "corrected" into another.
TYPO_CUTOFF = 0.8
# Words shorter than this are never corrected.
MIN_TYPO_LENGTH = 4
# The vocabulary is built from at most this many of the newest visible entries.
VOCABULARY_LIMIT = 1000
# A person's vocabulary is kept briefly, so typing a misspelt word doesn't rebuild it on every keystroke.
VOCABULARY_SECONDS = 120
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _scoped(*, family_group, department=None, object_type=None, changed=None):
    qs = SearchIndexEntry.objects.filter(family_group=family_group)
    if department:
        qs = qs.filter(department=department)
    if object_type:
        qs = qs.filter(object_type=object_type)
    days = CHANGED_WINDOWS.get(changed or "")
    if days:
        qs = qs.filter(indexed_at__gte=timezone.now() - timedelta(days=days))
    return qs


def _matching(qs, q: str):
    return qs.filter(Q(indexed_text__icontains=q) | Q(title__icontains=q) | Q(body__icontains=q))


def _present(entries) -> list[dict]:
    return [
        {
            "department": entry.department,
            "object_type": entry.object_type,
            "object_id": entry.object_id,
            "title": entry.title,
            "snippet": entry.body[:240],
        }
        for entry in entries
    ]


def _vocabulary(scope, *, account, family_group, filters: tuple = ()) -> set[str]:
    """Words in the records this person may see: their titles and searchable text, which an exact search would
    already find, so a correction reveals nothing new. Only visible records count (privacy). Cached per
    person and filter for a short while; the cache is the server's own, never shared between people."""
    import hashlib

    from django.core.cache import cache

    key = "search-vocab:" + hashlib.sha256(
        f"{account.pk}|{family_group.pk}|{filters}".encode()
    ).hexdigest()
    cached = cache.get(key)
    if cached is not None:
        return set(cached)
    newest = scope.order_by("-indexed_at")[:VOCABULARY_LIMIT]
    words: set[str] = set()
    for entry in _permitted(newest, account=account, family_group=family_group):
        text = f"{entry.title} {entry.indexed_text or ''} {entry.body or ''}"
        words.update(w.lower() for w in _WORD.findall(text) if MIN_TYPO_LENGTH - 1 <= len(w) <= 40)
    cache.set(key, sorted(words), VOCABULARY_SECONDS)
    return words


def _corrected(q: str, vocabulary: set[str]) -> str | None:
    """The query with each misspelt word swapped for its closest visible word, or None if nothing changed."""
    if not vocabulary:
        return None
    pool = sorted(vocabulary)
    changed = False
    out = []
    for word in q.split():
        low = word.lower()
        if len(low) < MIN_TYPO_LENGTH or low in vocabulary or not _WORD.fullmatch(low):
            out.append(word)
            continue
        close = difflib.get_close_matches(low, pool, n=1, cutoff=TYPO_CUTOFF)
        if close:
            out.append(close[0])
            changed = True
        else:
            out.append(word)
    return " ".join(out) if changed else None


def run_search(
    *,
    account,
    family_group,
    query: str,
    department: str | None = None,
    object_type: str | None = None,
    changed: str | None = None,
) -> dict:
    """Search with typo tolerance. Returns ``{"results": [...], "corrected_query": str | None}``."""
    q = (query or "").strip()
    if not q:
        return {"results": [], "corrected_query": None}

    scope = _scoped(family_group=family_group, department=department, object_type=object_type, changed=changed)
    permitted = _permitted(_matching(scope, q), account=account, family_group=family_group)
    corrected_query = None
    if len(permitted) < FEW_RESULTS:
        vocabulary = _vocabulary(scope, account=account, family_group=family_group,
                                 filters=(department or "", object_type or "", changed or ""))
        fixed = _corrected(q, vocabulary)
        if fixed:
            # Every word must appear somewhere in the record, as a whole query would.
            match = scope
            for word in fixed.split():
                match = _matching(match, word)
            extra = _permitted(match, account=account, family_group=family_group)
            seen = {(e.object_type, e.object_id) for e in permitted}
            added = [e for e in extra if (e.object_type, e.object_id) not in seen]
            if added:
                permitted = permitted + added
                corrected_query = fixed
    results = _present(permitted)

    filters = {}
    if department:
        filters["department"] = department
    if object_type:
        filters["object_type"] = object_type
    if changed in CHANGED_WINDOWS:
        filters["changed"] = changed
    SearchHistoryEntry.objects.create(
        account=account,
        query=q,
        filters=filters,
        result_count_visible=len(results),
    )
    return {"results": results, "corrected_query": corrected_query}


def search(
    *,
    account,
    family_group,
    query: str,
    department: str | None = None,
    object_type: str | None = None,
    changed: str | None = None,
) -> list[dict]:
    """The results only; see ``run_search``."""
    return run_search(
        account=account, family_group=family_group, query=query,
        department=department, object_type=object_type, changed=changed,
    )["results"]


def clear_history(*, account) -> int:
    """Forget this person's searches and what they recently opened (G6): on request, and when they sign out.
    "Recently opened" is the history people see on the Search screen, so clearing only the typed searches
    looked like nothing happened (found on a test phone)."""
    from apps.platform.navigation.models import RecentItem

    searches, _ = SearchHistoryEntry.objects.filter(account=account).delete()
    opened, _ = RecentItem.objects.filter(account=account).delete()
    return searches + opened


def visible_entries(*, account, family_group, terms: list[str], limit: int = 200) -> list[SearchIndexEntry]:
    """Index entries matching any of the words, that this person may see: the same checks as search, without
    recording a search history entry. Used by the assistant (Batch 11) to find what it may read."""
    words = [t for t in (terms or []) if t]
    if not words:
        return []
    match = Q()
    for t in words:
        match |= Q(indexed_text__icontains=t) | Q(title__icontains=t)
    qs = SearchIndexEntry.objects.filter(family_group=family_group).filter(match)[:limit]
    return _permitted(qs, account=account, family_group=family_group)


def _permitted(qs, *, account, family_group) -> list[SearchIndexEntry]:
    permission_codes = user_permission_codes(account=account, family_group=family_group)
    # The read-time re-check runs once per distinct set of permissions, not once per entry (review finding).
    rechecked: dict[tuple, bool] = {}
    permitted = []
    for entry in qs.iterator():
        if not _visible_to_user(
            entry=entry, account=account, permission_codes=permission_codes
        ):
            # Restricted records must not appear in counts/snippets/ids.
            continue
        # Re-check each required permission explicitly at read time.
        needed = tuple(sorted(entry.required_permissions or []))
        if needed:
            if needed not in rechecked:
                rechecked[needed] = all(
                    has_permission(account=account, family_group=family_group, permission_code=code)
                    for code in needed
                )
            if not rechecked[needed]:
                continue
        permitted.append(entry)

    # Every index entry points at a record; show it only if the owning
    # department says this user may see that record (ADR 0001). Entries for
    # record types with no registered rule are hidden (fail closed).
    permitted = filter_visible(
        permitted,
        account=account,
        family_group=family_group,
        type_of=lambda e: e.object_type,
        id_of=lambda e: e.object_id,
    )
    return permitted
