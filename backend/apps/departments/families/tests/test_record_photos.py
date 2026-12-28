"""Photos on archive items and family stories: who sees them, what is kept, limits, removal."""

import datetime
import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from apps.departments.families.models import ArchiveItem, FamilyMembership, RecordPhoto
from apps.platform.audit.models import AuditRecord
from apps.platform.identity.models import Person, UserAccount

from .test_d02_stage2 import PW, act, ancestor, client_for, fam  # noqa: F401


def _image(name="pic.jpg", size=(3000, 2000), fmt="JPEG", gps=False):
    img = Image.new("RGB", size, (184, 135, 58))
    buf = io.BytesIO()
    if gps:
        exif = Image.Exif()
        exif[0x010F] = "SecretCam"
        exif[0x8825] = {1: "N", 2: (5.0, 33.0, 0.0), 3: "W", 4: (0.0, 11.0, 0.0)}
        img.save(buf, format=fmt, exif=exif)
    else:
        img.save(buf, format=fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


def _bytes(response):
    return b"".join(response.streaming_content)


def _post(c, base, upload, **extra):
    return c.post(base, {"photo": upload, **extra}, format="multipart")


@pytest.fixture
def item(fam, family_group):  # noqa: F811
    ada = client_for(fam["ada"], family_group)
    return act(ada, "item-add", category="photograph", title="Wedding 1972", people_ids=[str(fam["yaw"].person_id)]).json()


def _url(item_id, photo_id=None, kind="archive"):
    base = f"/api/v1/families/{kind}/{item_id}/photos/"
    return base + (f"{photo_id}/" if photo_id else "")


@pytest.mark.django_db
def test_photos_are_reencoded_ordered_and_hidden_data_dropped(fam, family_group, item):  # noqa: F811
    ada, kofi = client_for(fam["ada"], family_group), client_for(fam["kofi"], family_group)
    first = _post(ada, _url(item["id"]), _image(gps=True), caption="Outside the church")
    assert first.status_code == 201, first.json()
    second = _post(ada, _url(item["id"]), _image("two.png", (800, 600), "PNG"))
    assert second.status_code == 201
    photos = kofi.get(f"/api/v1/families/archive/{item['id']}/").json()["photos"]
    assert [p["caption"] for p in photos] == ["Outside the church", ""] and [p["position"] for p in photos] == [0, 1]

    full = _bytes(kofi.get(_url(item["id"], first.json()["id"]) + "?size=full"))
    img = Image.open(io.BytesIO(full))
    assert max(img.size) == 2048 and not img.getexif() and b"SecretCam" not in full and b"GPS" not in full
    small = Image.open(io.BytesIO(_bytes(kofi.get(_url(item["id"], first.json()["id"])))))
    assert max(small.size) <= 600
    r = kofi.get(_url(item["id"], first.json()["id"]))
    assert r["Cache-Control"] == "private, no-store" and r["X-Content-Type-Options"] == "nosniff"
    listed = {i["id"]: i for i in kofi.get("/api/v1/families/archive/").json()}
    assert len(listed[item["id"]]["photos"]) == 2
    assert AuditRecord.objects.filter(action="archive.photo_added").count() == 2


@pytest.mark.django_db
def test_only_who_may_see_the_item_sees_its_photos(fam, family_group, other_family, item):  # noqa: F811
    ada, kofi, yaw, esi = (client_for(fam[n], family_group) for n in ("ada", "kofi", "yaw", "esi"))
    pid = _post(ada, _url(item["id"]), _image()).json()["id"]
    assert kofi.get(_url(item["id"], pid)).status_code == 200

    # Asked to be restricted by the person shown: kofi loses it at once, and the photo with it.
    assert act(yaw, "item-restrict", id=item["id"], reason="I'd rather this stays private").status_code == 200
    assert kofi.get(_url(item["id"], pid)).status_code == 403
    assert kofi.get(f"/api/v1/families/archive/{item['id']}/").status_code == 403
    assert yaw.get(_url(item["id"], pid)).status_code == 200 and esi.get(_url(item["id"], pid)).status_code == 200
    assert _post(kofi, _url(item["id"]), _image()).status_code == 403

    # A restricted collection hides its items' photos too.
    coll = act(esi, "collection-create", name="Legal papers", restricted=True).json()["id"]
    ArchiveItem.objects.filter(id=item["id"]).update(restricted=False)
    ArchiveItem.objects.filter(id=item["id"]).update(collection_id=coll)
    assert kofi.get(_url(item["id"], pid)).status_code == 403
    assert esi.get(_url(item["id"], pid)).status_code == 200

    # Someone from another family can't fetch it, even naming this family.
    other = UserAccount.objects.create_user(username="stranger", password=PW,
                                            person=Person.objects.create(legal_name="Stranger X", preferred_name="Stranger", date_of_birth=datetime.date(1980, 1, 1)))
    FamilyMembership.objects.create(family_group=other_family, person=other.person, status="active")
    outsider = client_for(other, other_family)
    assert outsider.get(_url(item["id"], pid)).status_code == 403
    outsider.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(family_group.id)
    assert outsider.get(_url(item["id"], pid)).status_code == 403


@pytest.mark.django_db
def test_downloads_off_gives_others_only_the_preview(fam, family_group, item):  # noqa: F811
    ada, kofi = client_for(fam["ada"], family_group), client_for(fam["kofi"], family_group)
    pid = _post(ada, _url(item["id"]), _image()).json()["id"]
    act(ada, "item-edit", id=item["id"], changes={"downloads_allowed": False})
    assert kofi.get(f"/api/v1/families/archive/{item['id']}/").json()["photos"][0]["full_available"] is False
    assert max(Image.open(io.BytesIO(_bytes(kofi.get(_url(item["id"], pid) + "?size=full")))).size) <= 600
    assert max(Image.open(io.BytesIO(_bytes(ada.get(_url(item["id"], pid) + "?size=full")))).size) == 2048


@pytest.mark.django_db
def test_bad_uploads_are_refused(fam, family_group, item):  # noqa: F811
    ada = client_for(fam["ada"], family_group)
    url = _url(item["id"])
    program = SimpleUploadedFile("me.jpg", b"MZ\x90\x00 a program", content_type="image/jpeg")
    assert _post(ada, url, program).status_code == 400
    assert _post(ada, url, SimpleUploadedFile("a.pdf", b"%PDF-1.4 x", content_type="application/pdf")).status_code == 400
    assert _post(ada, url, SimpleUploadedFile("a.jpg", b"\xff\xd8\xff not really an image", content_type="image/jpeg")).status_code == 400
    assert _post(ada, url, _image("a.gif", (10, 10), "GIF")).status_code == 400
    big = SimpleUploadedFile("big.jpg", b"\xff\xd8\xff" + b"0" * (10 * 1024 * 1024), content_type="image/jpeg")
    assert _post(ada, url, big).status_code == 400
    bomb = _image("bomb.png", (8000, 6000), "PNG")  # 48 million pixels
    assert _post(ada, url, bomb).status_code == 400
    assert _post(ada, url, _image(), caption="x" * 300).status_code == 400
    assert RecordPhoto.objects.count() == 0


@pytest.mark.django_db
def test_at_most_ten_photos(fam, family_group, item):  # noqa: F811
    ada = client_for(fam["ada"], family_group)
    for _ in range(10):
        assert _post(ada, _url(item["id"]), _image(size=(40, 30))).status_code == 201
    assert _post(ada, _url(item["id"]), _image(size=(40, 30))).status_code == 400
    assert RecordPhoto.objects.count() == 10


@pytest.mark.django_db
def test_who_adds_and_removes_and_the_files_go(fam, family_group, item):  # noqa: F811
    ada, kofi, esi = (client_for(fam[n], family_group) for n in ("ada", "kofi", "esi"))
    assert _post(kofi, _url(item["id"]), _image()).status_code == 403  # an ordinary member
    first = _post(ada, _url(item["id"]), _image(size=(100, 80))).json()["id"]
    second = _post(esi, _url(item["id"]), _image(size=(100, 80))).json()["id"]  # an archive manager
    assert kofi.delete(_url(item["id"], first)).status_code == 403
    stored = RecordPhoto.objects.get(id=first)
    paths = [stored.file.file.name, stored.preview.file.name]
    assert all(stored.file.file.storage.exists(path) for path in paths)
    assert ada.delete(_url(item["id"], first)).status_code == 200
    assert not RecordPhoto.objects.filter(id=first).exists()
    stored.file.refresh_from_db()
    stored.preview.refresh_from_db()
    assert stored.file.is_archived and stored.preview.is_archived
    assert not any(stored.file.file.storage.exists(path) for path in paths)  # the files themselves are gone
    assert [p["position"] for p in ada.get(f"/api/v1/families/archive/{item['id']}/").json()["photos"]] == [0]
    assert esi.delete(_url(item["id"], second)).status_code == 200
    assert {a.action for a in AuditRecord.objects.filter(action__startswith="archive.photo")} == {"archive.photo_added", "archive.photo_removed"}


@pytest.mark.django_db
def test_an_archived_item_serves_no_photos(fam, family_group, item):  # noqa: F811
    ada, kofi = client_for(fam["ada"], family_group), client_for(fam["kofi"], family_group)
    pid = _post(ada, _url(item["id"]), _image(size=(100, 80))).json()["id"]
    ArchiveItem.objects.filter(id=item["id"]).update(is_archived=True)
    assert kofi.get(_url(item["id"], pid)).status_code == 403
    assert ada.get(_url(item["id"], pid)).status_code == 403


@pytest.mark.django_db
def test_story_photos_follow_the_story(fam, family_group, other_family):  # noqa: F811
    yaw, ada, kofi = (client_for(fam[n], family_group) for n in ("yaw", "ada", "kofi"))
    gp = ancestor(ada, client_for(fam["ben"], family_group), "Nana Kwabena")["person_id"]
    act(yaw, "account-add", person_id=gp, title="How he came to Accra", text="He walked from Kumasi in 1931.")
    story = yaw.get(f"/api/v1/families/accounts/?person={gp}").json()[0]
    assert story["can_edit"] is True and story["photos"] == []
    url = _url(story["id"], kind="accounts")
    assert _post(kofi, url, _image()).status_code == 403  # only the one who wrote it
    assert _post(ada, url, _image()).status_code == 403
    pid = _post(yaw, url, _image(size=(400, 300)), caption="The lorry").json()["id"]
    assert kofi.get(url + f"{pid}/").status_code == 200
    seen = kofi.get(f"/api/v1/families/accounts/?person={gp}").json()[0]
    assert seen["can_edit"] is False and seen["photos"][0]["caption"] == "The lorry"
    assert kofi.delete(url + f"{pid}/").status_code == 403
    assert yaw.delete(url + f"{pid}/").status_code == 200
    assert yaw.get(url + f"{pid}/").status_code == 403
    assert AuditRecord.objects.filter(action="history.photo_added").count() == 1


@pytest.mark.django_db
def test_a_story_about_a_hidden_event_hides_its_photos(fam, family_group):  # noqa: F811
    yaw, ada = client_for(fam["yaw"], family_group), client_for(fam["ada"], family_group)
    me = str(fam["yaw"].person_id)
    event = yaw.post("/api/v1/families/life-events/", {"event_type": "custom", "custom_label": "Therapy", "title": "Private matter",
                                                       "person_id": me, "privacy": "private"}, format="json").json()
    assert act(yaw, "account-add", life_event_id=event["id"], title="That year", text="It was a hard year for me.").status_code == 200
    story = yaw.get(f"/api/v1/families/accounts/?event={event['id']}").json()[0]
    url = _url(story["id"], kind="accounts")
    pid = _post(yaw, url, _image(size=(400, 300))).json()["id"]
    assert yaw.get(url + f"{pid}/").status_code == 200
    assert ada.get(url + f"{pid}/").status_code == 403
    assert ada.get(url).status_code in (403, 405)


@pytest.mark.django_db
def test_a_story_about_another_familys_person_cannot_be_started(fam, family_group, other_family):  # noqa: F811
    outsider = Person.objects.create(legal_name="Other Person", preferred_name="Other")
    FamilyMembership.objects.create(family_group=other_family, person=outsider, status="active")
    assert act(client_for(fam["yaw"], family_group), "account-add", person_id=str(outsider.id), title="About them",
               text="Something written about them.").status_code == 403
