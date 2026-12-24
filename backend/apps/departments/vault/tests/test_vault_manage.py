"""Several named vaults per person: create, rename, archive, restore.

Names are encrypted on the phone, so the server only stores and checks sized blobs.
"""

import pytest

from apps.departments.vault import services
from apps.departments.vault.models import Vault, VaultAccessEvent
from apps.departments.vault.tests.test_vault_server import PASSWORD, _client, _member, _ready_vault, b64, secret_body, vault_body


def _step_up(c):
    assert c.post("/api/v1/vault/step-up/", {"password": PASSWORD}, format="json").status_code == 200


@pytest.fixture
def ada(family_group):
    return _member("ada", family_group)


@pytest.mark.django_db
def test_a_person_can_hold_several_vaults_up_to_the_limit(family_group, ada, settings, monkeypatch):
    c = _client("ada", family_group)
    _ready_vault(c)
    assert c.post("/api/v1/vault/vaults/", vault_body(), format="json").status_code == 201
    assert len(c.get("/api/v1/vault/vaults/").json()) == 2
    monkeypatch.setattr(services, "MAX_ACTIVE_VAULTS", 2)
    r = c.post("/api/v1/vault/vaults/", vault_body(), format="json")
    assert r.status_code == 400 and "up to 2 vaults" in r.json()["error"]["message"]


@pytest.mark.django_db
def test_renaming_needs_a_step_up_and_accepts_only_an_encrypted_name(family_group, ada):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    new = {"name_nonce": b64(24), "name_ct": b64(40)}
    assert c.patch(f"/api/v1/vault/vaults/{vid}/", new, format="json").status_code == 403
    _step_up(c)
    plain = c.patch(f"/api/v1/vault/vaults/{vid}/", {**new, "name": "Bank"}, format="json")
    assert plain.status_code == 400 and "Unexpected fields: name" in plain.json()["error"]["message"]
    assert c.patch(f"/api/v1/vault/vaults/{vid}/", {**new, "name_ct": b64(4)}, format="json").status_code == 400
    r = c.patch(f"/api/v1/vault/vaults/{vid}/", new, format="json")
    assert r.status_code == 200 and r.json()["name_ct"] == new["name_ct"]
    assert VaultAccessEvent.objects.filter(vault_id=vid, action="vault_renamed").exists()


@pytest.mark.django_db
def test_archive_hides_a_vault_keeps_one_active_and_restore_brings_it_back(family_group, ada):
    c = _client("ada", family_group)
    first = _ready_vault(c)
    assert c.post(f"/api/v1/vault/vaults/{first}/archive/", {}, format="json").status_code == 403  # step-up first
    _step_up(c)
    last = c.post(f"/api/v1/vault/vaults/{first}/archive/", {}, format="json")
    assert last.status_code == 400 and "at least one vault" in last.json()["error"]["message"]
    second = c.post("/api/v1/vault/vaults/", vault_body(), format="json").json()["id"]
    assert c.post(f"/api/v1/vault/vaults/{first}/archive/", {}, format="json").status_code == 200
    assert [v["id"] for v in c.get("/api/v1/vault/vaults/").json()] == [second]
    assert [v["id"] for v in c.get("/api/v1/vault/vaults/?archived=true").json()] == [first]
    assert c.post(f"/api/v1/vault/vaults/{first}/restore/", {}, format="json").status_code == 200
    assert {v["id"] for v in c.get("/api/v1/vault/vaults/").json()} == {first, second}


@pytest.mark.django_db
def test_nobody_else_can_rename_or_archive_your_vault(family_group, ada):
    _member("kofi", family_group)
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    other = _client("kofi", family_group)
    _step_up(other)
    assert other.patch(f"/api/v1/vault/vaults/{vid}/", {"name_nonce": b64(24), "name_ct": b64(40)}, format="json").status_code == 403
    assert other.post(f"/api/v1/vault/vaults/{vid}/archive/", {}, format="json").status_code == 403
    assert other.get("/api/v1/vault/vaults/?archived=true").json() == []
    assert Vault.objects.get(id=vid).is_archived is False


@pytest.mark.django_db
def test_a_vault_label_has_room_for_tags_but_stays_bounded(family_group, ada):
    """Tags travel inside the encrypted label (the name plus tags), so the label may be larger than a name."""
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    _step_up(c)
    with_tags = {"name_nonce": b64(24), "name_ct": b64(16 + 600)}
    assert c.patch(f"/api/v1/vault/vaults/{vid}/", with_tags, format="json").status_code == 200
    assert c.post("/api/v1/vault/vaults/", {**vault_body(), "name_ct": b64(16 + 600)}, format="json").status_code == 201
    too_big = {"name_nonce": b64(24), "name_ct": b64(16 + 1025)}
    assert c.patch(f"/api/v1/vault/vaults/{vid}/", too_big, format="json").status_code == 400


@pytest.mark.django_db
@pytest.mark.parametrize("category", ["bank_account", "wifi"])
def test_bank_accounts_and_wifi_are_item_categories(family_group, ada, category):
    c = _client("ada", family_group)
    vid = _ready_vault(c)
    r = c.post(f"/api/v1/vault/vaults/{vid}/secrets/", secret_body(category=category), format="json")
    assert r.status_code == 201 and r.json()["category"] == category
