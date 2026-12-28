"""New versions of the phone apps: who may publish, one build kept, who is told, and what a phone gets."""
import datetime
import hashlib
import io
import re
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


def manifest(package, code, name="2.0.0"):
    """The start of a compiled AndroidManifest.xml, as Android's build tools write it."""
    words = ["versionCode", "versionName", "package", "manifest", name, package]
    data, offsets = b"", []
    for w in words:
        offsets.append(len(data))
        data += struct.pack("<H", len(w)) + w.encode("utf-16-le") + b"\0\0"
    data += b"\0" * (-len(data) % 4)
    head = 28 + 4 * len(words)
    pool = struct.pack("<HHIIIIII", 1, 28, head + len(data), len(words), 0, 0, head, 0) + struct.pack(f"<{len(words)}I", *offsets) + data
    ids = struct.pack("<HHIII", 0x0180, 8, 16, 0x0101021B, 0x0101021C)
    none = 0xFFFFFFFF
    attrs = (struct.pack("<IIIHBBI", none, 0, none, 8, 0, 0x10, code) + struct.pack("<IIIHBBI", none, 1, 4, 8, 0, 3, 4)
             + struct.pack("<IIIHBBI", none, 2, 5, 8, 0, 3, 5))
    tag = struct.pack("<HHIII", 0x0102, 16, 36 + len(attrs), 1, none) + struct.pack("<IIHHHHHH", none, 3, 20, 20, 3, 0, 0, 0) + attrs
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


def app_file(package=FAMILY, code=4, name="2.0.0", filler=b"code", cert=b"our key", packed=zipfile.ZIP_STORED):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", packed) as z:
        z.writestr("AndroidManifest.xml", manifest(package, code, name))
        z.writestr("classes.dex", filler)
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


def put(actor, data, app="family", notes=""):
    upload = services.start_upload(app=app, size=len(data))
    services.add_piece(upload_id=upload, offset=0, piece=SimpleUploadedFile("piece", data))
    return services.publish(actor=actor, upload_id=upload, notes=notes)


def kept(files):
    return sorted(f.name for f in files.rglob("*") if f.is_file())


def test_the_app_and_version_are_read_from_the_file(tmp_path):
    path = tmp_path / "a.apk"
    path.write_bytes(app_file(AI, 70000, "3.1"))
    assert apk.read(path) == apk.Manifest(AI, 70000, "3.1", hashlib.sha256(b"our key").hexdigest())


@pytest.mark.parametrize("data", [b"", b"not an app", manifest(FAMILY, 1), app_file()[:-40]], ids=["empty", "text", "manifest", "cut short"])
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
    start = client.post("/api/v1/apps/builds/upload/", {"app": "family", "size": len(data)}, format="json")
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
    assert AuditRecord.objects.filter(action="app_build.published").count() == 1
    listed = client.get("/api/v1/apps/builds/").data
    assert [(r["app"], bool(r["build"])) for r in listed] == [("family", True), ("circle", False), ("familyai", False)]


@pytest.mark.django_db
def test_only_the_newest_build_of_each_app_stays(office, files, settings, tmp_path):
    holder = office[0]
    by_hand = tmp_path / "family-circle.apk"
    by_hand.write_bytes(b"older")
    settings.CIRCLE_APP_FILE = str(by_hand)
    put(holder, app_file(code=4))
    circle_file = app_file(CIRCLE, 4)  # built once: the time is part of the file
    put(holder, circle_file, app="circle")
    assert not by_hand.exists()
    newer = put(holder, app_file(code=5))
    circle = AppBuild.objects.get(app="circle")
    assert kept(files) == sorted([newer.file_name, circle.file_name]) and AppBuild.objects.count() == 2
    page = APIClient().get("/api/v1/circle/get/app.apk")
    assert page.status_code == 200 and b"".join(page.streaming_content) == circle_file


