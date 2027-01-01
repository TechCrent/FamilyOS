"""New versions of the phone apps: who may publish, one build kept, who is told, and what a phone gets."""
import re
import datetime
import hashlib
import io
import struct
import zipfile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory
from django.utils import timezone
from rest_framework.test import APIClient

from apps.platform.audit.models import AuditRecord
from apps.platform.authn.models import AuthSession, RegisteredDevice, hash_token
from apps.platform.authn.services import login_with_password
from apps.platform.common.exceptions import ValidationPlatformError
from apps.platform.identity.models import ConsoleOffice, Person, UserAccount
from apps.platform.notifications.models import Notification
from apps.platform.updates import apk, services
from apps.platform.updates.models import AppBuild

PASSWORD = "CorrectHorseBattery1!"
FAMILY, CIRCLE, AI = "com.familyos.app", "com.familyos.outsider", "com.familyos.ai"


def manifest(package, code, name="2.0.0", test_only=None):
    """The start of a compiled AndroidManifest.xml, as Android's build tools write it."""
    words = ["versionCode", "versionName", "package", "manifest", name, package, "testOnly", "application"]
    data, offsets = b"", []
    for w in words:
        offsets.append(len(data))
        data += struct.pack("<H", len(w)) + w.encode("utf-16-le") + b"\0\0"
    data += b"\0" * (-len(data) % 4)
    head = 28 + 4 * len(words)
    pool = struct.pack("<HHIIIIII", 1, 28, head + len(data), len(words), 0, 0, head, 0) + struct.pack(f"<{len(words)}I", *offsets) + data
    ids = struct.pack("<HHI7I", 0x0180, 8, 36, 0x0101021B, 0x0101021C, 0, 0, 0, 0, 0x01010272)
    none = 0xFFFFFFFF
    attrs = (struct.pack("<IIIHBBI", none, 0, none, 8, 0, 0x10, code) + struct.pack("<IIIHBBI", none, 1, 4, 8, 0, 3, 4)
             + struct.pack("<IIIHBBI", none, 2, 5, 8, 0, 3, 5))
    tag = struct.pack("<HHIII", 0x0102, 16, 36 + len(attrs), 1, none) + struct.pack("<IIHHHHHH", none, 3, 20, 20, 3, 0, 0, 0) + attrs
    if test_only is not None:  # <application android:testOnly=...>
        attr = struct.pack("<IIIHBBI", none, 6, none, 8, 0, 0x12, 0xFFFFFFFF if test_only else 0)
        tag += struct.pack("<HHIII", 0x0102, 16, 36 + len(attr), 2, none) + struct.pack("<IIHHHHHH", none, 7, 20, 20, 1, 0, 0, 0) + attr
    return struct.pack("<HHI", 3, 8, 8 + len(pool + ids + tag)) + pool + ids + tag


def signed(data, cert):
    """The block Android's tools put before the zip's directory, holding only what the server reads."""
    part = lambda b: struct.pack("<I", len(b)) + b  # noqa: E731
    value = part(part(part(part(b"") + part(part(cert)))))
    pair = struct.pack("<QI", len(value) + 4, 0x7109871A) + value
    size = struct.pack("<Q", len(pair) + 24)
    end = data.rindex(b"PK\x05\x06")
    start = struct.unpack_from("<I", data, end + 16)[0]
    block = size + pair + size + b"APK Sig Block 42"
    return data[:start] + block + data[start:end + 16] + struct.pack("<I", start + len(block)) + data[end + 20:]


A64, A32 = "arm64-v8a", "armeabi-v7a"
PACKAGE = {"family": FAMILY, "circle": CIRCLE, "familyai": AI}


def app_file(package=FAMILY, code=4, name="2.0.0", filler=b"code", cert=b"our key", packed=zipfile.ZIP_STORED, abi=A64, libs=None,
             test_only=None):
    """`libs` replaces the native parts: the folder names, or a dict of folder -> file names."""
    out = io.BytesIO()
    libs = libs if libs is not None else [abi]
    with zipfile.ZipFile(out, "w", packed) as z:
        z.writestr("AndroidManifest.xml", manifest(package, code, name, test_only))
        z.writestr("classes.dex", filler)
        for folder in libs:
            for lib in (libs[folder] if isinstance(libs, dict) else apk.REQUIRED_LIBS):
                z.writestr(f"lib/{folder}/{lib}", b"native " + folder.encode())
    return signed(out.getvalue(), cert) if cert else out.getvalue()


