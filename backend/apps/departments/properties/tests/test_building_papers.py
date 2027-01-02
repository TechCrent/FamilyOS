"""Photos and papers on building work follow who sees the work, and quotes and receipts who sees its money."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.departments.documents import links
from apps.departments.documents.services import PERM_VIEW_COLLECTIVE, visible_documents
from apps.platform.common.exceptions import PermissionDeniedError

from .building_setup import build_family, client, family_house, give, project
from .test_property_stage1 import _grant

pytestmark = pytest.mark.django_db
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


@pytest.fixture
def w(family_group):
    p = build_family(family_group)
    prop = family_house(p, family_group)
    give(p, prop, "kofi", ["edit", "view"])
    give(p, prop, "ama", ["view"])
    _grant(p["yaw"], family_group, PERM_VIEW_COLLECTIVE)  # the documents officer, with no right here
    return {"p": p, "prop": prop, "proj": project(p, prop), "fg": family_group}


def _add(w, who, kind, title):
    _, doc = links.attach_upload(account=w["p"][who], family_group=w["fg"], record_type="BuildProject", record_id=str(w["proj"].id),
                                 upload=SimpleUploadedFile(f"{title}.pdf", PDF + title.encode(), content_type="application/pdf"), title=title, kind=kind)
    return doc


def _titles(w, who):
    return {d.title for d in visible_documents(account=w["p"][who], family_group=w["fg"])}


def test_papers_follow_the_work_and_quotes_follow_the_money(w):
    _add(w, "kofi", "plan", "Drawing")
    _add(w, "kofi", "quote", "Roof quote")
    assert _titles(w, "kofi") >= {"Drawing", "Roof quote"}
    assert _titles(w, "ama") == {"Drawing"}  # sees the work, not what it costs
    assert not _titles(w, "esi") and not _titles(w, "yaw")
    _, _, rows = links.linked_documents(account=w["p"]["ama"], family_group=w["fg"], record_type="BuildProject", record_id=str(w["proj"].id))
    assert [d.title for _, d in rows] == ["Drawing"]


def test_a_quote_taken_off_the_work_does_not_reach_the_documents_officer(w):
    link, _ = links.attach_upload(account=w["p"]["kofi"], family_group=w["fg"], record_type="BuildProject", record_id=str(w["proj"].id), title="Quote",
                                  upload=SimpleUploadedFile("q.pdf", PDF, content_type="application/pdf"), kind="quote")
    links.unlink(account=w["p"]["kofi"], family_group=w["fg"], link_id=link.id)
    assert "Quote" in _titles(w, "kofi") and "Quote" not in _titles(w, "yaw") and "Quote" not in _titles(w, "ama")


def test_only_people_who_plan_the_work_add_to_it_and_others_cannot_find_it(w):
    with pytest.raises(PermissionDeniedError):
        _add(w, "ama", "photo", "Mine")
    for who in ("esi", "yaw"):
        with pytest.raises(PermissionDeniedError):
            _add(w, who, "photo", "Mine")
        assert client(who, w["fg"]).get(f"/api/v1/documents/records/BuildProject/{w['proj'].id}/").status_code in (403, 404)


def test_a_private_propertys_building_papers_are_its_owners_alone(w):
    from apps.departments.properties import services as ps

    home = ps.propose_property(account=w["p"]["esi"], family_group=w["fg"], name="Esi's flat", city="Accra", ownership_choice="private")
    mine = {**w, "proj": project(w["p"], home, who="esi", name="Kitchen")}
    _add(mine, "esi", "plan", "Kitchen plan")
    assert "Kitchen plan" in _titles(w, "esi")
    for who in ("boss", "kofi", "ama", "yaw"):
        assert "Kitchen plan" not in _titles(w, who), who
