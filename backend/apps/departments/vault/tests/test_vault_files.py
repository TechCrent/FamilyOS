"""Files and pictures on vault items.

The phone encrypts each file in pieces with its own key; the server stores only ciphertext,
checks its shape and size, enforces the storage limits and never serves it directly.
"""

import uuid

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.vault import services
from apps.departments.vault.models import VaultAccessEvent, VaultFile
from apps.departments.vault.tests.test_vault_server import PASSWORD, _client, _member, _ready_vault, b64, secret_body


@pytest.fixture(autouse=True)
def media(tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


def _step_up(c):
    assert c.post("/api/v1/vault/step-up/", {"password": PASSWORD}, format="json").status_code == 200


def _item(c, vid, **kw):
    r = c.post(f"/api/v1/vault/vaults/{vid}/secrets/", secret_body(**kw), format="json")
    assert r.status_code == 201, r.content
    return r.json()["id"]


def _file_body(size=1000, **extra):
    body = {"id": str(uuid.uuid4()), "key_version": "1", "key_nonce": b64(24), "key_ct": b64(48),
            "meta_nonce": b64(24), "meta_ct": b64(60)}
    body.update(extra)
    blob = bytes(range(256)) * (size // 256) + bytes(size % 256)
    body["blob"] = SimpleUploadedFile("x.bin", blob, content_type="application/octet-stream")
    return body, blob


def _upload(c, vid, sid, size=1000, **extra):
    body, blob = _file_body(size, **extra)
    return c.post(f"/api/v1/vault/vaults/{vid}/secrets/{sid}/files/", body, format="multipart"), body, blob


@pytest.mark.django_db
def test_a_file_goes_up_encrypted_and_comes_back_byte_for_byte(family_group, ada):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid, category="file")
    r, body, blob = _upload(c, vid, sid, 5000, thumb_nonce=b64(24), thumb_ct=b64(200))
    assert r.status_code == 201, r.content
    fid = body["id"]
    listed = c.get(f"/api/v1/vault/vaults/{vid}/secrets/{sid}/files/").json()
    assert [f["id"] for f in listed] == [fid] and listed[0]["key_ct"] == body["key_ct"] and listed[0]["size"] == 5000
    got = c.get(f"/api/v1/vault/vaults/{vid}/files/{fid}/")
    assert got.status_code == 200 and b"".join(got.streaming_content) == blob
    assert got["Cache-Control"] == "no-store"
    stored = VaultFile.objects.get(id=fid)
    assert stored.blob.name == f"vault/{vid}/{fid}.bin", "the stored name says nothing about the file"
    assert VaultAccessEvent.objects.filter(vault_id=vid, action="file_added").exists()
    assert VaultAccessEvent.objects.filter(vault_id=vid, action="file_opened").exists()
    usage = c.get(f"/api/v1/vault/vaults/{vid}/usage/").json()
    assert usage["vault_bytes"] == 5000 and usage["person_bytes"] == 5000 and usage["file_limit"] == 50 * 1024 * 1024


@pytest.mark.django_db
def test_uploads_are_checked_for_shape(family_group, ada):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid)
    url = f"/api/v1/vault/vaults/{vid}/secrets/{sid}/files/"
    plain, _ = _file_body(name="passport.jpg")
    r = c.post(url, plain, format="multipart")
    assert r.status_code == 400 and "Unexpected fields: name" in r.json()["error"]["message"]
    no_blob, _ = _file_body()
    no_blob.pop("blob")
    assert c.post(url, no_blob, format="multipart").status_code == 400
    assert _upload(c, vid, sid, 10)[0].status_code == 400, "too small to be an encrypted piece"
    assert _upload(c, vid, sid, key_ct=b64(20))[0].status_code == 400
    assert _upload(c, vid, sid, thumb_nonce=b64(24))[0].status_code == 400, "a thumbnail needs both parts"
    assert _upload(c, vid, sid, key_version="7")[0].status_code == 400
    assert VaultFile.objects.count() == 0


@pytest.mark.django_db
def test_the_file_vault_and_person_limits_hold(family_group, ada, settings):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid)
    settings.VAULT_MAX_FILE_MB = 1
    r = _upload(c, vid, sid, services.encrypted_size(1024 * 1024) + 1)[0]
    assert r.status_code == 400 and "up to 1 MB" in r.json()["error"]["message"]
    assert _upload(c, vid, sid, services.encrypted_size(1024 * 1024))[0].status_code == 201, "exactly 1 MB of file fits"

    settings.VAULT_MAX_VAULT_MB = 2
    assert _upload(c, vid, sid, 900_000)[0].status_code == 201
    full = _upload(c, vid, sid, 900_000)[0]
    assert full.status_code == 400 and "This vault is full" in full.json()["error"]["message"]

    # The person's limit counts all of their vaults.
    settings.VAULT_MAX_VAULT_MB = 100
    settings.VAULT_MAX_PERSON_MB = 3
    other = c.post("/api/v1/vault/vaults/", {"id": str(uuid.uuid4()), "name_nonce": b64(24), "name_ct": b64(40), "sealed_key": b64(80)}, format="json").json()["id"]
    other_item = _item(c, other)
    assert _upload(c, other, other_item, 900_000)[0].status_code == 201
    over = _upload(c, other, other_item, 900_000)[0]
    assert over.status_code == 400 and "Your vaults are full" in over.json()["error"]["message"]