@pytest.fixture(autouse=True)
def files(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.CIRCLE_APP_FILE = ""
    return tmp_path / "app-builds"


@pytest.fixture
def office(account, membership):
    person = Person.objects.create(legal_name="Console Admin", date_of_birth=datetime.date(1975, 1, 1))
    holder = UserAccount.objects.create_user(username="admin", password=PASSWORD, person=person, is_staff=True, is_console_holder=True)
    ConsoleOffice.objects.create(holder=holder, steward=membership.person)
    request = RequestFactory().post("/api/v1/auth/login/")
    request.request_id = "t"
    request.META["REMOTE_ADDR"] = "127.0.0.1"
    session, token = login_with_password(request=request, username="admin", password=PASSWORD,
                                         device_fingerprint="console-laptop", device_label="Console laptop")
    session.step_up_at = timezone.now()
    session.save(update_fields=["step_up_at"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return holder, session, client


def phone(account, family_group, surface="family", parent=None):
    token = f"{surface}-{account.username}"
    device = parent.device if parent else RegisteredDevice.objects.create(
        account=account, device_label="Phone", device_fingerprint_hash="phone", status="authorised")
    session = AuthSession.objects.create(account=account, token_hash=hash_token(token), surface=surface, family_group=family_group,
                                         parent=parent, device=device, expires_at=timezone.now() + datetime.timedelta(days=1))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return session, client


def put(actor, data, app="family", notes="", abi=A64):
    upload = services.start_upload(app=app, abi=abi, size=len(data))
    services.add_piece(upload_id=upload, offset=0, piece=SimpleUploadedFile("piece", data))
    return services.publish(actor=actor, upload_id=upload, notes=notes)


def put_both(actor, app="family", code=5, name="2.1.0", notes="", **extra):
    """Both kinds of the same version, so it is announced. Returns the 64-bit and 32-bit builds."""
    first = put(actor, app_file(PACKAGE[app], code, name, abi=A64, **extra), app=app, notes=notes, abi=A64)
    second = put(actor, app_file(PACKAGE[app], code, name, abi=A32, **extra), app=app, notes=notes, abi=A32)
    first.refresh_from_db()
    return first, second


def kept(files):
    return sorted(f.name for f in files.rglob("*") if f.is_file())


def test_the_app_and_version_are_read_from_the_file(tmp_path):
    path = tmp_path / "a.apk"
    path.write_bytes(app_file(AI, 70000, "3.1"))
    assert apk.read(path) == apk.Manifest(AI, 70000, "3.1", hashlib.sha256(b"our key").hexdigest(), A64)


# Names of their own: a file holds the time it was made, so its bytes as a name differ between two test runners.
@pytest.mark.parametrize("data", [b"", b"not an app", manifest(FAMILY, 1), app_file()[:-40]],
                         ids=["empty", "not an app", "only a manifest", "cut short"])
def test_anything_else_is_refused(tmp_path, data):
    path = tmp_path / "a.apk"
    path.write_bytes(data)
    with pytest.raises(apk.NotAnApp):
        apk.read(path)


def test_a_broken_manifest_is_refused_not_a_crash():
    good = manifest(FAMILY, 4)
    for cut in range(0, len(good), 3):
        try:
            apk.parse_manifest(good[:cut])
        except apk.NotAnApp:
            pass
    for i in range(8, len(good), 5):
        try:
            apk.parse_manifest(good[:i] + b"\xff\xff\xff\x7f" + good[i + 4:])
        except apk.NotAnApp:
            pass


@pytest.mark.django_db
def test_publishing_in_pieces_from_the_console(office, files):
    holder, _session, client = office
    data = app_file(code=5, name="2.1.0")
    start = client.post("/api/v1/apps/builds/upload/", {"app": "family", "abi": A64, "size": len(data)}, format="json")
    assert start.status_code == 201
    url = f"/api/v1/apps/builds/upload/{start.data['upload']}/"
    half = len(data) // 2

    def piece(offset, part):
        return client.post(url, {"offset": offset, "piece": SimpleUploadedFile("p", part)}, format="multipart")

    assert piece(0, data[:half]).data == {"received": half}
    assert piece(0, data[:half]).data == {"received": half}  # its answer was lost and it was sent again
    assert client.post(url + "publish/", {}, format="json").status_code == 400  # not all here yet
    assert piece(half, data[half:]).data == {"received": len(data)}
    done = client.post(url + "publish/", {"notes": "  Faster.  "}, format="json")
    assert done.status_code == 201 and done.data["version_code"] == 5 and done.data["version"] == "2.1.0" and done.data["notes"] == "Faster."
    assert done.data["out"] is False and "32-bit" in done.data["summary"]  # the other kind is still needed
    assert AuditRecord.objects.filter(action="app_build.published").count() == 0
    listed = client.get("/api/v1/apps/builds/").data
    assert [(r["app"], bool(r["build"]), bool(r["waiting"][A64]), bool(r["waiting"][A32])) for r in listed] == [
        ("family", False, True, False), ("circle", False, False, False), ("familyai", False, False, False)]
    second = app_file(code=5, name="2.1.0", abi=A32)
    start = client.post("/api/v1/apps/builds/upload/", {"app": "family", "abi": A32, "size": len(second)}, format="json")
    url = f"/api/v1/apps/builds/upload/{start.data['upload']}/"
    client.post(url, {"offset": 0, "piece": SimpleUploadedFile("p", second)}, format="multipart")
    assert client.post(url + "publish/", {}, format="json").data["out"] is True
    assert AuditRecord.objects.filter(action="app_build.published").count() == 1
    listed = client.get("/api/v1/apps/builds/").data
    assert (listed[0]["build"]["version_code"], bool(listed[0]["live"][A32]), listed[0]["waiting"]) == (5, True, {A64: None, A32: None})
    assert listed[0]["live"][A64]["notes"] == listed[0]["live"][A32]["notes"] == "Faster."


@pytest.mark.django_db
def test_only_the_newest_build_of_each_app_stays(office, files, settings, tmp_path):
    holder = office[0]
    by_hand = tmp_path / "family-circle.apk"
    by_hand.write_bytes(b"older")
    settings.CIRCLE_APP_FILE = str(by_hand)
    put_both(holder, code=4)
    circle_file = app_file(CIRCLE, 4)  # built once: the time is part of the file
    put(holder, circle_file, app="circle")
    assert by_hand.exists()  # until the Circle build goes out for both kinds, the old file is still the one given
    put(holder, app_file(CIRCLE, 4, abi=A32), app="circle", abi=A32)
    assert not by_hand.exists()
    newer, newer32 = put_both(holder, code=5)
    circle = AppBuild.objects.get(app="circle", abi=A64)
    assert kept(files) == sorted([newer.file_name, newer32.file_name, circle.file_name, AppBuild.objects.get(app="circle", abi=A32).file_name])
    assert AppBuild.objects.count() == 4
    page = APIClient().get("/api/v1/circle/get/app.apk")
    assert page.status_code == 200 and b"".join(page.streaming_content) == circle_file


@pytest.mark.django_db
def test_a_file_outside_the_uploads_folder_is_never_deleted(office, settings, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "circle.apk"
    elsewhere.write_bytes(b"mine")
    settings.CIRCLE_APP_FILE = str(elsewhere)
    put_both(office[0], "circle", 4)
    assert elsewhere.exists()


@pytest.mark.django_db
def test_an_older_a_wrong_or_a_broken_file_changes_nothing(office, files):
    holder = office[0]
    out = put_both(holder, code=5)
    for data in (app_file(code=5, filler=b"other"), app_file(code=4), app_file(CIRCLE, 9), b"nonsense"):
        with pytest.raises(ValidationPlatformError):
            put(holder, data)
    assert kept(files) == sorted(b.file_name for b in out) and {b.version_code for b in AppBuild.objects.all()} == {5}


@pytest.mark.django_db
def test_bad_upload_names_and_sizes_are_refused(office, files):
    for size in (0, -1, True, "5", services.MAX_SIZE + 1):
        with pytest.raises(ValidationPlatformError):
            services.start_upload(app="family", abi=A64, size=size)
    for app, abi in (("../family", A64), ("family", "x86"), ("family", None), ("family", "../arm64-v8a")):
        with pytest.raises(ValidationPlatformError):
            services.start_upload(app=app, abi=abi, size=5)
    for name in ("../../etc/passwd", "family-5-" + "0" * 32, "", None):
        with pytest.raises(ValidationPlatformError):
            services.add_piece(upload_id=name, offset=0, piece=SimpleUploadedFile("p", b"x"))
    upload = services.start_upload(app="family", abi=A64, size=3)
    with pytest.raises(ValidationPlatformError):
        services.add_piece(upload_id=upload, offset=0, piece=SimpleUploadedFile("p", b"four"))


@pytest.mark.django_db
def test_only_the_console_publishes_and_only_after_confirming(office, account, family_group):
    _holder, session, client = office
    _s, family = phone(account, family_group)
    assert family.get("/api/v1/apps/update/?code=4").status_code == 200  # signed in and approved, so the refusals are about the console
    assert family.get("/api/v1/apps/builds/").status_code == 403
    assert family.post("/api/v1/apps/builds/upload/", {"app": "family", "abi": A64, "size": 5}, format="json").status_code == 403
    assert APIClient().get("/api/v1/apps/builds/").status_code in (401, 403)
    upload = services.start_upload(app="family", abi=A64, size=5)
    session.step_up_at = None
    session.save(update_fields=["step_up_at"])
    for url in ("/api/v1/apps/builds/upload/", f"/api/v1/apps/builds/upload/{upload}/publish/"):
        refused = client.post(url, {"app": "family", "abi": A64, "size": 5}, format="json")
        assert refused.status_code == 403 and refused.data["error"]["code"] == "step_up_required"


@pytest.mark.django_db
def test_a_phone_checks_then_downloads_only_its_own_app(office, account, membership, family_group):
    session, family = phone(account, family_group)
    _ai, assistant = phone(account, family_group, "familyai", parent=session)
    assert family.get("/api/v1/apps/update/?code=4").data == {"update": None}
    assert family.get("/api/v1/apps/update/file/").status_code == 404
    data = app_file(code=5, name="2.1.0")
    put(office[0], data, notes="Faster.")
    assert family.get("/api/v1/apps/update/?code=4").data == {"update": None}  # the 32-bit file is not here yet: nobody is told
    put(office[0], app_file(code=5, name="2.1.0", abi=A32), notes="Faster.", abi=A32)
    found = family.get("/api/v1/apps/update/?code=4").data["update"]
    assert (found["version"], found["version_code"], found["notes"], found["size"]) == ("2.1.0", 5, "Faster.", len(data))
    assert family.get("/api/v1/apps/update/?code=5").data == {"update": None}
    for odd in ("", "x", "-1", "9" * 30, "\u0665"):
        assert family.get("/api/v1/apps/update/", {"code": odd}).status_code == 400
    file = family.get("/api/v1/apps/update/file/", headers={"Range": "bytes=10-"})
    assert file.status_code == 206 and b"".join(file.streaming_content) == data[10:]
    assert assistant.get("/api/v1/apps/update/?code=1").data == {"update": None}  # there is no FamilyAI build
    assert assistant.get("/api/v1/apps/update/file/").status_code == 404
    assert APIClient().get("/api/v1/apps/update/file/").status_code in (401, 403)
    assert office[2].get("/api/v1/apps/update/?code=1").status_code == 403


@pytest.mark.django_db
def test_people_with_that_app_are_told_once_and_can_read_it(office, account, membership, family_group):
    phone(account, family_group)
    put_both(office[0], "circle", 4)
    assert not Notification.objects.filter(source_object_type="AppUpdate").exists()  # nobody has Circle
    put(office[0], app_file(code=5, name="2.1.0"), notes="Faster.")
    assert not Notification.objects.filter(source_object_type="AppUpdate").exists()  # only one kind is here
    put(office[0], app_file(code=5, name="2.1.0", abi=A32), notes="Faster.", abi=A32)
    note = Notification.objects.get(source_object_type="AppUpdate")
    assert note.recipient == account and note.title == "FamilyOS update: version 2.1.0" and note.source_object_id == "family"
    from apps.platform.authz.record_visibility import can_view_record

    assert can_view_record(account=account, family_group=family_group, object_type="AppUpdate", object_id="family")
    assert not can_view_record(account=account, family_group=family_group, object_type="AppUpdate", object_id="circle")


def test_familyais_sign_in_reaches_its_update_but_not_the_builds():
    from apps.platform.authn.familyai import may_call

    assert may_call("/api/v1/apps/update/") and may_call("/api/v1/apps/update/file/")
    assert not may_call("/api/v1/apps/builds/") and not may_call("/api/v1/apps/builds/upload/")


@pytest.mark.django_db
@pytest.mark.parametrize("cert, words", [(b"another key", "different key"), (b"", "isn't signed"), (b"CN=Android Debug", "test build")])
def test_a_wrongly_signed_file_changes_nothing(office, files, cert, words):
    good = put_both(office[0], code=4)
    with pytest.raises(ValidationPlatformError, match=words):
        put(office[0], app_file(code=5, cert=cert))
    assert services.current("family").version_code == 4
    assert sorted(f.name for f in files.glob("*.apk")) == sorted(b.file_name for b in good)
    assert not list(files.glob("incoming/*"))


@pytest.mark.django_db
def test_a_damaged_packed_file_is_refused_in_words(office, files):
    data = bytearray(app_file(filler=b"some code " * 4000, packed=zipfile.ZIP_DEFLATED))
    at = data.index(b"classes.dex") + 20
    data[at:at + 30] = b"\xff" * 30
    with pytest.raises(ValidationPlatformError):
        put(office[0], bytes(data))
    assert not list(files.glob("incoming/*"))


@pytest.mark.django_db
def test_a_build_whose_file_is_gone_can_be_put_back(office):
    build, _ = put_both(office[0], code=4)
    services.path_of(build).unlink()
    assert services.current("family") is None
    put(office[0], app_file(code=4))
    assert services.current("family").version_code == 4


@pytest.mark.django_db
def test_a_file_that_came_in_after_is_not_the_one_deleted(office, files):
    put_both(office[0], code=4)
    newer = put_both(office[0], code=5)
    services._delete_older("family")  # the slower of two publishers, finishing last
    assert sorted(f.name for f in files.glob("*.apk")) == sorted(b.file_name for b in newer)


@pytest.mark.django_db
def test_only_the_newest_versions_notice_stays_in_the_inbox(office, account, family_group):
    phone(account, family_group)
    put_both(office[0], code=4, name="2.0.0")
    put_both(office[0], code=5, name="2.1.0")
    waiting = Notification.objects.filter(recipient=account, source_object_type="AppUpdate", status__in=Notification.UNREAD)
    assert [n.title for n in waiting] == ["FamilyOS update: version 2.1.0"]


def test_the_link_gives_the_family_app_and_familyai_and_nothing_else(office, account, family_group):
    holder, _, client = office
    data = app_file(code=6, name="2.2.0")
    put_both(holder, code=6, name="2.2.0")
    put_both(holder, "familyai", 6, "2.2.0")
    put_both(holder, "circle", 6, "2.2.0")
    data = services.path_of(services.current("family")).read_bytes()
    made = client.post("/api/v1/apps/builds/link/")
    path = made.data["url"].split("testserver")[1]
    anyone = APIClient()
    page = anyone.get(path)
    assert page.status_code == 200 and "Download FamilyOS" in page.content.decode() and "Download FamilyAI" in page.content.decode()
    assert "Circle" not in page.content.decode()
    path = re.search(r'href="([^"]+/)family/"', page.content.decode())[1]  # the files keep their longer address
    got = anyone.get(path + "family/")
    assert got.status_code == 200 and b"".join(got.streaming_content) == data
    assert anyone.get(path + "circle/").status_code == 404
    assert anyone.get(path[:-3] + "x/").status_code == 404 and anyone.get(path[:-3] + "x/family/").status_code == 404
    _, member = phone(account, family_group)
    assert member.post("/api/v1/apps/builds/link/").status_code == 403


def test_the_link_ends_after_30_days(office, monkeypatch):
    from django.core import signing

    holder, _, client = office
    put_both(holder, code=6)
    path = client.post("/api/v1/apps/builds/link/").data["url"].split("testserver")[1]
    now = signing.time.time()
    monkeypatch.setattr(signing.time, "time", lambda: now + 31 * 24 * 3600)
    assert APIClient().get(path).status_code == 404 and APIClient().get(f"/api/v1/apps{path}/family/").status_code == 404


def test_uploading_in_pieces_sends_only_the_update_notice(office, account, family_group):
    holder, _, client = office
    phone(account, family_group)
    client.credentials(**{**client._credentials, "HTTP_X_FAMILY_GROUP_ID": str(family_group.id)})
    data = app_file(code=9, filler=b"x" * 5000)
    upload = client.post("/api/v1/apps/builds/upload/", {"app": "family", "abi": A64, "size": len(data)}, format="json").data["upload"]
    for at in range(0, len(data), 1000):
        sent = client.post(f"/api/v1/apps/builds/upload/{upload}/",
                           {"offset": at, "piece": SimpleUploadedFile("piece", data[at:at + 1000])}, format="multipart")
        assert sent.status_code == 200
    assert not Notification.objects.exists()
    assert client.post(f"/api/v1/apps/builds/upload/{upload}/publish/", {"notes": ""}, format="json").status_code == 201
    put(holder, app_file(code=9, filler=b"x" * 5000, abi=A32), abi=A32)  # now both kinds are here
    client.post("/api/v1/apps/builds/link/")
    assert [(n.recipient, n.source_object_type) for n in Notification.objects.all()] == [(account, "AppUpdate")]
    log = AuditRecord.objects.values_list("action", flat=True)
    assert "post:app-build-piece" not in log and "app_build.published" in log


@pytest.mark.django_db
def test_long_notes_are_kept_whole_and_the_notice_shows_the_start(office, files, account, family_group):
    phone(account, family_group)
    notes = "Something new. " * 150
    assert put_both(office[0], code=5, name="2.1.0", notes=notes)[0].notes == notes.strip()
    notice = Notification.objects.get(recipient=account, source_object_type="AppUpdate")
    assert len(notice.body) <= services.NOTICE_NOTES and notice.body.startswith("Something new.")
    with pytest.raises(ValidationPlatformError):
        put(office[0], app_file(code=6, name="2.2.0"), notes="x" * (services.MAX_NOTES + 1))


# ---------------------------------------------------------------- one file for each kind of phone


def test_the_kind_of_phone_is_read_from_the_file(tmp_path):
    for abi in (A64, A32):
        path = tmp_path / f"{abi}.apk"
        path.write_bytes(app_file(abi=abi))
        assert apk.read(path).abi == abi


@pytest.mark.parametrize("libs, words", [
    ([], "no 64-bit or 32-bit parts"),
    ([A64, A32], "both 32-bit and 64-bit"),
    ([A64, "x86_64"], "emulators"),
    ({A32: ["libreactnative.so", "libhermes.so", "libfbjni.so", "libc++_shared.so"]}, "missing libexpo-modules-core.so"),  # the 3.0.0 32-bit parts
    ({A64: ["libhermes.so"]}, "64-bit parts in that file are incomplete"),
    ({A32: [x for x in apk.REQUIRED_LIBS if x != "libsodium.so"]}, "missing libsodium"),  # opens, then fails at encryption
])
def test_a_file_that_would_not_open_or_is_not_for_one_kind_is_refused(tmp_path, libs, words):
    path = tmp_path / "a.apk"
    path.write_bytes(app_file(libs=libs))
    with pytest.raises(apk.NotAnApp, match=words):
        apk.read(path)


@pytest.mark.django_db
def test_a_file_in_the_wrong_place_is_refused_and_nothing_stays(office, files):
    with pytest.raises(ValidationPlatformError, match="32-bit file, but you put it in the 64-bit place"):
        put(office[0], app_file(abi=A32), abi=A64)
    with pytest.raises(ValidationPlatformError, match="incomplete"):
        put(office[0], app_file(libs={A32: ["libhermes.so"]}), abi=A32)
    assert not AppBuild.objects.exists() and kept(files) == []


@pytest.mark.django_db
def test_a_new_version_waits_for_both_files_and_the_old_one_stays_until_then(office, account, family_group, files):
    holder = office[0]
    _s, family = phone(account, family_group)
    old64, old32 = put_both(holder, code=4, name="2.0.0")
    new64 = put(holder, app_file(code=5, name="2.1.0", abi=A64), abi=A64)
    assert new64.live is False and services.current("family").version_code == 4 and services.current("family", A32).version_code == 4
    assert family.get("/api/v1/apps/update/?code=4").data == {"update": None}
    assert set(kept(files)) == {old64.file_name, old32.file_name, new64.file_name}
    status = services.status("family")
    assert status["waiting"][A64]["version_code"] == 5 and status["waiting"][A32] is None and "32-bit" in status["summary"]
    assert [n.title for n in Notification.objects.filter(source_object_type="AppUpdate")] == ["FamilyOS update: version 2.0.0"]  # nothing new yet
    # a different 64-bit file for the same waiting version replaces it, and the old waiting file is removed
    again = put(holder, app_file(code=5, name="2.1.0", filler=b"fixed", abi=A64), abi=A64)
    assert set(kept(files)) == {old64.file_name, old32.file_name, again.file_name}
    new32 = put(holder, app_file(code=5, name="2.1.0", abi=A32), abi=A32)
    assert set(kept(files)) == {again.file_name, new32.file_name}
    assert family.get("/api/v1/apps/update/?code=4").data["update"]["abi"] == A64
    assert family.get("/api/v1/apps/update/?code=4&abi=armeabi-v7a").data["update"]["sha256"] == new32.sha256
    unread = Notification.objects.filter(source_object_type="AppUpdate", status__in=Notification.UNREAD)
    assert [n.title for n in unread] == ["FamilyOS update: version 2.1.0"]


@pytest.mark.django_db
def test_a_waiting_file_for_another_build_is_dropped_or_the_newer_one_kept(office, files):
    holder = office[0]
    put(holder, app_file(code=5, abi=A64), abi=A64)
    newer = put(holder, app_file(code=6, abi=A32), abi=A32)  # the 64-bit one was for an older build that never went out
    assert [b.version_code for b in AppBuild.objects.all()] == [6] and kept(files) == [newer.file_name]
    with pytest.raises(ValidationPlatformError, match="newer build"):
        put(holder, app_file(code=5, abi=A64), abi=A64)
    assert kept(files) == [newer.file_name]


@pytest.mark.django_db
def test_both_files_must_have_the_same_signing_key(office, files):
    put(office[0], app_file(abi=A64), abi=A64)
    with pytest.raises(ValidationPlatformError, match="different key"):
        put(office[0], app_file(abi=A32, cert=b"another key"), abi=A32)


@pytest.mark.django_db
def test_a_phone_is_never_offered_the_other_kinds_file(office, account, family_group):
    _s, family = phone(account, family_group)
    put_both(office[0], code=4)
    assert family.get("/api/v1/apps/update/?code=3&abi=armeabi-v7a").data["update"]["abi"] == A32
    assert family.get("/api/v1/apps/update/?code=3").data["update"]["abi"] == A64  # sends nothing: 64-bit, as 3.0.0 does
    assert family.get("/api/v1/apps/update/?code=3&abi=arm64-v8a").data["update"]["abi"] == A64
    assert family.get("/api/v1/apps/update/?code=3&abi=x86_64").data == {"update": None}
    assert family.get("/api/v1/apps/update/?code=3&abi=nonsense").data == {"update": None}
    small = b"".join(family.get("/api/v1/apps/update/file/?abi=armeabi-v7a").streaming_content)
    assert small == services.path_of(AppBuild.objects.get(abi=A32)).read_bytes()
    assert b"".join(family.get("/api/v1/apps/update/file/").streaming_content) == services.path_of(AppBuild.objects.get(abi=A64)).read_bytes()
    assert family.get("/api/v1/apps/update/file/?abi=x86").status_code == 404


@pytest.mark.django_db
def test_what_is_out_before_the_change_keeps_working(office, account, family_group, files):
    """One 64-bit file per app, as 3.0.0 left it: the migration's defaults."""
    _s, family = phone(account, family_group)
    data = app_file(code=3, abi=A64)
    (files).mkdir(parents=True, exist_ok=True)
    (files / "family-3-abc.apk").write_bytes(data)
    AppBuild.objects.create(app="family", version_code=3, version_name="3.0.0", file_name="family-3-abc.apk", size=len(data),
                            sha256="a" * 64, signer="s" * 64, published_at=timezone.now())
    old = AppBuild.objects.get()
    assert (old.abi, old.live) == (A64, True)
    assert family.get("/api/v1/apps/update/?code=2").data["update"]["version"] == "3.0.0"
    assert b"".join(family.get("/api/v1/apps/update/file/").streaming_content) == data
    assert family.get("/api/v1/apps/update/?code=2&abi=armeabi-v7a").data == {"update": None}
    assert "64-bit phones only" in services.status("family")["summary"]


@pytest.mark.django_db
def test_not_enough_room_is_said_plainly_and_nothing_is_changed(office, files, monkeypatch):
    import collections

    free = collections.namedtuple("usage", "total used free")
    monkeypatch.setattr(services.shutil, "disk_usage", lambda _p: free(500, 0, 30 * 1024 * 1024))
    with pytest.raises(ValidationPlatformError, match="room on the server for this 25 MB file. It needs 45 MB free and 30 MB is free"):
        services.start_upload(app="family", abi=A64, size=25 * 1024 * 1024)
    assert services.start_upload(app="family", abi=A64, size=5 * 1024 * 1024)
    # what another upload in progress still needs is not free either
    with pytest.raises(ValidationPlatformError, match="room"):
        services.start_upload(app="circle", abi=A64, size=10 * 1024 * 1024)
    assert not any(files.glob("*.apk"))


@pytest.mark.django_db
def test_a_failed_upload_never_costs_the_published_files(office, files):
    live = put_both(office[0], code=4)
    for data in (app_file(code=5, abi=A64, cert=b""), app_file(code=5, abi=A64, libs={A64: ["libhermes.so"]}), b"junk"):
        with pytest.raises(ValidationPlatformError):
            put(office[0], data)
    assert sorted(kept(files)) == sorted(b.file_name for b in live)


# ---------------------------------------------------------------- FamilyAI on its own


@pytest.mark.django_db
def test_the_circle_page_offers_the_64_bit_file_and_older_phone_for_the_other(office):
    circle64, circle32 = put_both(office[0], "circle", 6, "2.2.0")
    put_both(office[0], "family", 6, "2.2.0")
    anyone = APIClient()
    page = anyone.get("/api/v1/circle/get/?code=abc").content.decode()
    assert 'href="/api/v1/circle/get/app.apk"' in page and "Older phone?" in page and "abi=armeabi-v7a" in page
    assert "FamilyOS" not in page.split("<body>")[1]
    big = b"".join(anyone.get("/api/v1/circle/get/app.apk").streaming_content)
    small = b"".join(anyone.get("/api/v1/circle/get/app.apk?abi=armeabi-v7a").streaming_content)
    assert big == services.path_of(circle64).read_bytes() and small == services.path_of(circle32).read_bytes()
    assert anyone.get("/api/v1/circle/get/app.apk?abi=x86").status_code == 404
    # only Circle's files, whatever is asked for
    assert anyone.get("/api/v1/circle/get/app.apk?abi=../family").status_code == 404


@pytest.mark.django_db
def test_the_circle_page_has_no_older_phone_link_without_a_32_bit_file(office):
    put(office[0], app_file(CIRCLE, 6, "2.2.0"), app="circle")  # waiting: not out yet
    assert "Older phone?" not in APIClient().get("/api/v1/circle/get/?code=abc").content.decode()


def test_a_test_only_build_is_refused_and_a_normal_one_is_not(tmp_path):
    path = tmp_path / "a.apk"
    path.write_bytes(app_file(test_only=True))
    with pytest.raises(apk.NotAnApp, match="test-only"):
        apk.read(path)
    for flag in (False, None):
        path.write_bytes(app_file(test_only=flag))
        assert apk.read(path).package == FAMILY
    assert apk.is_test_only(manifest(FAMILY, 4, test_only=True)) and not apk.is_test_only(manifest(FAMILY, 4, test_only=False))


@pytest.mark.django_db
def test_the_publish_of_an_app_takes_its_own_lock_on_postgres(monkeypatch):
    class Cursor:
        def __init__(self, log):
            self.log = log

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            self.log.append((sql, params))

    class Fake:
        vendor = "postgresql"

        def __init__(self):
            self.log = []

        def cursor(self):
            return Cursor(self.log)

    fake = Fake()
    monkeypatch.setattr(services, "connection", fake)
    services._lock("family")
    assert fake.log == [("SELECT pg_advisory_xact_lock(hashtext(%s))", ["app-build:family"])]
    fake.vendor = "sqlite"
    services._lock("family")
    assert len(fake.log) == 1  # nothing on SQLite


@pytest.mark.django_db
def test_the_console_sees_how_much_room_there_is(office, files):
    put_both(office[0], code=4)
    room = office[2].get("/api/v1/apps/builds/room/").data
    assert room["apps"] > 0 and room["free"] > 0 and room["total"] >= room["free"]


@pytest.mark.django_db
def test_what_the_next_update_needs_follows_the_files_that_are_here(office, files):
    def wanted():
        return office[2].get("/api/v1/apps/builds/room/").data["wanted"]

    assert wanted() is None  # nothing uploaded, nothing to judge by
    pair = put_both(office[0], code=4)
    assert wanted() == sum(b.size for b in pair) + services.ROOM_LEFT
    AppBuild.objects.filter(pk=pair[0].pk).update(size=pair[0].size + 7_000_000)
    assert wanted() == sum(b.size for b in pair) + 7_000_000 + services.ROOM_LEFT
    put(office[0], app_file(code=5, abi=A64))  # one of the next pair is in: only the other is still needed
    assert wanted() == AppBuild.objects.get(live=True, abi="armeabi-v7a").size + services.ROOM_LEFT


def test_a_link_for_familyai_alone(office, account, family_group):
    from apps.platform.updates import links

    holder = office[0]
    put_both(holder, code=6, name="2.2.0")
    ai64, ai32 = put_both(holder, "familyai", 6, "2.2.0")
    _s, family = phone(account, family_group)
    made = family.post("/api/v1/apps/familyai-link/")
    assert made.status_code == 201 and made.data["url"].endswith("/familyai/page/") and "/get/" in made.data["url"]
    path = made.data["url"].split("testserver")[1]
    anyone = APIClient()
    page = anyone.get(path)
    body = page.content.decode()
    assert page.status_code == 200 and "Download FamilyAI" in body and "Older phone?" in body
    inside = body.split("<body>")[1]  # the preview words above it are the page's own
    assert "FamilyOS" not in inside and 'href="/get/' not in inside and 'href="/"' not in inside
    token = path.split("/")[2]
    assert anyone.get(path.rstrip("/")).status_code == 200  # the host may drop the slash
    got = anyone.get(f"/api/v1/apps/get/{token}/familyai/")
    assert got.status_code == 200 and b"".join(got.streaming_content) == services.path_of(ai64).read_bytes()
    older = anyone.get(f"/api/v1/apps/get/{token}/familyai/?abi=armeabi-v7a")
    assert b"".join(older.streaming_content) == services.path_of(ai32).read_bytes()
    assert anyone.get(f"/api/v1/apps/get/{token}/familyai/?abi=x86").status_code == 404
    # only what it should allow
    assert anyone.get(f"/api/v1/apps/get/{token}/family/").status_code == 404
    assert anyone.get(f"/get/{token}").status_code == 404 and anyone.get(f"/api/v1/apps/get/{token}/").status_code == 404
    full = links.make()
    assert anyone.get(f"/get/{full}/familyai/page/").status_code == 404
    assert anyone.get(f"/api/v1/apps/get/{full}/familyai/").status_code == 200  # the page with both apps gives it too
    changed = token[:-1] + ("1" if token.endswith("0") else "0")  # one link in 16 already ends in 0
    assert anyone.get(f"/get/{changed}/familyai/page/").status_code == 404


@pytest.mark.django_db
def test_the_familyai_link_ends_like_the_others_and_is_for_the_family_app_only(office, account, family_group, monkeypatch):
    from apps.platform.updates import links

    put_both(office[0], "familyai", 6, "2.2.0")
    session, family = phone(account, family_group)
    _o, circle = phone(account, family_group, "outsider", parent=session)
    assert circle.post("/api/v1/apps/familyai-link/").status_code == 403
    assert office[2].post("/api/v1/apps/familyai-link/").status_code == 403
    assert APIClient().post("/api/v1/apps/familyai-link/").status_code in (401, 403)
    url = family.post("/api/v1/apps/familyai-link/").data["url"].split("testserver")[1]
    now = links.time.time()
    monkeypatch.setattr(links.time, "time", lambda: now + 31 * 24 * 3600)
    assert APIClient().get(url).status_code == 404


@pytest.mark.django_db
def test_no_familyai_link_while_there_is_nothing_to_download(account, family_group):
    _s, family = phone(account, family_group)
    assert family.post("/api/v1/apps/familyai-link/").status_code == 404


def test_the_familyai_page_says_nothing_of_the_family_app(office, account, family_group):
    put_both(office[0], "familyai", 6, "2.2.0")
    _s, family = phone(account, family_group)
    path = family.post("/api/v1/apps/familyai-link/").data["url"].split("testserver")[1]
    page = APIClient().get(path).content.decode()
    assert "Get FamilyAI" in page and "family" not in page.replace("font-family", "").lower().replace("familyai", "") and "og-ai.png" in page and "mail-ai.png" in page
