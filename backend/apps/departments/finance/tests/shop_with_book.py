"""A family shop and a private one, each with its own book, for the tests of what belongs to a place."""

import pytest

from apps.departments.businesses import services as bs
from apps.departments.finance import place_books
from apps.departments.finance.models import FinancialEntity
from apps.departments.places.tests.helpers import member
from apps.departments.properties import services as ps
from apps.departments.properties.tests.test_property_stage1 import _grant

BODY = {"name": "Shop money", "currency": "GHS", "account_name": "Till", "account_type": "cash"}


@pytest.fixture
def w(family_group):
    """nana owns the shop and its book (kofi keeps the till); sam runs the shop but has no access to its book; lee is a plain member; ada has a
    private shop with a private book."""
    p = {n: member(n, family_group) for n in ("admin", "nana", "kofi", "sam", "lee", "ada")}
    _grant(p["admin"], family_group, ps.PERM_ADMIN, bs.PERM_ADMIN, bs.PERM_VERIFY)
    shop = bs.propose_business(account=p["nana"], family_group=family_group, name="Corner Shop", structure="llc")
    bs.review_registration(account=p["admin"], business=shop, decision="approve")
    out = place_books.set_up(actor=p["nana"], family=family_group, kind_name="business", place_id=shop.id, d={**BODY, "keeper_id": str(p["kofi"].id)})
    book = FinancialEntity.objects.get(id=out["book"]["id"])
    bs.add_member(account=p["nana"], business=shop, member=p["sam"], role="administrator")  # runs the shop after its book was set up: no access to the book
    secret = bs.propose_business(account=p["ada"], family_group=family_group, name="Ada Secret Shop", ownership_choice="private")
    out2 = place_books.set_up(actor=p["ada"], family=family_group, kind_name="business", place_id=secret.id, d=BODY)
    return {"p": p, "shop": shop, "book": book, "till": book.accounts.get(), "family": family_group, "secret": secret,
            "ada_book": FinancialEntity.objects.get(id=out2["book"]["id"])}
