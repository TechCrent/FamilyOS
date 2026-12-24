"""Vault succession on the server.

As in test_vault_server.py, sealed keys are correctly sized random bytes: the server
can't tell them from real ciphertext and never opens anything.
"""
import datetime

import pytest
from django.utils import timezone

from apps.departments.families import life_status
from apps.departments.vault import succession
from apps.departments.vault.models import QuietKey, SuccessionPackage, SuccessionRelease, Vault, VaultKeyCopy
from apps.platform.authn.models import RegisteredDevice
from apps.platform.authn.services import revoke_device
from apps.platform.notifications.models import Notification

from .test_vault_server import PASSWORD, _client, _member, _ready_vault, b64, keyset_body, secret_body


def _step_up(c):
    c.session_obj.step_up_at = timezone.now()
    c.session_obj.save(update_fields=["step_up_at"])


def _quiet(c):
    assert c.post("/api/v1/vault/quiet-key/", {"public_key": b64(32)}, format="json").status_code == 204


def _seal_everything(c):
    needed = c.get("/api/v1/vault/succession/seal/").json()
    packages = [{**{k: n[k] for k in ("vault_id", "successor_id", "target", "public_key", "key_version")},
                 "quiet_key_id": n["quiet_key_id"], "sealed_key": b64(80)} for n in needed]
    r = c.post("/api/v1/vault/succession/seal/", {"packages": packages}, format="json")
    assert r.status_code == 200, r.content
    return len(packages)


def _confirm(family_group, person, kind, reporter, confirmer):
    row = life_status.report(account=reporter, family_group=family_group, person=person, kind=kind, details="Seen at the hospital")
    life_status.confirm(account=confirmer, row=row)


def _past(release_qs, **fields):
    release_qs.update(**{k: timezone.now() - datetime.timedelta(minutes=1) for k in fields})
    succession.advance()


@pytest.fixture
def family(family_group):
    """Ada owns a vault; Kofi, Esi and Yaw are members. Each has the family app on a phone."""
    accounts = {n: _member(n, family_group) for n in ("ada", "kofi", "esi", "yaw")}
    clients = {n: _client(n, family_group, platform="android") for n in accounts}
    for c in clients.values():
        _quiet(c)
    vault_id = _ready_vault(clients["ada"])
    return accounts, clients, vault_id


def _line(c, accounts, *names, vault_id=None, hours=None):
    _step_up(c)
    body = {"successors": [str(accounts[n].person_id) for n in names]}
    if vault_id:
        body["vault_id"] = vault_id
    if hours:
        body["waiting_hours"] = hours
    return c.put("/api/v1/vault/succession/", body, format="json")


def _accept_and_claim(kofi, rid):
    kofi.post(f"/api/v1/vault/inheritance/{rid}/accept/", {"password": PASSWORD}, format="json")
    kofi.post("/api/v1/vault/keyset/", keyset_body(), format="json")
    kofi.post("/api/v1/vault/keyset/recovery-confirmed/", {}, format="json")
    return kofi.post(f"/api/v1/vault/inheritance/{rid}/claim/", {"sealed_key": b64(80)}, format="json")


@pytest.mark.django_db
def test_choosing_successors_needs_step_up_and_tells_nobody(family, family_group):
    accounts, clients, vault_id = family
    ada = clients["ada"]
    r = ada.put("/api/v1/vault/succession/", {"successors": [str(accounts["kofi"].person_id)]}, format="json")
    assert r.status_code == 403  # no recent step-up
    r = _line(ada, accounts, "kofi", "esi", "yaw")
    assert r.status_code == 200, r.content
    assert [s["name"] for s in r.json()["line"]] == ["Kofi", "Esi", "Yaw"]
    # The picker offers exactly who may be chosen: never yourself.
    assert {c["name"] for c in r.json()["candidates"]} == {"Kofi", "Esi", "Yaw"}
    assert _line(ada, accounts, "kofi", "esi", "yaw", "ada").status_code == 400  # at most three, and never yourself
    assert not Notification.objects.filter(recipient__in=[accounts[n] for n in ("kofi", "esi", "yaw")], department="D12").exists()