@pytest.mark.django_db
def test_a_high_risk_items_files_need_a_fresh_check_that_its_you(family_group, ada):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid, risk="high")
    assert _upload(c, vid, sid)[0].status_code == 403, "adding needs the check too"
    _step_up(c)
    r, body, _ = _upload(c, vid, sid)
    assert r.status_code == 201
    fresh = _client("ada", family_group)  # a new session, without the check
    listed = fresh.get(f"/api/v1/vault/vaults/{vid}/secrets/{sid}/files/").json()
    assert listed[0]["withheld"] is True and "key_ct" not in listed[0]
    assert fresh.get(f"/api/v1/vault/vaults/{vid}/files/{body['id']}/").status_code == 403
    assert VaultAccessEvent.objects.filter(action="file_opened", result="refused").exists()
    _step_up(fresh)
    assert "key_ct" in fresh.get(f"/api/v1/vault/vaults/{vid}/secrets/{sid}/files/").json()[0]
    assert fresh.get(f"/api/v1/vault/vaults/{vid}/files/{body['id']}/").status_code == 200


@pytest.mark.django_db
def test_nobody_else_can_see_add_or_remove_files(family_group, ada):
    _member("kofi", family_group)
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid)
    fid = _upload(c, vid, sid)[1]["id"]
    kofi = _client("kofi", family_group)
    _step_up(kofi)
    assert kofi.get(f"/api/v1/vault/vaults/{vid}/secrets/{sid}/files/").status_code == 403
    assert kofi.get(f"/api/v1/vault/vaults/{vid}/files/{fid}/").status_code == 403
    assert kofi.delete(f"/api/v1/vault/vaults/{vid}/files/{fid}/").status_code == 403
    assert _upload(kofi, vid, sid)[0].status_code == 403
    assert kofi.get(f"/api/v1/vault/vaults/{vid}/usage/").status_code == 403


@pytest.mark.django_db
def test_saving_a_file_out_needs_the_check_and_is_recorded(family_group, ada):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid)
    fid = _upload(c, vid, sid)[1]["id"]
    assert c.post(f"/api/v1/vault/vaults/{vid}/files/{fid}/export/", {}, format="json").status_code == 403
    _step_up(c)
    assert c.post(f"/api/v1/vault/vaults/{vid}/files/{fid}/export/", {}, format="json").status_code == 204
    assert VaultAccessEvent.objects.filter(vault_id=vid, action="file_exported").exists()


@pytest.mark.django_db
def test_removing_a_file_deletes_its_stored_ciphertext(family_group, ada, tmp_path):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid)
    fid = _upload(c, vid, sid)[1]["id"]
    path = tmp_path / "vault" / vid / f"{fid}.bin"
    assert path.exists()
    assert c.delete(f"/api/v1/vault/vaults/{vid}/files/{fid}/").status_code == 204
    assert not path.exists() and not VaultFile.objects.filter(id=fid).exists()
    assert c.get(f"/api/v1/vault/vaults/{vid}/files/{fid}/").status_code == 403


@pytest.mark.django_db
def test_changing_the_vault_key_must_rewrap_every_files_key(family_group, ada):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    sid = _item(c, vid)
    fid = _upload(c, vid, sid)[1]["id"]
    _step_up(c)
    material = c.get(f"/api/v1/vault/vaults/{vid}/rotate/").json()
    assert [f["id"] for f in material["files"]] == [fid]
    body = {
        "key_version": material["key_version"] + 1, "name_nonce": b64(24), "name_ct": b64(40), "sealed_key": b64(80),
        "readers": [],
        "secrets": [{"id": s["id"], "meta_nonce": b64(24), "meta_ct": b64(60), "item_key_nonce": b64(24), "item_key_ct": b64(48)}
                    for s in material["secrets"]],
    }
    missing = c.post(f"/api/v1/vault/vaults/{vid}/rotate/", body, format="json")
    assert missing.status_code == 400 and "Every file's key" in missing.json()["error"]["message"]
    new_wrap = {"id": fid, "key_nonce": b64(24), "key_ct": b64(48)}
    r = c.post(f"/api/v1/vault/vaults/{vid}/rotate/", {**body, "files": [new_wrap]}, format="json")
    assert r.status_code == 200, r.content
    f = VaultFile.objects.get(id=fid)
    assert f.key_version == material["key_version"] + 1 and f.key_ct == new_wrap["key_ct"]
