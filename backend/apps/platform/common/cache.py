"""The file cache used in development when Redis is off.

On Windows a cache file can be locked for a moment (another request reading it, OneDrive syncing it). Django's
file cache then raises PermissionError while making room, and the request fails with a 500. A file that can't be
deleted now is left for the next clean-up instead.
"""

from django.core.cache.backends.filebased import FileBasedCache


class LockTolerantFileCache(FileBasedCache):
    def _delete(self, fname):
        try:
            return super()._delete(fname)
        except PermissionError:
            return False
