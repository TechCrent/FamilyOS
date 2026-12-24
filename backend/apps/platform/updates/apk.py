"""Reads which app and which version an Android app file is, from the file itself, so nobody has to type it and the
wrong file can't be sent out. Only the first tag of the compiled AndroidManifest.xml is needed."""

from __future__ import annotations

import hashlib
import struct
import zipfile
import zlib
from dataclasses import dataclass, replace

MANIFEST = "AndroidManifest.xml"
MAX_MANIFEST = 4 * 1024 * 1024
MAX_UNPACKED = 1024 * 1024 * 1024
MAX_SIGNATURE = 8 * 1024 * 1024
_SIGNATURE_MAGIC = b"APK Sig Block 42"
_SIGNATURES = (0x7109871A, 0xF05368C0)  # APK Signature Scheme v2 and v3
_STRINGS, _RESOURCE_IDS, _START_TAG, _XML = 0x0001, 0x0180, 0x0102, 0x0003
_VERSION_CODE, _VERSION_NAME = 0x0101021B, 0x0101021C
_TYPE_STRING = 0x03
_NONE = 0xFFFFFFFF


class NotAnApp(ValueError):
    """The file isn't an Android app this can read."""


@dataclass(frozen=True)
class Manifest:
    package: str
    version_code: int
    version_name: str
    signer: str = ""  # SHA-256 of the certificate it is signed with; empty when it isn't signed


def _length(data: bytes, at: int, wide: bool) -> tuple[int, int]:
    """A string's length and where it starts: one unit, or two when the top bit is set."""
    if wide:
        n = struct.unpack_from("<H", data, at)[0]
        if n & 0x8000:
            return ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, at + 2)[0], at + 4
        return n, at + 2
    n = data[at]
    return (((n & 0x7F) << 8) | data[at + 1], at + 2) if n & 0x80 else (n, at + 1)


def _strings(data: bytes, at: int) -> list[str]:
    count, _styles, flags, start = struct.unpack_from("<IIII", data, at + 8)
    if count > len(data) // 4:
        raise NotAnApp("The file's details can't be read.")
    header = struct.unpack_from("<H", data, at + 2)[0]
    utf8 = bool(flags & 0x100)
    out = []
    total = 0
    for offset in struct.unpack_from(f"<{count}I", data, at + header):
        p = at + start + offset
        n, p = _length(data, p, wide=not utf8)
        if utf8:
            n, p = _length(data, p, wide=False)  # the length in bytes follows the length in letters
        total += n
        if total > len(data):  # strings that overlap to blow up the memory
            raise NotAnApp("The file's details can't be read.")
        out.append(data[p:p + (n if utf8 else n * 2)].decode("utf-8" if utf8 else "utf-16-le", "replace"))
    return out


def parse_manifest(data: bytes) -> Manifest:
    try:
        if struct.unpack_from("<H", data, 0)[0] != _XML:
            raise NotAnApp("The file's details can't be read.")
        strings: list[str] = []
        ids: tuple[int, ...] = ()
        at = struct.unpack_from("<H", data, 2)[0]
        while at + 8 <= len(data):
            kind, header, size = struct.unpack_from("<HHI", data, at)
            if size < 8:
                break
            if kind == _STRINGS:
                strings = _strings(data, at)
            elif kind == _RESOURCE_IDS:
                ids = struct.unpack_from(f"<{(size - header) // 4}I", data, at + header)
            elif kind == _START_TAG:
                return _first_tag(data, at + header, strings, ids)
            at += size
    except (struct.error, IndexError) as exc:
        raise NotAnApp("The file's details can't be read.") from exc
    raise NotAnApp("The file's details can't be read.")


def _first_tag(data: bytes, at: int, strings: list[str], ids: tuple[int, ...]) -> Manifest:
    if strings[struct.unpack_from("<I", data, at + 4)[0]] != "manifest":
        raise NotAnApp("The file's details can't be read.")
    start, size, count = struct.unpack_from("<HHH", data, at + 8)
    package, code, name = "", 0, ""
    for i in range(count):
        _ns, key, raw, _size, _zero, kind, value = struct.unpack_from("<IIIHBBI", data, at + start + i * size)
        resource = ids[key] if key < len(ids) else 0
        words = strings[raw] if raw != _NONE else strings[value] if kind == _TYPE_STRING else ""
        if resource == _VERSION_CODE:
            code = value
        elif resource == _VERSION_NAME:
            name = words
        elif not resource and strings[key] == "package":
            package = words
    if not package or not code:
        raise NotAnApp("The file's details can't be read.")
    return Manifest(package, code, name)


def _part(data: bytes, at: int = 0) -> tuple[bytes, int]:
    """A length, then that many bytes. Also where the next one starts."""
    n = struct.unpack_from("<I", data, at)[0]
    if at + 4 + n > len(data):
        raise NotAnApp("The file's signature can't be read.")
    return data[at + 4:at + 4 + n], at + 4 + n


def _certificate(value: bytes) -> bytes:
    signed, _ = _part(_part(_part(value)[0])[0])  # the signers, the first of them, what it signed
    _digests, at = _part(signed)
    return _part(_part(signed, at)[0])[0]


def certificate(file, directory: int) -> bytes:
    """The certificate an app is signed with, from the block just before the zip's directory. Whether the signature
    itself is good is Android's to check; this only tells one key from another."""
    if directory < 32:
        return b""
    file.seek(directory - 24)
    size, magic = struct.unpack("<Q16s", file.read(24))
    if magic != _SIGNATURE_MAGIC or not 24 <= size <= min(MAX_SIGNATURE, directory - 8):
        return b""
    file.seek(directory - size)
    block = file.read(size - 24)
    at = 0
    try:
        while at + 12 <= len(block):
            length, kind = struct.unpack_from("<QI", block, at)
            if kind in _SIGNATURES:
                return _certificate(block[at + 12:at + 8 + length])
            at += 8 + length
    except struct.error as exc:
        raise NotAnApp("The file's signature can't be read.") from exc
    return b""


def read(path) -> Manifest:
    """Also reads the whole file once, so one damaged on the way is refused."""
    try:
        with zipfile.ZipFile(path) as z:
            info = z.getinfo(MANIFEST)
            if info.file_size > MAX_MANIFEST:
                raise NotAnApp("The file's details can't be read.")
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise NotAnApp("The file is too big once it's unpacked.")
            found = parse_manifest(z.read(info))
            if z.testzip() is not None:
                raise NotAnApp("The file was damaged on the way. Upload it again.")
            with open(path, "rb") as raw:
                cert = certificate(raw, z.start_dir)
            if b"Android Debug" in cert:
                raise NotAnApp("That's a test build. Use the release one.")
            return replace(found, signer=hashlib.sha256(cert).hexdigest() if cert else "")
    except (zlib.error, EOFError) as exc:
        raise NotAnApp("The file was damaged on the way. Upload it again.") from exc
    except (zipfile.BadZipFile, KeyError, OSError, NotImplementedError, RuntimeError) as exc:
        raise NotAnApp("That isn't an Android app file (.apk).") from exc
