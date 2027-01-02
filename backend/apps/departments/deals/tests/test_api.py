import pytest
from rest_framework.test import APIClient

from .helpers import family_book, member


def _c(account, fg):
    c = APIClient()
    c.force_authenticate(account)
    c.defaults["HTTP_X_FAMILY_GROUP_ID"] = str(fg.id)
    return c


def test_the_api_end_to_end(family_group):
    ama, kofi = member("ama", family_group), member("kofi", family_group)
    book, bank = family_book(family_group, ama)
    c = _c(ama, family_group)
    r = c.post("/api/v1/deals/", {"ownership": "family", "name": "Cement", "currency": "GHS", "profit_split": "equal", "entity_id": str(book.id),
                                  "account_id": str(bank.id), "partners": [{"person_id": str(kofi.person_id)}]}, format="json")
    assert r.status_code == 201, r.content
    d = r.json()
    assert {"id", "can", "partners", "moves", "status", "my_access"} <= set(d) and "add_money" in d["can"]
    assert _c(kofi, family_group).post(f"/api/v1/deals/{d['id']}/agree/").status_code == 200
    pid = [p["id"] for p in c.get(f"/api/v1/deals/{d['id']}/").json()["partners"] if not p["ours"]][0]
    for body in ({"kind": "put_in", "amount": "12000"}, {"kind": "put_in", "amount": "6000", "partner_id": pid}, {"kind": "money_back", "amount": "24000"}):
        assert c.post(f"/api/v1/deals/{d['id']}/moves/", body, format="json").status_code == 201
    assert c.post(f"/api/v1/deals/{d['id']}/undo/", {}, format="json").status_code == 200
    assert c.post(f"/api/v1/deals/{d['id']}/moves/", {"kind": "money_back", "amount": "24000"}, format="json").status_code == 201
    assert c.post(f"/api/v1/deals/{d['id']}/propose-close/").json()["status"] == "closing"
    assert _c(kofi, family_group).post(f"/api/v1/deals/{d['id']}/confirm/", {}, format="json").status_code == 200
    assert len(c.get("/api/v1/deals/").json()) == 1 and c.get("/api/v1/deals/waiting/").json() == []