@pytest.mark.django_db
def test_a_file_outside_the_uploads_folder_is_never_deleted(office, settings, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "circle.apk"
    elsewhere.write_bytes(b"mine")
    settings.CIRCLE_APP_FILE = str(elsewhere)
    put(office[0], app_file(CIRCLE, 4), app="circle")
    assert elsewhere.exists()


@pytest.mark.django_db
def test_an_older_a_wrong_or_a_broken_file_changes_nothing(office, files):
    holder = office[0]
    out = put(holder, app_file(code=5))
    for data in (app_file(code=5, filler=b"other"), app_file(code=4), app_file(CIRCLE, 9), b"nonsense"):
        with pytest.raises(ValidationPlatformError):
            put(holder, data)
    assert kept(files) == [out.file_name] and AppBuild.objects.get().version_code == 5


@pytest.mark.django_db
def test_bad_upload_names_and_sizes_are_refused(office, files):
    for size in (0, -1, True, "5", services.MAX_SIZE + 1):
        with pytest.raises(ValidationPlatformError):
            services.start_upload(app="family", size=size)
    with pytest.raises(ValidationPlatformError):
        services.start_upload(app="../family", size=5)
    for name in ("../../etc/passwd", "family-5-" + "0" * 32, "", None):
        with pytest.raises(ValidationPlatformError):
            services.add_piece(upload_id=name, offset=0, piece=SimpleUploadedFile("p", b"x"))
    upload = services.start_upload(app="family", size=3)
    with pytest.raises(ValidationPlatformError):
        services.add_piece(upload_id=upload, offset=0, piece=SimpleUploadedFile("p", b"four"))


@pytest.mark.django_db
def test_only_the_console_publishes_and_only_after_confirming(office, account, family_group):
    _holder, session, client = office
    _s, family = phone(account, family_group)
    assert family.get("/api/v1/apps/update/?code=4").status_code == 200  # signed in and approved, so the refusals are about the console
    assert family.get("/api/v1/apps/builds/").status_code == 403
    assert family.post("/api/v1/apps/builds/upload/", {"app": "family", "size": 5}, format="json").status_code == 403
    assert APIClient().get("/api/v1/apps/builds/").status_code in (401, 403)
    upload = services.start_upload(app="family", size=5)
    session.step_up_at = None
    session.save(update_fields=["step_up_at"])
    for url in ("/api/v1/apps/builds/upload/", f"/api/v1/apps/builds/upload/{upload}/publish/"):
        refused = client.post(url, {"app": "family", "size": 5}, format="json")
        assert refused.status_code == 403 and refused.data["error"]["code"] == "step_up_required"


@pytest.mark.django_db
def test_a_phone_checks_then_downloads_only_its_own_app(office, account, membership, family_group):
    session, family = phone(account, family_group)
    _ai, assistant = phone(account, family_group, "familyai", parent=session)
    assert family.get("/api/v1/apps/update/?code=4").data == {"update": None}
    assert family.get("/api/v1/apps/update/file/").status_code == 404
    data = app_file(code=5, name="2.1.0")
    put(office[0], data, notes="Faster.")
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
    put(office[0], app_file(CIRCLE, 4), app="circle")
    assert not Notification.objects.filter(source_object_type="AppUpdate").exists()  # nobody has Circle
    put(office[0], app_file(code=5, name="2.1.0"), notes="Faster.")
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
    good = put(office[0], app_file(code=4))
    with pytest.raises(ValidationPlatformError, match=words):
        put(office[0], app_file(code=5, cert=cert))
    assert services.current("family").version_code == 4
    assert [f.name for f in files.glob("*.apk")] == [good.file_name]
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
    build = put(office[0], app_file(code=4))
    services.path_of(build).unlink()
    assert services.current("family") is None
    put(office[0], app_file(code=4))
    assert services.current("family").version_code == 4


@pytest.mark.django_db
def test_a_file_that_came_in_after_is_not_the_one_deleted(office, files):
    put(office[0], app_file(code=4))
    newer = put(office[0], app_file(code=5))
    services._delete_older("family")  # the slower of two publishers, finishing last
    assert [f.name for f in files.glob("*.apk")] == [newer.file_name]


@pytest.mark.django_db
def test_only_the_newest_versions_notice_stays_in_the_inbox(office, account, family_group):
    phone(account, family_group)
    put(office[0], app_file(code=4))
    put(office[0], app_file(code=5, name="2.1.0"))
    waiting = Notification.objects.filter(recipient=account, source_object_type="AppUpdate", status__in=Notification.UNREAD)
    assert [n.title for n in waiting] == ["FamilyOS update: version 2.1.0"]


def test_the_link_gives_the_family_app_and_familyai_and_nothing_else(office, account, family_group):
    holder, _, client = office
    data = app_file(code=6, name="2.2.0")
    put(holder, data)
    put(holder, app_file(AI, 6, "2.2.0"), app="familyai")
    put(holder, app_file(CIRCLE, 6, "2.2.0"), app="circle")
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
    put(holder, app_file(code=6))
    path = client.post("/api/v1/apps/builds/link/").data["url"].split("testserver")[1]
    now = signing.time.time()
    monkeypatch.setattr(signing.time, "time", lambda: now + 31 * 24 * 3600)
    assert APIClient().get(path).status_code == 404 and APIClient().get(f"/api/v1/apps{path}/family/").status_code == 404


def test_uploading_in_pieces_sends_only_the_update_notice(office, account, family_group):
    holder, _, client = office
    phone(account, family_group)
    client.credentials(**{**client._credentials, "HTTP_X_FAMILY_GROUP_ID": str(family_group.id)})
    data = app_file(code=9, filler=b"x" * 5000)
    upload = client.post("/api/v1/apps/builds/upload/", {"app": "family", "size": len(data)}, format="json").data["upload"]
    for at in range(0, len(data), 1000):
        sent = client.post(f"/api/v1/apps/builds/upload/{upload}/",
                           {"offset": at, "piece": SimpleUploadedFile("piece", data[at:at + 1000])}, format="multipart")
        assert sent.status_code == 200
    assert not Notification.objects.exists()
    assert client.post(f"/api/v1/apps/builds/upload/{upload}/publish/", {"notes": ""}, format="json").status_code == 201
    client.post("/api/v1/apps/builds/link/")
    assert [(n.recipient, n.source_object_type) for n in Notification.objects.all()] == [(account, "AppUpdate")]
    log = AuditRecord.objects.values_list("action", flat=True)
    assert "post:app-build-piece" not in log and "app_build.published" in log


def test_long_notes_are_kept_whole_and_the_notice_shows_the_start(office, files, account, family_group):
    phone(account, family_group)
    notes = "Something new. " * 150
    assert put(office[0], app_file(code=5, name="2.1.0"), notes=notes).notes == notes.strip()
    notice = Notification.objects.get(recipient=account, source_object_type="AppUpdate")
    assert len(notice.body) <= services.NOTICE_NOTES and notice.body.startswith("Something new.")
    with pytest.raises(ValidationPlatformError):
        put(office[0], app_file(code=6, name="2.2.0"), notes="x" * (services.MAX_NOTES + 1))