@pytest.mark.django_db
def test_the_owners_phone_seals_to_every_successor_phone_and_new_phones_need_it_again(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    assert _seal_everything(clients["ada"]) == 1  # Kofi's phone (he has no vault of his own)
    cover = clients["ada"].get("/api/v1/vault/succession/").json()["vaults"][0]["coverage"]
    assert cover == [{"position": 1, "name": "Kofi", "state": "ready"}]
    # The owner's phone gets each successor's keys to compute their check codes.
    keys = clients["ada"].get("/api/v1/vault/succession/").json()["successors"]
    assert [k["name"] for k in keys] == ["Kofi"] and len(keys[0]["keys"]) == 1
    kofi2 = _client("kofi", family_group, platform="ios")  # a second phone
    _quiet(kofi2)
    cover = clients["ada"].get("/api/v1/vault/succession/").json()["vaults"][0]["coverage"]
    assert cover[0]["state"] == "needs_phone"
    assert _seal_everything(clients["ada"]) == 1


@pytest.mark.django_db
def test_nothing_is_released_before_a_confirmed_death_and_the_waiting_period(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi", "esi")
    _seal_everything(clients["ada"])
    row = life_status.report(account=accounts["yaw"], family_group=family_group, person=accounts["ada"].person,
                             kind="deceased", details="Passed away")
    assert not SuccessionRelease.objects.exists()  # one person's word starts nothing
    life_status.confirm(account=accounts["esi"], row=row)
    release = SuccessionRelease.objects.get()
    assert release.status == "waiting"
    assert clients["kofi"].get("/api/v1/vault/inheritance/").json() == []
    succession.advance()
    release.refresh_from_db()
    assert release.status == "waiting"


@pytest.mark.django_db
def test_a_successor_without_a_vault_accepts_opens_and_owns_it(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi", "esi")
    _seal_everything(clients["ada"])
    _confirm(family_group, accounts["ada"].person, "deceased", accounts["yaw"], accounts["esi"])
    _past(SuccessionRelease.objects.all(), waiting_until=True)
    kofi = clients["kofi"]
    offers = kofi.get("/api/v1/vault/inheritance/").json()
    assert len(offers) == 1 and offers[0]["owner"] == "Ada" and offers[0]["can_accept"]
    rid = offers[0]["id"]
    assert kofi.get(f"/api/v1/vault/inheritance/{rid}/package/").status_code == 403  # not before accepting
    assert kofi.post(f"/api/v1/vault/inheritance/{rid}/accept/", {"password": "wrong"}, format="json").status_code == 403
    assert kofi.post(f"/api/v1/vault/inheritance/{rid}/accept/", {"password": PASSWORD}, format="json").status_code == 200
    pkg = kofi.get(f"/api/v1/vault/inheritance/{rid}/package/").json()
    assert pkg["vault_id"] == vault_id and [p["target"] for p in pkg["packages"]] == ["quiet"]
    assert clients["esi"].get(f"/api/v1/vault/inheritance/{rid}/package/").status_code == 403
    # To keep it he must have his own vault keys first.
    assert kofi.post(f"/api/v1/vault/inheritance/{rid}/claim/", {"sealed_key": b64(80)}, format="json").status_code == 400
    assert kofi.post("/api/v1/vault/keyset/", keyset_body(), format="json").status_code == 201
    assert kofi.post("/api/v1/vault/keyset/recovery-confirmed/", {}, format="json").status_code == 200
    r = kofi.post(f"/api/v1/vault/inheritance/{rid}/claim/", {"sealed_key": b64(80)}, format="json")
    assert r.status_code == 201, r.content
    assert r.json()["role"] == "owner" and r.json()["inherited_from"] == "Ada"
    assert Vault.objects.get(id=vault_id).owner_id == accounts["kofi"].id
    assert [v["id"] for v in kofi.get("/api/v1/vault/vaults/").json()] == [vault_id]
    assert kofi.post(f"/api/v1/vault/vaults/{vault_id}/secrets/", secret_body(), format="json").status_code == 201
    assert not SuccessionPackage.objects.filter(vault_id=vault_id).exists()
    # Ada keeps a read-only copy, never a second owner's.
    assert VaultKeyCopy.objects.get(vault_id=vault_id, account=accounts["ada"]).role == "reader"


@pytest.mark.django_db
def test_one_at_a_time_declines_and_unreachable_successors_pass_it_on(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi", "esi", "yaw")
    _seal_everything(clients["ada"])
    kofi_phone = RegisteredDevice.objects.get(account=accounts["kofi"])
    revoke_device(account=accounts["kofi"], device_id=kofi_phone.id, reason="lost")
    assert not QuietKey.objects.filter(device=kofi_phone).exists()
    _confirm(family_group, accounts["ada"].person, "deceased", accounts["yaw"], accounts["kofi"])
    _past(SuccessionRelease.objects.all(), waiting_until=True)
    release = SuccessionRelease.objects.get()
    assert release.successor_id == accounts["esi"].id  # Kofi can't open it any more, so he's skipped
    assert clients["yaw"].get("/api/v1/vault/inheritance/").json() == []  # one at a time
    assert clients["esi"].post(f"/api/v1/vault/inheritance/{release.id}/decline/").status_code == 200
    release.refresh_from_db()
    assert release.successor_id == accounts["yaw"].id
    _past(SuccessionRelease.objects.all(), offer_expires_at=True)  # Yaw doesn't answer in 14 days
    release.refresh_from_db()
    assert release.status == "exhausted"


@pytest.mark.django_db
def test_after_an_incapacity_the_successor_reads_only_until_six_months_pass(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    _seal_everything(clients["ada"])
    _confirm(family_group, accounts["ada"].person, "incapacitated", accounts["yaw"], accounts["esi"])
    _past(SuccessionRelease.objects.all(), waiting_until=True)
    kofi = clients["kofi"]
    r = _accept_and_claim(kofi, SuccessionRelease.objects.get().id)
    assert r.json()["role"] == "reader"
    assert kofi.get(f"/api/v1/vault/vaults/{vault_id}/secrets/").status_code == 200
    assert kofi.post(f"/api/v1/vault/vaults/{vault_id}/secrets/", secret_body(), format="json").status_code == 403
    release = SuccessionRelease.objects.get()
    assert release.ownership_at - release.accepted_at >= datetime.timedelta(days=180)
    _past(SuccessionRelease.objects.all(), ownership_at=True)
    release.refresh_from_db()
    assert release.status == "owned"
    assert VaultKeyCopy.objects.get(vault_id=vault_id, account=accounts["kofi"]).role == "owner"
    assert VaultKeyCopy.objects.get(vault_id=vault_id, account=accounts["ada"]).role == "reader"


@pytest.mark.django_db
def test_if_the_owner_recovers_the_successors_access_ends(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    _seal_everything(clients["ada"])
    _confirm(family_group, accounts["ada"].person, "incapacitated", accounts["yaw"], accounts["esi"])
    _past(SuccessionRelease.objects.all(), waiting_until=True)
    kofi = clients["kofi"]
    _accept_and_claim(kofi, SuccessionRelease.objects.get().id)
    life_status.report(account=accounts["ada"], family_group=family_group, person=accounts["ada"].person, kind="recovered", details="")
    assert SuccessionRelease.objects.get().status == "ended"
    assert kofi.get(f"/api/v1/vault/vaults/{vault_id}/secrets/").status_code == 403
    assert Notification.objects.filter(recipient=accounts["ada"], title__contains="opened one of your vaults").exists()


@pytest.mark.django_db
def test_the_owner_cancels_during_the_waiting_period(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    _seal_everything(clients["ada"])
    _confirm(family_group, accounts["ada"].person, "deceased", accounts["yaw"], accounts["esi"])
    rid = SuccessionRelease.objects.get().id
    assert Notification.objects.filter(recipient=accounts["ada"], title__contains="will pass to your successors").exists()
    # Recorded as deceased, she's no longer an active member, but still sees what to cancel.
    mine = clients["ada"].get("/api/v1/vault/succession/releases/").json()
    assert [r["id"] for r in mine] == [str(rid)] and mine[0]["can_cancel"]
    r = clients["ada"].post(f"/api/v1/vault/succession/releases/{rid}/cancel/", {"password": PASSWORD}, format="json")
    assert r.status_code == 200, r.content
    assert SuccessionRelease.objects.get().status == "cancelled"
    accounts["ada"].person.refresh_from_db()
    assert not accounts["ada"].person.is_deceased


@pytest.mark.django_db
def test_a_vault_can_have_its_own_line(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    assert _line(clients["ada"], accounts, "yaw", vault_id=vault_id).status_code == 200
    needed = clients["ada"].get("/api/v1/vault/succession/seal/").json()
    assert {n["successor_id"] for n in needed} == {str(accounts["yaw"].id)}


# ---- key rotation (vault review M1) ----------------------------------------------------------


def _rotation_body(material, *, readers=()):
    return {
        "key_version": material["key_version"] + 1, "name_nonce": b64(24), "name_ct": b64(40), "sealed_key": b64(80),
        "readers": [{"account_id": r, "sealed_key": b64(80)} for r in readers],
        "secrets": [{"id": s["id"], "meta_nonce": b64(24), "meta_ct": b64(60), "item_key_nonce": b64(24), "item_key_ct": b64(48)}
                    for s in material["secrets"]],
    }


@pytest.mark.django_db
def test_after_a_successor_returns_the_vault_the_owner_is_asked_to_change_the_key(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    _seal_everything(clients["ada"])
    _confirm(family_group, accounts["ada"].person, "incapacitated", accounts["yaw"], accounts["esi"])
    _past(SuccessionRelease.objects.all(), waiting_until=True)
    _accept_and_claim(clients["kofi"], SuccessionRelease.objects.get().id)
    life_status.report(account=accounts["ada"], family_group=family_group, person=accounts["ada"].person, kind="recovered", details="")
    ada = clients["ada"]
    assert ada.get("/api/v1/vault/vaults/").json()[0]["rotation_due"] is True
    ada.session_obj.step_up_at = None
    ada.session_obj.save(update_fields=["step_up_at"])
    assert ada.get(f"/api/v1/vault/vaults/{vault_id}/rotate/").status_code == 403  # step-up first
    _step_up(ada)
    material = ada.get(f"/api/v1/vault/vaults/{vault_id}/rotate/").json()
    r = ada.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", _rotation_body(material), format="json")
    assert r.status_code == 200, r.content
    v = ada.get("/api/v1/vault/vaults/").json()[0]
    assert v["key_version"] == 2 and v["rotation_due"] is False
    # The old succession packages sealed the old key; the phone is asked to seal the new one.
    assert not SuccessionPackage.objects.filter(vault_id=vault_id).exists()
    assert {n["key_version"] for n in ada.get("/api/v1/vault/succession/seal/").json()} == {2}


@pytest.mark.django_db
def test_rotation_reencrypts_every_secret_and_only_the_owner_may_do_it(family, family_group):
    accounts, clients, vault_id = family
    ada = clients["ada"]
    ids = []
    for risk in ("normal", "high"):
        r = ada.post(f"/api/v1/vault/vaults/{vault_id}/secrets/", secret_body(risk=risk), format="json")
        assert r.status_code == 201, r.content
        ids.append(r.json()["id"])
    _step_up(ada)
    material = ada.get(f"/api/v1/vault/vaults/{vault_id}/rotate/").json()
    # Withheld item keys come with rotation material: the phone needs them all.
    assert {s["id"] for s in material["secrets"]} == set(ids) and all("item_key_ct" in s for s in material["secrets"])
    body = _rotation_body(material)
    partial = {**body, "secrets": body["secrets"][:1]}
    assert ada.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", partial, format="json").status_code == 400
    stale = {**body, "key_version": 5}
    assert ada.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", stale, format="json").status_code == 400
    plaintext = {**body, "name": "Family bank"}
    assert ada.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", plaintext, format="json").status_code == 400
    stranger = {**body, "readers": [{"account_id": str(accounts["yaw"].id), "sealed_key": b64(80)}]}
    assert ada.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", stranger, format="json").status_code == 400
    assert ada.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", body, format="json").status_code == 200
    from apps.departments.vault.models import Secret

    assert set(Secret.objects.filter(vault_id=vault_id).values_list("key_version", flat=True)) == {2}
    assert list(VaultKeyCopy.objects.filter(vault_id=vault_id).values_list("account__username", "key_version")) == [("ada", 2)]
    # Nobody else can rotate (or even see) the vault.
    _step_up(clients["kofi"])
    assert clients["kofi"].get(f"/api/v1/vault/vaults/{vault_id}/rotate/").status_code == 403


@pytest.mark.django_db
def test_a_new_owner_can_keep_or_drop_the_previous_owners_read_only_copy(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    _seal_everything(clients["ada"])
    _confirm(family_group, accounts["ada"].person, "deceased", accounts["yaw"], accounts["esi"])
    _past(SuccessionRelease.objects.all(), waiting_until=True)
    kofi = clients["kofi"]
    _accept_and_claim(kofi, SuccessionRelease.objects.get().id)
    _step_up(kofi)
    material = kofi.get(f"/api/v1/vault/vaults/{vault_id}/rotate/").json()
    assert [r["name"] for r in material["readers"]] == ["Ada"]
    ada_id = material["readers"][0]["account_id"]
    assert kofi.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", _rotation_body(material, readers=[ada_id]), format="json").status_code == 200
    assert VaultKeyCopy.objects.get(vault_id=vault_id, account=accounts["ada"]).key_version == 2
    material = kofi.get(f"/api/v1/vault/vaults/{vault_id}/rotate/").json()
    assert kofi.post(f"/api/v1/vault/vaults/{vault_id}/rotate/", _rotation_body(material), format="json").status_code == 200
    assert not VaultKeyCopy.objects.filter(vault_id=vault_id, account=accounts["ada"]).exists()


@pytest.mark.django_db
def test_rotation_waits_while_a_succession_is_under_way(family, family_group):
    accounts, clients, vault_id = family
    _line(clients["ada"], accounts, "kofi")
    _seal_everything(clients["ada"])
    _confirm(family_group, accounts["ada"].person, "incapacitated", accounts["yaw"], accounts["esi"])
    ada = clients["ada"]
    _step_up(ada)
    r = ada.get(f"/api/v1/vault/vaults/{vault_id}/rotate/")
    # Either refusal is right: an owner recorded as incapacitated may not reach the vault at all.
    assert r.status_code in (400, 403)
    if r.status_code == 400:
        assert "under way" in r.content.decode()
