"""The development file cache must not fail a request when Windows refuses to delete a locked cache file."""

import os

import pytest

from apps.platform.common.cache import LockTolerantFileCache


def test_full_cache_still_adds_when_an_old_file_is_locked(tmp_path, monkeypatch):
    cache = LockTolerantFileCache(str(tmp_path), {"OPTIONS": {"MAX_ENTRIES": 2, "CULL_FREQUENCY": 1}})
    cache.set("a", 1)
    cache.set("b", 2)

    def locked(path):
        raise PermissionError(5, "Access is denied", path)

    monkeypatch.setattr(os, "remove", locked)

    assert cache.add("c", 3) is True  # culling hit a locked file; the new entry is still stored
    assert cache.get("c") == 3


def test_settings_use_the_lock_tolerant_cache_when_redis_is_off():
    from config import settings as configured  # the module itself; tests swap in a memory cache

    if "Redis" in configured.CACHES["default"]["BACKEND"]:
        pytest.skip("Redis cache in use")
    assert configured.CACHES["default"]["BACKEND"] == "apps.platform.common.cache.LockTolerantFileCache"
