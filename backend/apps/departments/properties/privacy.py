"""Whether a property is private and whose it is. No imports of other property code, so any module can ask."""

from __future__ import annotations

from .models import Property


def business_of(prop):
    """The business a business-owned property belongs to, else None. Looked up once per object, and again when its ownership
    changes, or a property just given to a business would still read as having none."""
    key = (prop.ownership, str(prop.business_id or ""))
    known = getattr(prop, "_place_business", None)
    if known is not None and known[0] == key:
        return known[1]
    found = None
    if prop.ownership == Property.Ownership.BUSINESS and prop.business_id:
        from apps.departments.businesses.models import Business

        try:
            found = Business.objects.filter(id=prop.business_id).first()
        except (ValueError, TypeError):
            found = None
    prop._place_business = (key, found)
    return found


def is_private(prop) -> bool:
    if prop.ownership == Property.Ownership.INDIVIDUAL:
        return True
    biz = business_of(prop)
    if biz is None:  # its business is gone: nobody can say it was a family one, so it stays closed
        return prop.ownership == Property.Ownership.BUSINESS and bool(prop.business_id)
    return biz.ownership == "private"


def owned_by(business):
    """The properties a business owns, deleted ones too. They are private, family, frozen and handed over with it."""
    return Property.objects.filter(family_group_id=business.family_group_id, ownership=Property.Ownership.BUSINESS, business_id=business.id)


def owner_of(prop):
    """Whose a private property is, else None."""
    if prop.ownership == Property.Ownership.INDIVIDUAL:
        return prop.owner_person
    biz = business_of(prop)
    return biz.owner_person if biz is not None and biz.ownership == "private" else None


def choice_of(prop) -> str:
    """"private" | "family" | "business", as phones read it (a property always has one)."""
    return {Property.Ownership.INDIVIDUAL: "private", Property.Ownership.COLLECTIVE: "family"}.get(prop.ownership, "business")
